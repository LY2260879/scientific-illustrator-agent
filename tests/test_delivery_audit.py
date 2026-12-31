"""Offline and Illustrator regressions for the same delivery entry point."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))

from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from models.delivery_plan import DeliveryPlan
from renderer.delivery_audit import (FAILED, PASSED, PROBE_JSX, REVIEW, analyze, check_receipt,
                                        finish_probes, read_json, verify_delivery)
from renderer.delivery_evidence import file_hash


def part(name, geometry='organic', strategy='primitive', **updates):
    return dict(dict(entity_id='figure',part_id=name,geometry=geometry,build_strategy=strategy,
                     strategy_rationale='Construct the independently edited contour in artboard coordinates',
                     native_names=[name],capabilities=[],foreground_occluders=[],edit_operations=['move'],
                     protected_features=[]), **updates)


def plan(*parts, entry='custom_python'):
    return dict(version=1,entry=entry,parts=parts)


def source_evidence(path, declared_part, source, selector, candidates):
    path.write_text(json.dumps(dict(version=1,part=f"{declared_part['entity_id']}/{declared_part['part_id']}",
        code=declared_part['reuse_exception']['code'],geometry=declared_part['geometry'],
        build_strategy=declared_part['build_strategy'],native_names=declared_part['native_names'],
        capability_ids=candidates,source=dict(path=source.name,sha256=file_hash(source),selector=selector))),encoding='utf-8')


def shape(name, ident, points, holes=(), color='#000000'):
    points = [list(p) for p in points]
    paths = [dict(closed=True,nodes=[[p,p,p] for p in points],fill=color,stroke=None,
                  width=0,dashed=False,clipping=False)]
    for hole in holes:
        paths.append(dict(paths[0], nodes=[[p,p,p] for p in hole]))
    x,y=zip(*points)
    return dict(id=str(ident),parent=None,name=name,kind='CompoundPathItem' if holes else 'PathItem',
                bounds=[min(x),min(y),max(x),max(y)],editable=True,safe_paint=True,paths=paths)


def rect(x,y,w,h):
    return [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]


ARROW = [(8,20),(40,20),(40,16),(52,24),(40,32),(40,28),(8,28)]
WEB = [(18,68),(47,68),(47,80),(73,80),(73,68),(102,68),(102,97),(73,97),(73,84),(47,84),(47,97),(18,97)]
DENSE = [(115+25*math.cos(i*math.tau/200),65+(25+i%2*.5)*math.sin(i*math.tau/200)) for i in range(200)]
STROKE_WEB = [(45,82),(45,70),(20,70),(20,95),(45,95),(45,82),
              (75,82),(75,70),(100,70),(100,95),(75,95),(75,82)]


def curve_nodes(points, reach, *, tangent=False):
    result=[]
    for i,p in enumerate(points):
        before,after = points[i-1], points[(i+1)%len(points)]
        if tangent:
            vector = [(b-a)*reach/2 for a,b in zip(before,after)]
            left,right = [[a+direction*v for a,v in zip(p,vector)] for direction in (-1,1)]
        else:
            left,right = [[a+(b-a)*reach for a,b in zip(p,n)] for n in (before,after)]
        result.append([list(p),left,right])
    return result


def as_stroke(row,width,tint):
    for path in row['paths']:
        path.update(fill=None,stroke=tint,width=width)
    return row


def native(*rows):
    return dict(rows=rows,board=[0,160,230,0],board_count=1,raster=0,placed=0,
                reopened=True,illustrator_version='test',counts=dict(
                    paths=sum(len(r.get('paths', ())) for r in rows),
                    compounds=sum(r['kind']=='CompoundPathItem' for r in rows),
                    text=sum(r['kind']=='TextFrame' for r in rows),groups=sum(r['kind']=='GroupItem' for r in rows)))


def inspect(raw,*rows,**kwargs):
    return analyze(DeliveryPlan.parse(json.loads(json.dumps(raw))), native(*rows),ROOT,**kwargs)


def good_probe(request):
    return dict(id=request['id'],passed=True,restored=True,operation=request['operation'])


class DeliveryOffline(unittest.TestCase):
    def test_plan_rejects_double_ownership_and_cycles(self):
        with self.assertRaisesRegex(ValueError,'unique ownership'):
            DeliveryPlan.parse(json.loads(json.dumps(plan(part('a'),part('b',native_names=['a'])))))
        raw = plan(part('a',foreground_occluders=['figure/b']), part('b',foreground_occluders=['figure/a']))
        with self.assertRaisesRegex(ValueError,'cyclic'):
            DeliveryPlan.parse(json.loads(json.dumps(raw)))

    def test_primitive_and_arrow_evidence_from_existing_capabilities(self):
        raw = plan(part('frame','rect',capabilities=['native_primitives']),
                   part('arrow','arrow',capabilities=['geometric_arrows']))
        results = inspect(raw, shape('frame',0,rect(0,0,45,12)), shape('arrow',1,ARROW),
                          execution={'frame':['native_primitives'],'arrow':['geometric_arrows']})
        self.assertEqual(results[3],[])
        self.assertEqual(results[2]['figure/arrow']['runtime_capabilities'],['geometric_arrows'])

    def test_relabelled_dense_contour_and_regular_trace_require_review(self):
        dense=shape('trace',0,DENSE)
        for geometry,strategy,code in [('ellipse','controlled_contour','REGULAR_GEOMETRY_TRACED'),
                                       ('organic','controlled_contour','CONTOUR_SAMPLING_PATTERN'),
                                       ('mesh','procedural','STRATEGY_CONTOUR_CONFLICT')]:
            with self.subTest(geometry=geometry):
                results=inspect(plan(part('trace',geometry,strategy)),dense)
                self.assertIn((code,REVIEW),{(i['code'],i['severity']) for i in results[3]})

    def test_foreground_residue_requires_native_evidence(self):
        raw=plan(part('front',role='annotation'),part('back',foreground_occluders=['figure/front']))
        _,_,_,issues,requests,pending=inspect(raw,shape('front',0,ARROW),shape('back',1,ARROW))
        self.assertFalse(issues)
        self.assertEqual(len(pending),1)
        observations=[dict(good_probe(r),changed_pixels=31,probe_images_sha256=['0'*64,'1'*64]) for r in requests]
        self.assertIn(('BAKED_FOREGROUND_RESIDUE',FAILED),{(i['code'],i['severity']) for i in finish_probes(requests,pending,observations)})
        self.assertIn('DESKTOP_PROBE_FAILED',{i['code'] for i in finish_probes(requests,pending,[])})

    def test_undeclared_duplicate_and_same_group_duplicate_do_not_pass(self):
        a,b=shape('front',0,ARROW),shape('back',1,ARROW)
        for raw in (plan(part('front'),part('back')), plan(part('both',native_names=['front','back']))):
            findings=inspect(raw,a,b)[3]
            self.assertIn(('UNDECLARED_COEXTENSIVE_PAINT',REVIEW),{(i['code'],i['severity']) for i in findings})

    def test_fused_outline_requires_two_independent_native_parts(self):
        a,b = rect(20,70,25,25),rect(75,70,25,25)
        ink=shape('ink',0,WEB,[rect(21,71,23,23),rect(76,71,23,23)])
        raw=plan(part('ink',role='linework'),part('a'),part('b'))
        _,_,_,_,requests,pending=inspect(raw,ink,shape('a',1,a,color='#ff0000'),shape('b',2,b,color='#00cccc'))
        findings=finish_probes(requests,pending,[good_probe(r) for r in requests])
        self.assertIn(('FUSED_INK_WEB',FAILED),{(i['code'],i['severity']) for i in findings})
        merged=plan(part('merged',native_names=['ink','a','b']))
        self.assertIn('SHARED_INK_OWNERSHIP_REVIEW',{i['code'] for i in inspect(
            merged,ink,shape('a',1,a,color='#ff0000'),shape('b',2,b,color='#00cccc'))[3]})

    def test_legitimate_stylization_particles_and_mesh_are_preserved(self):
        hand=shape('hand',0,[(5,7),(11,3),(20,8),(22,12),(26,12),(19,14),(16,12),(10,14)])
        first=shape('first',1,[(60,14),(85,14),(85,30)])
        second=shape('second',2,[(60,14),(85,30),(60,30)])
        specks=[shape(f'p{i}',i+3,[(i+100,2),(i+100.25,2.2),(i+100.2,2.4)]) for i in range(6)]
        raw=plan(part('hand','organic','controlled_contour'),part('mesh','mesh','procedural',native_names=['first','second']),
                 part('specks','particles','procedural',native_names=[s['name'] for s in specks]))
        self.assertEqual(inspect(raw,hand,first,second,*specks)[3],[])

    def test_coverage_checks_native_identity_and_protected_features(self):
        raw=plan(part('panel','rect',protected_features=[dict(native_name='panel',reason='data series',fill='#ababab')]))
        _,orphans,_,issues,_,_=inspect(raw,shape('panel',0,ARROW),shape('extra',1,rect(1,1,1,1)))
        self.assertEqual([row['name'] for row in orphans],['extra'])
        self.assertTrue({'UNMAPPED_NATIVE_ART','PRIMITIVE_SIGNATURE_MISMATCH','PROTECTED_FILL_CHANGED'} <= {i['code'] for i in issues})

    def test_protected_text_accepts_native_line_breaks_and_rejects_changed_content(self):
        raw = plan(part('label','text','native_text',capabilities=['native_text'],
                        edit_operations=['move','edit_text'],
                        protected_features=[dict(native_name='label',reason='Measured label',text='First\nSecond\n')]))
        row = dict(id='0',parent=None,name='label',kind='TextFrame',bounds=[1,2,3,4],editable=True)
        for observed in ('First\rSecond\r','First\r\nSecond\r\n','First\nSecond\n'):
            findings = inspect(raw,dict(row,text=observed),execution={'label':['native_text']})[3]
            self.assertEqual(findings,[])
        for observed in ('First\rSecond','First\r Second\r','First\rThird\r'):
            findings = inspect(raw,dict(row,text=observed),execution={'label':['native_text']})[3]
            self.assertEqual([f['code'] for f in findings],['PROTECTED_TEXT_CHANGED'])

    def test_report_must_exist_be_complete_and_match_current_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            ai, spec, audit=folder/'deliver.ai',folder/'plan.json',folder/'delivery-audit.json'
            ai.write_bytes(b'ai-contents')
            raw=plan(part('target'))
            spec.write_text(json.dumps(raw),encoding='utf-8')
            with self.assertRaises(FileNotFoundError):
                check_receipt(ai,spec)
            audit.write_text('{"status":"PASSED"}',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'Incomplete'):
                check_receipt(ai,spec)
            audit.unlink()
            data=native(shape('target',0,ARROW))
            with patch('renderer.delivery_audit.DesktopProbe') as probe:
                probe.return_value.run.return_value=data
                probe.return_value.observations.side_effect=lambda requests, **context:[good_probe(r) for r in requests]
                self.assertEqual(verify_delivery(ai,spec)['status'],PASSED)
            check_receipt(ai,spec)
            original=audit.read_bytes()
            edited=read_json(audit)
            edited['probe_results'][0]['passed']='false'
            audit.write_text(json.dumps(edited),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'Inconsistent|inconsistent'):
                check_receipt(ai,spec)
            audit.write_bytes(original)
            ai.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                check_receipt(ai,spec)
            ai.write_bytes(b'ai-contents')
            spec.write_text(json.dumps(raw,indent=2),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                check_receipt(ai,spec)


class HardeningOffline(unittest.TestCase):
    def test_external_route_cannot_supply_internal_runtime_capability_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            ai=Path(directory)/'external.ai'
            ai.write_bytes(b'fixture')
            for entry in ('custom_python','jsx',None):
                with self.subTest(entry=entry),self.assertRaisesRegex(ValueError,'integrated construction route'):
                    verify_delivery(ai,ai.with_suffix('.json'),runtime_entry=entry,
                                    execution={'SCI_PATH_relabelled':['native_primitives']})

    def test_relative_and_collinear_handles_cannot_disguise_dense_trace(self):
        for scale in (.01,1,70):
            points=[(x*scale,y*scale) for x,y in DENSE]
            for reach in (.003,.33):
                with self.subTest(scale=scale,reach=reach):
                    trace=shape('trace',0,points)
                    trace['paths'][0]['nodes']=curve_nodes(points,reach)
                    findings=inspect(plan(part('trace','organic','controlled_contour')),trace)[3]
                    self.assertIn('CONTOUR_SAMPLING_PATTERN',{i['code'] for i in findings})

    def test_dense_meaningful_bezier_and_scientific_contours_are_preserved(self):
        for frequency in (3,9,17):
            angles=[i*math.tau/200 for i in range(200)]
            points=[((20+4*math.sin(frequency*a))*math.cos(a),(20+4*math.sin(frequency*a))*math.sin(a)) for a in angles]
            curve=shape('curve',0,points)
            curve['paths'][0]['nodes']=curve_nodes(points,.33,tangent=True)
            self.assertEqual(inspect(plan(part('curve','organic','controlled_contour')),curve)[3],[])

    def test_stroked_ink_web_varies_by_scale_and_tint(self):
        for scale,tint in ((.65,'#141414'),(1,'#163e55'),(4,'#000000')):
            scaled=lambda points:[(x*scale,y*scale) for x,y in points]
            stroke=as_stroke(shape('ink',0,scaled(STROKE_WEB)),2*scale,tint)
            stroke['paths'][0]['closed']=False
            rows=[stroke,shape('a',1,scaled(rect(20,70,25,25)),color='#ff8844'),
                  shape('b',2,scaled(rect(75,70,25,25)),color='#88cccc')]
            _,_,_,_,requests,pending=inspect(plan(part('ink',role='linework'),part('a'),part('b')),*rows)
            findings=finish_probes(requests,pending,[good_probe(r) for r in requests])
            self.assertEqual([(i['code'],i['evidence']['paint_mode']) for i in findings],[('FUSED_INK_WEB','stroke')])

    def test_disconnected_stroke_components_need_review_not_hard_fail(self):
        ink=as_stroke(shape('ink',0,rect(20,70,25,25),[rect(75,70,25,25)]),2,'#292929')
        bodies=[shape('a',1,rect(20,70,25,25),color='#ff8844'),shape('b',2,rect(75,70,25,25),color='#88cccc')]
        _,_,_,_,requests,pending=inspect(plan(part('ink',role='linework'),part('a'),part('b')),ink,*bodies)
        findings=finish_probes(requests,pending,[good_probe(r) for r in requests])
        self.assertEqual([(i['code'],i['severity']) for i in findings],[('FUSED_INK_CANDIDATE',REVIEW)])

    def test_touching_shared_boundary_and_crossing_connector_are_legal(self):
        shared=as_stroke(shape('separator',0,[(45,70),(45,95)]),1,'#000000')
        shared['paths'][0]['closed']=False
        bodies=[shape('a',1,rect(20,70,25,25),color='#ff8844'),shape('b',2,rect(45,70,25,25),color='#ff9950')]
        result=inspect(plan(part('separator',role='annotation'),part('a'),part('b')),shared,*bodies)
        self.assertFalse(result[3] or result[5])
        deliberate=as_stroke(shape('separator',0,STROKE_WEB),2,'#000000')
        deliberate['paths'][0]['closed']=False
        bodies[1]=shape('b',2,rect(75,70,25,25),color='#ff9950')
        _,_,_,_,requests,pending=inspect(plan(part('separator',role='annotation'),part('a'),part('b')),deliberate,*bodies)
        findings=finish_probes(requests,pending,[good_probe(r) for r in requests])
        self.assertTrue(findings)
        self.assertTrue(all(i['severity']==REVIEW for i in findings))

    def test_near_ink_and_unstated_coextent_are_cautious_findings(self):
        for scale,front_ink,back_ink in ((.4,'#101010','#111011'),(1,'#000000','#010101'),(3,'#285971','#2a5971')):
            front=shape('front',0,[(x*scale,y*scale) for x,y in ARROW],color=front_ink)
            back=shape('back',1,[((x+4)*scale,y*scale) for x,y in ARROW],color=back_ink)
            raw=plan(part('front',role='annotation'),part('back'))
            self.assertEqual([(i['code'],i['severity']) for i in inspect(raw,front,back)[3]],
                             [('UNDECLARED_COEXTENSIVE_PAINT',REVIEW)])
            raw['parts'][1]['foreground_occluders']=['figure/front']
            _,_,_,_,requests,pending=inspect(raw,front,back)
            observations=[dict(good_probe(r),changed_pixels=31,probe_images_sha256=['0'*64,'1'*64]) for r in requests]
            findings=finish_probes(requests,pending,observations)
            self.assertEqual([(i['code'],i['severity']) for i in findings],[('FOREGROUND_RESIDUE_CANDIDATE',REVIEW)])

    def test_similar_color_nested_and_translucent_layers_do_not_hard_fail(self):
        front=shape('front',0,rect(5,5,30,30),color='#285971')
        back=shape('back',1,rect(6,6,4,4),color='#285972')
        raw=plan(part('front'),part('back'))
        self.assertEqual(inspect(raw,front,back)[3],[])
        back=shape('back',1,rect(5,5,30,30),color='#285972')
        back['safe_paint']=False
        self.assertEqual(inspect(raw,front,back)[3],[])

    def test_empty_permission_file_and_geometry_labels_do_not_certify_reuse(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            (folder/'empty.txt').touch()
            for geometry in ('solid','curve','ellipse'):
                raw=plan(part('same',geometry,reuse_exception=dict(code='external_generator',evidence='empty.txt')))
                wrong=shape('same',0,[(2,2)]*4 if geometry=='ellipse' else ARROW)
                result=analyze(DeliveryPlan.parse(json.loads(json.dumps(raw))),native(wrong),folder)
                codes={i['code'] for i in result[3]}
                self.assertIn('REUSE_EVIDENCE_INVALID',codes)
                self.assertIn('CAPABILITY_REUSE_UNPROVEN',codes)
                self.assertIn('SOLID_REPRESENTATION_UNVERIFIED' if geometry=='solid' else 'PRIMITIVE_SIGNATURE_MISMATCH',codes)

    def test_svg_reuse_evidence_binds_actual_source_leaf_and_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            source=folder/'source.svg'
            manifest=folder/'reuse.json'
            declared=part('same','rect',reuse_exception=dict(code='authored_source',evidence=manifest.name))
            raw=DeliveryPlan.parse(json.loads(json.dumps(plan(declared))))
            row=shape('same',0,rect(10,20,20,10))
            def set_source(markup):
                source.write_text('<svg xmlns="http://www.w3.org/2000/svg">'+markup+'</svg>',encoding='utf-8')
                source_evidence(manifest,declared,source,'same',['native_primitives'])
            set_source('<rect id="same" width="40" height="20"/>')
            result=analyze(raw,native(row),folder)
            self.assertEqual(result[3],[])
            self.assertFalse(result[2]['figure/same']['reuse_evidence']['execution_proven'])
            source.write_text('drift',encoding='utf-8')
            self.assertIn('REUSE_EVIDENCE_INVALID',{i['code'] for i in analyze(raw,native(row),folder)[3]})
            for bad in ('<rect id="different" width="40" height="20"/>',
                        '<defs><rect id="same" width="40" height="20"/></defs>',
                        '<rect id="same" width="0" height="20"/>',
                        '<rect id="same" width="40" height="40"/>'):
                set_source(bad)
                self.assertIn('REUSE_EVIDENCE_INVALID',{i['code'] for i in analyze(raw,native(row),folder)[3]})

    def test_external_jsx_literals_and_reassigned_variables_are_not_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            source=folder/'generator.jsx'; manifest=folder/'reuse.json'
            declared=part('same','text','native_text',edit_operations=['move','edit_text'],
                          reuse_exception=dict(code='external_generator',evidence=manifest.name))
            raw=DeliveryPlan.parse(json.loads(json.dumps(plan(declared))))
            row=dict(id='0',parent=None,name='same',kind='TextFrame',editable=True,text='x')
            construct="var t=doc.textFrames.pointText([20,30]); t.name='same';"
            for script,expected in ((construct,True),('// '+construct,False),('var inert="'+construct+'";',False),
                                    (construct.replace(' t.name',' t=existing; t.name'),False)):
                source.write_text(script,encoding='utf-8')
                source_evidence(manifest,declared,source,'same',['native_text'])
                result=analyze(raw,native(row),folder)
                self.assertEqual(not result[3],expected,result[3])


FIXTURE_JSX = r'''(function(input) {
    var d=app.documents.add(DocumentColorSpace.RGB,230,160);
    try {
        var b=d.artboards[0].artboardRect;
        function color(v){var c=new RGBColor();c.red=v[0];c.green=v[1];c.blue=v[2];return c;}
        function path(container,points,tint){
            var p=container.pathItems.add(), a=[];
            for(var i=0;i<points.length;i++) a.push([b[0]+points[i][0],b[1]-points[i][1]]);
            p.setEntirePath(a); p.closed=true;p.filled=true;p.fillColor=color(tint);p.stroked=false;return p;
        }
        for(var j=0;j<input.rows.length;j++) {
            var r=input.rows[j];
            if(r.holes){
                var cp=d.compoundPathItems.add();cp.name=r.name;
                path(cp,r.points,r.tint).evenodd=true;
                for(var k=0;k<r.holes.length;k++) path(cp,r.holes[k],r.tint).evenodd=true;
            } else {
                var p=path(d,r.points,r.tint);p.name=r.name;
                if(r.stroke){p.filled=false;p.stroked=true;p.strokeColor=color(r.stroke);p.strokeWidth=r.width;}
                if(r.open)p.closed=false;
                if(r.nodes)for(var k=0;k<r.nodes.length;k++){
                    var h=r.nodes[k];
                    p.pathPoints[k].leftDirection=[b[0]+h[1][0],b[1]-h[1][1]];
                    p.pathPoints[k].rightDirection=[b[0]+h[2][0],b[1]-h[2][1]];
                }
            }
        }
        if(input.text){
            var t=d.textFrames.pointText([b[0]+20,b[1]-132]);t.contents='Live\rlabel';t.name='live';
        }
        var opts=new IllustratorSaveOptions();opts.pdfCompatible=true;
        d.saveAs(new File(input.file),opts);
    } finally {d.close(SaveOptions.DONOTSAVECHANGES);}
    return 'saved';
})'''


@unittest.skipUnless(os.environ.get('ILLUSTRATOR_INTEGRATION')=='1','Requires Illustrator desktop')
class DeliveryDesktop(unittest.TestCase):
    def setUp(self):
        destination=os.environ.get('ILLUSTRATOR_P0_EVIDENCE')
        if destination:
            self.folder=Path(destination).resolve()/f'{self._testMethodName}-{uuid4().hex[:8]}'
            self.folder.mkdir(parents=True)
        else:
            temporary=tempfile.TemporaryDirectory()
            self.addCleanup(temporary.cleanup)
            self.folder=Path(temporary.name).resolve()

    def write(self,name,data):
        output=self.folder/name
        output.write_text(json.dumps(data,indent=2),encoding='utf-8')
        return output

    def create(self,rows,text=False):
        ai=self.folder/'custom.ai'
        (self.folder/'producer.jsx').write_text(FIXTURE_JSX,encoding='utf-8')
        data=dict(file=ai.as_posix(),rows=rows,text=text)
        self.write('producer-input.json',data)
        with GuardedIllustratorClient() as client:
            self.assertEqual(client.execute_jsx(FIXTURE_JSX+'('+jsx_literal(data)+');',owned_document=False),'saved')
        return ai

    def run_cli(self,*args):
        try:
            result=subprocess.run([sys.executable,*(str(a) for a in args)],cwd=ROOT,capture_output=True,
                                  text=True,encoding='utf-8',errors='replace',timeout=120)
            (self.folder/'execution.log').write_text(result.stdout+result.stderr,encoding='utf-8')
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        finally:
            created=[p.as_posix() for p in self.folder.rglob('*.ai')]
            if created:
                close=r'''(function (files) {
                    var owned={}, i;
                    for(i=0;i<files.length;i++) owned[new File(files[i]).fsName.toLowerCase()]=true;
                    for(i=app.documents.length-1;i>=0;i--) {
                        var d=app.documents[i], name;
                        try { name=d.fullName.fsName.toLowerCase(); } catch(e) { continue; }
                        if(owned[name]) { d.activate(); d.close(SaveOptions.DONOTSAVECHANGES); }
                    }
                    return 'closed fixtures';
                })'''
                with GuardedIllustratorClient() as client:
                    self.assertEqual(client.execute_jsx(close+'('+jsx_literal(created)+');',owned_document=False),
                                     'closed fixtures')

    def test_custom_output_reopens_and_edits_legitimate_art(self):
        rows=[dict(name='hand',points=[(5,7),(11,3),(20,8),(22,12),(26,12),(19,14),(16,12),(10,14)],tint=[20,40,50]),
              dict(name='mesh_a',points=[(60,14),(85,14),(85,30)],tint=[0,90,120]),
              dict(name='mesh_b',points=[(60,14),(85,30),(60,30)],tint=[0,90,120]),
              dict(name='speck',points=[(80,40),(81,39),(82,41)],tint=[250,104,70])]
        ai=self.create(rows,text=True)
        reuse=dict(code='external_generator',evidence='reuse.json')
        live=part('live','text','native_text',edit_operations=['move','edit_text'],reuse_exception=reuse,
                  protected_features=[dict(native_name='live',reason='Native label',text='Live\nlabel')])
        source_evidence(self.folder/'reuse.json',live,self.folder/'producer.jsx','live',['native_text'])
        spec=self.write('plan.json',plan(part('hand','organic','controlled_contour',edit_operations=['move','recolor']),
            part('mesh','mesh','procedural',native_names=['mesh_a','mesh_b']),part('speck','particles','procedural',
                 protected_features=[dict(native_name='speck',reason='Measured particle',fill='#fa6846')]),
            live))
        self.run_cli(ROOT/'examples/verify_delivery.py','verify',ai,spec)
        receipt=check_receipt(ai,spec)
        self.assertEqual(receipt['status'],PASSED)
        self.assertFalse(receipt['strategies']['figure/live']['reuse_evidence']['execution_proven'])

    def test_custom_output_fails_for_foreground_residue_and_fused_ink(self):
        rows=[dict(name='base',points=rect(3,10,60,32),tint=[190,220,230]),
              dict(name='residue',points=ARROW,tint=[0,0,0]),dict(name='front',points=ARROW,tint=[0,0,0]),
              dict(name='a',points=rect(20,70,25,25),tint=[200,90,80]),dict(name='b',points=rect(75,70,25,25),tint=[10,110,130]),
              dict(name='ink',points=WEB,holes=[rect(21,71,23,23),rect(76,71,23,23)],tint=[0,0,0])]
        ai=self.create(rows)
        spec=self.write('plan.json',plan(part('front',role='annotation'),
            part('base',native_names=['base','residue'],foreground_occluders=['figure/front']),
            part('a'),part('b'),part('ink',role='linework')))
        result=verify_delivery(ai,spec,evidence_dir=self.folder/'probe-images')
        self.assertEqual(result['status'],FAILED,result['issues'])
        self.assertTrue({'BAKED_FOREGROUND_RESIDUE','FUSED_INK_WEB'} <= {i['code'] for i in result['issues']},result['issues'])
        self.assertEqual(len(list((self.folder/'probe-images').glob('*.png'))),2)

    def test_custom_output_requires_review_for_dense_contour(self):
        ai=self.create([dict(name='trace',points=DENSE,tint=[40,50,60])])
        spec=self.write('plan.json',plan(part('trace','organic','controlled_contour')))
        result=verify_delivery(ai,spec)
        self.assertEqual(result['status'],REVIEW,result['issues'])
        self.assertEqual({i['code'] for i in result['issues']},{'CONTOUR_SAMPLING_PATTERN'})

    def test_native_tiny_handles_are_reviewed_but_sampled_bends_are_kept(self):
        points=[(x*.7,y*.7) for x,y in DENSE]
        smooth=[(x+95,y) for x,y in points[::2]]
        ai=self.create([dict(name='trace',points=points,nodes=curve_nodes(points,.003),tint=[50,60,70]),
                        dict(name='smooth',points=smooth,nodes=curve_nodes(smooth,.33,tangent=True),tint=[10,110,135])])
        spec=self.write('plan.json',plan(part('trace','organic','controlled_contour'),part('smooth','organic','controlled_contour')))
        result=verify_delivery(ai,spec)
        self.assertEqual([(i['code'],i['part']) for i in result['issues']],
                         [('CONTOUR_SAMPLING_PATTERN','figure/trace')],result['issues'])
        self.assertEqual(result['status'],REVIEW)

    def test_native_stroke_web_and_near_color_residual_have_distinct_severity(self):
        rows=[dict(name='base',points=rect(3,10,60,32),tint=[190,220,230]),
              dict(name='residue',points=[(x+2,y) for x,y in ARROW],tint=[18,17,16]),
              dict(name='front',points=ARROW,tint=[17,17,16]),
              dict(name='a',points=rect(20,70,25,25),tint=[200,90,80]),
              dict(name='b',points=rect(75,70,25,25),tint=[10,110,130]),
              dict(name='ink',points=STROKE_WEB,tint=[0,0,0],stroke=[22,50,65],width=2,open=True)]
        ai=self.create(rows)
        spec=self.write('plan.json',plan(part('front',role='annotation'),
            part('base',native_names=['base','residue'],foreground_occluders=['figure/front']),
            part('a'),part('b'),part('ink',role='linework')))
        result=verify_delivery(ai,spec,evidence_dir=self.folder/'probe-images')
        self.assertEqual({(i['code'],i['severity']) for i in result['issues']},
                         {('FOREGROUND_RESIDUE_CANDIDATE',REVIEW),('FUSED_INK_WEB',FAILED)},result['issues'])
        self.assertTrue(result['native']['desktop_probe']['session'])

    def test_reopen_probe_error_closes_clone_and_preserves_unowned_document(self):
        ai=self.create([dict(name='tile',points=rect(10,10,30,20),tint=[50,60,70])])
        spec=self.write('plan.json',plan(part('tile')))
        injected=self.folder/'failure-probe.jsx'
        injected.write_text(PROBE_JSX.read_text(encoding='utf-8').replace(
            'state.board = doc.artboards[0].artboardRect;',"throw Error('Intentional open failure after ownership');"),encoding='utf-8')
        name=jsx_literal('P0_SENTINEL_'+uuid4().hex)
        with GuardedIllustratorClient() as witness:
            start=witness.execute_jsx(f'$.global[{name}]=app.documents.add(DocumentColorSpace.RGB,60,60); '
                                      'app.documents.length;',owned_document=False)
            try:
                with patch('renderer.delivery_audit.PROBE_JSX',injected):
                    receipt=verify_delivery(ai,spec)
                self.assertEqual(receipt['issues'][0]['code'],'ILLUSTRATOR_JSX_FAILED')
                self.assertEqual(receipt['status'],FAILED)
                probe=f'$.global[{name}].artboards.length+"|"+app.documents.length;'
                self.assertEqual(witness.execute_jsx(probe,owned_document=False),f'1|{start}')
            finally:
                witness.execute_jsx(f'var d=$.global[{name}]; d.activate(); d.close(SaveOptions.DONOTSAVECHANGES); '
                                    f'delete $.global[{name}]; "closed witness";',owned_document=False)

    def test_artwork_cli_reuses_primitive_and_geometric_arrow(self):
        scene=self.write('scene.json',dict(width=230,height=160,items=[
            dict(id='panel',kind='rect',layer='main',x=10,y=10,width=50,height=25,fill='#eeaa66'),
            dict(id='flow',kind='arrow',layer='main',points=[[90,35],[150,45]],stroke='#000000',stroke_width=3,
                 arrowheads=dict(end=7,end_width=14,end_length=11),arrow_backend='geometry')]))
        spec=self.write('plan.json',plan(part('panel','rect',native_names=['SCI_PATH_panel'],capabilities=['native_primitives']),
            part('flow','arrow',native_names=['SCI_PATH_flow'],capabilities=['geometric_arrows']),entry='artwork'))
        ai=self.folder/'artwork.ai'
        self.run_cli(ROOT/'examples/render_artwork.py',scene,'--output',ai,'--delivery-plan',spec)
        result=check_receipt(ai,spec)
        self.assertEqual(result['strategies']['figure/flow']['runtime_capabilities'],['geometric_arrows'])

    def test_figure_spec_cli_uses_same_gate(self):
        scene=ROOT/'examples/specs/reference_demo.json'
        spec=self.write('plan.json',plan(part('banner','organic',native_names=['SCI_NODE_banner']),
            part('underline','curve',native_names=['SCI_EDGE_underline'],capabilities=['native_primitives']),
            part('caption','text','native_text',native_names=['SCI_TEXT_banner'],capabilities=['native_text'],
                 edit_operations=['move','edit_text']),entry='figure_spec'))
        ai=self.folder/'figure.ai'
        self.run_cli(ROOT/'examples/render_spec.py',scene,'--output',ai,'--delivery-plan',spec)
        self.assertEqual(check_receipt(ai,spec)['status'],PASSED)

    def test_svg_cli_uses_same_gate(self):
        svg=self.folder/'authored.svg'
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="60pt" height="60pt">'
                       '<rect id="shape" x="10" y="10" width="40" height="30" fill="#4a6b7c"/></svg>',encoding='utf-8')
        frame=part('frame','rect',native_names=['SCIUNIT00000'],capabilities=['svg_vector_import'],
                   reuse_exception=dict(code='authored_source',evidence='reuse.json'))
        source_evidence(self.folder/'reuse.json',frame,svg,'shape',['native_primitives'])
        spec=self.write('plan.json',plan(frame,entry='svg'))
        dest=self.folder/'svg-output'
        self.run_cli(ROOT/'examples/progressive_svg.py','--source-svg',svg,'--output-dir',dest,'--mode','instant','--delivery-plan',spec)
        self.assertEqual(check_receipt(dest/'progressive.ai',spec)['status'],PASSED)
