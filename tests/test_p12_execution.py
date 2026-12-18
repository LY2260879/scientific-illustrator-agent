"""Capability, cross-entry delivery, and bounded recovery regression cases."""
import json
from copy import deepcopy
from pathlib import Path
import queue
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image

from test_component_geometry import DESKTOP
from test_component_appearance_connections import plan_for_process, process
from test_delivery_audit import inspect, part, plan, rect, shape
from artwork_execution import prepare_artwork
from artwork_recovery import compare_recovery, save_artwork
from illustrator.com_client import IllustratorError
from illustrator.guarded_client import GuardedIllustratorClient
from layout.capability_preflight import check_applicability, recommend
from renderer import delivery_audit
from renderer.delivery_audit import _recovery_findings, _run_findings, check_receipt
from render_artwork import render_artwork
from swarm_draw import render
from swarm_primitives import validate_scene


def test_discovery_precedes_authored_geometry():
    rows = recommend([
        dict(id='Sleeve',family='shell',evidence='Orthographic drawing and confirmed diameter',
             projection='orthographic',section='circle',axis_and_dimensions=True),
        dict(id='Bed',family='spheres',evidence='Measured size range',projection='orthographic',
             radii=[1.4,2.0],known_nonintersecting_sites=True),
        dict(id='Tube',family='connection',evidence='Three visible route segments',segments=3),
    ])
    assert [row['status'] for row in rows]==['eligible','excluded','excluded']
    assert rows[1]['exclusions']==['polydisperse_radii']
    assert rows[2]['exclusions']==['multi_segment_routing']


def authored_shapes():
    def shell(name,x):
        base = dict(layer='Projection',group=name,x=x,width=36,fill='#5599CC')
        return [dict(base,id=name,kind='rect',y=25,height=50),
                dict(base,id=name+'Top',kind='ellipse',y=20,height=10)]
    return dict(width=170,height=100,items=shell('VesselA',10)+shell('VesselB',115)+[
        dict(layer='Projection',id='Transfer',kind='path',points=[[46,50],[115,50]],
             handles=[{'right':[70,42]},{'left':[92,56]}],stroke='#225599',stroke_width=2.0)])


def test_reverse_candidates_do_not_depend_on_authored_classes_or_claims():
    scene = authored_shapes()
    scene['capability_assessments'] = [dict(id='VesselA',capability='projected_cylinder_shells',
                                            reason_code='insufficient',evidence='Unknown')]
    results = check_applicability(scene)
    assert {row['evidence']['id'] for row in results['issues']}=={'VesselA','VesselB','Transfer'}
    assert all(row['code']=='COMPONENT_CANDIDATE_UNASSESSED' for row in results['issues'])


def test_polydisperse_exclusion_requires_actual_radius_variation():
    scene = dict(items=[dict(id=f'Bead{i}',kind='ellipse',layer='Projection',group='Particles',
                            x=i*12,y=30,width=10,height=10,gradient={'type':'radial'}) for i in range(6)])
    scene['capability_assessments'] = [dict(id='Bead0',capability='projected_sphere_arrays',
                                           reason_code='polydisperse_radii',evidence='Measured sizes')]
    assert len(check_applicability(scene)['issues'])==1
    scene['items'][2].update(width=9,height=9)
    assert not check_applicability(scene)['issues']


def test_flat_equal_circles_need_assessment_but_allow_documented_planar_marks():
    dots = [dict(id=f'Mark{i}',kind='ellipse',layer='Grid',x=i*12,y=0,width=8,height=8,
                 fill='#3498AB') for i in range(6)]
    scene = dict(items=dots)
    assert check_applicability(scene)['issues'][0]['code']=='COMPONENT_CANDIDATE_UNASSESSED'
    scene['capability_assessments'] = [dict(id='Mark0',capability='projected_sphere_arrays',
        reason_code='planar_marks',evidence='The drawing legend labels each dot as a planar sampling site.')]
    assert not check_applicability(scene)['issues']
    for dot in dots:
        dot['gradient'] = {'type':'radial'}
    assert check_applicability(scene)['issues']


