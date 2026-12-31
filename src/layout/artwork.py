"""Shared Artwork validation, curve sampling and arrow preparation. No desktop imports."""
from __future__ import annotations

import json
import math
import re

from .arrow_geometry import artwork_arrow, split
from .occlusion import compile_spatial, group_path


def _check_group_scopes(items, plan):
    # Illustrator builds by (layer, full path). A bare probe name is global.
    addresses = {}
    for item in items:
        path = (item.get('layer'), *group_path(item))
        for depth, name in enumerate(path[1:], 2):
            addresses.setdefault(name, set()).add(path[:depth])
    shared = {name for name, paths in addresses.items() if len(paths) > 1}
    if not shared:
        return
    selectors = {n for part in plan.parts for n in part.native_names} if plan else set()
    assemblies = {n for n, _ in plan.assembly_probes} if plan else set()
    for item in items:
        path = group_path(item)
        for name in shared.intersection(path):
            leaf = ('SCI_TEXT_' if item['kind'] == 'text' else 'SCI_PATH_') + item['id']
            unique = {leaf} | {'SCI_GROUP_' + n for n in path if n not in shared}
            if name in assemblies or 'SCI_GROUP_' + name in selectors or len(unique & selectors) != 1:
                raise ValueError('Ambiguous native group: ' + name)


def text_alignment(item):
    """Fractions for the rotated block in its box and lines within the unrotated block."""
    fractions = {"left": 0, "center": .5, "right": 1}
    block = item.get("align")
    paragraph = item.get("paragraph_align")
    if block not in (None, *fractions) or paragraph not in (None, *fractions):
        raise ValueError("Unknown text alignment")
    return fractions[block or "center"], fractions[paragraph or "left"]


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _check_numbers(item):
    for key in ('opacity', 'stroke_width', 'radius', 'x', 'y', 'width', 'height', 'rotation', 'size'):
        if key in item and not _finite(item[key]):
            raise ValueError('Expected finite number: ' + key)
    if not 0 <= item.get('opacity', 100) <= 100 or min(item.get('stroke_width', 0), item.get('radius', 0)) < 0:
        raise ValueError('Invalid opacity, stroke width or radius')
    if item['kind'] in ('rect', 'ellipse', 'text') and min(item['width'], item['height']) <= 0:
        raise ValueError('Invalid box dimensions')
    for pair in item.get('handles', []):
        if not isinstance(pair, dict) or set(pair) - {'left', 'right'}:
            raise ValueError('Expected left/right Bezier handles')
        for point in pair.values():
            if len(point) != 2 or not all(map(_finite, point)):
                raise ValueError('Bezier handles require finite 2D coordinates')
    for point in item.get('points', []):
        if len(point) != 2 or not all(map(_finite, point)):
            raise ValueError('Expected a pair of finite coordinates')
    dash = item.get('dash', [])
    if not isinstance(dash, (list, tuple)) or (dash and
            (not all(_finite(v) and v >= 0 for v in dash) or max(dash) == 0)):
        raise ValueError('Invalid dash length')


