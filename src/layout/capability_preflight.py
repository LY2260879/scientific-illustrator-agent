"""Component suitability cross-checks over authored geometry before Illustrator runs."""
from collections import defaultdict
from itertools import combinations
from math import dist, isclose


CAPABILITY_REQUIREMENTS = {
    'projected_cylinder_shells': {
        'requires': ['circular section', 'known axis and dimensions', 'shared orthographic camera'],
        'exclusions': ['non_circular_profile', 'perspective_convergence', 'ambiguous_depth_order'],
        'example': 'examples/specs/component_water.json',
    },
    'projected_sphere_arrays': {
        'requires': ['equal model radii', 'known non-intersecting sites', 'shared orthographic camera'],
        'exclusions': ['polydisperse_radii', 'perspective_convergence', 'ambiguous_depth_order', 'planar_marks'],
        'example': 'examples/specs/component_materials.json',
    },
    'component_connections': {
        'requires': ['two known surface ports', 'distinct projected endpoints', 'nonzero projected tangents',
                     'one cubic preserves the route'],
        'exclusions': ['multi_segment_routing', 'ambiguous_depth_order', 'unverified_surface_ports'],
        'example': 'examples/specs/component_process.json',
    },
}

FAMILIES = {'shell':'projected_cylinder_shells','spheres':'projected_sphere_arrays',
            'connection':'component_connections'}


def recommend(facts):
    """Assess scientific observations before choosing a low-level drawing geometry."""
    if not isinstance(facts,list):
        raise ValueError('Capability facts must be a list')
    results, seen = [], set()
    for row in facts:
        if (not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id'].strip()
                or not isinstance(row.get('family'),str) or row['family'] not in FAMILIES or row['id'] in seen
                or not isinstance(row.get('evidence'),str) or not row['evidence'].strip()):
            raise ValueError('Each fact needs a unique entity ID, a supported family, and a source observation')
        seen.add(row['id'])
        family = row['family']
        missing, exclusions = [], []
        if row.get('projection')=='perspective' and family!='connection':
            exclusions.append('perspective_convergence')
        if family in ('shell','spheres') and row.get('projection')!='orthographic':
            missing.append('orthographic projection')
        if family=='shell':
            if row.get('section') not in (None,'circle'):
                exclusions.append('non_circular_profile')
            if row.get('section')!='circle' or row.get('axis_and_dimensions') is not True:
                missing.append('confirmed circular section, axis and dimensions')
        elif family=='spheres':
            radii = row.get('radii',[])
            if not isinstance(radii,list) or any(type(r) not in (int,float) or not 0<r<float('inf') for r in radii):
                raise ValueError('Observed sphere radii must be finite and positive')
            if len(radii)>1 and not _near(max(radii),min(radii),1e-6):
                exclusions.append('polydisperse_radii')
            if not radii or row.get('known_nonintersecting_sites') is not True:
                missing.append('known sites and radius')
        else:
            segments = row.get('segments')
            if type(segments) is int and segments>1:
                exclusions.append('multi_segment_routing')
            if row.get('two_known_surface_ports') is not True or row.get('visible_projected_tangents') is not True:
                missing.append('two confirmed ports with visible projected tangents')
            if segments!=1:
                missing.append('single cubic preserves scientific routing')
        results.append(dict(id=row['id'],capability=FAMILIES[family],evidence=row['evidence'],
                            status='excluded' if exclusions else 'needs_evidence' if missing else 'eligible',
                            exclusions=exclusions,missing=missing))
    return results


def _near(a, b, tolerance=.05):
    return isclose(a, b, abs_tol=tolerance, rel_tol=0)


def _bounds(item):
    if item['kind'] in ('rect', 'ellipse'):
        return item['x'], item['y'], item['x'] + item['width'], item['y'] + item['height']
    if item['kind'] == 'path' and item.get('closed'):
        x, y = zip(*item['points'])
        return min(x), min(y), max(x), max(y)
    return None


def _on_boundary(point, box):
    x,y = point
    a,b,c,d = box
    tolerance = .25
    return (a-tolerance <= x <= c+tolerance and b-tolerance <= y <= d+tolerance and
            min(abs(x-a),abs(x-c),abs(y-b),abs(y-d)) <= tolerance)


def _cylinder_members(items):
    caps = [item for item in items if item['kind']=='ellipse' and 0 < item['height'] < item['width']*.7]
    walls = [item for item in items if item['kind']=='rect' or
             item['kind']=='path' and item.get('closed') and item.get('fill') and not item.get('hole')]
    for wall in walls:
        x0,y0,x1,y1 = _bounds(wall)
        if y1-y0 < (x1-x0)*.5:
            continue
        if wall['kind']=='path':
            # Opposed axial sides must be visible in the authored anchor sequence.
            anchors = wall['points']
            pairs = list(zip(anchors, anchors[1:] + anchors[:1]))
            if not all(any(_near(a[0],x) and _near(b[0],x) and
                           abs(b[1]-a[1]) >= (y1-y0)*.5 for a,b in pairs) for x in (x0,x1)):
                continue
        cap = next((item for item in caps if _near(item['x'],x0) and
                    _near(item['x']+item['width'],x1) and
                    min(abs(item['y']+item['height']/2-y0),
                        abs(item['y']+item['height']/2-y1)) <= item['height']/2+.05), None)
        if cap is not None:
            yield wall['id'], [wall['id'],cap['id']], (x0,y0,x1,y1)


