"""Lower reusable orthographic definitions to named native Artwork parts."""
from __future__ import annotations

from itertools import combinations, product
import math
import re

from .solid_geometry import Camera, EPS, _cross, _dot, _positive, _unit, _vec


COMMON = ('stroke', 'stroke_width', 'ports')
KINDS = {'cylinder_shell': ('origin', 'axis', 'radius', 'height', 'inner_radius',
                            'wall_fill', 'cap_fill', 'interior_fill', 'wall_stops'),
         'sphere_array': ('origin', 'radius', 'fill', 'counts', 'basis', 'offsets', 'site_fills',
                          'radial_highlight')}
IDENTIFIER = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,63}')
HEX = re.compile(r'#[0-9A-Fa-f]{6}')
QUARTER = 4/3*(math.sqrt(2)-1)
MAX_SITES = 512


def _fields(row, required, optional=()):
    if not isinstance(row, dict) or not set(required) <= row.keys() or row.keys()-set(required)-set(optional):
        raise ValueError(f'Expected {", ".join(required)} with optional {", ".join(optional)}')


def _name(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f'Invalid component ID: {value}')
    return value


def _color(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise ValueError('Component colors require #RRGGBB')
    return value


def _add(point, vector, scale=1):
    return [p+scale*v for p, v in zip(point, vector)]


def _stroke(spec):
    color, width = spec.get('stroke'), spec.get('stroke_width')
    if color is None and width is None:
        return {}
    if color is None or width is None:
        raise ValueError('Provide stroke and stroke_width together')
    return dict(stroke=_color(color), stroke_width=_positive(width, 'stroke width'))


def _named_ports(params):
    ports = params.get('ports', {})
    if not isinstance(ports, dict):
        raise ValueError('Ports must be an object keyed by local port ID')
    for name, spec in ports.items():
        yield _name(name), spec


def _project_port(camera, point, outward):
    return dict(world=list(point), outward=list(outward), screen=camera.project(camera.to_view(point)))


def _shell_ports(params, camera, origin, axis, height, radius, inner):
    for name, spec in _named_ports(params):
        _fields(spec, ('surface',), ('axial_fraction', 'direction'))
        surface = spec['surface']
        if surface == 'side':
            _fields(spec, ('surface', 'axial_fraction', 'direction'))
            fraction, = _vec([spec['axial_fraction']], 1, 'port axial_fraction')
            if not 0 <= fraction <= 1:
                raise ValueError('Port axial_fraction must be within [0, 1]')
            vector = _unit(_vec(spec['direction'], 3, 'port direction'))
            outward = _unit(_add(vector, axis, -_dot(vector, axis)))
            point = _add(_add(origin, axis, fraction*height), outward, radius)
        elif surface in ('base', 'end'):
            _fields(spec, ('surface',))
            if surface == 'end' and inner is not None:
                raise ValueError('An open end has no center surface for a port')
            outward = axis if surface == 'end' else [-v for v in axis]
            point = _add(origin, axis, height) if surface == 'end' else origin
        else:
            raise ValueError('Port surface must be side, base or end')
        yield name, _project_port(camera, point, outward)


def _arc(center, u, v):
    """The visible half of a projected circle, in two cubic segments."""
    a, b, c = _add(center, u), _add(center, v), _add(center, u, -1)
    return [
        (a, _add(a, v, QUARTER), _add(b, u, QUARTER), b),
        (b, _add(b, u, -QUARTER), _add(c, v, QUARTER), c),
    ]


def _reverse(segments):
    return [tuple(reversed(segment)) for segment in reversed(segments)]


def _line(a, b):
    return a, a, b, b


def _loop(segments):
    return dict(points=[segment[0] for segment in segments],
                handles=[dict(left=segments[i-1][2], right=segment[1])
                         for i, segment in enumerate(segments)])


def _ellipse(center, u, v):
    return _arc(center, u, v) + _arc(center, [-d for d in u], [-d for d in v])


def _shell(p, camera, ports):
    _fields(p, ('origin', 'axis', 'radius', 'height', 'wall_fill', 'cap_fill'),
            ('inner_radius', 'interior_fill', 'wall_stops', *COMMON))
    axis = _unit(_vec(p['axis'], 3, 'cylinder axis'))
    origin = _vec(p['origin'], 3, 'cylinder origin')
    radius = _positive(p['radius'], 'cylinder radius')
    height = _positive(p['height'], 'cylinder height')
    wall, cap = _color(p['wall_fill']), _color(p['cap_fill'])
    inner = _positive(p['inner_radius'], 'inner radius') if p.get('inner_radius') is not None else None
    if inner is not None and inner >= radius:
        raise ValueError('Inner radius must be smaller than outer radius')
    interior = _color(p['interior_fill']) if p.get('interior_fill') is not None else None
    if interior is not None and inner is None:
        raise ValueError('Interior paint requires an open shell')
    stroke = _stroke(p)
    ports.update(_shell_ports(p, camera, origin, axis, height, radius, inner))
    forward = camera.axes[2]
    direction = _dot(forward, axis)
    top = _add(origin, axis, height)
    if direction <= 0:
        near, far, toward = top, origin, axis
    else:
        # An open shell has one aperture at the axis end and a closed base.
        near, far, toward = origin, top, tuple(-v for v in axis)
    a, b = (camera.project(camera.to_view(point)) for point in (near, far))
    end_on = math.hypot(*_cross(forward, toward)) <= EPS
    # U is the silhouette tangent diameter. V points toward the camera.
    across = camera.axes[0] if end_on else _unit(_cross(forward, toward))
    front = camera.axes[1] if end_on else _unit(_cross(toward, across))
    u, v = ([radius*camera.scale*_dot(d, basis) for basis in camera.axes[:2]] for d in (across, front))
    if not end_on:
        # cross(toward, across) points away or toward the camera depending on basis.
        # Use the arc on the same side as the far cap in screen space.
        if _dot(v, [q-p for p, q in zip(a, b)]) < 0:
            v = [-d for d in v]
        if abs(direction) <= EPS:
            v = [0, 0]
        near_arc, far_arc = _arc(a, u, v), _arc(b, u, v)
        if any(v):
            outline = [_line(near_arc[0][0], far_arc[0][0]), *far_arc,
                       _line(far_arc[-1][-1], near_arc[-1][-1]), *_reverse(near_arc)]
        else:
            corners = [_add(a, u), _add(b, u), _add(b, u, -1), _add(a, u, -1)]
            outline = [_line(x, y) for x, y in zip(corners, corners[1:]+corners[:1])]
        body = dict(id='wall', kind='path', closed=True, fill=wall, **_loop(outline), **stroke)
        if p.get('wall_stops') is not None:
            body['gradient'] = dict(start=_add(a, u, -1), end=_add(a, u), stops=p['wall_stops'])
        yield body
    if abs(direction) <= EPS:
        return
    disk = _ellipse(a, u, v)
    face = dict(id='cap', kind='path', closed=True, fill=cap, **_loop(disk), **stroke)
    if inner is not None and direction < 0:
        hole = _ellipse(a, [d*inner/radius for d in u], [d*inner/radius for d in v])
        if interior is not None:
            yield dict(id='interior', kind='path', closed=True, fill=interior, **_loop(hole))
        face['id'] = 'rim'
        face['hole'] = _loop(_reverse(hole))
    yield face


def _sites(p):
    optional = ('site_fills', 'radial_highlight', *COMMON)
    if 'offsets' in p:
        _fields(p, ('origin', 'radius', 'fill', 'offsets'), optional)
        offsets = p['offsets']
        if not isinstance(offsets, list) or not 1 <= len(offsets) <= MAX_SITES:
            raise ValueError(f'Provide 1..{MAX_SITES} cluster offsets')
        return [(f'site_{i}', _vec(value, 3, 'site offset')) for i, value in enumerate(offsets)]
    _fields(p, ('origin', 'radius', 'fill', 'counts', 'basis'), optional)
    counts, basis = p['counts'], p['basis']
    if not isinstance(counts, list) or len(counts) != 3 or any(type(n) is not int or n < 1 for n in counts):
        raise ValueError('Lattice counts need three positive integers')
    if math.prod(counts) > MAX_SITES:
        raise ValueError(f'Lattice exceeds {MAX_SITES} sites per instance')
    if not isinstance(basis, list) or len(basis) != 3:
        raise ValueError('Lattice needs three model-space basis vectors')
    a, b, c = [_vec(row, 3, 'lattice basis vector') for row in basis]
    if abs(_dot(_cross(_unit(a), _unit(b)), _unit(c))) <= EPS:
        raise ValueError('Lattice basis vectors must be linearly independent')
    return [(f'site_{i}_{j}_{k}', [i*x+j*y+k*z for x, y, z in zip(a, b, c)])
            for i, j, k in product(*(range(count) for count in counts))]


def _highlight(spec):
    if spec is None:
        return None
    _fields(spec, ('stops',), ('focus',))
    focus = _vec(spec.get('focus', [-.28, -.34]), 2, 'radial highlight focus')
    if math.hypot(*focus) >= 1:
        raise ValueError('Radial highlight focus must be inside the projected sphere')
    stops = spec['stops']
    if not isinstance(stops, list) or len(stops) < 2:
        raise ValueError('Radial highlight needs at least two stops')
    values = []
    for stop in stops:
        _fields(stop, ('offset', 'mix'))
        offset, mix = _vec([stop['offset'], stop['mix']], 2, 'radial highlight stop')
        if not -1 <= mix <= 1 or (values and offset <= values[-1][0]):
            raise ValueError('Use ascending highlight offsets and mix within [-1, 1]')
        values.append((offset, mix))
    if values[0][0] != 0 or values[-1][0] != 100:
        raise ValueError('Highlight stops must span 0..100')
    return focus, values


def _radial_gradient(highlight, color, center, radius):
    focus, stops = highlight
    base = bytes.fromhex(color[1:])
    return dict(type='radial', center=_add(center, focus, radius), stops=[
        dict(offset=offset, color='#'+''.join(
            f'{round(c+(255-c)*mix if mix >= 0 else c*(1+mix)):02X}' for c in base))
        for offset, mix in stops])


def _spheres(p, camera, ports):
    sites = _sites(p)
    origin = _vec(p['origin'], 3, 'sphere-array origin')
    radius = _positive(p['radius'], 'sphere radius')
    fill = _color(p['fill'])
    stroke, highlight = _stroke(p), _highlight(p.get('radial_highlight'))
    overrides = p.get('site_fills', {})
    if not isinstance(overrides, dict) or overrides.keys()-{ident for ident, _ in sites}:
        raise ValueError('site_fills must name existing sites')
    for color in overrides.values():
        _color(color)
    for (_, a), (_, b) in combinations(sites, 2):
        if math.dist(a, b) < radius*(2-EPS):
            raise ValueError('Sphere sites must not intersect in model space')
    locations = {ident: _add(origin, offset) for ident, offset in sites}
    for name, spec in _named_ports(p):
        _fields(spec, ('site', 'direction'))
        site = spec['site']
        if not isinstance(site, str) or site not in locations:
            raise ValueError('Sphere port must name an existing site')
        outward = _unit(_vec(spec['direction'], 3, 'port direction'))
        ports[name] = _project_port(camera, _add(locations[site], outward, radius), outward)
    r = radius*camera.scale
    for ident, position in sorted(locations.items(), key=lambda pair: -camera.to_view(pair[1])[2]):
        x, y = camera.project(camera.to_view(position))
        color = overrides.get(ident, fill)
        item = dict(id=ident, kind='ellipse', x=x-r, y=y-r, width=2*r, height=2*r, fill=color, **stroke)
        if highlight is not None:
            item['gradient'] = _radial_gradient(highlight, color, (x, y), r)
        yield item


def _layer(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError('Component layer must be a nonempty name')
    return name


def _connect(spec, ports, camera):
    _fields(spec, ('id', 'from', 'to', 'layer', 'stroke', 'stroke_width'), ('lead',))
    lead = _positive(spec.get('lead', 1), 'connection lead')
    stroke = _stroke(spec)
    if not stroke:
        raise ValueError('A connection needs a painted stroke')
    ends, controls = [], []
    for field in ('from', 'to'):
        ref = spec[field]
        if not isinstance(ref, str) or ref not in ports:
            raise ValueError(f'Unknown connection port: {ref}')
        port = ports[ref]
        tip = _add(port['world'], port['outward'], lead)
        handle = camera.project(camera.to_view(tip))
        if math.dist(port['screen'], handle) <= lead*camera.scale*EPS:
            raise ValueError(f'Port direction has no projected tangent: {ref}')
        ends.append(port['screen'])
        controls.append(handle)
    if math.dist(*ends) <= EPS:
        raise ValueError('Connection ports must have distinct projected endpoints')
    return dict(id=_name(spec['id']), layer=_layer(spec['layer']), kind='path', points=ends,
                handles=[dict(right=controls[0]), dict(left=controls[1])], **stroke)


def project_components(scene):
    """Return lowered Artwork and actual instance-to-leaf IDs from expansion."""
    if 'components' not in scene:
        return scene, {}
    spec = scene['components']
    _fields(spec, ('definitions', 'instances'), ('connections',))
    definitions, instances = spec['definitions'], spec['instances']
    if not isinstance(definitions, dict) or not isinstance(instances, list) or not instances:
        raise ValueError('Components need named definitions and a nonempty instance list')
    for ident, recipe in definitions.items():
        _name(ident)
        _fields(recipe, ('kind', 'params'))
        if not isinstance(recipe['kind'], str) or recipe['kind'] not in KINDS or not isinstance(recipe['params'], dict):
            raise ValueError(f'Invalid component definition: {ident}')
        if recipe['params'].keys()-set(KINDS[recipe['kind']]+COMMON):
            raise ValueError(f'Unknown parameters in definition {ident}')
    if 'camera' not in scene:
        raise ValueError('Components require the shared Artwork camera')
    camera = Camera.from_spec(scene['camera'])
    if camera.projection != 'orthographic':
        raise ValueError('Parameterized components require orthographic projection')
    items = list(scene.get('items', []))
    reserved = {item['id'] for item in items} | {solid['id'] for solid in scene.get('solids', [])}
    groups = {item.get('group') for item in items}
    aliases, manifest, relations, all_ports = {}, {}, [], {}
    for instance in instances:
        _fields(instance, ('id', 'definition', 'layer'), ('overrides',))
        ident = _name(instance['id'])
        group = 'Component_' + ident
        if ident in reserved or group in groups:
            raise ValueError(f'Conflicting component instance ID or group: {ident}')
        reserved.add(ident)
        layer = _layer(instance['layer'])
        ref = _name(instance['definition'])
        if ref not in definitions:
            raise ValueError(f'Unknown component definition: {ref}')
        recipe = definitions[ref]
        kind = recipe['kind']
        overrides = instance.get('overrides', {})
        if not isinstance(overrides, dict) or overrides.keys()-set(KINDS[kind]+COMMON):
            raise ValueError(f'Invalid parameter overrides: {ident}')
        params = {**recipe['params'], **overrides}
        generate = _shell if kind == 'cylinder_shell' else _spheres
        names, ports = [], {}
        for part in generate(params, camera, ports):
            name = f'{ident}__{part["id"]}'
            if name in reserved:
                raise ValueError(f'Generated component part ID already exists: {name}')
            reserved.add(name)
            names.append(name)
            items.append(dict(part, id=name, layer=layer, group=group))
        aliases[ident] = names
        manifest[ident] = dict(definition=ref, kind=kind, group=group, parts=names)
        if ports:
            manifest[ident]['ports'] = ports
            all_ports.update({f'{ident}/{name}': value for name, value in ports.items()})
        relations.extend(dict(back=a, front=b) for a, b in zip(names, names[1:]))
    connections = spec.get('connections', [])
    if not isinstance(connections, list):
        raise ValueError('Component connections must be a list')
    for connection in connections:
        pipe = _connect(connection, all_ports, camera)
        if pipe['id'] in reserved:
            raise ValueError(f'Conflicting connection ID: {pipe["id"]}')
        reserved.add(pipe['id'])
        items.append(pipe)
    for relation in scene.get('occlusions', []):
        back, front = relation['back'], relation['front']
        if back == front:
            raise ValueError(f'Invalid occlusion endpoints: {back}, {front}')
        relations.extend(dict(back=a, front=b) for a in aliases.get(back, [back]) for b in aliases.get(front, [front]))
    compiled = {k: v for k, v in scene.items() if k != 'components'}
    return dict(compiled, items=items, occlusions=relations), manifest
