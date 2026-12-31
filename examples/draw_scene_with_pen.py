"""Draw an Artwork scene in Illustrator with a single onscreen cartoon hand."""
from __future__ import annotations

import argparse
from contextlib import suppress
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from PIL import Image, ImageDraw

from progressive_svg import export_png
from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from layout.occlusion import compile_spatial
from renderer.reference_checks import compare_reference
from artwork_recovery import _SnapshotDocument
from pen_motion import FPS, NIB, exit_motion, gesture_frames, pen_plan
from swarm_primitives import initialize_scene, validate_scene, verify_scene

ASSETS = Path(__file__).with_name('assets')
SPRITE = ASSETS / 'cartoon_stylus.png'


def capture_stages(client, scene, counts, folder, frames, plan):
    """Verify a disposable saved copy. Export backwards, off the live drawing clock."""
    path = frames/'readback.ai'
    shutil.copyfile(folder/'drawing.ai', path)
    key = 'PenReadback'+uuid.uuid4().hex
    symbol = '$.global['+jsx_literal(key)+']'
    client.execute_jsx("""(function(path,key){
        var original=app.activeDocument, copy=app.open(new File(path));
        if(copy===original)throw Error('Expected an independent document');
        $.global[key]=copy;
        return 'opened';
    })("""+jsx_literal(path.as_posix())+','+jsx_literal(key)+');')
    copy = _SnapshotDocument(client, key)
    try:
        if verify_scene(copy, scene) != counts:
            raise RuntimeError('Reopened artwork differs from verified original')
        if not plan:
            return
        script = """(function(batch){
            var doc=app.activeDocument, b=doc.artboards[0].artboardRect;
            var paint=new ExportOptionsPNG24();
            paint.antiAliasing=true;paint.artBoardClipping=true;paint.transparency=false;
            paint.horizontalScale=paint.verticalScale=Math.min(300,160000/Math.max(b[2]-b[0],b[1]-b[3]));
            for(var i=0;i<batch.length;i++){
                var slot=doc.pageItems.getByName(batch[i][0]);
                doc.exportFile(new File(batch[i][1]),ExportType.PNG24,paint);
                slot.hidden=true;
            }
            return 'captured';
        })"""
        def native_root(mark):
            item=scene['items'][mark['index']]
            if item['kind']=='arrow' and item.get('dash') and counts['arrow_backends'][item['id']]=='geometric_arrows':
                return 'SCI_ARROW_'+item['id']
            return ('SCI_TEXT_' if item['kind']=='text' else 'SCI_PATH_')+item['id']
        jobs = [[native_root(mark), (frames/f'stage-{i:02}.png').as_posix()]
                for i, mark in enumerate(plan, 1)]
        jobs.reverse()
        for i in range(0, len(jobs), 12):
            copy.execute_jsx(script+'('+jsx_literal(jobs[i:i+12])+');')
    finally:
        if client.available:
            client.execute_jsx('(function(){var d='+symbol+'; if(d){d.close(SaveOptions.DONOTSAVECHANGES);'
                               'delete '+symbol+';} return "closed";})();', owned_document=False)


def replay_canvas(size, hand_width):
    """Leave room for the grip when following an artboard edge or corner."""
    margin = max(2, round(hand_width/2))
    canvas = Image.new('RGB', (size[0]+2*margin, size[1]+2*margin), '#303339')
    ImageDraw.Draw(canvas).rectangle((margin+2, margin+3, margin+size[0]+2,
                                      margin+size[1]+3), fill='#202329')
    return canvas, margin