def test_polydisperse_evidence_cannot_borrow_a_different_layer_or_ellipse():
    dot = dict(id='Site',kind='ellipse',layer='A',group='Field',x=0,y=0,width=8,height=8)
    scene = dict(items=[dot,dict(dot,id='Other',layer='B',width=9,height=9),
                        dict(dot,id='Cap',width=20,height=4)], capability_assessments=[
        dict(id='Site',capability='projected_sphere_arrays',reason_code='polydisperse_radii',
             evidence='Measured sample')])
    assert check_applicability(scene)['issues']
    scene['items'][1]['layer']='A'
    assert not check_applicability(scene)['issues']


def test_source_comparison_rejects_missing_metadata_changed_source_and_extra_bindings(tmp_path):
    scene = process()
    spec = tmp_path/'plan.json'
    spec.write_text(json.dumps(plan_for_process(scene)),encoding='utf8')
    prepared = prepare_artwork(scene,spec)
    output = tmp_path/'built.ai'
    output.write_bytes(b'unit test fixture')
    run = prepared.execution_report(output,range(len(prepared.scene['items'])),'render_artwork')
    receipt = dict(construction=dict(run=run,bindings=prepared.bindings({})))
    prepared.check_source(receipt)
    changed = deepcopy(scene)
    changed['components']['instances'][1]['overrides']['height'] += .1
    with pytest.raises(ValueError,match='source_sha256'):
        prepare_artwork(changed,spec).check_source(receipt)
    incomplete = deepcopy(run)
    del incomplete['applicability']
    assert _run_findings(incomplete,'artwork',run['ai_sha256'],run['plan_sha256'])[0]['severity']=='FAILED'
    receipt['construction']['bindings']['SCI_PATH_Divider'].append('native_gradients')
    with pytest.raises(ValueError,match='bindings'):
        prepared.check_source(receipt)


def test_save_failure_preserves_canvas_and_previous_diagnostics(tmp_path):
    scene = dict(width=90,height=50,items=[dict(id='Panel',kind='rect',layer='Art',
                 x=1,y=1,width=25,height=20,fill='#7799A0')])
    spec = tmp_path/'plan.json'
    spec.write_text(json.dumps(plan(part('panel','rect',native_names=['SCI_PATH_Panel'],
        capabilities=['native_primitives']),entry='artwork')),encoding='utf8')
    existing = tmp_path/'test.execution-failure.json'
    existing.write_text('first diagnostic',encoding='utf8')
    failure = IllustratorError('Save failed',code='ILLUSTRATOR_SAVE_FAILED',native_number=8700)
    with patch('render_artwork.IllustratorClient') as factory, patch('render_artwork.initialize_scene'), \
         patch('render_artwork.draw_primitive_wave'), patch('render_artwork.verify_scene'), \
         patch('render_artwork.text_recovery_events',return_value=[]), \
         patch('render_artwork.save_artwork',side_effect=failure):
        with pytest.raises(IllustratorError,match='Save failed'):
            render_artwork(scene,tmp_path/'test.ai',delivery_plan=spec,close_after_render=True)
    session = factory.return_value.__enter__.return_value
    assert all('close(' not in call.args[0] for call in session.execute_jsx.call_args_list)
    assert existing.read_text(encoding='utf8')=='first diagnostic'
    assert len(list(tmp_path.glob('*.execution-failure.json')))==2
    assert not (tmp_path/'delivery-audit.json').exists()


@pytest.mark.parametrize('points, handles', [
    ([[0,0],[5,5],[0,0]], None),
    ([[0,0],[5,5],[5,5],[3,6]], [{},{},{},{}]),
])
def test_zero_length_closed_edges_stop_before_execution(points,handles):
    path = dict(id='Panel',kind='path',layer='Geometry',closed=True,points=points)
    if handles is not None:
        path['handles'] = handles
    with pytest.raises(ValueError,match='closed path'):
        validate_scene(dict(width=75,height=60,items=[path]))


