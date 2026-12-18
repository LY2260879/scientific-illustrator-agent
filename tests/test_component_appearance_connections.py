"""P1.1 parameter, native appearance and attachment regressions."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
from time import perf_counter

import pytest
from PIL import Image, ImageChops

from test_component_geometry import DESKTOP, ROOT, index, plan_for, source, write_json
from illustrator.com_client import IllustratorError, jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from layout.arrow_geometry import split
from layout.component_geometry import project_components
from layout.occlusion import compile_spatial
from layout.solid_geometry import Camera
from models.delivery_plan import DeliveryPlan
from render_artwork import render_artwork
from renderer.delivery_audit import check_receipt
from swarm_primitives import draw_primitive_wave, validate_scene


def process():
    return json.loads((ROOT/'examples/specs/component_process.json').read_text(encoding='utf-8'))


def variant(scene):
    revised = deepcopy(scene)
    revised['components']['instances'][1]['overrides'].update(height=2.82, radius=1.04, stroke_width=2.3)
    revised['components']['instances'][2]['overrides'] = dict(
        radius=.19, site_fills={'site_1_0_1': '#98A846'},
        radial_highlight=dict(focus=[.18,-.31], stops=[dict(offset=0,mix=.73),dict(offset=100,mix=-.38)]),
    )
    return revised


def test_radial_color_interpolates_from_each_site_and_preserves_path_count():
    scene = process()
    styled, native = project_components(scene)
    spec = scene['components']['definitions']['Packing']['params']
    items = index(styled)
    leaf = items['GranularBed__site_1_0_1']
    assert leaf['kind']=='ellipse' and leaf['stroke_width']==.9
    assert leaf['fill']=='#D89961'
    assert leaf['gradient']['center'] == pytest.approx([leaf['x']+.68*leaf['width']/2, leaf['y']+.65*leaf['height']/2])
    assert leaf['gradient']['stops'] == [
        {'offset':0, 'color':'#F4E3D4'}, {'offset':44, 'color':'#DDA574'}, {'offset':100, 'color':'#865F3C'}]
    assert len(native['GranularBed']['parts']) == math.prod(spec['counts'])
    assert index(styled)['Reservoir__cap']['stroke_width']==1.65
    validate_scene(styled)


def test_legacy_styles_and_order_remain_optional():
    for case in ('water','materials'):
        original = source(case)
        equivalent = deepcopy(original)
        for definition in equivalent['components']['definitions'].values():
            definition['params'].update(stroke=None, stroke_width=None)
            if definition['kind']=='sphere_array':
                definition['params']['radial_highlight'] = None
        assert project_components(original) == project_components(equivalent)
        assert compile_spatial(original) == compile_spatial(equivalent)


@pytest.mark.parametrize('overrides, message', [
    ({'stroke_width': 0}, 'positive'),
    ({'stroke': None}, 'Provide stroke and stroke_width'),
    ({'stroke': 'red'}, '#RRGGBB'),
    ({'radial_highlight': {'focus':[1,1], 'stops':[]}}, 'inside'),
    ({'radial_highlight': {'stops':[{'offset':0,'mix':1.1},{'offset':100,'mix':0}]}}, 'ascending highlight'),
    ({'radial_highlight': {'stops':[{'offset':10,'mix':.2},{'offset':100,'mix':0}]}}, 'span 0..100'),
])
def test_invalid_appearance_fails_preflight(overrides, message):
    scene = process()
    scene['components']['instances'][2]['overrides'] = overrides
    with pytest.raises(ValueError, match=message):
        compile_spatial(scene)


def test_reduced_counts_requires_valid_replacement_site_fills():
    scene = process()
    packing = scene['components']['instances'][2]
    packing['overrides'] = {'counts':[2,2,2]}
    with pytest.raises(ValueError, match='existing sites'):
        compile_spatial(scene)
    packing['overrides']['site_fills'] = {'site_0_0_0': '#C07050'}
    lowered = index(compile_spatial(scene))
    assert lowered['GranularBed__site_1_0_1']['fill']=='#4C9A98'
    assert lowered['GranularBed__site_0_0_0']['fill']=='#C07050'
    packing['overrides']['site_fills'] = {}
    assert index(compile_spatial(scene))['GranularBed__site_0_0_0']['fill']=='#4C9A98'


def assert_terminals(scene, pipe, manifest, spec):
    camera = Camera.from_spec(scene['camera'])
    for position, field, side in ((0,'from','right'),(1,'to','left')):
        component, name=spec[field].split('/')
        port=manifest[component]['ports'][name]
        assert pipe['points'][position]==port['screen']
        end = camera.project(camera.to_view(port['world']))
        assert pipe['points'][position]==pytest.approx(end)
        lead=spec['lead']
        out=[c+lead*d for c,d in zip(port['world'],port['outward'])]
        assert pipe['handles'][position][side]==pytest.approx(camera.project(camera.to_view(out)))


def test_ports_resolve_per_instance_and_connect_different_geometry_families():
    scene = process()
    lowered, manifest = project_components(scene)
    pipe = index(lowered)['Transfer']
    spec = scene['components']['connections'][0]
    assert_terminals(scene, pipe, manifest, spec)
    moved = variant(scene)
    lowered_again, newer = project_components(moved)
    next_pipe = index(lowered_again)['Transfer']
    assert_terminals(moved, next_pipe, newer, spec)
    assert pipe['points'][0]==next_pipe['points'][0]
    assert pipe['points'][1]!=next_pipe['points'][1]
    assert manifest['Reservoir']==newer['Reservoir']
    cl = scene['components']['definitions']['Packing']['params']
    cl['ports']={'test': {'site':'site_0_0_0','direction':[-1,0,0]}}
    spec['to']='GranularBed/test'
    lowered, manifest = project_components(scene)
    tangent_site=manifest['GranularBed']['ports']['test']
    assert tangent_site['world'][0]==pytest.approx(cl['origin'][0]-cl['radius'])
    assert_terminals(scene, index(lowered)['Transfer'], manifest, spec)


def test_cap_and_base_ports_follow_the_model_axis():
    scene = process()
    params=scene['components']['definitions']['Shell']['params']
    params['ports'].update(inlet={'surface':'base'}, outlet={'surface':'end'})
    original=project_components(scene)[1]['Reservoir']['ports']
    assert original['inlet']['world']==params['origin']
    assert original['outlet']['world']==pytest.approx([
        *params['origin'][:2],params['origin'][2]+params['height'],
    ])
    assert original['inlet']['outward']==[0,0,-1] and original['outlet']['outward']==[0,0,1]
    params['inner_radius']=.7
    with pytest.raises(ValueError, match='open end has no center surface'):
        compile_spatial(scene)


@pytest.mark.parametrize('target, error', [
    ('missing', 'Unknown connection port'),
    ('coincident', 'distinct projected endpoints'),
    ('axial', 'nonzero and nonparallel'),
    ('depth', 'no projected tangent'),
    ('duplicate-id', 'Conflicting connection ID'),
    ('unpainted', 'needs a painted stroke'),
])
def test_invalid_connections_fail_before_illustrator(target, error):
    scene = process()
    spec = scene['components']['connections'][0]
    recipe = scene['components']['definitions']['Shell']['params']
    if target=='missing':
        spec['to']='Column/unknown'
    elif target=='coincident':
        spec['to']=spec['from']
    elif target=='axial':
        recipe['ports']['transfer']['direction']=[0,0,2]
    elif target=='depth':
        camera=Camera.from_spec(scene['camera'])
        packing=scene['components']['definitions']['Packing']['params']
        packing['ports']={'hidden':{'site':'site_0_0_0','direction':list(camera.axes[2])}}
        spec['to']='GranularBed/hidden'
    elif target=='duplicate-id':
        spec['id']='Divider'
    else:
        spec.update(stroke=None,stroke_width=None)
    with pytest.raises(ValueError, match=error):
        compile_spatial(scene)


def test_native_error_classifies_parm_without_retry():
    class Failing:
        def execute_jsx(self, call):
            return "ERROR|Title|line 240: 1346458189 ('PARM') [first font size]"

    with pytest.raises(IllustratorError, match='Title.*first font size') as caught:
        draw_primitive_wave(Failing(), {}, 'temporary', [0], 1, 1)
    assert caught.value.code=='ILLUSTRATOR_PARM'


def plan_for_process(scene):
    parts = []
    foreground = {
        'Collar': ['CollarDetail/art'],
        'Inset': ['GranularBed/component'],
        'Reservoir': ['Transfer/pipe'],
        'Column': ['Transfer/pipe'],
    }
    for item in scene['items']:
        kind = item['kind']
        text = kind=='text'
        geometry = ('text' if text else 'curve' if item.get('radius') else
                    'rect' if kind=='rect' else 'unknown')
        parts.append(dict(entity_id=item['id'], part_id='art', geometry=geometry,
                          role='linework' if kind=='path' else 'figure',
                          strategy_rationale='Native science label, schematic detail or panel geometry.',
                          native_names=[('SCI_TEXT_' if text else 'SCI_PATH_')+item['id']],
                          build_strategy='native_text' if text else 'primitive',
                          capabilities=['native_text' if text else 'native_primitives'],
                          foreground_occluders=foreground.get(item['id'], []), protected_features=[],
                          edit_operations=['move','edit_text'] if text else ['move']))
    for ident, entry in project_components(scene)[1].items():
        cap = 'projected_sphere_arrays' if entry['kind']=='sphere_array' else 'projected_cylinder_shells'
        parts.append(dict(entity_id=ident, part_id='component', geometry=entry['kind'],
                          strategy_rationale='Projected reusable component with native editable appearance.',
                          native_names=['SCI_GROUP_'+entry['group']], build_strategy='procedural',
                          capabilities=[cap], foreground_occluders=foreground.get(ident, []),
                          edit_operations=['move','scale','recolor'], protected_features=[]))
    parts.append(dict(entity_id='Transfer', part_id='pipe', geometry='curve', role='linework',
                      strategy_rationale='Stroked cubic bounded by projected shell ports.',
                      native_names=['SCI_PATH_Transfer'], build_strategy='procedural',
                      capabilities=['native_primitives','component_connections'],
                      foreground_occluders=['Collar/art','CollarDetail/art'],
                      edit_operations=['move','scale','recolor'], protected_features=[]))
    plan = dict(version=1,entry='artwork',parts=parts)
    DeliveryPlan.parse(plan)
    return plan


FONT_STATUS = """(function() {
    var fonts=['ArialMT','Arial-BoldMT'], result=[app.version,app.documents.length];
    for(var i=0;i<fonts.length;i++){
        try {result.push(app.textFonts.getByName(fonts[i]).name);}
        catch(e) {result.push(fonts[i]+': '+e.message);}
    }
    return result.join('|');
})()"""


def pixel_probe(folder, ai, pipe):
    target = folder/'scratch.ai'
    target.write_bytes(ai.read_bytes())
    prefix = '$.global.SCI_P11Probe'
    captures=[folder/f'pipe-{state}.png' for state in ('covered','revealed','restored')]
    with GuardedIllustratorClient() as client:
        client.execute_jsx(prefix+'=app.open(new File('+jsx_literal(target.as_posix())+')); "open";',
                           owned_document=False)
        try:
            for i,path in enumerate(captures):
                client.execute_jsx(prefix+f""".activate(); var d=app.activeDocument;
                    d.pathItems.getByName('SCI_PATH_Collar').hidden={str(i==1).lower()};
                    d.pathItems.getByName('SCI_PATH_CollarDetail').hidden={str(i==1).lower()};
                    var o=new ExportOptionsPNG24(); o.antiAliasing=true; o.artBoardClipping=true;
                    o.transparency=false; o.horizontalScale=100; o.verticalScale=100;
                    d.exportFile(new File({jsx_literal(path.as_posix())}), ExportType.PNG24, o);
                    "captured";""", owned_document=False)
        finally:
            if client.available:
                client.execute_jsx(prefix+'.close(SaveOptions.DONOTSAVECHANGES); delete '+prefix+'; "closed";',
                                   owned_document=False)
    p, q = pipe['points']
    handles = pipe['handles']
    curve = (p,handles[0]['right'],handles[1]['left'],q)
    # Sample the pipe continuously across the overlay and at its two exposed sides.
    pixels=[tuple(map(round, split(curve,t)[0][-1])) for t in (.3,.44,.5,.56,.7)]
    with Image.open(captures[0]) as before, Image.open(captures[1]) as shown, Image.open(captures[2]) as again:
        covered=[before.getpixel(p) for p in pixels]
        revealed=[shown.getpixel(p) for p in pixels]
        assert all(color==(43,103,119) for color in revealed)
        assert covered[0]==revealed[0] and covered[-1]==revealed[-1]
        assert covered[2]!=revealed[2]
        assert ImageChops.difference(before,again).getbbox() is None
    write_json(folder/'pixel-probe.json',dict(points=pixels,covered=covered,revealed=revealed,restored_exact=True))


@DESKTOP
def test_process_reopens_with_native_labels_radial_stroke_connections_and_occlusion(tmp_path):
    folder = Path(os.environ.get('P11_EVIDENCE_DIR', str(tmp_path)))
    folder.mkdir(parents=True, exist_ok=True)
    with GuardedIllustratorClient() as client:
        fonts = client.execute_jsx(FONT_STATUS, owned_document=False).split('|')
    diagnostic = dict(illustrator=fonts[0], documents_before=int(fonts[1]), font_catalog=fonts[2:], runs=[])
    log = folder/'text-diagnostics.json'
    write_json(log,diagnostic)
    observed = {}
    first = process()
    for name,scene in (('initial',first),('variant',variant(first))):
        run=folder/name
        run.mkdir()
        write_json(run/'scene.json',scene)
        plan=write_json(run/'delivery-plan.json',plan_for_process(scene))
        ai=run/'artwork.ai'
        started=perf_counter()
        try:
            result=render_artwork(scene,ai,delivery_plan=plan,close_after_render=True,preview_scale=400)
        except (RuntimeError, ValueError) as exc:
            diagnostic['runs'].append(dict(run=name,code=getattr(exc,'code',type(exc).__name__),message=str(exc)))
            write_json(log,diagnostic)
            raise
        diagnostic['runs'].append(dict(run=name,delivery=result['delivery_status'], warnings=result['warnings']))
        write_json(log,diagnostic)
        write_json(run/'render.json',dict(result,elapsed_seconds=perf_counter()-started))
        assert result['delivery_status']=='PASSED', result['delivery_issues']
        audit=check_receipt(ai,plan)
        assert audit['native']['reopened'] and not audit['unmapped']
        assert audit['native']['raster']==audit['native']['placed']==0
        assert audit['native']['counts']['text']==8
        assert 'component_connections' in audit['strategies']['Transfer/pipe']['runtime_capabilities']
        assert all(row['passed'] and row['restored'] for row in audit['probe_results'])
        rows={row['name']:row for row in audit['native']['rows'] if row['kind']!='GroupItem'}
        observed[name]=rows
        lowered=index(compile_spatial(scene))
        for item in lowered.values():
            if item.get('stroke'):
                paths=rows['SCI_PATH_'+item['id']]['paths']
                assert all(path['stroke']==item['stroke'].lower() for path in paths)
                assert all(path['width']==pytest.approx(item['stroke_width'],abs=.02) for path in paths)
            gradient=item.get('gradient')
            if gradient and gradient.get('type')=='radial':
                native=rows['SCI_PATH_'+item['id']]['paths'][0]['gradient']
                assert native['type']=='radial'
                assert native['origin']==pytest.approx(gradient['center'], abs=1.001)
                assert native['radius']==pytest.approx(item['width']/2, abs=.02)
                assert [stop['color'] for stop in native['stops']]==[stop['color'].lower() for stop in gradient['stops']]
        pipe=rows['SCI_PATH_Transfer']['paths'][0]
        assert not pipe['closed'] and pipe['fill'] is None and len(pipe['nodes'])==2
        expected_pipe=lowered['Transfer']
        for node,expected in zip(pipe['nodes'],expected_pipe['points']):
            assert node[0]==pytest.approx(expected,abs=.02)
        assert pipe['nodes'][0][2]==pytest.approx(expected_pipe['handles'][0]['right'],abs=.02)
        assert pipe['nodes'][1][1]==pytest.approx(expected_pipe['handles'][1]['left'],abs=.02)
        for row in scene['items']:
            if row['kind']=='text':
                assert rows['SCI_TEXT_'+row['id']]['text']==row['text']
        with Image.open(run/'artwork.png') as image:
            assert image.size==(3840,2240)
            # Compare the frontmost sphere focus against a point toward its darker rim.
            front=next(entry for entry in audit['native']['rows'] if entry['name'].startswith('SCI_PATH_GranularBed__'))
            sphere=lowered[front['name'].removeprefix('SCI_PATH_')]
            cx,cy=sphere['gradient']['center']
            bright=image.getpixel((round(4*cx),round(4*cy)))
            shade=image.getpixel((round(4*(sphere['x']+.85*sphere['width'])),round(4*(sphere['y']+.76*sphere['height']))))
            assert sum(bright)>sum(shade)+65
        if name=='initial':
            pixel_probe(run,ai,lowered['Transfer'])
    assert observed['initial'].keys()==observed['variant'].keys()
    changed=set()
    for key,row in observed['initial'].items():
        new=observed['variant'][key]
        if (row.get('paths'),row['bounds'])!=(new.get('paths'),new['bounds']):
            changed.add(key.removeprefix('SCI_PATH_').split('__')[0])
    assert changed=={'Transfer','Column','GranularBed'}


@DESKTOP
def test_open_shell_stroke_remains_a_native_compound_with_a_hole(tmp_path):
    scene=source('materials')
    scene['components']['instances'][0]['overrides'].update(stroke='#493B68',stroke_width=1.8)
    ai=tmp_path/'open-shell.ai'
    plan=write_json(tmp_path/'delivery-plan.json',plan_for(scene,'materials'))
    result=render_artwork(scene,ai,delivery_plan=plan,close_after_render=True)
    assert result['delivery_status']=='PASSED', result['delivery_issues']
    native=check_receipt(ai,plan)['native']
    rim=next(row for row in native['rows'] if row['name']=='SCI_PATH_Carrier__rim')
    assert rim['kind']=='CompoundPathItem' and len(rim['paths'])==2
    for path in rim['paths']:
        assert path['stroke']=='#493b68' and path['width']==pytest.approx(1.8,abs=.02)
    with Image.open(ai.with_suffix('.png')) as image:
        assert image.getpixel((119,189))==(255,255,255)