def validate_scene(scene, *, plan=None, backend="illustrator"):
    scene = compile_spatial(scene)
    for dimension in ('width', 'height'):
        value = scene[dimension]
        if not _finite(value) or not 1 <= value <= 16383:
            raise ValueError('Scene dimensions must be finite and 1..16383 points')
    items = scene['items']
    if not items or len({item['id'] for item in items}) != len(items):
        raise ValueError('Scene needs primitives with unique IDs')
    masks = set()
    _check_group_scopes(items, plan)
    for item in items:
        _check_numbers(item)
        if 'svg' in item and backend != 'svg':
            raise ValueError('SVG-specific appearance requires the SVG backend: ' + item['id'])
        address=(item.get('layer'),*group_path(item))
        if 'port_refs' in item:
            ports=scene.get('ports',{})
            refs=item['port_refs']
            if item['kind']!='path' or item.get('closed') or len(refs)!=2 or refs[0]==refs[1]:
                raise ValueError('Invalid port routing')
            for ref,vertex in zip(refs,(item['points'][0],item['points'][-1])):
                point=ports.get(ref)
                if isinstance(point,dict): point=point.get('screen')
                if not point or math.dist(point,vertex)>.001:
                    raise ValueError('Disconnected port '+str(ref))
        if item.get('clipping'):
            if (len(address)<2 or address in masks or item.get('hole') or
                    not (item['kind'] in ('ellipse','rect') or item['kind']=='path' and item.get('closed'))
                    or any(item.get(k) for k in ('fill','stroke','gradient'))
                    or not any(other is not item and (other['layer'], *group_path(other))[:len(address)]==address for other in items)):
                raise ValueError('Expected one unpainted closed clipping path in a populated group')
            masks.add(address)
        if item['kind'] not in ('rect', 'ellipse', 'path', 'arrow', 'text'):
            raise ValueError('Unsupported primitive kind')
        if item['kind'] in ('path', 'arrow') and len(item['points']) < 2:
            raise ValueError('A path needs at least two points')
        if 'handles' in item:
            handles = item['handles']
            if item['kind'] not in ('path','arrow') or len(handles) != len(item['points']):
                raise ValueError('Provide one Bezier handle record per path anchor')
        if item['kind'] in ('path', 'arrow') and type(item.get('closed', False)) is not bool:
            raise ValueError('closed must be boolean')
        if item['kind'] == 'path':
            validate_edges(item, item['id'], item.get('closed', False))
        if 'hole' in item:
            hole = item['hole']
            if (item['kind'] != 'path' or not item.get('closed') or item.get('gradient')
                    or not isinstance(hole, dict) or set(hole) != {'points', 'handles'}
                    or len(hole['points']) < 3 or len(hole['points']) != len(hole['handles'])):
                raise ValueError('A compound path needs one closed hole with matching handles and solid paint')
            _check_numbers(dict(hole, kind='path'))
            validate_closed_edges(hole, item['id'] + ' hole')
            for point in item_trace(dict(hole, kind='path', closed=True)):
                if not all(math.isfinite(value) for value in point):
                    raise ValueError('Hole coordinates must be finite')
        for point in item_trace(item):
            if not all(math.isfinite(value) for value in point):
                raise ValueError('Primitive coordinates must be finite')
        if 'gradient' in item:
            validate_gradient(item)
        if item['kind'] == 'text':
            if not isinstance(item.get('text'), str) or not item['text'].strip():
                raise ValueError('A text primitive needs a nonempty semantic label')
            if not _finite(item.get('size')) or not 0 < item['size'] <= 1296:
                raise ValueError('Invalid text size')
            length=len(item['text'].replace('\r\n','\n'))
            for span in item.get('runs',[]):
                if (type(span.get('start')) is not int or type(span.get('length')) is not int
                        or span['start']<0 or span['length']<1 or span['start']+span['length']>length
                        or not _finite(span.get('size',1)) or not 0 < span.get('size',1) <= 1296
                        or not _finite(span.get('shift',0))
                        or ('font' in span and (not isinstance(span['font'], str) or not span['font'].strip()))):
                    raise ValueError('Invalid text run: '+item['id'])
            leading = item.get('leading')
            if leading is not None and (type(leading) not in (int, float) or not 0 < leading <= 1000):
                raise ValueError('Text leading must be in (0, 1000] points')
            text_alignment(item)
        if item['kind'] == 'arrow':
            validate_arrow(item)
            prepare_arrow(item)
    # Validate all nested numeric attributes, including opacity and rich text runs.
    json.dumps(scene, allow_nan=False)
    return scene


def validate_closed_edges(path, label):
    validate_edges(path, label, True)


def validate_edges(path, label, closed):
    points = [tuple(point) for point in path['points']]
    if closed and points[0] == points[-1]:
        raise ValueError(f'{label}: closed path repeats its first anchor')
    handles = path.get('handles') or [{} for _ in points]
    for index, (start, end) in enumerate(zip(points, points[1:])):
        if (start == end and tuple(handles[index].get('right', start)) == start and
                tuple(handles[index+1].get('left', end)) == end):
            kind = 'closed' if closed else 'open'
            raise ValueError(f'{label}: zero-length {kind} path edge at anchor {index}')