def test_preparation_preserves_actual_component_port_and_scene_identity(tmp_path):
    scene = process()
    target = tmp_path/'delivery-plan.json'
    delivery = plan_for_process(scene)
    target.write_text(json.dumps(delivery),encoding='utf8')
    assert not prepare_artwork(scene,target).applicability['issues']
    next(part for part in delivery['parts'] if part['entity_id']=='Collar')['foreground_occluders'] = []
    target.write_text(json.dumps(delivery),encoding='utf8')
    prepared = prepare_artwork(scene,target)
    findings = prepared.applicability['issues']
    assert [(row['code'],row['part'],row['evidence']['foreground']) for row in findings] == [
        ('SCENE_OCCLUSION_NOT_IN_PLAN','Collar/art','CollarDetail/art')]
    assert prepared.manifest['Column']['native_group']=='SCI_GROUP_Component_Column'
    assert prepared.connection_summary()['Transfer']['to_port'].startswith('Column/')
    output = tmp_path/'built.ai'
    output.write_bytes(b'mock')
    count = len(prepared.scene['items'])
    with pytest.raises(ValueError,match='Incomplete'):
        prepared.execution_report(output,[0]*count,'swarm_artwork')
    run = prepared.execution_report(output,list(reversed(range(count))),'swarm_artwork')
    assert _run_findings(run,'artwork',run['ai_sha256'],run['plan_sha256'])==prepared.applicability['issues']
    assert _run_findings(run,'artwork','0'*64,run['plan_sha256'])[0]['code']=='EXECUTION_RECORD_MISMATCH'


def test_readback_failure_keeps_native_edit_probes_available():
    row = dict(id='0',parent=None,name='label',kind='TextFrame',bounds=[0,1,2,3],editable=True,
               text='Measured',font_readback_error=dict(first='PARM',second='PARM',attempts=2))
    result = inspect(plan(part('label','text','native_text',capabilities=['native_text'],
                               edit_operations=['move','edit_text'])),row,execution={'label':['native_text']})
    assert [r['code'] for r in result[3]]==['TEXT_FONT_READBACK_UNAVAILABLE']
    assert {r['operation'] for r in result[4]}=={'move','edit_text'}


@pytest.mark.parametrize('confirmed, width, ordered, passes', [
    (True, 8, True, True),
    (True, 75, True, False),
    (False, 8, True, False),
    (True, 8, False, False),
])
def test_gradient_occlusion_requires_positive_clearance_evidence(confirmed,width,ordered,passes):
    background = shape('back',int(ordered),rect(10,10,100,50))
    foreground = shape('front',int(not ordered),rect(10,10,width,50))
    foreground['paths'][0].update(fill='GradientColor',opaque_gradient_fill=confirmed)
    raw = plan(part('back',foreground_occluders=['figure/front']),part('front'))
    rows = [foreground,background] if ordered else [background,foreground]
    _,_,_,findings,probes,_ = inspect(raw,*rows)
    visibility = next(request for request in probes if request['operation']=='hide')
    assert ('opaque_gradient_overlap_upper_bound' in visibility) is passes
    assert any(row['code']=='OCCLUSION_PAINT_NOT_FULLY_MODELED' for row in findings) is not passes


def test_8700_enters_one_recovery_only_and_timeout_does_not(tmp_path):
    target = tmp_path/'art.ai'
    class Client:
        available=True
        def save_document(self,path):
            raise self.failure
    client=Client()
    with patch('artwork_recovery._recover',return_value={'restored':True}) as recover:
        client.failure=IllustratorError('8700',code='ILLUSTRATOR_SAVE_FAILED',native_number=8700)
        assert save_artwork(client,target,target.with_suffix('.png'),{}, {},allow_recovery=True)=={'restored':True}
        recover.assert_called_once()
        client.failure=IllustratorError('unknown completion',code='ILLUSTRATOR_COMMAND_TIMEOUT')
        with pytest.raises(IllustratorError,match='unknown completion'):
            save_artwork(client,target,target.with_suffix('.png'),{}, {},allow_recovery=True)
        recover.assert_called_once()


