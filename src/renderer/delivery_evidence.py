"""Validate alternate construction evidence without claiming external execution."""
from __future__ import annotations

import ast
from hashlib import sha256
import json
from math import dist,isfinite
import re
from xml.etree import ElementTree


def file_hash(path):
    digest = sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    def object_pairs(pairs):
        result = {}
        for key,value in pairs:
            if key in result:
                raise ValueError(f'Duplicate JSON field: {key}')
            result[key] = value
        return result

    return json.loads(path.read_text(encoding='utf-8-sig'),object_pairs_hook=object_pairs)


def _svg_binding(payload, selector, geometry, leaf):
    try:
        root = ElementTree.fromstring(payload)
    except ElementTree.ParseError as exc:
        raise ValueError('Source SVG is not parseable') from exc
    ns = '{http://www.w3.org/2000/svg}'
    matches = []
    def visible(element):
        if (element.tag in {ns+k for k in ('defs','mask','symbol','clipPath','pattern','marker')}
                or element.get('display')=='none' or element.get('visibility') in ('hidden','collapse')
                or any(k in element.attrib for k in ('opacity','style','class','transform'))
                or element.get('preserveAspectRatio')=='none'):
            return
        if element.get('id')==selector:
            matches.append(element)
        for child in element:
            visible(child)
    visible(root)
    if root.tag!=ns+'svg' or len(matches)!=1:
        raise ValueError('SVG source selector must identify one authored element')
    element = matches[0]
    permitted = {'rect':{'rect'}, 'ellipse':{'ellipse','circle'}, 'curve':{'path','line'},
                 'polygon':{'polygon'}, 'text':{'text'}}
    kind = element.tag.removeprefix(ns)
    if kind not in permitted.get(geometry,()):
        raise ValueError(f'SVG element {kind} does not corroborate {geometry}')
    # Illustrator imports an ID with underscores as a display name with spaces.
    if leaf['name'].replace(' ','_') != selector.replace(' ','_'):
        raise ValueError('Authored SVG element and reopened native leaf names differ')
    dimensions = {'rect':('width','height'), 'ellipse':('rx','ry'), 'circle':('r',)}
    if kind in dimensions:
        sizes = [float(element.get(k,'0')) for k in dimensions[kind]]
        if any(not isfinite(size) or size<=0 for size in sizes):
            raise ValueError('Authored SVG primitive has non-positive dimensions')
        anchors = [n[0] for n in leaf['paths'][0]['nodes']]
        native_sizes = [dist(anchors[0],anchors[1]),dist(anchors[1],anchors[2])] if kind=='rect' else [
            dist(anchors[0],anchors[2]),dist(anchors[1],anchors[3])]
        ratio = min(sizes)/max(sizes)
        if abs(min(native_sizes)/max(native_sizes)-ratio) > .005:
            raise ValueError('Authored primitive and native leaf aspect ratios differ')
    if geometry=='rect' and any(float(element.get(k,'0')) != 0 for k in ('rx','ry')):
        raise ValueError('Rounded SVG rectangle is not a plain rectangle')
    return f'svg:{kind}#{selector}'


def _jsx_binding(payload, selector, geometry):
    # Keep literals as separate tokens. An inert string cannot introduce a constructor.
    tokens = re.compile(r"(?P<string>'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\")|(?P<comment>/\*[\s\S]*?\*/|//[^\r\n]*)")
    def token(match):
        if match['string'] and match['string'][1:-1]==selector:
            return '\x01'
        return ' '
    source = tokens.sub(token,payload.decode('utf-8-sig').replace('\x01',' '))
    methods = {'rect':'pathItems.rectangle', 'ellipse':'pathItems.ellipse', 'text':'textFrames.pointText'}
    method = methods.get(geometry)
    if method:
        assignment = (rf'\b([A-Za-z_$][\w$]*)\s*=\s*[\w$.]+\.{re.escape(method)}\s*\([^;]*\)\s*;'
                      r'(?:(?![{}]|\b\1\s*=).)*?\b\1\.name\s*=\s*\x01\s*;')
        matches = list(re.finditer(assignment,source,re.S))
        if len(matches)==1:
            return f'jsx:{method}:{selector}'
    raise ValueError('Source JSX must bind a supported Illustrator constructor to the named leaf')


