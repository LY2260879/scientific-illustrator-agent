"""Conservative spatial evidence for the delivery gate, in artboard points."""
from __future__ import annotations

from functools import cached_property
from math import dist, hypot
import re

from shapely import make_valid
from shapely.geometry import GeometryCollection, LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from layout.arrow_geometry import split


# Local geometric tolerances, not document complexity gates. The paint probe
# uses antialiased 2x exports and compares changes only inside its crop.
FLATNESS = .12
NEAR_INK_DISTANCE = .018  # normalized RGB distance, for candidate ranking only
RESIDUE_OVERLAP = .35


def _flatten(cubic, depth=0):
    chord = LineString([cubic[0], cubic[-1]])
    if depth >= 10 or max(chord.distance(Point(p)) for p in cubic[1:3]) <= FLATNESS:
        return [cubic[-1]]
    a, b = split(cubic, .5)
    return _flatten(a, depth + 1) + _flatten(b, depth + 1)


def _coordinates(path):
    nodes = path['nodes']
    if not nodes:
        return []
    points = [nodes[0][0]]
    pairs = zip(nodes, nodes[1:] + (nodes[:1] if path['closed'] else []))
    for first, second in pairs:
        points.extend(_flatten([first[0], first[2], second[1], second[0]]))
    return points


def _has_handles(path):
    return any(dist(a, b) > .001 or dist(a, c) > .001 for a, b, c in path['nodes'])


def _solid(color):
    return isinstance(color, str) and color.startswith('#')


class NativeShape:
    def __init__(self, row):
        self.row = row

    @cached_property
    def paths(self):
        return self.row.get('paths', [])

    @cached_property
    def fills(self):
        return {p['fill'] for p in self.paths if _solid(p['fill'])}

    @cached_property
    def colors(self):
        return {p[k] for p in self.paths for k in ('fill', 'stroke') if _solid(p[k])}

    @cached_property
    def safe(self):
        return bool(self.paths and self.row['safe_paint'] and self.row['editable']
                    and all(not p['clipping'] and not p['dashed'] and
                            all(p[k] is None or _solid(p[k]) for k in ('fill', 'stroke')) for p in self.paths))

    @cached_property
    def fill(self):
        geometry = GeometryCollection()
        for path in self.paths:
            if not _solid(path['fill']):
                continue
            coords = _coordinates(path)
            if len(coords) >= 3:
                geometry = geometry.symmetric_difference(make_valid(Polygon(coords)))
        return geometry

    @cached_property
    def stroke(self):
        stroke = []
        for path in self.paths:
            if not _solid(path['stroke']) or path['width'] <= 0:
                continue
            coords = _coordinates(path)
            if len(coords) < 2:
                continue
            cap = {'ROUNDENDCAP': 'round', 'PROJECTINGENDCAP': 'square'}.get(path.get('cap', '').split('.')[-1], 'flat')
            join = {'ROUNDENDJOIN': 'round', 'BEVELENDJOIN': 'bevel'}.get(path.get('join', '').split('.')[-1], 'mitre')
            stroke.append(LineString(coords).buffer(path['width'] / 2, cap_style=cap, join_style=join))
        return unary_union(stroke)

    @cached_property
    def paint(self):
        return unary_union([self.fill, self.stroke])


def _cubic_segments(path):
    nodes = path['nodes']
    for a,b in zip(nodes, nodes[1:] + (nodes[:1] if path['closed'] else [])):
        yield a[0],a[2],b[1],b[0]


def _segment_metrics(segment):
    """Chord length, handle reach and normal departure expressed locally."""
    a,right,left,b = segment
    length = dist(a,b)
    if not length:
        return 0, 0, False
    ux,uy = (b[0]-a[0])/length, (b[1]-a[1])/length
    reach = max(dist(a,right),dist(b,left))/length
    relative = [((p[0]-a[0])/length,(p[1]-a[1])/length) for p in (right,left)]
    on_chord = all(abs(x*uy-y*ux) <= 1e-6 and -1e-6 <= x*ux+y*uy <= 1+1e-6 for x,y in relative)
    return length,reach,on_chord