def test_recovery_threshold_and_non_text_pixel_evidence(tmp_path):
    name = 'SCI_TEXT_Tag'
    scene = dict(width=20,height=20,items=[dict(id='Tag',kind='text',font='ArialMT')])
    before = {name:dict(bounds=[4,4,8,8],font='ArialMT',size='10',leading='12')}
    after = {name:dict(before[name],bounds=[4,5.01,8,9.01])}
    before_file,after_file = tmp_path/'before.png',tmp_path/'after.png'
    image = Image.new('RGB',(20,20), '#ffffff')
    image.save(before_file)
    image.putpixel((0,0),(0,0,0))
    image.save(after_file)
    record = compare_recovery(before,after,before_file,after_file,scene)
    assert record['non_text_changed_pixels']==1
    assert record['max_text_bounds_drift_pt']>1
    record.update(mode='editable_svg_snapshot',snapshot_sha256='1'*64,ai_sha256='2'*64,native_match=True)
    assert _recovery_findings(record,'2'*64)[0]['severity']=='REVIEW_REQUIRED'
    record.update(max_text_bounds_drift_pt=1,non_text_changed_pixels=0)
    assert not _recovery_findings(record,'2'*64)


@DESKTOP
def test_artwork_swarm_worker_and_instant_match_final_evidence(tmp_path):
    scene = process()
    spec = tmp_path/'delivery-plan.json'
    spec.write_text(json.dumps(plan_for_process(scene)),encoding='utf8')
    output = tmp_path/'instant.ai'
    ordinary = render_artwork(scene,output,delivery_plan=spec,close_after_render=True)
    assert ordinary['delivery_status']=='PASSED',ordinary
    expected = check_receipt(output,spec)
    p = prepare_artwork(scene,spec)
    folder = tmp_path/'swarm'
    folder.mkdir()
    args = SimpleNamespace(scene_json=True,output_dir=folder,delivery_plan=spec,agents=3,duration=0,
                           artboard_rect=[10,10,200,200],manual_align=False,calibration_timeout=1,start_delay=0)
    ready,cancel = threading.Event(),threading.Event()
    ready.set()
    result = {}
    render(args,None,len(p.scene['items']),queue.Queue(),ready,cancel,result,p)
    assert result['report']['status']=='complete',result
    actual = check_receipt(folder/'swarm.ai',spec)
    assert actual['construction']['bindings']==expected['construction']['bindings']
    assert actual['construction']['run']['connections']==expected['construction']['run']['connections']
    assert actual['coverage']==expected['coverage']
    assert len(actual['probe_results'])==len(expected['probe_results'])
    for receipt in (actual,expected):
        p.check_source(receipt)
        wrong = deepcopy(receipt['construction']['run'])
        wrong['connections']['Transfer']['from_port'] = wrong['connections']['Transfer']['to_port']
        assert delivery_audit._run_native_findings(wrong,receipt['native'])[0]['code']=='BOUND_PORT_GEOMETRY_MISMATCH'
        wrong = deepcopy(receipt['construction']['run'])
        wrong['components']['Column']['native_parts'] = wrong['components']['Reservoir']['native_parts']
        assert delivery_audit._run_native_findings(wrong,receipt['native'])[0]['code']=='COMPONENT_EXECUTION_MAPPING_MISMATCH'


