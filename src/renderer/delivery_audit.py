"""Verify a saved Illustrator delivery independently of the construction route."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
import json
from math import ceil, dist, floor
from pathlib import Path
import re
import sys
from shutil import copyfile
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4

from PIL import Image, ImageChops

from illustrator.com_client import IllustratorError, jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from models.delivery_plan import CAPABILITIES, REGULAR, DeliveryPlan, label_line_breaks
from renderer.delivery_evidence import file_hash, read_json, verify_reuse_evidence
from renderer.delivery_geometry import (NativeShape, contour_warning, fused_candidates,
                                        opaque_gradient_clearance, overlap_candidates, primitive_signature,
                                        undeclared_duplicates)


MAX_GRADIENT_REOPENS = 8
AUDIT_VERSION = 1
RULES_VERSION = 'p0.2'
EXECUTION_RULES_VERSION = 'p1.2'
PASSED, FAILED, REVIEW = 'PASSED', 'FAILED', 'REVIEW_REQUIRED'
SUPPORTED_LEAVES = {'PathItem', 'CompoundPathItem', 'TextFrame'}
CONSTRUCTION_ROUTES = {'artwork','figure_spec','svg'}
PROBE_JSX = Path(__file__).resolve().parents[1] / 'illustrator' / 'jsx' / 'delivery_probe.jsx'


def report_status(issues):
    if any(i['severity'] == FAILED for i in issues):
        return FAILED
    return REVIEW if issues else PASSED


def issue(code, severity, part=None, **evidence):
    return {'code': code, 'severity': severity, 'part': part, 'evidence': evidence}


def _map_parts(plan, rows):
    names, children = defaultdict(list), defaultdict(list)
    for row in rows:
        names[row['name']].append(row)
        children[row['parent']].append(row)

    def leaves(row):
        if row['kind'] == 'GroupItem':
            return [leaf for child in children[row['id']] for leaf in leaves(child)]
        return [row]

    roots, parts, owners, issues = {}, {}, {}, []
    for part in plan.parts:
        chosen = []
        for name in part.native_names:
            if len(names[name]) != 1:
                issues.append(issue('NATIVE_NAME_UNRESOLVED', FAILED, part.key, name=name, matches=len(names[name])))
            else:
                chosen.append(names[name][0])
        roots[part.key] = chosen
        covered = [leaf for row in chosen for leaf in leaves(row)]
        parts[part.key] = covered
        if not covered:
            issues.append(issue('PART_WITHOUT_NATIVE_ART', FAILED, part.key))
        for leaf in covered:
            ident = leaf['id']
            if ident in owners:
                issues.append(issue('OVERLAPPING_NATIVE_OWNERSHIP', FAILED, part.key, native_id=ident, other=owners[ident]))
            else:
                owners[ident] = part.key
            if leaf['kind'] not in SUPPORTED_LEAVES or not leaf['editable']:
                issues.append(issue('NATIVE_LEAF_NOT_EDITABLE', FAILED, part.key, native_id=ident, kind=leaf['kind']))
        for feature in part.protected_features:
            matches = [leaf for leaf in covered if leaf['name'] == feature['native_name']]
            if len(matches) != 1:
                issues.append(issue('PROTECTED_FEATURE_UNRESOLVED', FAILED, part.key, feature=feature))
                continue
            leaf = matches[0]
            if 'text' in feature and label_line_breaks(leaf.get('text')) != label_line_breaks(feature['text']):
                issues.append(issue('PROTECTED_TEXT_CHANGED', FAILED, part.key, feature=feature))
            if 'fill' in feature:
                actual = {p['fill'] for p in leaf.get('paths', [])} | {leaf.get('fill')}
                if feature['fill'].lower() not in actual:
                    issues.append(issue('PROTECTED_FILL_CHANGED', FAILED, part.key, feature=feature))
    orphaned = [row for row in rows if row['kind'] != 'GroupItem' and row['id'] not in owners]
    if orphaned:
        issues.append(issue('UNMAPPED_NATIVE_ART', FAILED, native_ids=[row['id'] for row in orphaned]))
    return roots, parts, owners, orphaned, issues


def _strategy(part, rows, execution, plan_folder):
    findings = []
    compatible = [key for key, capability in CAPABILITIES.items() if part.geometry in capability['geometries']]
    reported = set(part.capabilities)
    selectors = set(part.native_names) | {row['name'] for row in rows}
    proven = set().union(*(set(execution.get(name, ())) for name in selectors))
    available = reported & set(compatible)
    exception = part.reuse_exception
    reuse_record = None
    signature = primitive_signature(part.geometry, rows)
    if exception:
        try:
            reuse_record = verify_reuse_evidence(part,compatible,rows,plan_folder,signature)
        except (ValueError,OSError,TypeError) as exc:
            findings.append(issue('REUSE_EVIDENCE_INVALID',REVIEW,part.key,exception=exception,reason=str(exc)))
    if compatible and not (available & proven) and reuse_record is None:
        findings.append(issue('CAPABILITY_REUSE_UNPROVEN', REVIEW, part.key, available=compatible, selected=sorted(reported)))
    dense = contour_warning(rows)
    if part.build_strategy == 'controlled_contour':
        if part.geometry in REGULAR:
            findings.append(issue('REGULAR_GEOMETRY_TRACED', REVIEW, part.key, geometry=part.geometry))
        if dense:
            findings.append(issue('CONTOUR_SAMPLING_PATTERN', REVIEW, part.key, **dense))
    elif dense:
        findings.append(issue('STRATEGY_CONTOUR_CONFLICT', REVIEW, part.key, **dense))
    if part.build_strategy != 'controlled_contour' and signature is False:
        findings.append(issue('PRIMITIVE_SIGNATURE_MISMATCH', FAILED, part.key, geometry=part.geometry))
    if part.geometry=='solid' and part.build_strategy=='primitive':
        findings.append(issue('SOLID_REPRESENTATION_UNVERIFIED',REVIEW,part.key))
    if (part.geometry == 'text' or part.build_strategy == 'native_text') and (
            len(rows) != 1 or rows[0]['kind'] != 'TextFrame' or 'edit_text' not in part.edit_operations):
        findings.append(issue('NATIVE_TEXT_CONTRACT', FAILED, part.key))
    if part.geometry == 'arrow' and part.build_strategy != 'controlled_contour' and not (
            'geometric_arrows' in proven or 'native_arrow_styles' in proven or
            (len(rows) == 1 and rows[0]['kind'] == 'PathItem' and rows[0]['paths'][0]['closed'])):
        findings.append(issue('ARROW_REPRESENTATION_UNVERIFIED', REVIEW, part.key))
    evidence = {**asdict(part), 'catalog_candidates': compatible, 'runtime_capabilities': sorted(proven),
                'reuse_evidence': reuse_record}
    return evidence, findings


def _ids(rows):
    return [row['id'] for row in rows]


def _crop(bounds, board):
    x0,y0,x1,y1 = bounds
    return [max(0, floor(x0)-1), max(0, floor(y0)-1),
            min(ceil(board[2]-board[0]), ceil(x1)+1), min(ceil(board[1]-board[3]), ceil(y1)+1)]


def analyze(plan, native, plan_folder, execution=None):
    """Analyze complete native evidence and prepare narrow, disposable desktop probes."""
    execution = execution or {}
    rows = native['rows']
    roots, parts, owners, unmapped, issues = _map_parts(plan, rows)
    counts = native['counts']
    covered_paths = sum(len(row.get('paths', ())) for row in rows)
    covered_counts = {'paths': covered_paths, 'text': sum(row['kind']=='TextFrame' for row in rows),
                      'compounds': sum(row['kind']=='CompoundPathItem' for row in rows),
                      'groups': sum(row['kind']=='GroupItem' for row in rows)}
    if covered_counts != counts:
        issues.append(issue('INCOMPLETE_NATIVE_INVENTORY', FAILED, observed=covered_counts, illustrator=counts))
    if native['raster'] or native['placed']:
        issues.append(issue('RASTER_OR_PLACED_ART', FAILED, raster=native['raster'], placed=native['placed']))
    if native['board_count'] != 1:
        issues.append(issue('MULTI_ARTBOARD_INSPECTION', REVIEW, artboards=native['board_count']))
    for row in rows:
        if row['kind']=='TextFrame' and row.get('font_readback_error'):
            issues.append(issue('TEXT_FONT_READBACK_UNAVAILABLE',REVIEW,owners.get(row['id']),
                                native_name=row['name'], diagnostic=row['font_readback_error']))
    strategies, probes, pending = {}, [], []
    for part in plan.parts:
        key = part.key
        evidence, findings = _strategy(part, parts[key], execution, plan_folder)
        strategies[key] = evidence
        issues.extend(findings)
        if not roots[key]:
            continue
        witnesses = [node['id'] for other, nodes in roots.items() if other != key for node in nodes]
        for operation in part.edit_operations:
            if operation == 'edit_text':
                targets = [r for r in parts[key] if r['kind']=='TextFrame']
            elif operation == 'recolor':
                targets = [r for r in parts[key] if any(p['fill'] for p in r.get('paths', ()))]
                if not targets:
                    targets = [r for r in parts[key] if any(p['stroke'] for p in r.get('paths', ()))]
            else:
                targets = roots[key]
            if not targets:
                issues.append(issue('EDIT_TARGET_MISSING', FAILED, key, operation=operation))
                continue
            probes.append(dict(id=f'{key}:{operation}', part=key, operation=operation,
                               targets=_ids(targets), witnesses=witnesses if operation in ('move','scale') else []))
    # Assemblies are aggregate checks, never a second owner for the same leaves.
    if plan.assembly_probes:
        children = defaultdict(list)
        for row in rows:
            children[row['parent']].append(row)

        def leaf_ids(group):
            for node in children[group['id']]:
                if node['kind'] == 'GroupItem':
                    yield from leaf_ids(node)
                else:
                    yield node['id']

        for entity, operations in plan.assembly_probes:
            name = 'SCI_GROUP_' + entity
            found = [row for row in rows if row['name'] == name]
            expected = {leaf['id'] for p in plan.parts if p.entity_id == entity for leaf in parts[p.key]}
            if (len(found) != 1 or found[0]['parent'] is not None or found[0]['kind'] != 'GroupItem'
                    or not found[0]['editable'] or not expected or set(leaf_ids(found[0])) != expected):
                issues.append(issue('ASSEMBLY_UNRESOLVED', FAILED, entity, name=name, matches=len(found)))
                continue
            for operation in operations:
                probes.append(dict(id=f'assembly:{entity}:{operation}', part=entity, operation=operation,
                                   targets=_ids(found), witnesses=_ids([r for r in children[None] if r != found[0]])))
    shapes = [NativeShape(row) for row in rows if row.get('paths')]
    by_owner = defaultdict(list)
    for shape in shapes:
        if shape.row['id'] in owners:
            by_owner[owners[shape.row['id']]].append(shape)
    declared = set()
    plan_parts = {p.key:p for p in plan.parts}
    for p in plan.parts:
        for fg in p.foreground_occluders:
            back, front = by_owner[p.key], by_owner[fg]
            if not roots[fg] or not roots[p.key]:
                issues.append(issue('OCCLUSION_TARGET_MISSING', FAILED, p.key, foreground=fg))
                continue
            stem = f'{p.key}:hide:{fg}'
            visibility = dict(id=stem, part=p.key, operation='hide', targets=_ids(roots[fg]), witnesses=_ids(roots[p.key]))
            probes.append(visibility)
            if not back or not front or any(not s.safe for s in front+back):
                clearance = opaque_gradient_clearance(front,back)
                if clearance is None:
                    issues.append(issue('OCCLUSION_PAINT_NOT_FULLY_MODELED', REVIEW, p.key, foreground=fg))
                else:
                    visibility['opaque_gradient_overlap_upper_bound'] = clearance
            for shape, fractions, bounds, distance in overlap_candidates(front, back):
                leaf = shape.row['id']
                declared.update(frozenset((s.row['id'],leaf)) for s in front)
                ident = f'{stem}:{leaf}'
                # The sibling inventory enumerates front-to-back; candidates
                # crossing an ambiguous group order still require review.
                ordered = all(int(s.row['id']) < int(leaf) for s in front)
                box = _crop(bounds, native['board'])
                details = dict(foreground=fg, native_id=leaf, overlap_fractions=fractions, ordered=ordered, ink_distance=distance,
                               foreground_is_annotation=plan_parts[fg].role=='annotation', crop=box)
                if box[0] >= box[2] or box[1] >= box[3]:
                    issues.append(issue('FOREGROUND_RESIDUE_CANDIDATE', REVIEW, p.key, **details))
                    continue
                probes.append(dict(id=ident, part=p.key, operation='hide', targets=_ids(roots[fg]), witnesses=[leaf], box=box))
                pending.append((ident, p.key, 'residue', details))
    for (a,b),overlap,distance in undeclared_duplicates(shapes, declared):
        issues.append(issue('UNDECLARED_COEXTENSIVE_PAINT', REVIEW, owners.get(b), native_ids=[a,b],
                            other_part=owners.get(a),two_way_overlap=overlap,ink_distance=distance))
    roles = {p.key: p.role for p in plan.parts}
    for ink, first, second, support, connected, mode in fused_candidates(shapes, owners, roles):
        leaf = ink.row['id']
        a,b = owners[first.row['id']], owners[second.row['id']]
        if len({a,b,owners.get(leaf)}) != 3:
            issues.append(issue('SHARED_INK_OWNERSHIP_REVIEW', REVIEW, owners.get(leaf), native_id=leaf,
                                possible_body_ids=[first.row['id'],second.row['id']], edge_support=support))
            continue
        ident = f'fused:{leaf}:{a}:{b}'
        for part in (a,b):
            probes.append(dict(id=f'{ident}:{part}', part=part, operation='move',
                               targets=_ids(roots[part]), witnesses=[leaf]))
        pending.append((ident, owners.get(leaf), 'fused', dict(native_id=leaf, parts=[a,b], edge_support=support,
                                                             connected_component=connected,paint_mode=mode,
                                                             ink_role=roles.get(owners.get(leaf)))))
    mapping = {key: dict(roots=_ids(roots[key]), leaves=_ids(leaves)) for key, leaves in parts.items()}
    return mapping, unmapped, strategies, issues, probes, pending


def finish_probes(probes, pending, observations):
    issues = []
    results = {r['id']: r for r in observations}
    for request in probes:
        observed = results.get(request['id'], {})
        valid = (observed.get('passed') is True and observed.get('restored') is True
                 and observed.get('operation') == request['operation'])
        if 'box' in request:
            hashes = observed.get('probe_images_sha256')
            valid = (valid and type(observed.get('changed_pixels')) is int and observed['changed_pixels'] >= 0
                     and isinstance(hashes, list) and len(hashes)==2
                     and all(isinstance(h,str) and re.fullmatch('[0-9a-f]{64}',h) for h in hashes))
        if not valid:
            issues.append(issue('DESKTOP_PROBE_FAILED', FAILED, request['part'], request=request['id']))
    for ident, part, kind, details in pending:
        if kind == 'residue':
            observed = results.get(ident, {})
            changed = observed.get('changed_pixels', 0)
            confirmed = (observed.get('passed') is True and type(changed) is int and changed > 0 and details['ordered']
                         and details['foreground_is_annotation'] and details['ink_distance']==0
                         and min(details['overlap_fractions']) >= .75)
            code = 'BAKED_FOREGROUND_RESIDUE' if confirmed else 'FOREGROUND_RESIDUE_CANDIDATE'
            issues.append(issue(code, FAILED if confirmed else REVIEW, part, changed_pixels=changed, **details))
        else:
            moved = all(results.get(f'{ident}:{other}', {}).get('passed') is True for other in details['parts'])
            confirmed = (moved and details['connected_component'] and details['edge_support'] >= .70
                         and details['ink_role']=='linework')
            code = 'FUSED_INK_WEB' if confirmed else 'FUSED_INK_CANDIDATE'
            issues.append(issue(code, FAILED if confirmed else REVIEW, part, **details))
    return issues


TEXT_EDIT_JSX = PROBE_JSX.with_name('scientific_text.jsx')


class DesktopProbe:
    def __init__(self, ai, folder, evidence_dir=None, *, disposable=False):
        self.disposable = disposable
        self.key = 'SCI_DELIVERY_' + uuid4().hex
        self.ai, self.folder = ai, folder
        self.client = GuardedIllustratorClient(timeout=90)
        self.script = PROBE_JSX.read_text(encoding='utf-8').replace(
            '/* SCIENTIFIC_TEXT_HELPERS */', TEXT_EDIT_JSX.read_text(encoding='utf-8'))
        self.evidence_dir = evidence_dir

    def run(self, action, *, cancel=None, expected_hash=None, **extra):
        # Only opening a disposable copy is replayable, never an edit or a drawing.
        if action != 'open':
            return self._once(action, **extra)
        mac_copy = sys.platform == 'darwin' and self.disposable
        if mac_copy and not expected_hash:
            expected_hash = file_hash(self.ai)
        native = self._open(cancel, expected_hash, extra)
        if 'incomplete_palette' not in native:
            return native
        # Carry only native swatch values between opens of the same private
        # file. Never combine path rows or replay an edit or a transport error.
        if not mac_copy:
            raise ValueError('Unexpected partial gradient inspection')
        initial_retry = native.get('inspection_retry')
        for attempt in range(1, MAX_GRADIENT_REOPENS + 1):
            self._once('close')
            if cancel is not None and cancel():
                raise InterruptedError('Delivery cancelled before gradient readback')
            if file_hash(self.ai) != expected_hash:
                raise ValueError('Inspection copy changed')
            native = self._once('open', previous_palette=native['incomplete_palette'], **extra)
            if 'incomplete_palette' not in native:
                if file_hash(self.ai) != expected_hash:
                    raise ValueError('Inspection copy changed')
                if initial_retry:
                    native['inspection_retry'] = initial_retry
                native['gradient_readback'] = dict(reopens=attempt, copy_sha256=expected_hash)
                return native
        raise IllustratorError('Native gradient remained unreadable on the inspection copy (MRAP)')

    def _open(self, cancel, expected_hash, extra):
        digest = expected_hash or file_hash(self.ai)
        failures = []
        while True:
            try:
                native = self._once('open', **extra)
                if failures:
                    native['inspection_retry'] = '\n'.join(failures)
                return native
            except IllustratorError as failure:
                if failure.code != 'ILLUSTRATOR_PARM' or not self.client.available:
                    raise
                # A Mac path can still expose an unreadable gradient after one
                # reopen. Only give verified disposable copies additional reads.
                mac_read = (sys.platform == 'darwin' and self.disposable and expected_hash
                            and ' read failure: ' in str(failure) and '1346458189' in str(failure))
                if len(failures) >= (3 if mac_read else 1):
                    raise
                failures.append(str(failure))
                self._once('close')
                if cancel is not None and cancel():
                    raise InterruptedError('Delivery cancelled before inspection retry')
                if file_hash(self.ai) != digest:
                    raise ValueError('Inspection copy changed')

    def _once(self, action, **extra):
        output = self.folder/f'{action}.json'
        data = dict(key=self.key, action=action, ai=self.ai.as_posix(), output=output.as_posix(), **extra)
        if action == 'open' and self.disposable and sys.platform == 'darwin':
            data['mac_readback'] = True
        result = self.client.execute_jsx(self.script+'('+jsx_literal(data)+');', owned_document=False)
        if action == 'close':
            return None
        if result != 'OK':
            raise IllustratorError(f'Unexpected verification result: {result}')
        result = read_json(output)
        if action=='open':
            result['desktop_probe'] = self.client.desktop_probe
        return result

    def _test_batch(self, requests, native, expected_hash, cancel, events):
        """Resume once from a failed text probe on a clean, identical inspection copy."""
        rows = self.run('test', probes=requests)
        if not rows or rows[-1].get('host_code') != 1346458189:
            return rows
        index = len(rows) - 1
        first = rows[-1]
        if (index >= len(requests) or first.get('passed') is not False or
                requests[index]['operation'] != 'edit_text' or
                any((row['id'], row['operation']) != (req['id'], req['operation'])
                    for row, req in zip(rows, requests))):
            raise ValueError('Invalid interrupted probe sequence')
        event = dict(first=first, retries=0, status='aborted', copy_sha256=expected_hash)
        events.append(event)
        if not self.client.available:
            return rows
        self.run('close')

        def check_copy():
            if cancel is not None and cancel():
                raise InterruptedError('Delivery cancelled before probe recovery')
            if file_hash(self.ai) != expected_hash:
                raise ValueError('Inspection copy changed')

        def identity(data):
            return [(r['id'], r['parent'], r['kind'], r['name'], r.get('text'), r['editable'])
                    for r in data['rows']]

        check_copy()
        reopened = (self.run('open', expected_hash=expected_hash, cancel=cancel)
                    if sys.platform == 'darwin' else self._once('open'))
        if not native['rows'] or identity(native) != identity(reopened):
            raise ValueError('Probe targets changed after reopen')
        check_copy()
        event['reopened_verified'] = True
        event['retries'] = 1
        event['status'] = 'failed'
        tail = self.run('test', probes=requests[index:])
        if tail:
            final = tail[0]
            event['final'] = final
            if (final['id'] == first['id'] and final['operation'] == 'edit_text' and
                    final.get('passed') is True and final.get('restored') is True):
                event['status'] = 'recovered'
        return rows[:index] + tail

    def observations(self, probes, *, native=None, expected_hash=None, cancel=None, events=None):
        requests, pictures = [], {}
        for i, probe in enumerate(probes):
            request = dict(probe)
            if 'box' in request:
                paths = [self.folder/f'residue-{i}-{k}.png' for k in range(2)]
                request['images'] = [p.as_posix() for p in paths]
                pictures[probe['id']] = paths
            requests.append(request)
        if not self.disposable or native is None or expected_hash is None or events is None:
            results = self.run('test', probes=requests)
        else:
            results = self._test_batch(requests, native, expected_hash, cancel, events)
        for result in results:
            if result['id'] not in pictures or not result['passed']:
                continue
            a,b = pictures[result['id']]
            with Image.open(a) as left, Image.open(b) as right:
                difference = ImageChops.difference(left.convert('RGB'),right.convert('RGB'))
                result['changed_pixels'] = sum(max(pixel)>4 for pixel in difference.getdata())
                result['probe_images_sha256'] = [file_hash(path) for path in (a,b)]
            if self.evidence_dir:
                for path in (a,b):
                    copyfile(path,self.evidence_dir/path.name)
                result['probe_images'] = [path.name for path in (a,b)]
        return results


def audit_path(ai):
    return ai.parent/'delivery-audit.json'


def _known_construction(entry, bindings):
    if entry is None:
        return not bindings
    return entry in CONSTRUCTION_ROUTES and all(
        cap in CAPABILITIES and entry in CAPABILITIES[cap]['entries'] for names in bindings.values() for cap in names)


def _run_findings(run, runtime_entry, ai_hash, plan_hash):
    if run is None:
        return []
    routes = {'render_artwork':'artwork','swarm_artwork':'artwork','swarm_svg_copy':'svg'}
    if (not isinstance(run,dict) or routes.get(run.get('route'))!=runtime_entry or runtime_entry is None or
            run.get('ai_sha256')!=ai_hash or run.get('plan_sha256')!=plan_hash or
            not isinstance(run.get('object_count'),int) or run['object_count']<1 or
            not isinstance(run.get('submitted'),list) or
            any(type(index) is not int for index in run['submitted']) or
            len(run['submitted'])!=run['object_count'] or
            sorted(run['submitted'])!=list(range(run['object_count'])) or
            not all(isinstance(run.get(k),str) and re.fullmatch('[0-9a-f]{64}',run[k])
                    for k in ('source_sha256','compiled_sha256','jsx_sha256'))):
        return [issue('EXECUTION_RECORD_MISMATCH',FAILED)]
    allowed = {'COMPONENT_CANDIDATE_UNASSESSED','SCENE_OCCLUSION_NOT_IN_PLAN'}
    applicability = run.get('applicability',{})
    if not isinstance(applicability,dict):
        return [issue('EXECUTION_RECORD_MISMATCH',FAILED)]
    if runtime_entry=='artwork' and (
            not all(isinstance(applicability.get(key),list)
                    for key in ('candidates','recommendations','assessments','issues'))
            or not all(isinstance(run.get(key),dict) for key in ('components','connections','fonts'))):
        return [issue('EXECUTION_RECORD_MISMATCH',FAILED)]
    findings = applicability.get('issues',[])
    if not isinstance(findings,list) or any(not isinstance(row,dict) or row.get('severity')!=REVIEW
                                           or row.get('code') not in allowed for row in findings):
        return [issue('EXECUTION_RECORD_MISMATCH',FAILED)]
    return findings


def _recovery_findings(recovery, ai_hash):
    if recovery is None:
        return []
    if (not isinstance(recovery,dict) or recovery.get('mode')!='editable_svg_snapshot' or
            recovery.get('ai_sha256')!=ai_hash or not isinstance(recovery.get('snapshot_sha256'),str) or
            not re.fullmatch('[0-9a-f]{64}',recovery['snapshot_sha256'])):
        return [issue('RECOVERY_EVIDENCE_INVALID',FAILED)]
    if (recovery.get('native_match') is not True or recovery.get('non_text_changed_pixels')!=0 or
            recovery.get('font_match') is not True or
            not isinstance(recovery.get('max_text_bounds_drift_pt'),(int,float)) or
            not 0<=recovery['max_text_bounds_drift_pt']<=1.0):
        return [issue('RECOVERY_EQUIVALENCE_UNPROVEN',REVIEW)]
    return []


def _matches_port(components, reference, point):
    if not isinstance(reference,str) or reference.count('/')!=1:
        return False
    instance,port = reference.split('/')
    expected = components.get(instance,{}).get('ports',{}).get(port,{}).get('screen')
    return isinstance(expected,list) and len(expected)==2 and dist(expected,point)<=.02


def _run_native_findings(run,native):
    if not run:
        return []
    rows = defaultdict(list)
    parents = {}
    for row in native['rows']:
        rows[row['name']].append(row)
        parents[row['id']] = row['parent']
    findings = []
    by_id = {row['id']:row for row in native['rows']}
    if run.get('native_features'):
        wrappers = [r['name'] for r in native['rows'] if r['kind']=='GroupItem' and r['name'].startswith('SWARM_SLOT')]
        if wrappers:
            findings.append(issue('UNRELEASED_SWARM_SLOTS', FAILED, count=len(wrappers)))
    for name,spec in run.get('native_features',{}).items():
        matches=rows[name]
        valid=len(matches)==1
        if valid:
            row=matches[0]
            parent=by_id.get(row['parent'])
            if spec.get('clipping'):
                valid = bool(parent and parent.get('clipped') and row.get('paths') and row['paths'][0]['clipping'])
            if 'groups' in spec:
                if parent and parent['name'].startswith('SCI_ARROW_'):
                    parent=by_id.get(parent['parent'])
                for group in reversed(spec['groups']):
                    if not parent or parent['name']!='SCI_GROUP_'+group:
                        valid=False
                        break
                    parent=by_id.get(parent['parent'])
            if 'runs' in spec:
                expected_fonts = {i: span['font'] for span in spec['runs'] if 'font' in span
                                  for i in range(span['start'], span['start'] + span['length'])}
                for i, face in expected_fonts.items():
                    if i >= len(row.get('styles', [])) or row['styles'][i][0] != face:
                        valid = False
                actual = {i: (dy, size) for i, dy, size in row.get('scripted', [])}
                styles = {}
                for span in spec['runs']:
                    for i in range(span['start'], span['start'] + span['length']):
                        styles.setdefault(i, {}).update(span)
                for i, style in styles.items():
                    dy, size = actual.get(i, (0, None))
                    if 'shift' in style and abs(dy - style['shift']) > .02:
                        valid = False
                    if style.get('shift') and 'size' in style and (size is None or abs(size-style['size']) > .02):
                        valid = False
            if 'port_refs' in spec and not row.get('paths'):
                valid=False
            elif 'port_refs' in spec:
                path=row['paths'][0]
                anchors=spec['anchors']
                handles=spec['handles'] or [{} for _ in anchors]
                if path['closed'] or len(path['nodes'])!=len(anchors):
                    valid=False
                for (point,left,right),anchor,pair in zip(path['nodes'],anchors,handles):
                    if max(dist(point,anchor),dist(left,pair.get('left',anchor)),dist(right,pair.get('right',anchor)))>.02:
                        valid=False
        if not valid:
            findings.append(issue('NATIVE_FEATURE_CHANGED',FAILED,native_name=name))
    for name,font in run.get('fonts',{}).items():
        matches = rows[name]
        if len(matches) == 1 and matches[0].get('styles'):
            runs = run.get('native_features', {}).get(name, {}).get('runs', [])
            covered = {i for r in runs if 'font' in r for i in range(r['start'], r['start']+r['length'])}
            if any(s[0] != font for i, s in enumerate(matches[0]['styles']) if i not in covered):
                findings.append(issue('EXPECTED_NATIVE_FONT_CHANGED',REVIEW,native_name=name,expected=font))
            continue
        if len(matches)!=1 or matches[0]['kind']!='TextFrame':
            findings.append(issue('EXPECTED_NATIVE_TEXT_MISSING',FAILED,native_name=name))
        elif not matches[0].get('font_readback_error') and matches[0].get('font')!=font:
            findings.append(issue('EXPECTED_NATIVE_FONT_CHANGED',REVIEW,native_name=name,expected=font))
    components = run.get('components',{})
    for ident,connection in run.get('connections',{}).items():
        matches = rows[connection['native_name']]
        paths = matches[0].get('paths',[]) if len(matches)==1 else []
        if len(paths)!=1 or paths[0]['closed'] or len(paths[0]['nodes'])!=2:
            findings.append(issue('BOUND_PORT_GEOMETRY_MISMATCH',FAILED,native_name=ident))
            continue
        a,b = paths[0]['nodes']
        p,q = connection['anchors']
        h1,h2 = connection['handles']
        if (connection['native_name']!='SCI_PATH_'+ident
                or not _matches_port(components,connection.get('from_port'),a[0])
                or not _matches_port(components,connection.get('to_port'),b[0])
                or any(dist(x,y)>.02 for x,y in ((a[0],p),(b[0],q),(a[2],h1['right']),(b[1],h2['left'])))):
            findings.append(issue('BOUND_PORT_GEOMETRY_MISMATCH',FAILED,native_name=ident))

    def belongs_to(name, group_id):
        if len(rows[name])!=1:
            return False
        parent = rows[name][0]['parent']
        visited = set()
        while parent is not None and parent not in visited:
            if parent==group_id:
                return True
            visited.add(parent)
            parent = parents.get(parent)
        return False

    for component in components.values():
        group = rows[component['native_group']]
        if (len(group)!=1 or group[0]['kind']!='GroupItem' or not component['native_parts']
                or any(not belongs_to(name, group[0]['id']) for name in component['native_parts'])):
            findings.append(issue('COMPONENT_EXECUTION_MAPPING_MISMATCH',FAILED,
                                  native_name=component['native_group']))
    return findings


def verify_delivery(ai, plan_path, *, report_path=None, runtime_entry=None, execution=None, evidence_dir=None,
                    run=None, recovery=None, cancel=None):
    """Write a fresh report; built-in adapters supply in-process execution bindings."""
    ai, plan_path = Path(ai).resolve(), Path(plan_path).resolve()
    report_path = Path(report_path).resolve() if report_path else audit_path(ai)
    if ai.suffix.lower() != '.ai' or report_path in (ai, plan_path):
        raise ValueError('Supply an AI file and a separate audit output path')
    if not _known_construction(runtime_entry,execution or {}):
        raise ValueError('Execution bindings require a known integrated construction route')
    if cancel is not None and cancel():
        raise InterruptedError('Delivery cancelled before opening audit copy')
    if report_path.exists():
        previous = read_json(report_path)
        if not isinstance(previous,dict) or previous.get('ai_name') != ai.name:
            raise ValueError('Audit path already belongs to another AI file; use a separate report path')
    if evidence_dir is not None:
        evidence_dir = Path(evidence_dir).resolve()
        evidence_dir.mkdir(parents=True,exist_ok=False)
    source_hash = file_hash(ai)
    plan_hash = file_hash(plan_path) if plan_path.is_file() else None
    rules = EXECUTION_RULES_VERSION if run is not None or recovery is not None else RULES_VERSION
    report = dict(audit_version=AUDIT_VERSION, rules_version=rules, ai_name=ai.name, ai_sha256=source_hash,
                  plan_sha256=plan_hash, entry=None, issues=[], mapping={}, unmapped=[],
                  coverage=dict(planned=0, resolved=0, native_leaves=0, mapped_leaves=0),
                  construction=dict(runtime_entry=runtime_entry, bindings=execution or {}),
                  strategies={}, native=None, requested_probes=[], probe_results=[])
    if run is not None:
        report['construction']['run'] = run
        report['issues'].extend(_run_findings(run,runtime_entry,source_hash,plan_hash))
    if recovery is not None:
        report['recovery_mode'] = 'editable_svg_snapshot'
        report['recovery'] = recovery
        report['issues'].extend(_recovery_findings(recovery,source_hash))
    try:
        plan = DeliveryPlan.parse(read_json(plan_path))
        report['entry'] = plan.entry
        if plan.intent:
            report['intent'] = plan.intent
        if runtime_entry and runtime_entry != plan.entry:
            raise ValueError('Plan entry disagrees with verified construction route')
    except (ValueError, OSError, TypeError) as exc:
        report['issues'].append(issue('PLAN_INVALID_OR_MISSING', FAILED, error=str(exc)))
    else:
        # The copy is named uniquely and never saved. No user document is edited.
        with TemporaryDirectory(prefix='sci-delivery-') as directory:
            folder = Path(directory)
            clone = folder/f'inspection-{uuid4().hex}.ai'
            copyfile(ai, clone)
            if file_hash(clone) != source_hash:
                report['issues'].append(issue('AI_CHANGED_DURING_COPY', FAILED))
            else:
                probe = DesktopProbe(clone, folder, evidence_dir, disposable=True)
                try:
                    with probe.client:
                        try:
                            features = (run or {}).get('native_features', {})
                            styled = [name for name, spec in features.items()
                                      if any('font' in r for r in spec.get('runs', []))]
                            native = probe.run('open', cancel=cancel, expected_hash=source_hash,
                                               text_styles={name: True for name in styled})
                            if native.get('inspection_retry'):
                                report['inspection_retry'] = native['inspection_retry']
                            report['native'] = native
                            report['issues'].extend(_run_native_findings(run,native))
                            mapping, orphans, strategies, issues, requests, pending = analyze(plan, native, plan_path.parent, execution)
                            report.update(mapping=mapping, unmapped=_ids(orphans), strategies=strategies, requested_probes=requests)
                            report['coverage'] = dict(planned=len(plan.parts), resolved=sum(bool(m['leaves']) for m in mapping.values()),
                                native_leaves=sum(row['kind']!='GroupItem' for row in native['rows']),
                                mapped_leaves=len({leaf for m in mapping.values() for leaf in m['leaves']}))
                            report['issues'].extend(issues)
                            report['probe_retries'] = []
                            report['probe_results'] = probe.observations(
                                requests, native=native, expected_hash=source_hash, cancel=cancel,
                                events=report['probe_retries'])
                            report['issues'].extend(finish_probes(requests, pending, report['probe_results']))
                        finally:
                            if probe.client.available:
                                try:
                                    probe.run('close')
                                except IllustratorError as cleanup:
                                    report['issues'].append(issue('DELIVERY_PROBE_CLEANUP_FAILED',FAILED,
                                                                  native_code=cleanup.code,error=str(cleanup)))
                except IllustratorError as exc:
                    report['issues'].append(issue(exc.code,FAILED,error=str(exc)))
                except (ValueError,OSError,RuntimeError) as exc:
                    report['issues'].append(issue('DELIVERY_INSPECTION_FAILED',FAILED,error=str(exc)))
    if file_hash(ai) != source_hash or (plan_hash is not None and (not plan_path.is_file() or file_hash(plan_path) != plan_hash)):
        report['issues'].append(issue('DELIVERY_INPUT_CHANGED', FAILED))
    report['status'] = report_status(report['issues'])
    if cancel is not None and cancel():
        raise InterruptedError('Delivery cancelled before publishing audit')
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=report_path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
    try:
        temporary.replace(report_path)
    finally:
        temporary.unlink(missing_ok=True)
    return report


def check_receipt(ai, plan_path, report_path=None):
    """Reject stale/incomplete receipts. An unsigned report is not authentication."""
    ai, plan_path = Path(ai).resolve(), Path(plan_path).resolve()
    report = read_json(Path(report_path) if report_path else audit_path(ai))
    plan = DeliveryPlan.parse(read_json(plan_path))
    required = {'audit_version', 'rules_version', 'ai_name', 'ai_sha256', 'plan_sha256', 'entry', 'issues',
                'mapping', 'unmapped', 'coverage', 'construction', 'strategies', 'native', 'requested_probes', 'probe_results', 'status'}
    if not isinstance(report, dict) or not required <= report.keys():
        raise ValueError('Incomplete delivery receipt')
    if (report['ai_name'], report['ai_sha256'], report['plan_sha256']) != (ai.name, file_hash(ai), file_hash(plan_path)):
        raise ValueError('Stale receipt: AI or plan hash mismatch')
    if (report['audit_version']!=AUDIT_VERSION or report['entry']!=plan.entry or
            report['rules_version'] not in (RULES_VERSION,EXECUTION_RULES_VERSION)):
        raise ValueError('Incompatible delivery receipt version or entry')
    if report.get('intent') != plan.intent:
        raise ValueError('Drawing intent mismatch')
    if report['status'] != PASSED or report['issues'] or report['unmapped']:
        raise ValueError(f"Delivery has not passed: {report['status']}")
    try:
        native = report['native']
        construction = report['construction']
        if ((report['rules_version']==EXECUTION_RULES_VERSION) !=
                (construction.get('run') is not None or 'recovery' in report)):
            raise ValueError('Required execution evidence is absent')
        if construction['runtime_entry'] not in (None, plan.entry) or not _known_construction(
            construction['runtime_entry'],construction['bindings']):
            raise ValueError('Inconsistent construction evidence')
        if (_run_findings(construction.get('run'),construction['runtime_entry'],report['ai_sha256'],report['plan_sha256'])
                or _run_native_findings(construction.get('run'),native)
                or _recovery_findings(report.get('recovery'),report['ai_sha256'])
                or ('recovery_mode' in report) != ('recovery' in report)
                or ('recovery' in report and report['recovery_mode']!='editable_svg_snapshot')):
            raise ValueError('Inconsistent execution or recovery evidence')
        versions = native['reopened'] is True and bool(native['illustrator_version'])
        mapping, orphans, strategies, findings, requests, pending = analyze(
            plan, native, plan_path.parent, report['construction']['bindings'])
        comparable = lambda value: json.dumps(value, sort_keys=True, ensure_ascii=False)
        coverage = dict(planned=len(plan.parts), resolved=len(mapping), native_leaves=sum(
            r['kind']!='GroupItem' for r in native['rows']), mapped_leaves=len({n for m in mapping.values() for n in m['leaves']}))
        consistent = (comparable(mapping)==comparable(report['mapping']) and comparable(strategies)==comparable(report['strategies'])
                      and comparable(requests)==comparable(report['requested_probes']) and report['coverage']==coverage)
        observed_ids = [r['id'] for r in report['probe_results']]
        if (not versions or not consistent or orphans or findings or sorted(observed_ids)!=sorted(r['id'] for r in requests)
                or finish_probes(requests, pending, report['probe_results'])):
            raise ValueError('Incomplete or inconsistent native delivery evidence')
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError('Incomplete native delivery evidence') from exc
    return report
