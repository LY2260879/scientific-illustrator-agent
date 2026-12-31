"""Draw waves of editable Illustrator objects with synchronized presentation cursors."""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import math
import queue
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from illustrator.com_client import jsx_literal, save_ai
from illustrator.guarded_client import GuardedIllustratorClient as IllustratorClient
from progressive_svg import export_png, prepare_svg, verify_svg_geometry
from svg_label_blocks import combine_prepared_labels
from artwork_execution import prepare_artwork
from artwork_recovery import save_artwork
from models.delivery_plan import DeliveryPlan
from renderer.delivery_audit import verify_delivery
from renderer.delivery_evidence import file_hash, read_json


def plan_waves(bounds, agents):
    """Assign nearby source groups to lanes without changing their final stacking."""
    if not 2 <= agents <= 30:
        raise ValueError('agents must be 2..30')
    # Contiguous spatial slices balance work while keeping cursors in separate areas.
    ordered = sorted(range(len(bounds)), key=lambda i: ((bounds[i][0] + bounds[i][2]) / 2,
                                                       (bounds[i][1] + bounds[i][3]) / 2))
    lanes = [[] for _ in range(agents)]
    for rank, index in enumerate(ordered):
        lane = min(agents - 1, rank * agents // max(1, len(ordered)))
        lanes[lane].append(index)
    for lane in lanes:
        lane.sort()
    waves = []
    for step in range(max((len(lane) for lane in lanes), default=0)):
        waves.append([{'agent': agent, 'index': lane[step], 'bounds': bounds[lane[step]]}
                      for agent, lane in enumerate(lanes) if step < len(lane)])
    return waves


def source_info(client, prepared, key, reveal=False):
    script = '''(function(file,key,reveal){
        var s=app.open(new File(file)); $.global[key]=s;
        if(s.rasterItems.length || s.placedItems.length) throw new Error('Raster input');
        MERGE_LABELS
        var b=s.artboards[0].artboardRect, w=b[2]-b[0], h=b[1]-b[3], rows=[], slots=[];
        for(var i=0;;i++){
            var g; try{g=s.groupItems.getByName('SCIUNIT'+('00000'+i).slice(-5));}
            catch(e){break;}
            var r=g.geometricBounds;
            rows.push([(r[0]-b[0])/w,(b[1]-r[1])/h,(r[2]-b[0])/w,(b[1]-r[3])/h].join(','));
            slots.push(g);
        }
        if(reveal){
            $.global[key+'Slots']=slots;
            for(var j=0;j<slots.length;j++)slots[j].hidden=true;
            app.executeMenuCommand('fitin');
            var view=s.views[0];view.zoom=view.zoom*.92;
            app.redraw();
        }
        return [w,h,s.pathItems.length,s.textFrames.length].join('|')+';'+rows.join(';');
    })('''+','.join(map(jsx_literal,(prepared.as_posix(),key,reveal)))+');'
    script = script.replace('MERGE_LABELS',combine_prepared_labels(prepared))
    header, *rows = client.execute_jsx(script, owned_document=False).split(';')
    width, height, paths, texts = map(float, header.split('|'))
    bounds = [list(map(float, row.split(','))) for row in rows]
    if not all(math.isfinite(value) for box in bounds for value in box):
        raise ValueError('Source has non-finite bounds')
    return width, height, int(paths), int(texts), bounds


class SVGRevealDocument:
    """Address the prepared SVG copy directly throughout the presentation."""

    def __init__(self, client, key):
        self.client, self.key = client, key

    def execute_jsx(self, script):
        prefix = ('var source=$.global['+jsx_literal(self.key)+'];'
                  'if(!app.documents.length || app.activeDocument.fullName.fsName!==source.fullName.fsName)'
                  'throw Error("The Illustrator drawing document changed");\n')
        return self.client.execute_jsx(prefix+script,owned_document=False)

    def reveal(self, jobs):
        indices = [job['index'] for job in jobs]
        return self.execute_jsx('''(function(key,indices){
            var slots=$.global[key+'Slots'];
            for(var i=0;i<indices.length;i++){
                var group=slots[indices[i]];
                if(!group.hidden)throw Error('Drawing unit already shown');
                group.hidden=false;
            }
            app.redraw();return 'shown';
        })('''+jsx_literal(self.key)+','+jsx_literal(indices)+');')

    def save(self, destination):
        return save_ai(self.execute_jsx,destination)


def create_slots(client, count):
    # Empty containers establish SVG stacking before any spatial wave is drawn.
    client.execute_jsx('''(function(count){
        var d=app.activeDocument, l=d.layers.length===1 && !d.layers[0].pageItems.length &&
            !d.layers[0].layers.length ? d.layers[0] : d.layers.add();
        l.name='SCI_SWARM';
        for(var i=0;i<count;i++){
            var slot=l.groupItems.add(); slot.name='SWARM_SLOT'+('00000'+i).slice(-5);
        }
        app.executeMenuCommand('fitin'); app.redraw(); return 'ready';
    })(COUNT);'''.replace('COUNT', str(count)))


def copy_wave(client, key, jobs):
    payload = {'key': key, 'indices': [job['index'] for job in jobs]}
    result = client.execute_jsx('''(function(p){
        var d=app.activeDocument, s=$.global[p.key], l=d.layers.getByName('SCI_SWARM');
        var sb=s.artboards[0].artboardRect, db=d.artboards[0].artboardRect;
        for(var n=0;n<p.indices.length;n++){
            var num=('00000'+p.indices[n]).slice(-5);
            var slot=l.groupItems.getByName('SWARM_SLOT'+num);
            if(slot.pageItems.length) throw new Error('Wave was already applied');
            var source=s.groupItems.getByName('SCIUNIT'+num);
            // left/top can include stroke extents while position uses path bounds.
            // Translate only the difference between like geometric anchors.
            var before=source.geometricBounds;
            var added=source.duplicate(l,ElementPlacement.PLACEATBEGINNING);
            added.move(slot,ElementPlacement.PLACEATBEGINNING);
            var after=added.geometricBounds;
            var dx=(before[0]-sb[0])-(after[0]-db[0]), dy=(before[1]-sb[1])-(after[1]-db[1]);
            if(Math.abs(dx)>.0001 || Math.abs(dy)>.0001)added.translate(dx,dy);
        }
        d.activate(); app.redraw();
        if(d.rasterItems.length || d.placedItems.length) throw new Error('Raster output');
        return d.pathItems.length+'|'+d.textFrames.length;
    })(DATA);'''.replace('DATA', jsx_literal(payload)))
    return tuple(map(int, result.split('|')))


def _clear_mac_rectangle_handles(client, key, scene, indices):
    """Illustrator on Mac can leave newly created rounded rectangles selected."""
    targets = []
    for i in indices:
        item = scene['items'][i]
        if item['kind'] == 'rect' and item.get('radius'):
            targets.append([i, 'SCI_PATH_' + item['id']])
    if not targets:
        return
    # Limit the presentation change to new paths in the owned document.
    # Deselecting the whole document would also clear unrelated selections.
    client.execute_jsx("""(function(slots, targets){
        var changed=false;
        for(var i=0;i<targets.length;i++){
            var pair=targets[i], paths=slots[pair[0]].pathItems;
            if(paths.length===1 && paths[0].name===pair[1] && paths[0].selected){
                paths[0].selected=false;
                changed=true;
            }
        }
        if(changed) app.redraw();
    })($.global[""" + jsx_literal(key) + "].slots," + jsx_literal(targets) + ");")


def illustrator_window():
    # Load the selected interpreter's pywin32 runtime before the native GUI extension.
    import pywintypes  # noqa: F401
    import win32gui
    windows = []
    def visit(hwnd, unused):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == 'illustrator':
            windows.append(hwnd)
    win32gui.EnumWindows(visit, None)
    if len(windows) != 1:
        raise RuntimeError(f'Expected one Illustrator main window, found {len(windows)}')
    return windows[0]


def finish_svg_copy(client, count):
    """Release only the exact one-unit wrappers owned by this copy run, in place."""
    result = client.execute_jsx("""(function(count){
        var l=app.activeDocument.layers.getByName('SCI_SWARM');
        for(var i=0;i<count;i++){
            var num=('00000'+i).slice(-5), slot=l.groupItems.getByName('SWARM_SLOT'+num);
            if(slot.parent!==l || slot.pageItems.length!==1 || slot.pageItems[0].name!=='SCIUNIT'+num)
                throw Error('Unexpected SVG slot '+num);
            slot.pageItems[0].move(slot,ElementPlacement.PLACEBEFORE);
            if(slot.pageItems.length)throw Error('SVG slot release failed '+num);
            slot.remove();
        }
        return 'released:'+count;
    })(COUNT);""".replace('COUNT', str(count)))
    if result != f'released:{count}':
        raise RuntimeError('SVG slot cleanup incomplete')


def verify_svg_copy(client, key, units):
    """Compare the actual copied groups in the active artboard to the imported source."""
    code = """(function(key,start,end){
        var from=$.global[key], to=app.activeDocument, a=from.artboards[0].artboardRect,
            b=to.artboards[0].artboardRect;
        function same(a,b) { if(Math.abs(a-b)>.02)throw Error('SVG copy coordinate drift '+(name||'artboard')+' '+a+' vs '+b); }
        function coordinate(x,y) { same(x[0]-a[0],y[0]-b[0]); same(x[1]-a[1],y[1]-b[1]); }
        // Reading alternating document proxies per anchor repeatedly switches
        // Illustrator's active context. Materialize the same checks one document at a time.
        function snapshot(item) {
            var type=item.typename, data={type:type,name:item.name,hidden:item.hidden,
                                          bounds:item.geometricBounds,children:[],points:[]};
            if(type==='GroupItem'||type==='CompoundPathItem') {
                var children=type==='GroupItem'?item.pageItems:item.pathItems;
                for(var i=0;i<children.length;i++)data.children.push(snapshot(children[i]));
            }
            if(type==='TextFrame')data.text=item.contents;
            if(type==='PathItem') {
                data.closed=item.closed;
                var points=item.pathPoints;
                for(var j=0;j<points.length;j++){
                    var p=points[j];
                    data.points.push(p.anchor,p.leftDirection,p.rightDirection);
                }
            }
            return data;
        }
        function walk(x,y) {
            if(x.type!==y.type || x.name!==y.name || x.hidden!==y.hidden)
                throw Error('SVG copy identity or visibility changed: '+name);
            var p=x.bounds,q=y.bounds;
            coordinate([p[0],p[1]],[q[0],q[1]]);
            coordinate([p[2],p[3]],[q[2],q[3]]);
            if(x.children.length!==y.children.length)throw Error('SVG copy hierarchy changed: '+name);
            if(x.text!==y.text)throw Error('SVG copy text changed: '+name);
            if(x.closed!==y.closed||x.points.length!==y.points.length)
                throw Error('SVG copy path changed: '+name);
            for(var j=0;j<x.points.length;j++)coordinate(x.points[j],y.points[j]);
            for(var k=0;k<x.children.length;k++)walk(x.children[k],y.children[k]);
        }
        same(a[2]-a[0],b[2]-b[0]);same(a[1]-a[3],b[1]-b[3]);
        var original=[], name;
        // Even one read on an inactive document can involve a host switch.
        // Both documents belong to this job. Restore the destination on failure.
        try {
            from.activate();
            for(var i=start;i<end;i++){
                name='SCIUNIT'+('00000'+i).slice(-5);
                original.push(snapshot(from.groupItems.getByName(name)));
            }
        } finally { to.activate(); }
        if(app.activeDocument!==to)throw Error('SVG destination changed');
        for(i=start;i<end;i++){
            name='SCIUNIT'+('00000'+i).slice(-5);
            walk(original[i-start],snapshot(to.groupItems.getByName(name)));
        }
        return 'verified:'+start+':'+end;
    })(DATA);"""
    # Limit each read-only inspection to a small group of units. Traversing
    # cross-document paths can exceed the guarded client's call timeout.
    for start in range(0, units, 8):
        end = min(start + 8, units)
        script = code.replace('DATA', ','.join(map(jsx_literal, (key, start, end))))
        if client.execute_jsx(script) != f'verified:{start}:{end}':
            raise RuntimeError(f'SVG copy verification incomplete for units {start}..{end-1}')


def render(args, prepared, units, events, ready, cancel, result, artwork=None):
    key = 'SCI_SWARM_' + uuid.uuid4().hex
    report = {'status': 'running', 'groups': units, 'cursors': args.agents, 'steps': [],
              'execution': 'single COM worker, batched vector waves, animated presentation cursors'}
    source_open = False
    reveal = getattr(args,'reveal_svg',False)
    plan = getattr(args,'delivery_plan',None)
    submitted = []
    locked = False
    recovered = None
    try:
        with IllustratorClient() as client:
            logging.info('Illustrator version %s desktop %s',client.version,client.desktop_probe)
            try:
                if cancel.is_set():
                    raise InterruptedError('Cancelled before document creation')
                source_open = True
                if args.scene_json:
                    from swarm_primitives import initialize_scene, plan_primitive_waves
                    source_open = False
                    scene = artwork.scene if artwork is not None else json.loads(prepared.read_text(encoding='utf-8'))
                    client.create_document(scene['width'], scene['height'])
                    if plan:
                        client.lock_active_document()
                        locked = True
                    initialize_scene(client, scene, key, fresh=True, locked=locked)
                    waves = getattr(args,'waves',None) or plan_primitive_waves(scene, args.agents)
                    expected_texts = sum(item['kind'] == 'text' for item in scene['items'])
                    expected_paths = units - expected_texts
                    report['execution'] = 'direct native primitives, one COM worker, spatial waves, synchronized cursor animation'
                    report['objects'] = report.pop('groups')
                    report['native_gradients'] = sum('gradient' in item for item in scene['items'])

                else:
                    if reveal:
                        width, height, expected_paths, expected_texts, bounds = source_info(client, prepared, key, True)
                        document = SVGRevealDocument(client, key)
                        report['execution']='preloaded editable SVG with visibility changes in spatial waves'
                    else:
                        width, height, expected_paths, expected_texts, bounds = source_info(client, prepared, key)
                    if len(bounds) != units:
                        raise RuntimeError('Imported source group count differs')
                    if not reveal:
                        client.create_document(width, height)
                        if plan:
                            client.lock_active_document()
                            locked = True
                        create_slots(client, units)
                    waves = plan_waves(bounds, args.agents)
                unit = 'objects' if args.scene_json else 'groups'
                mac = sys.platform == 'darwin'
                hwnd = None if mac else illustrator_window()
                track = mac and args.artboard_rect is None and not args.manual_align
                if mac:
                    report['execution'] = report['execution'].replace('COM worker', 'AppleScript worker')
                rectangle = args.artboard_rect
                if track:
                    from macos_alignment import MacCanvas
                    canvas = MacCanvas(document if reveal else client)
                    rectangle = canvas.locate()
                    report['alignment_history'] = [rectangle]
                if not mac and rectangle is None and not args.manual_align:
                    from swarm_alignment import align_artboard
                    rectangle = align_artboard(document if reveal else client, hwnd)
                    print(f'Auto-aligned artboard: {rectangle}', flush=True)
                result['rectangle'] = rectangle
                events.put({'type': 'init', 'total': units, 'hwnd': hwnd, 'unit': unit,
                            'rectangle': rectangle})
                if not ready.wait(args.calibration_timeout) or cancel.is_set():
                    raise InterruptedError('Calibration cancelled or timed out')
                if mac and not args.scene_json:
                    from macos_svg_traces import add_svg_traces
                    report['svg_contours'] = add_svg_traces(client, key, waves, units)
                if mac:
                    from macos_overlay import presentation_waves
                    previews = presentation_waves(waves, scene if args.scene_json else None)
                if cancel.wait(args.start_delay):
                    raise InterruptedError('Cancelled before drawing')
                paths = texts = completed = 0
                warnings = []
                batch_times = []
                started = time.perf_counter()
                report['animation_wait_seconds']=0.0
                report['batch_commit_seconds']=batch_times
                for number, jobs in enumerate(waves, 1):
                    seconds = args.duration / len(waves)
                    waiting = time.perf_counter()
                    if track:
                        canvas.refresh(events, report['alignment_history'])
                    presentation = previews[number-1] if mac else jobs
                    events.put({'type': 'wave', 'jobs': presentation, 'seconds': seconds,
                                'wave': number, 'waves': len(waves)})
                    if track:
                        deadline = time.perf_counter() + seconds
                        while deadline - time.perf_counter() > .65 and not cancel.wait(.4):
                            canvas.refresh(events, report['alignment_history'])
                        seconds = max(0, deadline - time.perf_counter())
                    if cancel.wait(seconds):
                        raise InterruptedError('Drawing cancelled before next wave')
                    batch_started=time.perf_counter()
                    report['animation_wait_seconds']+=batch_started-waiting
                    if args.scene_json:
                        from swarm_primitives import draw_primitive_wave
                        indices = [index for job in jobs for index in job['indices']]
                        completed += len(indices)
                        texts += sum(scene['items'][index]['kind'] == 'text' for index in indices)
                        paths = completed - texts
                        warning = draw_primitive_wave(client, scene, key, indices, completed, texts)
                        if mac:
                            _clear_mac_rectangle_handles(client, key, scene, indices)
                        if warning:
                            warnings.append(warning)
                    else:
                        if reveal:
                            document.reveal(jobs)
                            paths = texts = None
                        else:
                            paths, texts = copy_wave(client, key, jobs)
                        indices = [job['index'] for job in jobs]
                        completed += len(jobs)
                    batch_times.append(round(time.perf_counter()-batch_started,4))
                    logging.info('Wave %d/%d: %d objects in %.4fs',number,len(waves),len(indices),batch_times[-1])
                    submitted.extend(indices)
                    report['steps'].append({'wave': number, 'groups': completed,
                                            'jobs': [{k:j[k] for k in ('agent','indices','cost') if k in j} for j in jobs],
                                            'indices': indices,
                                            'paths': paths, 'texts': texts})
                    events.put({'type': 'progress', 'completed': completed})
                    print(f'Wave {number}/{len(waves)}: {completed}/{units} {unit}', flush=True)
                if cancel.is_set() or sorted(submitted)!=list(range(units)):
                    raise InterruptedError('Drawing cancelled or incomplete before final verification')
                if reveal:
                    checked=document.execute_jsx('''(function(){
                        var slots=$.global['''+jsx_literal(key)+'''+ 'Slots'];
                        for(var i=0;i<slots.length;i++)if(slots[i].hidden)throw Error('Hidden drawing unit');
                        if(source.rasterItems.length || source.placedItems.length)throw Error('Raster output');
                        return source.pathItems.length+'|'+source.textFrames.length;
                    })();''')
                    paths,texts=map(int,checked.split('|'))
                if (paths, texts) != (expected_paths, expected_texts):
                    raise RuntimeError('Final source/output path or text counts differ')
                if args.scene_json:
                    from swarm_primitives import text_recovery_events, verify_scene
                    from swarm_primitives import finish_scene
                    cleanup=time.perf_counter()
                    report.update(finish_scene(client,key))
                    report['cleanup_seconds']=time.perf_counter()-cleanup
                    counts = verify_scene(client, scene)
                    report.update(counts)
                    report['text_recovery'] = text_recovery_events(client,key)
                    if scene.get('occlusions'):
                        report['verified_occlusions'] = len(scene['occlusions'])
                else:
                    if not reveal:
                        finish_svg_copy(client, units)
                    report.update(verify_svg_geometry(document if reveal else client, prepared))
                    if plan and not reveal:
                        verify_svg_copy(client,key,units)
                if cancel.is_set():
                    raise InterruptedError('Drawing cancelled before saving')
                report['actual_construction_seconds'] = time.perf_counter() - started
                report['batch_total_seconds'] = sum(batch_times)
                events.put({'type': 'saving'})
                if reveal:
                    document.save(args.output_dir/'swarm.ai')
                    export_png(document,args.output_dir/'final.png')
                elif args.scene_json:
                    recovered = save_artwork(client,args.output_dir/'swarm.ai',args.output_dir/'final.png',
                                             scene,counts,scale=getattr(args,'preview_scale',100),allow_recovery=bool(plan),cancelled=cancel.is_set)
                else:
                    client.save_document(args.output_dir / 'swarm.ai')
                    export_png(client, args.output_dir / 'final.png')
                saved_sha256 = file_hash(args.output_dir/'swarm.ai') if plan else None
                report.update(status='complete', paths=paths, texts=texts, warnings=warnings)
            except Exception as failure:
                if args.scene_json and client.available and getattr(failure,'code',None)=='ILLUSTRATOR_PARM' and not str(failure).startswith('PALETTE|'):
                    from swarm_primitives import text_recovery_events
                    try:
                        report['text_recovery'] = text_recovery_events(client,key)
                    except (RuntimeError,OSError,ValueError):
                        logging.exception('Could not read the failed swarm text recovery trace')
                raise
            finally:
                if reveal and client.available:
                    client.execute_jsx('''(function(key){
                        var slots=$.global[key+'Slots'];
                        if(slots)for(var i=0;i<slots.length;i++)if(slots[i].hidden)slots[i].hidden=false;
                        delete $.global[key+'Slots'];delete $.global[key];return 'released';
                    })('''+jsx_literal(key)+');',owned_document=False)
                elif source_open and client.available:
                    cleanup = '''(function(key){var s=$.global[key];
                        if(s){s.close(SaveOptions.DONOTSAVECHANGES);delete $.global[key];}
                        return 'closed source';})(KEY);'''.replace('KEY', jsx_literal(key))
                    client.execute_jsx(cleanup, owned_document=False)
                elif args.scene_json and client.available:
                    client.execute_jsx('(function(key){var state=$.global[key];if(state&&state.releaseArrows)state.releaseArrows();delete $.global[key];return "released session";})(' + jsx_literal(key) + ');',
                                       owned_document=False)
                if locked and client.available:
                    client.release_active_document()
        if plan:
            if cancel.is_set():
                raise InterruptedError('Drawing cancelled before final delivery')
            target = args.output_dir/'swarm.ai'
            if file_hash(target)!=saved_sha256:
                raise RuntimeError('Saved swarm artwork changed before delivery')
            if reveal:
                report.update(delivery_status='REVIEW_REQUIRED', status='review_required',
                              delivery_issues=[dict(code='SVG_REVEAL_EQUIVALENCE_UNPROVEN')])
            else:
                if artwork is not None:
                    entry = 'artwork'
                    run = artwork.execution_report(target,submitted,'swarm_artwork',saved_sha256)
                    run['text_recovery'] = report['text_recovery']
                    bindings = artwork.bindings(report)
                    report['component_instances'] = artwork.manifest
                    report['component_connections'] = artwork.connection_summary()
                else:
                    entry = 'svg'
                    run = dict(route='swarm_svg_copy',source_sha256=args.svg_source_sha256,
                               compiled_sha256=file_hash(prepared),jsx_sha256=file_hash(Path(__file__)),
                               plan_sha256=args.plan_sha256,ai_sha256=file_hash(target),
                               submitted=submitted,object_count=units)
                    bindings = {f'SCIUNIT{i:05d}':['svg_vector_import'] for i in submitted}
                audit = verify_delivery(target,plan,runtime_entry=entry,execution=bindings,run=run,
                                        recovery=recovered,cancel=cancel.is_set)
                report.update(delivery_status=audit['status'],delivery_issues=audit['issues'])
                if audit['status']!='PASSED':
                    report['status'] = audit['status'].lower()
    except Exception as exc:
        logging.exception('Swarm drawing stopped')
        report.update(status='cancelled' if isinstance(exc, InterruptedError) else 'failed',
                      error=str(exc),error_code=getattr(exc,'code',None))
        print(f'Stopped: {exc}', file=sys.stderr, flush=True)
    finally:
        report['target_animation_seconds'] = args.duration
        report['artboard_screen_rect'] = result.get('rectangle')
        (args.output_dir / 'process.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        result['report'] = report
        events.put({'type': 'done' if report['status'] == 'complete' else 'error'})


def main():
    started=time.perf_counter()
    parser = argparse.ArgumentParser(description=__doc__)
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument('--source-svg', type=Path)
    source_group.add_argument('--scene-json', type=Path, help='Direct native primitive scene')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--reveal-svg',action='store_true',help='Preload editable SVG for faster animated reveals')
    parser.add_argument('--cursors', '--agents', dest='agents', type=int, default=12,
                        help='Number of presentation cursors; --agents is an alias')
    parser.add_argument('--duration', type=float, default=30, help='Animation seconds plus Illustrator work')
    parser.add_argument('--start-delay', type=float, default=3)
    parser.add_argument('--artboard-rect', type=int, nargs=4, metavar=('X', 'Y', 'WIDTH', 'HEIGHT'))
    parser.add_argument('--manual-align', action='store_true', help='Drag across the artboard instead of automatic alignment')
    parser.add_argument('--calibration-timeout', type=float, default=180)
    parser.add_argument('--preview-scale',type=int,choices=range(1,401),metavar='1..400',default=100)
    parser.add_argument('--validate-only', action='store_true')
    parser.add_argument('--delivery-plan',type=Path,help='Audit the final editable AI after all drawing waves')
    args = parser.parse_args()
    if sys.platform == 'darwin' and args.manual_align and args.artboard_rect:
        parser.error('Choose either --manual-align or --artboard-rect')
    if args.reveal_svg and args.scene_json:
        parser.error('--reveal-svg is for SVG input')
    if not 2 <= args.agents <= 30 or not math.isfinite(args.duration) or not 1 <= args.duration <= 3600:
        parser.error('agents must be 2..30 and duration 1..3600')
    valid_delay = math.isfinite(args.start_delay) and 0 <= args.start_delay <= 60
    valid_timeout = math.isfinite(args.calibration_timeout) and 10 <= args.calibration_timeout <= 600
    if not valid_delay or not valid_timeout:
        parser.error('start-delay must be 0..60 and calibration-timeout 10..600')
    if args.artboard_rect and min(args.artboard_rect[2:]) < 80:
        parser.error('Artboard rectangle must be at least 80 x 80 screen pixels')
    artwork = None
    if args.delivery_plan and not args.scene_json:
        if DeliveryPlan.parse(read_json(args.delivery_plan)).entry!='svg':
            parser.error('An SVG presentation requires an svg delivery plan')
        args.plan_sha256 = file_hash(args.delivery_plan)
    args.output_dir = args.output_dir.expanduser().resolve()
    if args.scene_json:
        from swarm_primitives import write_commands, plan_primitive_waves
        source = read_json(args.scene_json.expanduser().resolve())
        artwork = prepare_artwork(source,args.delivery_plan)
        scene = artwork.scene
        args.output_dir.mkdir(parents=True, exist_ok=False)
        prepared = args.output_dir / 'scene.json'
        prepared.write_text(json.dumps(scene, ensure_ascii=False, indent=2), encoding='utf-8')
        args.waves=plan_primitive_waves(scene,args.agents)
        write_commands(scene, args.output_dir / 'commands.jsx', args.agents, args.duration,args.waves)
        units = len(scene['items'])
    else:
        source = (args.source_svg or ROOT / 'examples/specs/swarm_demo.svg').expanduser().resolve()
        if args.delivery_plan:
            args.svg_source_sha256 = file_hash(source)
        args.output_dir.mkdir(parents=True, exist_ok=False)
        prepared = args.output_dir / 'prepared.svg'
        units = prepare_svg(source, prepared)
        if args.delivery_plan and args.svg_source_sha256!=file_hash(source):
            raise RuntimeError('SVG source changed during preparation')
    print(f'Validated {units} drawing units; {args.agents} animated cursors', flush=True)
    if args.validate_only:
        if artwork is not None and artwork.applicability.get('issues'):
            print(json.dumps(artwork.applicability,ensure_ascii=True))
            return 2
        return 0
    if sys.platform not in ('darwin','win32'):
        parser.error('Live Illustrator presentation requires Windows or macOS. Use --validate-only offline.')
    logging.basicConfig(level=logging.INFO, force=True, format='%(asctime)s %(levelname)s %(message)s', handlers=[logging.FileHandler(args.output_dir / 'process.log', encoding='utf-8')])
    events, ready, cancel = queue.Queue(), threading.Event(), threading.Event()
    result = {}
    if sys.platform == 'darwin':
        if args.artboard_rect is None and not args.manual_align:
            try:
                from macos_alignment import check_access
                check_access()
            except (ImportError, PermissionError) as exc:
                parser.error(f'Automatic alignment needs pyobjc-framework-ApplicationServices and Accessibility ({exc}). '
                             'Use --manual-align or --artboard-rect instead.')
        try:
            from macos_overlay import MacSwarmOverlay as SwarmOverlay
        except ImportError as exc:
            parser.error(f'Mac cursors need pyobjc-framework-ApplicationServices in this Python environment ({exc})')
    else:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except OSError:
            pass  # An embedding process may already have selected DPI awareness.
        from swarm_overlay import SwarmOverlay
    overlay = SwarmOverlay(events, ready, cancel, args.artboard_rect, args.agents, args.calibration_timeout)
    worker = threading.Thread(target=render, args=(args, prepared, units, events, ready, cancel, result, artwork))
    worker.start()
    try:
        overlay.run()
    finally:
        result['rectangle'] = overlay.rectangle
        cancel.set()
        ready.set()
        worker.join()  # Keep COM ownership alive until any in-flight operation finishes.
    report = result.get('report', {})
    report['total_seconds']=time.perf_counter()-started
    if sys.platform == 'win32':
        report['overlay_samples'] = overlay.samples
    report['artboard_screen_rect'] = overlay.rectangle
    (args.output_dir / 'process.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f"{report.get('status', 'failed')}: {args.output_dir}", flush=True)
    return {'complete':0,'review_required':2}.get(report.get('status'),1)


if __name__ == '__main__':
    raise SystemExit(main())