@pytest.mark.parametrize('interruption',['cancel','document_switch'])
def test_interrupted_swarm_cannot_publish_or_save(tmp_path,interruption):
    items = [dict(id=name,kind='rect',layer='Main',x=10+i*40,y=10,width=30,height=20,fill='#7799A0')
             for i,name in enumerate(('PanelA','PanelB'))]
    prepared = prepare_artwork(dict(width=130,height=80,items=items))
    args = SimpleNamespace(scene_json=True,output_dir=tmp_path,delivery_plan=tmp_path/'plan.json',
                           agents=2,duration=0,artboard_rect=[10,10,200,200],manual_align=False,
                           calibration_timeout=1,start_delay=0)
    ready,cancel = threading.Event(),threading.Event()
    ready.set()

    class InterruptingQueue(queue.Queue):
        def put(self,event):
            if interruption=='cancel' and event.get('wave')==2:
                cancel.set()
            super().put(event)

    switched = IllustratorError('SCI_DOCUMENT_CHANGED',code='ILLUSTRATOR_DOCUMENT_CHANGED')
    result = {}
    waves = [[{'indices':[0]}],[{'indices':[1]}]]
    with patch('swarm_draw.IllustratorClient') as factory, patch('swarm_draw.illustrator_window',return_value=0), \
         patch('swarm_primitives.initialize_scene'), patch('swarm_primitives.plan_primitive_waves',return_value=waves), \
         patch('swarm_primitives.draw_primitive_wave',side_effect=['',switched]) as draw, \
         patch('swarm_draw.save_artwork') as save, patch('swarm_draw.verify_delivery') as audit:
        render(args,None,2,InterruptingQueue(),ready,cancel,result,prepared)
    assert result['report']['status']==('cancelled' if interruption=='cancel' else 'failed')
    assert [step['indices'] for step in result['report']['steps']]==[[0]]
    assert draw.call_count==(1 if interruption=='cancel' else 2)
    save.assert_not_called()
    audit.assert_not_called()
    client = factory.return_value.__enter__.return_value
    assert all('close(' not in call.args[0] for call in client.execute_jsx.call_args_list)
    assert not (tmp_path/'delivery-audit.json').exists()


@DESKTOP
@pytest.mark.parametrize('corrupt_snapshot',[False,True])
def test_injected_8700_recovers_real_editable_snapshot(tmp_path,corrupt_snapshot):
    scene = dict(width=130,height=80,items=[dict(id='Panel',kind='rect',layer='Test',x=10,y=10,
                                                  width=30,height=20,fill='#7799A0')])
    target = tmp_path/'plan.json'
    target.write_text(json.dumps(plan(part('panel','rect',native_names=['SCI_PATH_Panel'],
                                           capabilities=['native_primitives']),entry='artwork')),encoding='utf8')
    class FailsFirstSave(GuardedIllustratorClient):
        def release_active_document(self):
            if corrupt_snapshot:
                # Verify preservation before disposing of this test's guarded document.
                assert self.execute_jsx('app.activeDocument.pathItems.getByName("SCI_PATH_Panel").name;')=='SCI_PATH_Panel'
                self.execute_jsx('app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); "closed test panel";')
            super().release_active_document()

        def save_document(self,path):
            raise IllustratorError('Injected completed save error',code='ILLUSTRATOR_SAVE_FAILED',native_number=8700)

        def execute_jsx(self,script,**kwargs):
            if corrupt_snapshot and 'options.preserveEditability=true' in script:
                folder = next(tmp_path.glob('recovered-recovery-*'))
                (folder/'editable.svg').write_text('<svg></svg>',encoding='utf8')
                return 'snapshot complete'
            return super().execute_jsx(script,**kwargs)

    ai = tmp_path/'recovered.ai'
    with patch('render_artwork.IllustratorClient',FailsFirstSave):
        if corrupt_snapshot:
            with pytest.raises(IllustratorError,match='no complete Illustrator edit data') as failure:
                render_artwork(scene,ai,delivery_plan=target,close_after_render=True)
            assert failure.value.code=='ILLUSTRATOR_SAVE_FAILED'
            assert not ai.exists() and not (tmp_path/'delivery-audit.json').exists()
            record = json.loads(next(tmp_path.glob('*/recovery.json')).read_text(encoding='utf8'))
            assert record['status']=='failed' and 'Injected completed save error' in record['original_error']
            return
        result = render_artwork(scene,ai,delivery_plan=target,close_after_render=True)
    assert result['delivery_status']=='PASSED',result
    receipt = check_receipt(ai,target)
    assert receipt['recovery_mode']=='editable_svg_snapshot'
    assert receipt['recovery']['non_text_changed_pixels']==0
    assert receipt['recovery']['steps'].count('reopened_native_copy_verified')==1
    assert 'Injected completed save error' in receipt['recovery']['original_error']


