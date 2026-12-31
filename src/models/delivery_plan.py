"""The small, renderer-independent contract for a scientific vector delivery."""
from __future__ import annotations

from dataclasses import dataclass
import re


PLAN_VERSION = 1
STRATEGIES = {'primitive', 'composite', 'procedural', 'controlled_contour', 'native_text'}
GEOMETRIES = {'assembly', 'rect', 'ellipse', 'arrow', 'curve', 'polyline', 'ring', 'polygon', 'solid', 'organic', 'particles', 'mesh', 'text',
              'unknown', 'cylinder_shell', 'sphere_array'}
REGULAR = {'polyline', 'ring', 'rect', 'ellipse', 'arrow', 'curve', 'solid', 'text', 'cylinder_shell', 'sphere_array'}
ENTRIES = {'artwork', 'figure_spec', 'svg', 'jsx', 'custom_python'}

# Only implemented capabilities are listed. The gate reports execution separately
# from selection, and never derives an execution claim from the plan alone.
INTENTS = ('strict_reconstruction', 'scientific_redraw', 'original_illustration')

CAPABILITIES = {
    'lab_instruments': {
        'geometries': [], 'entries': ['artwork'], 'implementation': 'src/layout/lab.py',
        'conditions': 'Authored instrument elevations, screen ports and projected molecule motifs',
        'dependencies': ['native_primitives', 'native_text', 'native_gradients'],
    },
    'native_clipping': {
        'geometries': [], 'entries': ['artwork'], 'implementation': 'examples/swarm_primitives.py',
        'conditions': 'One closed clipping path per semantic group', 'dependencies': ['native_primitives'],
    },
    'native_primitives': {
        'geometries': ['assembly', 'rect', 'ellipse', 'polygon', 'curve', 'polyline', 'ring'], 'entries': ['artwork', 'figure_spec'],
        'implementation': 'examples/swarm_primitives.py; src/illustrator/jsx/artwork.jsx; src/illustrator/jsx/render_scene.jsx',
        'conditions': 'Known anchors, curve handles, or supported analytic primitives', 'dependencies': ['Illustrator COM'],
    },
    'geometric_arrows': {
        'geometries': ['arrow'], 'entries': ['artwork', 'figure_spec'],
        'implementation': 'src/layout/arrow_geometry.py; src/illustrator/jsx/arrow_path.jsx',
        'conditions': 'Explicit route, width and head dimensions in the supported geometry', 'dependencies': ['native primitives'],
    },
    'native_arrow_styles': {
        'geometries': ['arrow'], 'entries': ['artwork'],
        'implementation': 'src/illustrator/jsx/native_arrows.jsx',
        'conditions': 'Supported bundled stroke preset and backend enabled', 'dependencies': ['bundled .ai styles', 'Illustrator COM'],
    },
    'projected_solids': {
        'geometries': ['solid'], 'entries': ['artwork'], 'implementation': 'src/layout/solid_geometry.py',
        'conditions': 'Supported cuboids and straight or planar circular-bend extrusions', 'dependencies': ['Artwork camera', 'native primitives'],
    },
    'projected_cylinder_shells': {
        'geometries': ['cylinder_shell'], 'entries': ['artwork'], 'implementation': 'src/layout/component_geometry.py',
        'conditions': 'Orthographic circular cylinder, capped or with an optional annular opening',
        'dependencies': ['Artwork camera', 'native primitives'],
    },
    'projected_sphere_arrays': {
        'geometries': ['sphere_array'], 'entries': ['artwork'], 'implementation': 'src/layout/component_geometry.py',
        'conditions': 'Orthographic equal-radius, disjoint site spheres from an explicit cluster or lattice basis',
        'dependencies': ['Artwork camera', 'native primitives'],
    },
    'component_connections': {
        'geometries': [], 'entries': ['artwork'], 'implementation': 'src/layout/component_geometry.py',
        'conditions': 'One stroked cubic between two projected component surface ports',
        'dependencies': ['Artwork camera', 'native primitives'],
    },
    'declared_occlusion': {
        'geometries': [], 'entries': ['artwork'], 'implementation': 'src/layout/occlusion.py',
        'conditions': 'Explicit cross-object ordering and supported straight-line completion', 'dependencies': ['Artwork object IDs'],
    },
    'native_text': {
        'geometries': ['text'], 'entries': ['artwork', 'figure_spec', 'svg'],
        'implementation': 'src/illustrator/jsx/text_frame.jsx; examples/svg_label_blocks.py',
        'conditions': 'Supported point text and semantic multiline labels; SVG subset only', 'dependencies': ['fonts', 'Illustrator COM'],
    },
    'svg_vector_import': {
        'geometries': [], 'entries': ['svg'], 'implementation': 'examples/progressive_svg.py; src/layout/svg_geometry.py',
        'conditions': 'Supported authored vector SVG, optional declared top-level trace cleanup', 'dependencies': ['fontTools', 'Shapely', 'Illustrator COM'],
    },
    'native_gradients': {
        'geometries': [], 'entries': ['artwork'], 'implementation': 'src/illustrator/jsx/artwork.jsx',
        'conditions': 'Linear direction and stops, or radial focus and stops on a circular path',
        'dependencies': ['Illustrator COM'],
    },
    'progressive_presentation': {
        'geometries': [], 'entries': ['artwork', 'svg'], 'implementation': 'examples/swarm_draw.py; examples/draw_scene_with_pen.py; examples/progressive_svg.py',
        'conditions': 'User-requested sequential or cursor presentation; same native artwork', 'dependencies': ['chosen render route', 'GUI overlay or optional animation tools'],
    },
}