def primitive_signature(geometry, rows):
    """True/false for observable contracts; None for shapes with no such proof."""
    if geometry == 'assembly':
        # Composite of native shapes. Text and arrows have independent contracts.
        return len(rows) > 1 and all(row['kind']=='PathItem' and len(row['paths'])==1 and
                                    len(row['paths'][0]['nodes'])>=2 for row in rows)
    if geometry == 'sphere_array':
        names = [row['name'].rsplit('__site_', 1) for row in rows]
        if (not names or any(len(name)!=2 or not re.fullmatch(r'\d+(?:_\d+_\d+)?', name[1]) for name in names)
                or len({name[0] for name in names}) != 1 or len({name[1] for name in names}) != len(names)):
            return False
        if not all(primitive_signature('ellipse', [row]) and _circular(row) for row in rows):
            return False
        widths = [row['bounds'][2]-row['bounds'][0] for row in rows]
        return min(widths) >= .994*max(widths)
    if geometry == 'cylinder_shell':
        return _shell_signature(rows)
    if geometry == 'ring':
        if len(rows) != 1 or rows[0]['kind'] != 'CompoundPathItem' or len(rows[0]['paths']) != 2:
            return False
        paths = rows[0]['paths']
        if not all(primitive_signature('ellipse', [{'kind': 'PathItem', 'paths': [p]}]) for p in paths):
            return False
        inner, outer = sorted((Polygon(_coordinates(p)) for p in paths), key=lambda p: p.area)
        return (inner.is_valid and outer.is_valid and inner.area > 0 and
                outer.contains(inner) and outer.boundary.disjoint(inner.boundary))
    if geometry not in ('rect', 'ellipse', 'curve', 'polygon', 'polyline', 'text'):
        return None
    if geometry == 'text':
        return len(rows)==1 and rows[0]['kind']=='TextFrame'
    if len(rows) != 1 or rows[0]['kind'] != 'PathItem' or len(rows[0]['paths']) != 1:
        return False
    path = rows[0]['paths'][0]
    if geometry in ('curve','polygon','polyline'):
        segments = [_segment_metrics(segment) for segment in _cubic_segments(path)]
        if not segments or any(length==0 for length,_,_ in segments):
            return False
        if geometry == 'polyline':
            return not path['closed'] and len(segments) >= 2 and not _has_handles(path)
        if geometry=='polygon':
            if not path['closed'] or len(segments)<3 or not all(flat for _,_,flat in segments):
                return False
            polygon = Polygon([node[0] for node in path['nodes']])
            return polygon.is_valid and polygon.area>0
        return any(not flat and reach>.075 for _,reach,flat in segments) or (not path['closed'] and len(segments)==1)
    if not path['closed'] or len(path['nodes']) != 4:
        return False
    anchors = [n[0] for n in path['nodes']]
    if geometry == 'rect':
        if _has_handles(path):
            return False
        edges = [(b[0]-a[0], b[1]-a[1]) for a, b in zip(anchors, anchors[1:] + anchors[:1])]
        for a, b in zip(edges, edges[1:] + edges[:1]):
            length_product = hypot(*a)*hypot(*b)
            if not length_product or abs(a[0]*b[0]+a[1]*b[1]) > .002*length_product:
                return False
        return True
    # A native four-knot ellipse can be affine-transformed. Its two pairs of
    # opposing anchors and all eight cubic handles still obey this construction.
    midpoint = lambda a, b: [(x+y)/2 for x, y in zip(a, b)]
    center = midpoint(anchors[0], anchors[2])
    axes = [[p[0]-center[0],p[1]-center[1]] for p in anchors[:2]]
    radius = max(hypot(*axis) for axis in axes)
    product = hypot(*axes[0])*hypot(*axes[1])
    if not product or abs(axes[0][0]*axes[1][1] - axes[0][1]*axes[1][0]) <= product*.001:
        return False
    if dist(center, midpoint(anchors[1], anchors[3])) > radius*.003:
        return False
    for i, (a, left, right) in enumerate(path['nodes']):
        delta = [v-c for v, c in zip(anchors[(i+1)%4], center)]
        for p, factor in ((left, -.55228475), (right, .55228475)):
            if dist(p, [v + factor*d for v, d in zip(a, delta)]) > radius*.006:
                return False
    return True


def _circular(row):
    x0, y0, x1, y1 = row['bounds']
    w, h = x1-x0, y1-y0
    return min(w,h) > 0 and abs(w-h) <= .006*max(w,h)