@DESKTOP
@pytest.mark.parametrize('fail_twice',[False,True])
@pytest.mark.parametrize('stage',['first font size','text fill'])
def test_write_parm_attempts_one_native_rebuild(fail_twice,stage):
    from swarm_primitives import installation_script, draw_primitive_wave, text_recovery_events, verify_scene
    scene = dict(width=130,height=80,items=[dict(id='Label',kind='text',layer='Test',x=10,y=10,width=100,
        height=20,text='Reference',font='ArialMT',size=12,fill='#000000',align='left')])
    key='P12NativeFontProbe'
    install = installation_script(scene,key)
    marker = f'stage = "{stage}";'
    fault = ('var probe=$.global['+json.dumps(key)+'];if(!probe.injected||'+str(fail_twice).lower()+')'
             '{probe.injected=true;throw Error("1346458189 (\'PARM\')");}')
    assert install.count(marker)==1
    with GuardedIllustratorClient() as client:
        client.create_document(130,80)
        try:
            client.execute_jsx(install.replace(marker,marker+fault))
            if fail_twice:
                with pytest.raises(IllustratorError) as failure:
                    draw_primitive_wave(client,scene,key,[0],1,1)
                assert failure.value.code=='ILLUSTRATOR_PARM'
                assert text_recovery_events(client,key)[0]['status']=='failed'
            else:
                draw_primitive_wave(client,scene,key,[0],1,1)
                assert text_recovery_events(client,key)[0]['status']=='rebuilt'
                assert verify_scene(client,scene)['path_items']==0
            events = text_recovery_events(client,key)
            assert len(events)==1 and events[0]['stage']==stage
        finally:
            if client.available:
                client.execute_jsx('app.activeDocument.close(SaveOptions.DONOTSAVECHANGES);'
                                   'delete $.global.P12NativeFontProbe;"closed";')


@DESKTOP
def test_audit_parm_readback_preserves_remaining_checks(tmp_path):
    scene = dict(width=130,height=80,items=[dict(id='Label',kind='text',layer='Test',x=10,y=10,width=100,
        height=20,text='Reference',font='ArialMT',size=12,fill='#000000',align='left')])
    target = tmp_path/'plan.json'
    target.write_text(json.dumps(plan(part('label','text','native_text',native_names=['SCI_TEXT_Label'],
        capabilities=['native_text'],edit_operations=['move','edit_text']),entry='artwork')),encoding='utf8')
    probe = tmp_path/'inject-readback.jsx'
    source = delivery_audit.PROBE_JSX.read_text(encoding='utf8')
    original = 'row.font = frame.textRange.characterAttributes.textFont.name;'
    assert source.count(original)==2
    probe.write_text(source.replace(original,'throw Error("1346458189 (\'PARM\')");'),encoding='utf8')
    ai = tmp_path/'label.ai'
    with patch.object(delivery_audit,'PROBE_JSX',probe):
        result = render_artwork(scene,ai,delivery_plan=target,close_after_render=True)
    assert result['delivery_status']=='REVIEW_REQUIRED',result
    receipt=json.loads((tmp_path/'delivery-audit.json').read_text(encoding='utf8'))
    assert [row['code'] for row in receipt['issues']]==['TEXT_FONT_READBACK_UNAVAILABLE']
    assert {r['operation'] for r in receipt['probe_results'] if r['passed']}=={'move','edit_text'}