def _tokens(value, field, *, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(f'{field} must be a list of unique nonempty strings')
    if any(not isinstance(v, str) or not v.strip() for v in value) or len(set(value)) != len(value):
        raise ValueError(f'{field} must be a list of unique nonempty strings')
    return tuple(value)


def _words(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field} requires a nonempty description')
    return value.strip()


def label_line_breaks(text):
    """Compare source and native labels without hiding whitespace or unit changes."""
    return text.replace('\r\n', '\n').replace('\r', '\n') if isinstance(text, str) else text


@dataclass(frozen=True)
class Part:
    entity_id: str
    part_id: str
    geometry: str
    build_strategy: str
    strategy_rationale: str
    native_names: tuple[str, ...]
    capabilities: tuple[str, ...]
    foreground_occluders: tuple[str, ...]
    edit_operations: tuple[str, ...]
    protected_features: tuple[dict, ...]
    reuse_exception: dict | None
    role: str

    @property
    def key(self):
        return f'{self.entity_id}/{self.part_id}'


@dataclass(frozen=True)
class DeliveryPlan:
    entry: str
    parts: tuple[Part, ...]
    intent: str | None = None
    assembly_probes: tuple[tuple[str, tuple[str, ...]], ...] = ()

    @classmethod
    def parse(cls, raw):
        if not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] != PLAN_VERSION:
            raise ValueError(f'Delivery plan version must be {PLAN_VERSION}')
        if set(raw) - {'intent', 'assembly_probes'} != {'version', 'entry', 'parts'}:
            raise ValueError('Delivery plan requires version, entry, parts and optional intent or assembly_probes')
        if 'intent' in raw and raw['intent'] not in INTENTS:
            raise ValueError('Unknown drawing intent')
        entry = raw['entry']
        if not isinstance(entry, str) or entry not in ENTRIES:
            raise ValueError(f'Unknown delivery entry: {entry}')
        if not isinstance(raw['parts'], list) or not raw['parts']:
            raise ValueError('Delivery plan requires at least one part')
        parts = tuple(cls._part(row) for row in raw['parts'])
        keys = {p.key for p in parts}
        names = [name for p in parts for name in p.native_names]
        if len(keys) != len(parts) or len(set(names)) != len(names):
            raise ValueError('Part IDs and native selectors must have unique ownership')
        graph = {p.key: p.foreground_occluders for p in parts}
        visiting, checked = set(), set()

        def visit(key):
            if key in visiting or key not in graph:
                raise ValueError(f'Unknown or cyclic foreground occluder: {key}')
            if key not in checked:
                visiting.add(key)
                for foreground in graph[key]:
                    visit(foreground)
                visiting.remove(key)
                checked.add(key)

        for key in graph:
            visit(key)
        assemblies = raw.get('assembly_probes', {})
        entities = {p.entity_id for p in parts}
        if not isinstance(assemblies, dict):
            raise ValueError('Expected an assembly_probes mapping')
        for entity, ops in assemblies.items():
            if (entity not in entities or not isinstance(ops, list) or not ops
                    or any(op not in ('move', 'scale') for op in ops) or len(set(ops)) != len(ops)):
                raise ValueError(f'Invalid assembly probe: {entity}')
        return cls(entry, parts, raw.get('intent'),
                   tuple((entity, tuple(ops)) for entity, ops in assemblies.items()))

    @staticmethod
    def _part(row):
        required = {'entity_id', 'part_id', 'geometry', 'build_strategy', 'strategy_rationale',
                    'native_names', 'capabilities', 'foreground_occluders', 'edit_operations', 'protected_features'}
        if not isinstance(row, dict) or not required <= row.keys() or row.keys() - required - {'reuse_exception', 'role'}:
            raise ValueError('Part fields do not conform to delivery plan v1')
        for field in ('entity_id', 'part_id'):
            if not isinstance(row[field], str) or not re.fullmatch(r'[\w.-]+', row[field]):
                raise ValueError(f'Invalid {field}')
        if not isinstance(row['geometry'], str) or row['geometry'] not in GEOMETRIES:
            raise ValueError('Unknown geometry class')
        if not isinstance(row['build_strategy'], str) or row['build_strategy'] not in STRATEGIES:
            raise ValueError('Unknown build strategy')
        role = row.get('role', 'figure')
        if role not in ('figure', 'annotation', 'decoration', 'linework'):
            raise ValueError('Unknown part role')
        names = _tokens(row['native_names'], 'native_names', nonempty=True)
        capabilities = _tokens(row['capabilities'], 'capabilities')
        if set(capabilities) - CAPABILITIES.keys():
            raise ValueError('Unknown capability')
        ops = _tokens(row['edit_operations'], 'edit_operations', nonempty=True)
        if 'move' not in ops or set(ops) - {'move', 'edit_text', 'recolor', 'scale'}:
            raise ValueError('Every part requires move and may request edit_text, recolor or scale')
        features = row['protected_features']
        if not isinstance(features, list):
            raise ValueError('protected_features must be a list')
        feature_names = []
        for feature in features:
            if not isinstance(feature, dict) or not {'native_name', 'reason'} <= feature.keys() or feature.keys() - {'native_name', 'reason', 'fill', 'text'}:
                raise ValueError('Protected features require native_name and reason; fill and text are optional')
            feature_names.append(_words(feature['native_name'], 'protected native_name'))
            _words(feature['reason'], 'protected reason')
            if 'fill' in feature and (not isinstance(feature['fill'], str) or not re.fullmatch(r'#[\da-fA-F]{6}', feature['fill'])):
                raise ValueError('Protected fill must be an RGB hex color')
            if 'text' in feature and not isinstance(feature['text'], str):
                raise ValueError('Protected text must be a string')
        if len(set(feature_names)) != len(feature_names):
            raise ValueError('Protected feature declarations must be unique within a part')
        exception = row.get('reuse_exception')
        if exception is not None:
            if not isinstance(exception, dict) or set(exception) != {'code', 'evidence'}:
                raise ValueError('A reuse exception requires a code and an evidence reference')
            if exception['code'] not in ('unsupported_geometry', 'authored_source', 'external_generator', 'preserve_mark'):
                raise ValueError('Unknown reuse exception code')
            _words(exception['evidence'], 'reuse exception evidence')
        return Part(row['entity_id'], row['part_id'], row['geometry'], row['build_strategy'],
                    _words(row['strategy_rationale'], 'strategy_rationale'), names, capabilities,
                    _tokens(row['foreground_occluders'], 'foreground_occluders'), ops,
                    tuple(features), exception, role)