def validate_gradient(item):
    if item['kind'] == 'text':
        raise ValueError('Gradient fills require a shape primitive')
    gradient = item['gradient']
    if type(gradient.get('independent', False)) is not bool:
        raise ValueError('Gradient independent must be boolean')
    mode = gradient.get('type', 'linear')
    if mode == 'radial':
        center = gradient.get('center')
        if (item['kind'] != 'ellipse' or item['width'] <= 0
                or not math.isclose(item['width'], item['height'], rel_tol=1e-8)
                or not isinstance(center, (list, tuple)) or len(center) != 2
                or not all(type(value) in (int, float) and math.isfinite(value) for value in center)):
            raise ValueError('Radial gradients require a circle and a finite focus')
        r = item['width']/2
        if math.dist(center, (item['x']+r,item['y']+r)) >= r:
            raise ValueError('Radial gradient focus must be inside the circle')
    elif mode == 'linear':
        start, end = gradient['start'], gradient['end']
        if len(start) != 2 or len(end) != 2 or not all(_finite(v) for v in start + end):
            raise ValueError('Gradient start and end require two finite coordinates')
        if math.dist(start, end) <= 0:
            raise ValueError('Gradient start and end must differ')
    else:
        raise ValueError('Unknown gradient type')
    stops = gradient['stops']
    if len(stops) < 2:
        raise ValueError('A gradient requires at least two stops')
    offsets = [stop['offset'] for stop in stops]
    if offsets != sorted(offsets) or not all(_finite(v) and 0 <= v <= 100 for v in offsets):
        raise ValueError('Gradient offsets must increase within 0..100')
    for stop in stops:
        if not re.fullmatch(r'#[0-9A-Fa-f]{6}', stop['color']):
            raise ValueError('Gradient colors must use #RRGGBB')
        opacity = stop.get('opacity', 100)
        if not _finite(opacity) or not 0 <= opacity <= 100:
            raise ValueError('Gradient opacity must be 0..100')


def validate_arrow(item):
    if item.get('arrow_backend', 'auto') not in ('auto','geometry','native'):
        raise ValueError('Unknown arrow_backend')
    if item.get('closed') or item.get('gradient') or not item.get('stroke') or item.get('stroke_width', 0) <= 0:
        raise ValueError('A native arrow requires an open stroked path')
    options = item.get('arrowheads', {})
    for end, default in [('start', 0), ('end', 7)]:
        number = options.get(end, default)
        if type(number) is not int or not 0 <= number <= 39:
            raise ValueError('Native arrowhead numbers must be 0..39')
        scale = options.get(end + '_scale', 100)
        if not _finite(scale) or scale <= 0:
            raise ValueError('Native arrowhead scales must be positive')
        for attr in ('length','width'):
            key=end+'_'+attr
            if key in options and (not _finite(options[key]) or options[key]<=0
                                   or item.get('arrow_backend')=='native'):
                raise ValueError('Explicit head dimensions require positive geometry lengths in points')
    if not options.get('start', 0) and not options.get('end', 7):
        raise ValueError('A native arrow requires at least one arrowhead')
    if type(options.get('align', 0)) is not int or options.get('align', 0) not in (0, 1):
        raise ValueError('Native arrowhead alignment must be 0 or 1')
    coordinates = [tuple(p) for p in item['points']]
    handles = item.get('handles') or [{} for _ in coordinates]
    for i, (a, b) in enumerate(zip(coordinates, coordinates[1:])):
        if a == b == tuple(handles[i].get('right', a)) == tuple(handles[i+1].get('left', b)):
            raise ValueError(f'Zero-length arrow segment at anchor {i}')
    coordinates.extend(tuple(p) for pair in item.get('handles', []) for p in pair.values())
    if len(set(coordinates)) < 2:
        raise ValueError('An arrow needs an endpoint direction')


def item_trace(item):
    if item['kind'] in ('path', 'arrow'):
        points = [list(point) for point in item['points']]
        if item.get('handles'):
            trace=[points[0]]
            segments=list(zip(points,points[1:]))
            if item.get('closed'):
                segments.append((points[-1],points[0]))
            for i,(a,b) in enumerate(segments):
                p=item['handles'][i].get('right',a)
                q=item['handles'][(i+1)%len(points)].get('left',b)
                trace.extend(split((a,p,q,b),j/16)[0][3] for j in range(1,17))
            return trace
        if item.get('closed'):
            points.append(points[0])
        return points
    x, y, width, height = (item[key] for key in ('x', 'y', 'width', 'height'))
    if item['kind'] == 'ellipse':
        return [[x + width / 2 * (1 + math.cos(i * math.tau / 32)),
                 y + height / 2 * (1 + math.sin(i * math.tau / 32))] for i in range(33)]
    return [[x, y], [x + width, y], [x + width, y + height], [x, y + height], [x, y]]


def item_bounds(item, width, height):
    points = item_trace(item)
    xs, ys = zip(*points)
    return [min(xs) / width, min(ys) / height, max(xs) / width, max(ys) / height]


def prepare_arrow(item):
    if item['kind']!='arrow':
        return item
    options=item.get('arrowheads',{})
    backend=item.get('arrow_backend','auto')
    triangular=all(n in (0,7) for n in (options.get('start',0),options.get('end',7)))
    sized=any(k.endswith(('_width','_length')) for k in options)
    attempt=backend=='native' or (backend=='auto' and not sized and (not triangular or bool(item.get('dash'))))
    result=dict(item,attempt_native=attempt)
    if backend!='native':
        result['geometry']=artwork_arrow(item)
    return result
