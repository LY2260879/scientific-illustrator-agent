"""Shared preparation and construction evidence for Artwork entry points."""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from layout.capability_preflight import check_applicability
from layout.component_geometry import project_components
from layout.occlusion import compile_spatial, group_path
from models.delivery_plan import DeliveryPlan, label_line_breaks
from renderer.delivery_evidence import file_hash, read_json
from layout.artwork import validate_scene
from swarm_primitives import TEMPLATE


def json_hash(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class PreparedArtwork:
    scene: dict
    source_sha256: str
    compiled_sha256: str
    solids: tuple
    connections: tuple
    manifest: dict
    applicability: dict
    plan_sha256: str | None
    jsx_sha256: str

    def execution_report(self, output, submitted, route, saved_sha256=None):
        # A duplicate or missing index cannot represent a complete wave or instant run.
        if sorted(submitted) != list(range(len(self.scene['items']))) or json_hash(self.scene)!=self.compiled_sha256:
            raise ValueError('Incomplete or changed Artwork construction')
        ai_hash = file_hash(output)
        if (saved_sha256 is not None and ai_hash!=saved_sha256) or file_hash(TEMPLATE)!=self.jsx_sha256:
            raise ValueError('Saved artwork or renderer changed before delivery')
        return dict(self.source_evidence(),route=route,ai_sha256=ai_hash,
                    jsx_sha256=self.jsx_sha256,submitted=list(submitted))

    def source_evidence(self):
        extra = {}
        for item in self.scene['items']:
            prefix='SCI_TEXT_' if item['kind']=='text' else 'SCI_PATH_'
            checks={}
            if item.get('runs'): checks['runs']=item['runs']
            if item.get('clipping'): checks['clipping']=True
            if item.get('group_path'): checks['groups']=item['group_path']
            if item.get('port_refs'):
                checks.update(port_refs=item['port_refs'], anchors=item['points'],handles=item.get('handles'))
            if checks: extra[prefix+item['id']]=checks
        return dict(**({'native_features':extra} if extra else {}),source_sha256=self.source_sha256, compiled_sha256=self.compiled_sha256,
                    plan_sha256=self.plan_sha256, object_count=len(self.scene['items']),
                    solids=list(self.solids), components=self.manifest, connections=self.connection_summary(),
                    fonts={'SCI_TEXT_'+item['id']:item['font'] for item in self.scene['items']
                           if item['kind']=='text'}, applicability=self.applicability)

    def connection_summary(self):
        by_id = {item['id']:item for item in self.scene['items']}
        return {spec['id']:dict(native_name='SCI_PATH_'+spec['id'],from_port=spec['from'],to_port=spec['to'],
                               anchors=by_id[spec['id']]['points'],handles=by_id[spec['id']]['handles'])
                for spec in self.connections}

    def bindings(self, counts):
        return execution_bindings(self.scene, counts, self.solids, self.manifest, self.connections)

    def check_source(self, receipt):
        """Replay only deterministic preparation. Never infer a missing execution record."""
        construction = receipt['construction']
        run = construction.get('run')
        if not run or run.get('route') not in ('render_artwork','swarm_artwork'):
            raise ValueError('Source comparison requires a recorded Artwork execution')
        for name,value in self.source_evidence().items():
            if name not in run or json_hash(run[name])!=json_hash(value):
                raise ValueError(f'Artwork source and recorded execution disagree: {name}')
        # The backend of an arrow is decided by Illustrator during the build.
        recorded = construction['bindings']
        backends = {}
        for item in self.scene['items']:
            if item['kind']!='arrow':
                continue
            bound = recorded.get('SCI_PATH_'+item['id'],[])
            if not bound or bound[0] not in ('native_arrow_styles','geometric_arrows'):
                raise ValueError('Artwork arrow backend evidence is missing')
            backends[item['id']] = bound[0]
        if self.bindings({'arrow_backends':backends})!=recorded:
            raise ValueError('Artwork source and recorded capability bindings disagree')


def _plan_occlusions(source, compiled, manifest, plan):
    selectors = {name:part for part in plan.parts for name in part.native_names}
    owners = {}
    for item in compiled['items']:
        ident = item['id']
        name = ('SCI_TEXT_' if item['kind']=='text' else 'SCI_PATH_')+ident
        owners[ident] = selectors.get(name) or next((selectors['SCI_GROUP_'+g] for g in reversed(group_path(item)) if 'SCI_GROUP_'+g in selectors),None)
    aliases = {ident:entry['parts'] for ident,entry in manifest.items()}
    for solid in source.get('solids', []):
        aliases[solid['id']] = [item['id'] for item in compiled['items'] if item.get('group')=='Solid_'+solid['id']]
    findings = []
    for relation in source.get('occlusions', []):
        for back in aliases.get(relation['back'], [relation['back']]):
            for front in aliases.get(relation['front'], [relation['front']]):
                a,b = owners.get(back),owners.get(front)
                if a and b and a.key!=b.key and b.key not in a.foreground_occluders:
                    finding = dict(code='SCENE_OCCLUSION_NOT_IN_PLAN', severity='REVIEW_REQUIRED',
                                   part=a.key,evidence=dict(foreground=b.key,relation=relation))
                    if finding not in findings:
                        findings.append(finding)
    return findings


def _check_protected_labels(compiled, plan):
    """Reject contradictions before either native Artwork entry opens Illustrator."""
    labels = {}
    for item in compiled['items']:
        if item['kind'] == 'text':
            name = 'SCI_TEXT_' + item['id']
            selectors = {name}
            selectors.update('SCI_GROUP_' + g for g in group_path(item))
            labels[name] = (item['text'], selectors)
    for part in plan.parts:
        for feature in part.protected_features:
            if 'text' not in feature:
                continue
            name = feature['native_name']
            if name not in labels or labels[name][1].isdisjoint(part.native_names):
                raise ValueError(f'PROTECTED_FEATURE_UNRESOLVED: {part.key} / {name}')
            if label_line_breaks(labels[name][0]) != label_line_breaks(feature['text']):
                raise ValueError(f'PROTECTED_TEXT_CHANGED: {part.key} / {name}')


def prepare_artwork(source, delivery_plan=None):
    lowered, manifest = project_components(source)
    compiled = compile_spatial(lowered)
    plan = DeliveryPlan.parse(read_json(Path(delivery_plan))) if delivery_plan else None
    validate_scene(compiled, plan=plan)
    for item in manifest.values():
        item['native_group'] = 'SCI_GROUP_'+item['group']
        item['native_parts'] = ['SCI_PATH_'+leaf for leaf in item['parts']]
    applicability = {}
    digest = None
    if delivery_plan:
        raw = Path(delivery_plan).read_bytes()
        if plan.intent and source.get('intent',plan.intent) != plan.intent:
            raise ValueError('Artwork and plan drawing intent disagree')
        if plan.entry!='artwork':
            raise ValueError('Artwork requires an artwork delivery plan')
        _check_protected_labels(compiled, plan)
        digest = sha256(raw).hexdigest()
        applicability = check_applicability(source)
        applicability['issues'] += _plan_occlusions(source, compiled, manifest, plan)
    return PreparedArtwork(compiled,json_hash(source),json_hash(compiled),tuple(source.get('solids',[])),
                           tuple(source.get('components',{}).get('connections',[])),manifest,applicability,digest,
                           file_hash(TEMPLATE))


def execution_bindings(scene, counts, solids, manifest, connections=()):
    bindings = {}
    for item in scene['items']:
        kind = item['kind']
        name = ('SCI_TEXT_' if kind=='text' else 'SCI_PATH_')+item['id']
        capability = ('native_text' if kind=='text' else counts['arrow_backends'][item['id']]
                      if kind=='arrow' else 'native_primitives')
        bindings[name] = [capability]
        if item.get('clipping'):
            bindings[name].append('native_clipping')
        if item.get('gradient'):
            bindings[name].append('native_gradients')
    for relation in scene.get('occlusions', []):
        ident = relation['back']
        bound = bindings.get('SCI_PATH_'+ident, bindings.get('SCI_TEXT_'+ident))
        if bound is not None and 'declared_occlusion' not in bound:
            bound.append('declared_occlusion')
    for solid in solids:
        group = 'Solid_'+solid['id']
        for item in scene['items']:
            if item.get('group')==group:
                bindings['SCI_PATH_'+item['id']].append('projected_solids')
        bindings['SCI_GROUP_'+group] = ['projected_solids']
    capabilities = {'sphere_array':'projected_sphere_arrays','cylinder_shell':'projected_cylinder_shells'}
    for instance in manifest.values():
        capability = capabilities[instance['kind']]
        bindings[instance['native_group']] = [capability]
        for name in instance['native_parts']:
            bindings[name].append(capability)
    for connection in connections:
        bindings['SCI_PATH_'+connection['id']].append('component_connections')
    return bindings