def _shell_signature(rows):
    if not rows or any('__' not in row['name'] for row in rows):
        return False
    groups = [row['name'].rsplit('__', 1) for row in rows]
    parts = {part: row for (_, part), row in zip(groups, rows)}
    if len({parent for parent, _ in groups}) != 1 or len(parts) != len(rows):
        return False
    if set(parts) - {'wall', 'cap', 'rim', 'interior'} or {'cap','rim'} <= parts.keys():
        return False
    if 'interior' in parts and 'rim' not in parts:
        return False
    if 'wall' in parts:
        if not _shell_wall(parts['wall']):
            return False
    if any(not primitive_signature('ellipse', [parts[name]]) for name in ('cap','interior') if name in parts):
        return False
    if 'rim' in parts:
        rim = parts['rim']
        if rim['kind'] != 'CompoundPathItem' or len(rim['paths']) != 2:
            return False
        if not all(primitive_signature('ellipse', [{'kind': 'PathItem', 'paths': [path]}])
                   for path in rim['paths']):
            return False
        first, second = (Polygon(_coordinates(path)) for path in rim['paths'])
        outer, inner = sorted((first, second), key=lambda shape: -shape.area)
        if not outer.contains(inner) or outer.boundary.intersects(inner.boundary):
            return False
        if first.exterior.is_ccw == second.exterior.is_ccw:
            return False
    return True


def _shell_wall(row):
    if row['kind'] != 'PathItem' or len(row['paths']) != 1:
        return False
    path = row['paths'][0]
    nodes = [n[0] for n in path['nodes']]
    if len(nodes) == 4:
        return primitive_signature('rect', [row])
    if len(nodes) != 6 or not path['closed']:
        return False
    for ordered in (nodes, nodes[::-1]):
        for start in range(6):
            a,b,c,d,e,f = ordered[start:]+ordered[:start]
            delta = (b[0]-a[0], b[1]-a[1])
            size = max(dist(a, b), dist(a, e))
            if size and all(dist(near, (far[0]-delta[0], far[1]-delta[1])) <= .006*size
                            for near, far in ((e,d),(f,c))):
                return primitive_signature('curve', [row])
    return False


def contour_warning(rows):
    """Flag densely sampled effectively linear segments in a local contour."""
    for row in rows:
        for path in row.get('paths', []):
            nodes = path['nodes']
            if len(nodes) < 12:
                continue
            x,y = zip(*(node[0] for node in nodes))
            extent = hypot(max(x)-min(x),max(y)-min(y))
            if not extent:
                continue
            segments = [_segment_metrics(segment) for segment in _cubic_segments(path)]
            local = [s for s in segments if s[0]/extent <= .025]
            weak = sum(reach <= .075 or straight for _,reach,straight in local)
            if len(local)/len(segments) >= .55 and weak/len(local) >= .85:
                return dict(native_id=row['id'], anchors=len(nodes), short_segment_fraction=len(local)/len(segments),
                            effective_linear_fraction=weak/len(local), contour_extent_pt=extent,
                            normalized_sampling_step=.025, relative_handle_reach_limit=.075)
    return None


def painted_union(shapes):
    return unary_union([shape.paint for shape in shapes])


def opaque_gradient_clearance(front, back):
    """Prove insufficient shared coverage even if every gradient hue matches.

    Test fill and stroke independently, including the combined foreground.
    Use outer/inner envelopes to account for curve flattening error. If the
    evidence cannot exclude comparable paint, the normal review still applies.
    """
    if not front or not back:
        return None

    def channels(shapes, *, foreground=False):
        areas = []
        for shape in shapes:
            # A clipping mask can only subtract from a foreground footprint.
            # Bound with the complete original stroke, never a masked denominator.
            if foreground and shape.row.get('clip_only') and shape.row['kind'] == 'PathItem':
                shape = NativeShape(dict(shape.row, safe_paint=True))
            if not shape.paths or not shape.row['editable'] or not shape.row['safe_paint']:
                return None
            paths = []
            for path in shape.paths:
                if path['clipping'] or path['dashed']:
                    return None
                if path['fill']=='GradientColor' and path.get('opaque_gradient_fill') is True and path['closed']:
                    path = dict(path, fill='#000000')  # Footprint only. Hue is deliberately unknown.
                if any(path[key] is not None and not _solid(path[key]) for key in ('fill','stroke')):
                    return None
                paths.append(path)
            if not shape.safe and not all(path['closed'] for path in paths):
                return None
            modeled = NativeShape(dict(shape.row,paths=paths))
            areas.extend((int(shape.row['id']),geometry) for geometry in (modeled.fill,modeled.stroke)
                         if not geometry.is_empty)
        return areas

    foreground, background = channels(front, foreground=True), channels(back)
    if not foreground or not background or max(i for i,_ in foreground)>=min(i for i,_ in background):
        return None
    outer_front = unary_union([area.buffer(FLATNESS) for _,area in foreground])
    bounds = []
    for _,area in background:
        lower = area.buffer(-FLATNESS).area
        if lower <= 0:
            return None
        bounds.append(outer_front.intersection(area.buffer(FLATNESS)).area/lower)
    fraction = max(bounds)
    return fraction if fraction < RESIDUE_OVERLAP else None


