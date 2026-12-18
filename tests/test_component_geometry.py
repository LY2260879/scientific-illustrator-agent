"""P1 regressions for projected recipes and Illustrator delivery."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import sys
from time import perf_counter

import pytest
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'examples')]

from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from layout.component_geometry import project_components
from layout.occlusion import compile_spatial
from layout.solid_geometry import Camera
from models.delivery_plan import DeliveryPlan
from progressive_svg import export_png
from render_artwork import render_artwork
from renderer.delivery_audit import check_receipt, verify_delivery
from renderer.delivery_geometry import primitive_signature
from swarm_primitives import item_bounds, validate_scene


CASES = ('water', 'materials')
EDITED = {'water': ('Basin', 'Upstream'), 'materials': ('Carrier', 'Crystal')}
COVER = {'water': ('Upstream', 'Leader'), 'materials': ('Carrier', 'Cover')}
DESKTOP = pytest.mark.skipif(os.environ.get('ILLUSTRATOR_INTEGRATION') != '1',
                             reason='Requires an interactive Windows Illustrator session')


def source(case):
    return json.loads((ROOT/'examples'/'specs'/f'component_{case}.json').read_text(encoding='utf-8'))


def index(scene):
    return {item['id']: item for item in scene['items']}


def revised(scene, case):
    scene = deepcopy(scene)
    shell, array = EDITED[case]
    by_id = {row['id']: row for row in scene['components']['instances']}
    by_id[shell].setdefault('overrides', {}).update(height=1.22, cap_fill='#346E76')
    by_id[array].setdefault('overrides', {}).update(radius=.19, fill='#6D97A0')
    return scene


@pytest.mark.parametrize('case', CASES)
def test_instances_are_deterministic_isolated_and_on_board(case):
    scene = source(case)
    original = deepcopy(scene)
    compiled, manifest = project_components(scene)
    ordered = compile_spatial(scene)
    assert scene == original
    assert compile_spatial(ordered) == ordered
    validate_scene(ordered)
    for item in ordered['items']:
        a, b, c, d = item_bounds(item, scene['width'], scene['height'])
        assert 0 <= a < c <= 1 and 0 <= b < d <= 1
    new, new_manifest = project_components(revised(scene, case))
    assert new_manifest == manifest
    assert len(index(compiled)) == len(index(new))
    for key, item in index(compiled).items():
        if key.split('__')[0] not in EDITED[case]:
            assert index(new)[key] == item
    for ident in EDITED[case]:
        assert any(index(new)[key] != index(compiled)[key] for key in manifest[ident]['parts'])


@pytest.mark.parametrize('camera, expected', [
    ([0, -10, 8], ('wall', 'interior', 'rim')),
    ([0, -10, -8], ('wall', 'cap')),
    ([0, -10, 0], ('wall',)),
    ([0, 0, 10], ('interior', 'rim')),
])
def test_shell_caps_and_tangent_joins_follow_camera(camera, expected):
    scene = source('water')
    scene['camera'].update(eye=camera, up=[0, 1, 0] if camera[1] == 0 else [0, 0, 1])
    compiled, manifest = project_components(scene)
    basin = [index(compiled)[name] for name in manifest['Basin']['parts']]
    assert tuple(item['id'].split('__')[1] for item in basin) == expected
    if expected[0]=='wall':
        wall = basin[0]
        assert len(wall['points']) == len({tuple(p) for p in wall['points']})
        if expected[-1] in ('cap', 'rim'):
            cap = basin[-1]
            assert wall['points'][0] == cap['points'][0]
            assert wall['points'][4] == cap['points'][2]
            assert wall['handles'][0]['left'] == cap['handles'][0]['right']
    if 'rim' in expected:
        rim = basin[-1]
        assert len(rim['points']) == len(rim['hole']['points']) == 4
        anchor = rim['points']
        hole = rim['hole']['points']
        # Opposite winding establishes the aperture even under nonzero fill.
        signed_area = lambda p: sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(p,p[1:]+p[:1]))
        assert signed_area(anchor)*signed_area(hole) < 0


def test_array_uses_world_basis_and_depth_with_stable_site_ids():
    scene = source('materials')
    camera = Camera.from_spec(scene['camera'])
    compiled, manifest = project_components(scene)
    data = scene['components']['definitions']['lattice']['params']
    rows = [index(compiled)[key] for key in manifest['Crystal']['parts']]
    expected_depths = []
    for row in rows:
        ijk = [int(s) for s in row['id'].split('__site_')[1].split('_')]
        p = [v+sum(i*d for i,d in zip(ijk, column)) for v, column in zip(data['origin'], zip(*data['basis']))]
        view = camera.to_view(p)
        assert camera.project(view) == pytest.approx([row['x']+row['width']/2, row['y']+row['height']/2])
        assert row['width'] == row['height'] == pytest.approx(data['radius']*2*camera.scale)
        expected_depths.append(view[2])
    assert expected_depths == sorted(expected_depths, reverse=True)
    assert len(rows) == math.prod(data['counts'])


@pytest.mark.parametrize('overrides, message', [
    (dict(inner_radius=2), 'Inner radius'),
    (dict(axis=[0,0,0]), 'nonzero'),
    (dict(radius=-1), 'positive'),
    (dict(height=float('inf')), 'finite'),
    (dict(cap_fill='transparent'), '#RRGGBB'),
    (dict(radiuss=1), 'Invalid parameter'),
])
def test_invalid_shell_overrides_are_rejected_before_com(overrides, message):
    scene = source('water')
    scene['components']['instances'][1]['overrides'].update(overrides)
    with pytest.raises(ValueError, match=message):
        compile_spatial(scene)


@pytest.mark.parametrize('overrides, message', [
    (dict(basis=[[1,0,0],[0,1,0],[1,1,0]]), 'linearly independent'),
    (dict(counts=[100,100,1]), 'sites per instance'),
    (dict(radius=.4), 'must not intersect'),
    (dict(site_fills={'site_9_9_9':'#FFFFFF'}), 'existing sites'),
    (dict(counts=[True,3,1]), 'positive integers'),
])
def test_invalid_array_overrides_are_rejected_before_com(overrides, message):
    scene = source('water')
    scene['components']['instances'][2]['overrides'] = overrides
    with pytest.raises(ValueError, match=message):
        compile_spatial(scene)


def test_id_collision_perspective_and_incompatible_group_stack_fail():
    scene = source('water')
    scene['items'][0]['id'] = 'Basin__rim'
    with pytest.raises(ValueError, match='Generated component part ID'):
        compile_spatial(scene)
    scene = source('water')
    scene['camera']['projection'] = 'perspective'
    with pytest.raises(ValueError, match='orthographic'):
        compile_spatial(scene)
    scene = source('water')
    scene['occlusions'].append({'back': 'Leader', 'front': 'Upstream__site_0_0_0'})
    with pytest.raises(ValueError, match='Incompatible stacking'):
        compile_spatial(scene)


def test_strategy_signatures_reject_relabelled_polygons_and_fake_rims():
    nodes = [[[x,y]]*3 for x,y in ((0,0),(20,0),(20,20),(0,20))]
    row = dict(name='SCI_PATH_fake__rim', kind='PathItem', bounds=[0,0,20,20],
               paths=[dict(closed=True, nodes=nodes)])
    assert primitive_signature('rect', [row])
    assert not primitive_signature('sphere_array', [row])
    assert not primitive_signature('cylinder_shell', [row])


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return path


def plan_for(scene, case):
    compiled, manifest = project_components(scene)
    covered, cover = COVER[case]
    parts = []
    for item in scene['items']:
        kind = item['kind']
        text = kind=='text'
        parts.append(dict(entity_id=item['id'], part_id='label' if text else 'overlay',
                          geometry='text' if text else 'rect' if kind=='rect' else 'polygon',
                          role='figure' if text else 'annotation',
                          strategy_rationale='Native label or independent schematic foreground marker.',
                          native_names=[('SCI_TEXT_' if text else 'SCI_PATH_')+item['id']],
                          build_strategy='native_text' if text else 'primitive',
                          capabilities=['native_text' if text else 'native_primitives'],
                          foreground_occluders=[], protected_features=[],
                          edit_operations=['move', 'edit_text'] if text else ['move']))
    for ident, instance in manifest.items():
        kind = instance['kind']
        cap = 'projected_cylinder_shells' if kind=='cylinder_shell' else 'projected_sphere_arrays'
        features = []
        for key in instance['parts']:
            item = index(compiled)[key]
            if item['kind']=='ellipse' or key.endswith(('__cap','__rim')):
                features.append(dict(native_name='SCI_PATH_'+key, fill=item['fill'],
                                     reason='Preserve component-site appearance during native delivery.'))
        parts.append(dict(entity_id=ident, part_id='component', geometry=kind,
                          strategy_rationale=f'Instantiate the shared {kind} definition with explicit model-space parameters.',
                          native_names=['SCI_GROUP_'+instance['group']], build_strategy='procedural',
                          capabilities=[cap], foreground_occluders=[cover+'/overlay'] if ident==covered else [],
                          edit_operations=['move', 'scale', 'recolor'], protected_features=features))
    plan = dict(version=1, entry='artwork', parts=parts)
    DeliveryPlan.parse(plan)
    return plan


def desktop_probe(case, folder, ai):
    """Hide, then restore the foreground on a reopened disposable copy."""
    _, cover = COVER[case]
    copy = folder/'probe-copy.ai'
    copy.write_bytes(ai.read_bytes())
    start, revealed, restored = (folder/name for name in ('probe-before.png','probe-revealed.png','probe-restored.png'))
    ref = '$.global.SCI_P1Probe'
    with GuardedIllustratorClient() as client:
        client.execute_jsx(ref+'=app.open(new File('+jsx_literal(copy.as_posix())+')); "opened";', owned_document=False)
        def capture(path):
            client.execute_jsx(f"""{ref}.activate();
                var o=new ExportOptionsPNG24(); o.antiAliasing=true; o.artBoardClipping=true; o.transparency=false;
                app.activeDocument.exportFile(new File({jsx_literal(path.as_posix())}),ExportType.PNG24,o);
                "exported";""", owned_document=False)
        foreground = ref+'.pathItems.getByName('+jsx_literal('SCI_PATH_'+cover)+')'
        try:
            capture(start)
            client.execute_jsx(foreground+'.hidden=true; "hidden";', owned_document=False)
            capture(revealed)
            client.execute_jsx(foreground+'.hidden=false; "shown";', owned_document=False)
            capture(restored)
        finally:
            if client.available:
                client.execute_jsx(ref+'.close(SaveOptions.DONOTSAVECHANGES); delete '+ref+'; "closed";', owned_document=False)
    point, expected = ((402, 186), (115, 165, 191)) if case=='water' else ((75, 202), (114,112,145))
    with Image.open(start) as before, Image.open(revealed) as after, Image.open(restored) as again:
        assert before.getpixel(point) != after.getpixel(point)
        assert after.getpixel(point) == expected
        assert ImageChops.difference(before, again).getbbox() is None
        if case=='materials':
            # The carrier has a true aperture; the near rim encloses blank space.
            assert after.getpixel((119, 189)) == (255,255,255)
        return dict(point=point, covered_rgb=before.getpixel(point), revealed_rgb=after.getpixel(point),
                    restore_pixel_exact=True, aperture_blank=case=='materials')


@DESKTOP
@pytest.mark.parametrize('case', CASES)
def test_component_instances_reopen_edit_and_replay(case, tmp_path):
    folder = Path(os.environ.get('P1_EVIDENCE_DIR', str(tmp_path)))/case
    folder.mkdir(parents=True)
    declared = source(case)
    observed = {}
    for name, scene in (('initial', declared), ('variant', revised(declared, case))):
        subdir = folder/name
        subdir.mkdir()
        write_json(subdir/'scene.json', scene)
        plan = write_json(subdir/'delivery-plan.json', plan_for(scene, case))
        ai = subdir/'artwork.ai'
        start = perf_counter()
        result = render_artwork(scene, ai, delivery_plan=plan, close_after_render=True)
        write_json(subdir/'render.json', dict(result, elapsed_seconds=perf_counter()-start))
        assert result['delivery_status']=='PASSED', result['delivery_issues']
        check_receipt(ai, plan)
        audit = json.loads((subdir/'delivery-audit.json').read_text(encoding='utf-8'))
        assert audit['native']['reopened'] and not audit['unmapped']
        assert audit['native']['raster'] == audit['native']['placed'] == 0
        assert {row['operation'] for row in audit['probe_results']} >= {'move','scale','recolor','hide'}
        assert all(row['passed'] and row['restored'] for row in audit['probe_results'])
        observed[name] = {row['name']: row for row in audit['native']['rows'] if row['kind']!='GroupItem'}
        if name=='initial':
            write_json(subdir/'pixel-probe.json', desktop_probe(case, subdir, ai))
    assert observed['initial'].keys() == observed['variant'].keys()
    changed = set()
    for key, before in observed['initial'].items():
        after = observed['variant'][key]
        if (before.get('paths'), before['bounds']) != (after.get('paths'), after['bounds']):
            changed.add(key.removeprefix('SCI_PATH_').split('__')[0])
    assert changed == set(EDITED[case])


@DESKTOP
def test_component_delivery_rejects_a_non_circular_native_leaf(tmp_path):
    scene = source('water')
    ai = tmp_path/'incorrect.ai'
    plan = write_json(tmp_path/'delivery-plan.json', plan_for(scene, 'water'))
    lowered, _ = project_components(scene)
    index(lowered)['Upstream__site_1_1_0']['width'] *= 1.2
    render_artwork(lowered, ai, close_after_render=True)
    result = verify_delivery(ai, plan)
    assert result['status']=='FAILED'
    assert any(row['code']=='PRIMITIVE_SIGNATURE_MISMATCH' and row['part']=='Upstream/component'
               for row in result['issues'])