def _is_circle(item):
    return item['kind']=='ellipse' and _near(item['width'],item['height'])


def observations(source):
    """Find geometric signals, without inferring physical shape or hidden topology."""
    items = source.get('items', [])
    containers = defaultdict(list)
    for item in items:
        containers[item['layer'], item.get('group')].append(item)
    seen, cylinders = [], []
    for members in containers.values():
        for ident, ids, box in _cylinder_members(members):
            cylinders.append((ident, box))
            seen.append(dict(id=ident, capability='projected_cylinder_shells', members=ids))
        circles = [item for item in members if _is_circle(item)]
        # Keep the existing radial signal even when a separate flat mark has a different size.
        radial = [item for item in circles if item.get('gradient',{}).get('type')=='radial']
        for cluster in (circles, radial):
            if len(cluster)<6 or not all(_near(item['width'],cluster[0]['width']) for item in cluster):
                continue
            seen.append(dict(id=cluster[0]['id'],capability='projected_sphere_arrays',
                             members=[item['id'] for item in cluster]))
            break
    for item in items:
        handles = item.get('handles', [])
        if (item['kind']!='path' or item.get('closed') or len(item['points'])!=2 or
                len(handles)!=2 or not handles[0].get('right') or not handles[1].get('left') or
                not item.get('stroke')):
            continue
        start,end = item['points']
        if dist(start,handles[0]['right'])==0 or dist(end,handles[1]['left'])==0:
            continue
        for (aid,a),(bid,b) in combinations(cylinders,2):
            if (_on_boundary(start,a) and _on_boundary(end,b)) or (_on_boundary(start,b) and _on_boundary(end,a)):
                seen.append(dict(id=item['id'],capability='component_connections',members=[item['id'],aid,bid]))
                break
    return seen


def _valid_exclusion(row, candidate, items):
    code = row.get('reason_code')
    if (code not in CAPABILITY_REQUIREMENTS[candidate['capability']]['exclusions'] or
            not isinstance(row.get('evidence'), str) or not row['evidence'].strip()):
        return False
    if code=='polydisperse_radii':
        widths = [items[ident]['width'] for ident in candidate['members']]
        return not _near(max(widths),min(widths))
    if code=='multi_segment_routing':
        return len(items[candidate['id']]['points'])>2
    if code=='planar_marks':
        return all(items[ident].get('gradient',{}).get('type')!='radial' for ident in candidate['members'])
    return True


def check_applicability(source):
    """Validate declared strategy and detect omitted evaluations of supported shapes."""
    items = {item['id']:item for item in source.get('items', [])}
    rows = source.get('capability_assessments', [])
    if not isinstance(rows,list):
        raise ValueError('capability_assessments must be a list')
    assessments = {}
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str) or not isinstance(row.get('capability'),str):
            raise ValueError('Each assessment needs an entity ID and capability')
        key = row['id'],row['capability']
        if key in assessments or key[1] not in CAPABILITY_REQUIREMENTS:
            raise ValueError(f'Invalid or duplicate capability assessment: {key}')
        assessments[key] = row
    signals = observations(source)
    by_key = {(row['id'],row['capability']):row for row in signals}
    findings = [dict(code='COMPONENT_CANDIDATE_UNASSESSED',severity='REVIEW_REQUIRED',part=None,evidence=row)
                for key,row in by_key.items() if not _valid_exclusion(assessments.get(key,{}),row,items)]
    # A contradictory exclusion is reviewable even if the heuristic did not nominate it.
    for key,row in assessments.items():
        if row.get('reason_code')=='polydisperse_radii' and key not in by_key:
            anchor = items.get(key[0])
            radii = [item['width'] for item in items.values() if anchor and _is_circle(item) and
                     item['layer']==anchor['layer'] and item.get('group')==anchor.get('group')]
            if (not anchor or not _is_circle(anchor) or len(radii)<2 or _near(max(radii),min(radii))
                    or not isinstance(row.get('evidence'),str) or not row['evidence'].strip()
                    or key[1]!='projected_sphere_arrays'):
                findings.append(dict(code='COMPONENT_CANDIDATE_UNASSESSED',severity='REVIEW_REQUIRED',
                                     part=None,evidence=row))
    recommendations = recommend(source.get('capability_facts',[]))
    components = source.get('components',{})
    definitions = components.get('definitions',{})
    actual = {(instance['id'], {'cylinder_shell':'projected_cylinder_shells',
                               'sphere_array':'projected_sphere_arrays'}[definitions[instance['definition']]['kind']])
              for instance in components.get('instances',[])}
    actual.update((edge['id'],'component_connections') for edge in components.get('connections',[]))
    for row in recommendations:
        key = row['id'],row['capability']
        if row['status']=='eligible' and key not in actual and key not in by_key:
            findings.append(dict(code='COMPONENT_CANDIDATE_UNASSESSED',severity='REVIEW_REQUIRED',
                                 part=None,evidence=row))
    return dict(candidates=signals, recommendations=recommendations, assessments=rows, issues=findings)