def make_replay(scene, folder, ffmpeg, frames, plan, width):
    with Image.open(frames/'stage-01.png') as first:
        size=first.size
    sx,sy=size[0]/scene['width'],size[1]/scene['height']
    with Image.open(SPRITE) as source:
        hand=source.resize((max(1,round(width*sx)),max(1,round(width*source.height/source.width*sy))),
                           Image.Resampling.LANCZOS)
    canvas, margin = replay_canvas(size, hand.width)

    def pixel(point):
        return (round(point[0]*sx),round(point[1]*sy))

    def write_frame(base, tip=None, opacity=1.):
        nonlocal count
        frame = canvas.copy()
        frame.paste(base, (margin, margin))
        if tip is not None:
            x,y = pixel(tip)
            sprite = hand
            if opacity < 1:
                sprite = hand.copy()
                sprite.putalpha(hand.getchannel('A').point(lambda value: round(value*opacity)))
            origin = (margin+x-round(hand.width*NIB[0]), margin+y-round(hand.height*NIB[1]))
            frame.paste(sprite,origin,sprite)
        encoder.stdin.write(frame.tobytes())
        count += 1

    count = 0
    base = Image.new('RGB',size,'white')
    command = [ffmpeg,'-hide_banner','-loglevel','error','-n','-f','rawvideo',
               '-pix_fmt','rgb24','-s',f'{canvas.width}x{canvas.height}','-r',str(FPS),'-i','pipe:0',
               '-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-c:v','libx264','-pix_fmt','yuv420p',
               '-movflags','+faststart',str(folder/'single-pen.mp4')]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        write_frame(base)
        write_frame(base, plan[0]['previous'])
        for done,mark in enumerate(plan,1):
            for frame in gesture_frames(mark):
                if frame['phase'] == 'commit':
                    base.close()
                    with Image.open(frames/f'stage-{done:02}.png') as stage:
                        base = stage.convert('RGB')
                elif mark['width'] and frame['phase'] == 'draw':
                    ImageDraw.Draw(base).line([pixel(p) for p in frame['vertices']], fill=tuple(mark['rgb']),
                                              width=max(1,round(mark['width']*sx)),joint='curve')
                write_frame(base,frame['tip'])
        for x,y,opacity in exit_motion(frame['tip'],width):
            write_frame(base,(x,y),opacity)
        for _ in range(2*FPS):
            write_frame(base)
        base.close()
    if encoder.returncode:
        raise subprocess.CalledProcessError(encoder.returncode,command)
    return count-2*FPS