def _python_binding(payload, selector, geometry):
    methods = {'rect':'Rectangle','ellipse':'Ellipse','text':'PointText'}
    method = methods.get(geometry)
    try:
        tree = ast.parse(payload)
    except SyntaxError as exc:
        raise ValueError('Source Python is not parseable') from exc
    matches = []
    for scope in ast.walk(tree):
        statements = getattr(scope,'body',None)
        if not isinstance(statements,list):
            continue
        bindings = {}
        for statement in statements:
            if not isinstance(statement,ast.Assign) or len(statement.targets)!=1:
                continue
            target,value = statement.targets[0],statement.value
            if isinstance(target,ast.Name):
                call = value.func if isinstance(value,ast.Call) else None
                bindings[target.id] = isinstance(call,ast.Attribute) and call.attr==method
            if (isinstance(target,ast.Attribute) and target.attr in ('name','Name') and isinstance(target.value,ast.Name)
                    and bindings.get(target.value.id) and isinstance(value,ast.Constant) and value.value==selector):
                matches.append(statement.lineno)
    if method and len(matches)==1:
        return f'python:{method}:{selector}'
    raise ValueError('Source Python must bind a supported COM constructor to the named leaf')


def verify_reuse_evidence(part, candidate_ids, rows, plan_folder, native_signature):
    """Verify scope, source and observable geometry for a narrow alternate route."""
    exception = part.reuse_exception
    manifest = (plan_folder/exception['evidence']).resolve()
    raw = read_json(manifest)
    expected = {'version':1,'part':part.key,'code':exception['code'],'geometry':part.geometry,
                'build_strategy':part.build_strategy,'native_names':list(part.native_names)}
    if (not isinstance(raw,dict) or type(raw.get('version')) is not int or any(raw.get(k)!=v for k,v in expected.items())
            or set(raw) != set(expected)|{'capability_ids','source'}):
        raise ValueError('Reuse evidence does not match the versioned part, strategy and native selectors')
    alternatives = raw['capability_ids']
    if (not candidate_ids or not isinstance(alternatives,list) or any(not isinstance(v,str) for v in alternatives)
            or sorted(alternatives)!=sorted(candidate_ids)):
        raise ValueError('Reuse evidence must account for the applicable historical capabilities')
    if (len(rows)!=1 or native_signature is not True or not rows[0]['editable']
            or exception['code'] not in ('authored_source','external_generator')):
        raise ValueError('The alternate route lacks an independently verifiable native representation')
    source = raw['source']
    if not isinstance(source,dict) or set(source)!={'path','sha256','selector'} or any(
        not isinstance(v,str) or not v.strip() for v in source.values()
    ):
        raise ValueError('Reuse evidence needs a source file, matching digest and object locator')
    source_file = (manifest.parent/source['path']).resolve()
    payload = source_file.read_bytes()
    digest = sha256(payload).hexdigest()
    if digest!=source['sha256'] or not payload.strip():
        raise ValueError('Source digest mismatch or empty source artifact')
    selector = source['selector']
    suffix = source_file.suffix.lower()
    if exception['code']=='authored_source' and suffix=='.svg':
        observation = _svg_binding(payload,selector,part.geometry,rows[0])
    elif exception['code']=='external_generator' and suffix in ('.jsx','.py') and selector==rows[0]['name']:
        binding = _jsx_binding if suffix=='.jsx' else _python_binding
        observation = binding(payload,selector,part.geometry)
    else:
        raise ValueError('Source format or selector does not substantiate this alternate route')
    return {**exception,'sha256':file_hash(manifest),'source_sha256':digest,
            'source_observation':observation,'execution_proven':False}
