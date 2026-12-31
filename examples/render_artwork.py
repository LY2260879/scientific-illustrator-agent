"""Render structured Illustrator or SVG Artwork scenes without a presentation overlay."""
import argparse
import json
import logging
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))

from renderer.delivery_evidence import read_json
from renderer.backend import add_backend, select_backend


# Dispatch before loading native dependencies, including the JSX templates.
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene',type=Path)
    add_backend(parser)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--reference',type=Path,help='Registered reference image for scene reference_probes')
    parser.add_argument('--validate-only',action='store_true')
    parser.add_argument('--delivery-plan',type=Path,help='Verify the saved AI and write delivery-audit.json')
    parser.add_argument('--preview-scale',type=int,default=None,help='PNG export percentage (1..400)')
    args=parser.parse_args()
    source_scene=read_json(args.scene)
    if select_backend(parser, args) == 'svg':
        if args.reference or args.preview_scale is not None:
            parser.error('PNG scale and reference probes require Illustrator. Use the SVG comparison tool for previews.')
        from renderer.svg_renderer import render_artwork_svg
        if not args.validate_only and not args.output:
            parser.error('Provide --output FILE.svg for rendering')
        print(json.dumps(render_artwork_svg(source_scene, None if args.validate_only else args.output)))
        raise SystemExit(0)

from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient as IllustratorClient
from artwork_execution import execution_bindings, prepare_artwork
from artwork_recovery import save_artwork
from swarm_primitives import initialize_scene, draw_primitive_wave, text_recovery_events, verify_scene
from renderer.delivery_audit import verify_delivery
from renderer.delivery_evidence import file_hash


def render_artwork(scene, output, reference=None, *, delivery_plan=None, close_after_render=False, preview_scale=100):
    if type(preview_scale) is not int or not 1 <= preview_scale <= 400:
        raise ValueError('PNG scale must be an integer between 1 and 400 percent')
    prepared = prepare_artwork(scene, delivery_plan)
    scene, manifest = prepared.scene, prepared.manifest
    output = Path(output).resolve()
    preview = output.with_suffix('.png')
    if output.suffix.lower() != '.ai' or output.exists() or preview.exists():
        raise ValueError('Choose a new .ai path with an unused PNG sibling')
    key = 'Artwork'+uuid.uuid4().hex
    items = scene['items']
    events = []
    recovered = None
    saved = False
    with IllustratorClient() as client:
        client.create_document(scene['width'],scene['height'])
        if delivery_plan:
            client.lock_active_document()
        try:
            initialize_scene(client,scene,key,fresh=True,locked=bool(delivery_plan))
            warning = draw_primitive_wave(client,scene,key,list(range(len(items))),len(items),
                                          sum(item['kind']=='text' for item in items))
            from swarm_primitives import finish_scene
            finish_scene(client,key)
            counts=verify_scene(client,scene)
            events = text_recovery_events(client,key)
            recovered = save_artwork(client,output,preview,scene,counts,scale=preview_scale,
                                     allow_recovery=bool(delivery_plan))
            saved_sha256 = file_hash(output) if delivery_plan else None
            saved = True
        except (RuntimeError,OSError,ValueError) as failure:
            if delivery_plan:
                if client.available and getattr(failure,'code',None)=='ILLUSTRATOR_PARM' and not str(failure).startswith('PALETTE|'):
                    try:
                        events = text_recovery_events(client,key)
                    except (RuntimeError,OSError,ValueError):
                        logging.exception('Could not read the failed Artwork text recovery trace')
                report = output.with_suffix('.execution-failure.json')
                if report.exists():
                    report = output.with_suffix('.'+key+'.execution-failure.json')
                with report.open('x', encoding='utf8') as stream:
                    json.dump(dict(status='failed',source_sha256=prepared.source_sha256,
                                   error_code=getattr(failure,'code',None),error=str(failure),
                                   text_recovery=events,ai_exists=output.exists()),stream,ensure_ascii=False,indent=2)
            raise
        finally:
            if client.available:
                client.execute_jsx('var s=$.global['+jsx_literal(key)+']; if(s){if(s.releaseArrows)s.releaseArrows();delete $.global['+
                                   jsx_literal(key)+'];} "released";',owned_document=False)
                if close_after_render and saved:
                    try:
                        client.execute_jsx('app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); "closed";')
                    except Exception:
                        if not delivery_plan:
                            raise
                        # A changed foreground is not authorized to close.
                        logging.exception('Artwork session document was not closed')
                if delivery_plan:
                    client.release_active_document()
    probes = []
    if reference:
        from renderer.reference_checks import compare_reference
        probes = compare_reference(scene,preview,reference)
        failed = [probe['label'] for probe in probes if not probe['passed']]
        if failed:
            raise ValueError(f'Reference differences in {preview}: {failed}')
    result = dict(reference_probes=probes, ai=str(output), png=str(preview), objects=len(items),
                  verified_occlusions=len(scene.get('occlusions',[])), warnings=warning, **counts)
    if events:
        result['text_recovery'] = events
    if manifest:
        result['component_instances'] = manifest
    if prepared.connections:
        result['component_connections'] = prepared.connection_summary()
    if delivery_plan:
        run = prepared.execution_report(output,range(len(items)),'render_artwork',saved_sha256)
        run['text_recovery'] = events
        audit = verify_delivery(output, delivery_plan, runtime_entry='artwork', execution=prepared.bindings(counts),
                                run=run,recovery=recovered)
        result['delivery_status'] = audit['status']
        result['delivery_issues'] = audit['issues']
    return result


if __name__ == '__main__':
    if args.validate_only:
        prepared=prepare_artwork(source_scene,args.delivery_plan)
        scene=prepared.scene
        print('Valid:',len(scene['items']),'objects,',len(scene.get('occlusions',[])),'occlusions')
        if prepared.applicability.get('issues'):
            print(json.dumps(prepared.applicability, ensure_ascii=True))
            raise SystemExit(2)
    elif not args.output:
        parser.error('Provide --output for rendering')
    else:
        result = render_artwork(source_scene,args.output,args.reference,delivery_plan=args.delivery_plan,
                                preview_scale=100 if args.preview_scale is None else args.preview_scale)
        status = result.pop('delivery_status', None)
        issues = result.pop('delivery_issues', [])
        print(json.dumps(result,ensure_ascii=False))
        if args.delivery_plan:
            audit = Path(result['ai']).with_name('delivery-audit.json')
            print(json.dumps(dict(status=status, audit=str(audit), issues=issues), ensure_ascii=True))
            raise SystemExit({'PASSED': 0, 'REVIEW_REQUIRED': 2}.get(status, 1))
