"""Single-hand motion in artboard points. Never change the native scene geometry."""
from __future__ import annotations

from bisect import bisect_right
import math

from layout.arrow_geometry import mix, split

FPS = 24
NIB = (87 / 1536, 636 / 1024)  # normalized contact of cartoon_stylus.png
TOLERANCE = 0.12  # pt, maximum control-point distance to a chord


def _flatten(curve, out, depth=0):
    a, p, q, b = curve
    dx, dy = b[0]-a[0], b[1]-a[1]
    length2 = dx*dx + dy*dy

    def gap(c):
        t = ((c[0]-a[0])*dx + (c[1]-a[1])*dy)/length2 if length2 else 0
        return math.dist(c, mix(a, b, min(1, max(0, t))))

    if depth >= 16 or max(gap(p), gap(q)) <= TOLERANCE:
        out.append(b)
    else:
        left, right = split(curve, .5)
        _flatten(left, out, depth+1)
        _flatten(right, out, depth+1)


def _outline(item):
    kind = item['kind']
    if kind in ('path', 'arrow'):
        anchors = item['points']
        handles = item.get('handles') or [{} for _ in anchors]
        out = [anchors[0]]
        for i in range(len(anchors)-1 + int(bool(item.get('closed')))):
            j = (i+1) % len(anchors)
            a, b = anchors[i], anchors[j]
            _flatten((a, handles[i].get('right', a), handles[j].get('left', b), b), out)
        return out
    x, y, w, h = (item[k] for k in ('x', 'y', 'width', 'height'))
    if kind == 'text':
        return [(x, y+h/2)]
    if kind == 'ellipse':
        rx, ry = w/2, h/2
    else:
        rx = ry = min(item.get('radius') or 0, w/2, h/2)
    # Four quarter cubics, with optional straight sides between them.
    k = 4*(math.sqrt(2)-1)/3
    out = [(x+rx, y)]
    for cx, cy, u, v in ((x+w-rx, y+ry, 0, -1), (x+w-rx, y+h-ry, 1, 0),
                         (x+rx, y+h-ry, 0, 1), (x+rx, y+ry, -1, 0)):
        a = (cx+rx*u, cy+ry*v)
        b = (cx-rx*v, cy+ry*u)
        out.append(a)
        _flatten((a, (a[0]-k*rx*v, a[1]+k*ry*u),
                  (b[0]+k*rx*u, b[1]+k*ry*v), b), out)
    return out


def _route(item, previous):
    route = []
    for point in _outline(item):
        if not route or math.dist(route[-1], point) > 1e-8:
            route.append(list(point))
    closed = item['kind'] in ('ellipse', 'rect') or (item['kind'] == 'path' and item.get('closed'))
    if closed and len(route) > 2 and route[0] == route[-1] and not item.get('dash'):
        # Rotate only the temporary trace. Preserve winding and authored open/arrow directions.
        i = min(range(len(route)-1), key=lambda i: math.dist(previous, route[i]))
        route = route[i:-1] + route[:i+1]
    distances = [0.]
    for a, b in zip(route, route[1:]):
        distances.append(distances[-1] + math.dist(a, b))
    return route, distances


def _ease(t):
    return t*t*(3-2*t)


def _travel(a, b, n, diagonal):
    # Zero velocity at lift-off and touchdown. No ink across even a short gap.
    height = min(.024*diagonal, .16*math.dist(a, b))
    for i in range(1, n):
        t = _ease(i/n)
        x, y = mix(a, b, t)
        yield [x, y-height*4*t*(1-t)]
    if n:
        yield b


def _steps(route, distances, n):
    """New vertices per frame, including every crossed corner and the exact tip."""
    last = 0
    for i in range(1, n):
        t = i/n
        distance = distances[-1]*(.65*t + .35*_ease(t))
        j = bisect_right(distances, distance)-1
        step = route[last+1:j+1]
        if distance > distances[j]:
            u = (distance-distances[j])/(distances[j+1]-distances[j])
            step.append(list(mix(route[j], route[j+1], u)))
        yield step
        last = j
    if n:
        yield route[last+1:]