def document_hand(client, key, symbol, plan, scene, folder, width):
    with Image.open(SPRITE) as asset:
        height = width*asset.height/asset.width
    exit_path = exit_motion(plan[-1]['strokes'][-1]['steps'][-1][-1],width)
    warnings = []
    script=(ASSETS/'scene_cartoon_hand.jsx').read_text(encoding='utf-8')
    args=map(jsx_literal,(key,SPRITE.as_posix(),width,height,plan[0]['previous'],NIB))
    client.execute_jsx(script+'('+','.join(args)+');')
    started=time.monotonic()
    texts=0
    stages={min(2,len(plan)):'early',len(plan)//2+1:'middle',len(plan):'late'}
    for done,mark in enumerate(plan,1):
        item=scene['items'][mark['index']]
        texts+=item['kind']=='text'
        preview=(folder/f'hand-{stages[done]}.png').as_posix() if done in stages else None
        # Yield to the desktop message loop even during a long stroke.
        motion = list(gesture_frames(mark))
        for offset in range(0, len(motion), 16):
            batch = motion[offset:offset+16]
            args = map(jsx_literal,(mark['index'],mark['rgb'],mark['width'],batch,preview,FPS))
            result = client.execute_jsx(symbol+'.penGesture('+','.join(args)+');')
            if batch[-1]['phase'] != 'commit' and result != 'continue':
                raise RuntimeError(result)
        if not result.startswith(f'OK|{done}|{texts}|'):
            raise RuntimeError(result)
        warning=result.split('|',3)[3]
        if warning:
            warnings.append(warning)
        print(f'{done}/{len(plan)} {item["id"]}',flush=True)
    client.execute_jsx(symbol+f'.penFinish({jsx_literal(exit_path)},{FPS});')
    elapsed=round(time.monotonic()-started,2)
    return dict(live_elapsed_seconds=elapsed, warnings=warnings)


def draw(scene, folder, seconds, reference=None, *, live_only=False, record_live=False,
         base_items=0, hand_scale=None):
    scene=compile_spatial(scene)
    validate_scene(scene)
    ffmpeg=shutil.which('ffmpeg')
    live = live_only or record_live
    if not live and (base_items or hand_scale is not None):
        raise ValueError('Base items and hand scale are for --live-only or --record-live')
    if hand_scale is not None and not .10 <= hand_scale <= .4:
        raise ValueError('Hand scale must be 0.10 to 0.40 of the artboard width')
    if not ffmpeg and (record_live or not live):
        raise RuntimeError('FFmpeg is required to produce video. Use --live-only for display only.')
    fps = FPS
    if live:
        from pen_live import LIVE_FPS
        fps = LIVE_FPS
        if sys.platform == 'darwin':
            from macos_pen import prepare_desktop, run_live
            dpi_request = prepare_desktop(record_live)
        else:
            from pen_live import configure_dpi, run_live
            dpi_request = configure_dpi()
    key='SinglePen'+uuid.uuid4().hex
    symbol='$.global['+jsx_literal(key)+']'
    width=min(scene['width']*(hand_scale or .29),scene['height']*.51)
    plan = pen_plan(scene, seconds, width, fps, base_items)
    order = list(scene.get('stack_order', range(len(scene['items']))))
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='illustrator-pen-',dir=folder) as temp:
        frames=Path(temp)
        with GuardedIllustratorClient(timeout=max(60,seconds+30)) as client:
            version=client.get_version()
            client.create_document(scene['width'],scene['height'])
            client.lock_active_document()
            try:
                initialize_scene(client,scene,key,fresh=True,locked=True)
                if live:
                    info = run_live(client, scene, plan, symbol, SPRITE, width, ffmpeg,
                                    folder/'live-pen.mp4' if record_live else None, order[:base_items],
                                    dpi_request=dpi_request)
                else:
                    info = document_hand(client, key, symbol, plan, scene, folder, width)
                from swarm_primitives import finish_scene
                finish_scene(client,key)
                counts=verify_scene(client,scene)
                client.save_document(folder/'drawing.ai')
                export_png(client,folder/'final.png',scale=200)
                print('Verifying saved copy',flush=True)
                capture_stages(client,scene,counts,folder,frames,None if live else plan)
            finally:
                if client.available:
                    with suppress(Exception):
                        client.execute_jsx('var s='+symbol+'; if(s){if(s.releasePen)s.releasePen();'
                                           'if(s.releaseArrows)s.releaseArrows();delete '+symbol+';} "released";',owned_document=False)
                    client.release_active_document()
        probes=compare_reference(scene,folder/'final.png',reference) if reference else []
        if any(not result['passed'] for result in probes):
            raise ValueError('Final Illustrator PNG differs at a reference probe')
        count=None if live else make_replay(scene,folder,ffmpeg,frames,plan,width)
    report=dict(illustrator=version,objects=len(order),verified_occlusions=len(scene.get('occlusions',[])),
                order=[scene['items'][index]['id'] for index in order], base_items=base_items,
                saved_copy_verified=True,requested_seconds=seconds,
                travel_frames=sum(len(s['approach']) for m in plan for s in m['strokes']),
                stroke_frames=sum(len(s['steps']) for m in plan for s in m['strokes']),
                presentation='desktop_overlay' if live else 'document_hand',
                video='viewport_capture' if record_live else (None if live else 'stage_replay'),
                fps=fps,animation_frames=count,recording_fps=30 if record_live else None,
                replay_seconds=None if live else round(count/FPS+2,2),
                reference_probes=probes,**info,**counts)
    (folder/'process.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene',type=Path)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--reference',type=Path)
    parser.add_argument('--seconds',type=float,default=9)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--live-only',action='store_true',help='Show the real-time hand without recording or replay')
    modes.add_argument('--record-live',action='store_true',help='Record the visible Illustrator canvas region to live-pen.mp4')
    parser.add_argument('--base-items', type=int, default=0, help='Draw the first N stacked objects before the live hand enters')
    parser.add_argument('--hand-scale', type=float, help='Live hand width as a fraction of the artboard (0.10 to 0.40)')
    args=parser.parse_args()
    if not math.isfinite(args.seconds) or not 3<=args.seconds<=120:
        parser.error('--seconds must be in 3..120')
    scene=json.loads(args.scene.read_text(encoding='utf-8-sig'))
    print(json.dumps(draw(scene,args.output_dir,args.seconds,args.reference,live_only=args.live_only,
                          record_live=args.record_live,base_items=args.base_items,
                          hand_scale=args.hand_scale),ensure_ascii=False))


if __name__=='__main__':
    main()