def _ink_distance(a,b):
    r,g,b1 = bytes.fromhex(a[1:])
    s,t,b2 = bytes.fromhex(b[1:])
    return hypot((r-s)*.8,(g-t),(b1-b2)*.8)/255


def overlap_candidates(front, back):
    """Return residual candidates with substantial two-way support, not mere crossing."""
    if not front or any(not shape.safe or len(shape.colors) != 1 for shape in front):
        return []
    inks = set().union(*(shape.colors for shape in front))
    if len(inks) != 1:
        return []
    tint = next(iter(inks))
    a = painted_union(front)
    if not a.area:
        return []
    result = []
    for shape in back:
        if not shape.safe or len(shape.colors)!=1:
            continue
        distance = _ink_distance(tint,next(iter(shape.colors)))
        if distance > NEAR_INK_DISTANCE:
            continue
        b = shape.paint
        if not b.area:
            continue
        common = a.intersection(b).area
        fractions = common/a.area, common/b.area
        if min(fractions) >= RESIDUE_OVERLAP:
            result.append((shape, fractions, a.intersection(b).bounds, distance))
    return result


def undeclared_duplicates(shapes, declared):
    """An aligned pair without declared roles is evidence for review, not deletion."""
    eligible = [s for s in shapes if s.safe and len(s.colors)==1]
    boxes = [box(*s.row['bounds']).buffer(.25) for s in eligible]
    tree = STRtree(boxes)
    for i, a in enumerate(eligible):
        for j in tree.query(boxes[i], predicate='intersects'):
            if j <= i:
                continue
            b = eligible[j]
            ids = (a.row['id'], b.row['id'])
            if frozenset(ids) in declared:
                continue
            distance = _ink_distance(next(iter(a.colors)),next(iter(b.colors)))
            if distance > NEAR_INK_DISTANCE:
                continue
            areas = a.paint.area,b.paint.area
            if not min(areas) or min(areas)/max(areas) < .6:
                continue
            coverage = a.paint.intersection(b.paint).area/max(areas)
            if coverage >= .62:
                yield ids,coverage,distance


def fused_candidates(shapes, ownership, roles):
    """Find shared ink following separate filled boundaries, excluding broad backdrops."""
    bodies = [s for s in shapes if s.safe and s.fills and s.row['id'] in ownership
              and roles[ownership[s.row['id']]] not in ('linework', 'annotation')]
    if len(bodies) < 2:
        return []
    regions = [s.fill for s in bodies]
    tree = STRtree(regions)
    found = []
    for ink in shapes:
        if not ink.safe or len(ink.colors) != 1:
            continue
        tint = next(iter(ink.colors))
        r,g,b = bytes.fromhex(tint[1:])
        if .213*r+.715*g+.072*b > 90:
            continue
        paint = ink.paint
        if paint.geom_type not in ('Polygon','MultiPolygon') or paint.is_empty:
            continue
        skin = paint.buffer(.25)
        supporters = []
        for i in tree.query(skin, predicate='intersects'):
            body = bodies[i]
            if body is ink:
                continue
            region = regions[i]
            if region.area and region.length and region.intersection(paint).area / region.area < .35:
                support = region.boundary.intersection(skin).length / region.length
                if support >= .50:
                    supporters.append((body, support))
        for j, (first, a) in enumerate(supporters):
            for second, b in supporters[j+1:]:
                if first.fill.distance(second.fill) <= .5:
                    continue
                components = [paint] if paint.geom_type=='Polygon' else paint.geoms
                connected = any(all(body.fill.boundary.intersection(p.buffer(.25)).length/body.fill.length >= .7
                                    for body in (first,second)) for p in components)
                mode = 'stroke' if not ink.fills else 'fill_and_stroke' if not ink.stroke.is_empty else 'fill'
                found.append((ink, first, second, min(a,b), connected, mode))
    return found