def _allocate(weights, minimum, maximum, target):
    """Redistribute excess hover time to actual drawing, with exact frame totals."""
    counts = minimum.copy()
    extra = min(target, sum(maximum))-sum(counts)
    while extra > 0:
        active = [i for i, n in enumerate(counts) if n < maximum[i]]
        total = sum(weights[i] for i in active)
        budget = extra
        used = cumulative = 0
        for i in active:
            cumulative += weights[i]
            end = round(budget*cumulative/total)
            take = min(end-used, maximum[i]-counts[i])
            counts[i] += take
            extra -= take
            used = end
    return iter(counts)


def pen_plan(scene, seconds, hand_width, fps=FPS, base_items=0):
    diagonal = math.hypot(scene['width'], scene['height'])
    previous = [hand_width/2, scene['height']*.78]
    weights, minimum, maximum, strokes, marks = [], [], [], [], []
    order = scene.get('stack_order', range(len(scene['items'])))
    if not 0 <= base_items < len(order):
        raise ValueError('Base items must leave at least one object to draw')
    for index in order[base_items:]:
        item = scene['items'][index]
        color = item.get('stroke') or item.get('fill') or '#486171'
        if not item.get('stroke') and item.get('gradient'):
            color = item['gradient']['stops'][len(item['gradient']['stops'])//2]['color']
        mark = dict(index=index, previous=previous, strokes=[],
                    width=0 if item.get('clipping') else item.get('stroke_width') or 1.6, rgb=list(bytes.fromhex(color[1:])))
        marks.append(mark)
        parts = [item]
        if 'hole' in item:
            parts.append(dict(item['hole'], kind='path', closed=True))
        for part in parts:
            route, distances = _route(part, previous)
            gap = math.dist(previous, route[0])/diagonal
            length = distances[-1]/diagonal
            weights.extend((gap*.68, length))
            # Bound peak displacement, even when the requested time is too short.
            minimum.extend((max(2, math.ceil(1.8*gap/.055)) if gap else 0,
                            max(2, math.ceil(1.18*length/.04)) if length else 1))
            maximum.extend((math.ceil(5+34*gap) if gap else 0,
                            math.ceil(5+200*length) if length else 1))
            strokes.append((mark, previous, route, distances))
            previous = route[-1]
    # A lone label or a tiny mark should not turn the whole time budget into
    # a slow hover. Allow long travel when required by the displacement bound.
    if fps != FPS:
        minimum = [math.ceil(n*fps/FPS) if n > 1 else n for n in minimum]
        maximum = [math.ceil(n*fps/FPS) if n > 1 else n for n in maximum]
    durations = _allocate(weights, minimum, maximum, round(seconds*fps))
    for mark, origin, route, distances in strokes:
        travel, draw = next(durations), next(durations)
        approach = list(_travel(origin, route[0], travel, diagonal))
        steps = list(_steps(route, distances, draw)) if distances[-1] else [[route[0]]]
        mark['strokes'].append(dict(start=route[0], approach=approach, steps=steps))
    return marks


def gesture_frames(mark):
    """Landing never deposits ink. Only the last frame commits the native object."""
    for s, stroke in enumerate(mark['strokes']):
        travel = stroke['approach']
        for j, tip in enumerate(travel, 1):
            # Ease the wrist back to neutral before touching the next contour.
            lift = math.sin(math.pi*j/len(travel))**2 if j < len(travel) else 0.
            yield dict(phase='lift', tip=tip, lift=lift*min(1., len(travel)/12))
        last = stroke['start']
        for i, step in enumerate(stroke['steps']):
            commit = s == len(mark['strokes'])-1 and i == len(stroke['steps'])-1
            yield dict(phase='commit' if commit else 'draw', tip=step[-1],
                       vertices=[last]+step, begin=i == 0,
                       preview=s == 0 and i == (len(stroke['steps'])-1)//2)
            last = step[-1]


def exit_motion(tip, width):
    return [[tip[0]+width*.48*_ease(i/8), tip[1]+width*.16*_ease(i/8), 1-i/8]
            for i in range(1, 9)]
