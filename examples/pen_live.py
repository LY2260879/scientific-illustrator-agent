"""Shared live presentation and Windows desktop adapter. Only the native commit touches Illustrator artwork."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import math
import struct
import subprocess
import sys
import time

from PIL import Image, ImageDraw

from illustrator.com_client import jsx_literal
from pen_motion import NIB, gesture_frames, exit_motion
from swarm_alignment import map_artboard

LIVE_FPS = 48


def place_hand(tip, size):
    return tuple(round(p - n*s) for p, n, s in zip(tip, NIB, size))


def fit_view(width, height, hand_width):
    # Shift the paper left a little to leave the grip visible at the right edge.
    return (width+1.14*hand_width, height+.92*hand_width,
            width/2+.40*hand_width, height/2-.07*hand_width)


def same_viewport(before, current):
    # Illustrator 26 can trim a single scrollbar pixel after fitting the document.
    return before[:2] == current[:2] and all(abs(before[i]-current[i]) <= 1 for i in (2, 3))


def extend_ink(ink, points, color, width):
    """Supersample only the new portion. Round caps meet at the same nib coordinates."""
    if all(p == points[0] for p in points[1:]):
        return
    pad = math.ceil(width/2)+1
    xs, ys = zip(*points)
    left, top = max(0, min(xs)-pad), max(0, min(ys)-pad)
    right, bottom = min(ink.width, max(xs)+pad+1), min(ink.height, max(ys)+pad+1)
    if left >= right or top >= bottom:
        return
    scale = 4
    size = right-left, bottom-top
    mask = Image.new('L', (size[0]*scale, size[1]*scale))
    brush = ImageDraw.Draw(mask)
    local = [((x-left)*scale+2, (y-top)*scale+2) for x,y in points]
    thickness = max(1, round(scale*width))
    brush.line(local, 255, thickness, joint='curve')
    r = thickness//2
    for x, y in (local[0], local[-1]):
        brush.ellipse((x-r, y-r, x-r+thickness-1, y-r+thickness-1), fill=255)
    # Pillow's tuple fill keeps straight RGB even at low coverage. Blending an
    # opaque image through the mask instead updates all four DIB channels alike.
    coverage = mask.resize(size, Image.Resampling.BOX)
    if color[3] != 255:
        coverage = coverage.point(lambda v: round(v*color[3]/255))
    patch = Image.new('RGBA', size, color[:3]+(255,))
    ink.paste(patch, (left, top), coverage)


def configure_dpi():
    """Request physical screen coordinates before Win32 creates any windows."""
    if sys.platform != 'win32':
        raise RuntimeError('Real-time Pen Mode requires an interactive Windows desktop')
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return 'per-monitor-v2'
    except (AttributeError, OSError):
        pass
    try:
        status = ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return 'per-monitor' if not status else f'host setting (HRESULT 0x{status & 0xffffffff:08X})'
    except (AttributeError, OSError) as exc:
        return f'host setting ({exc})'


def _dpi_info(owner, request):
    user = ctypes.windll.user32
    result = dict(request=request, awareness='unknown', window_dpi=None)
    try:
        context = user.GetThreadDpiAwarenessContext
        context.restype = ctypes.c_void_p
        mode = user.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(context()))
        result['awareness'] = {0:'unaware', 1:'system', 2:'per-monitor'}.get(mode, 'unknown')
    except (AttributeError, OSError):
        pass
    try:
        result['window_dpi'] = user.GetDpiForWindow(ctypes.c_void_p(owner)) or None
    except (AttributeError, OSError):
        pass
    return result


def match_viewport(candidates, expected, dpi):
    """Only use a unique pixel match. A scale ratio cannot locate ruler offsets."""
    matches, observed = [], []
    if not all(math.isfinite(d) and d > 0 for d in expected):
        raise RuntimeError(f'Invalid Illustrator view dimensions: {expected}, DPI={dpi}')
    for hwnd, rect in candidates:
        size = rect[2]-rect[0], rect[3]-rect[1]
        if min(size) <= 0:
            continue
        ratios = tuple(round(d/e, 3) for d,e in zip(size, expected))
        observed.append(f'rect={rect} size={size} scale={ratios}')
        if max(abs(d-e) for d,e in zip(size, expected)) <= 3:
            matches.append((hwnd, rect))
    if len(matches) != 1:
        reason = 'Ambiguous' if matches else 'No matching'
        raise RuntimeError(f'{reason} Illustrator viewport. Expected pixels={expected}, '
                           f'visible OS_ViewContainer candidates={observed}, DPI={dpi}. '
                           'Use a single untiled document, hide rulers, check display scaling '
                           'and try the primary display at 100%.')
    return matches[0]


def fit_illustrator_view(client, scene, width):
    view = fit_view(scene['width'], scene['height'], width)
    raw = client.execute_jsx("""(function(size){
        var d=app.activeDocument,v=d.views[0],b=d.artboards[0].artboardRect;
        var r=v.bounds;
        v.zoom=v.zoom*Math.min((r[2]-r[0])/size[0],(r[1]-r[3])/size[1]);
        v.centerPoint=[b[0]+size[2],b[1]-size[3]];
        app.redraw();
        return b.join(',')+'|'+v.bounds.join(',')+'|'+v.zoom;
    })("""+jsx_literal(view)+");")
    board, bounds, zoom = raw.split('|')
    board = list(map(float, board.split(',')))
    bounds = list(map(float, bounds.split(',')))
    zoom = float(zoom)
    expected = ((bounds[2]-bounds[0])*zoom, (bounds[1]-bounds[3])*zoom)
    return board, bounds, zoom, expected


def _viewport(client, owner, scene, width, dpi):
    import win32gui as gui
    board, bounds, zoom, expected = fit_illustrator_view(client, scene, width)
    candidates = []

    def visit(hwnd, _):
        if gui.IsWindowVisible(hwnd) and gui.GetWindowText(hwnd) == 'OS_ViewContainer':
            rect = gui.GetWindowRect(hwnd)
            candidates.append((hwnd, rect))
        return True

    gui.EnumChildWindows(owner, visit, None)
    window, rect = match_viewport(candidates, expected, dpi)
    left, top, w, h = map_artboard(board, bounds, rect)
    return window, rect, (left-rect[0], top-rect[1], w, h), (zoom, bounds)


def commit_script(symbol, indices, view):
    # A change in view bounds detects pans even if the window has not moved.
    # renderArtwork already redraws at the end. Keep the shared renderer intact.
    return """(function(s,indices,zoom,bounds){
        var d=app.activeDocument;
        function drift(phase){
            var v=d.views[0], b=v.bounds, z=v.zoom;
            var changed=Math.abs(z/zoom-1)>0.000001;
            for(var i=0;i<4;i++)if(Math.abs(b[i]-bounds[i])*zoom>1)changed=true;
            return changed ? 'VIEW_CHANGED|'+phase+'|zoom='+z+'|bounds='+b.join(',') : '';
        }
        var error=drift('before');
        if(error)return error;
        d.selection=null;
        var result=s.draw(indices);
        if(result.indexOf('OK|')!==0)return result;
        return drift('after') || result;
    })("""+symbol+','+','.join(map(jsx_literal, (indices, *view)))+');'


@contextmanager
def _surface(owner, rect):
    """One click-through, no-focus window. Its top-down DIB is never in the AI."""
    import win32gui as gui
    from win32con import (WS_EX_LAYERED, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
                          WS_EX_TRANSPARENT, WS_POPUP, SW_SHOWNOACTIVATE)
    x, y, right, bottom = rect
    size = w, h = right-x, bottom-y
    flags = WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT
    hwnd = gui.CreateWindowEx(flags, 'Static', 'Pen Mode', WS_POPUP, x, y, w, h, owner, 0, 0, None)
    dc = bitmap = old = None
    try:
        dc = gui.CreateCompatibleDC(0)
        header = struct.pack('<IiiHHIIiiII', 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        create = ctypes.windll.gdi32.CreateDIBSection
        create.restype = ctypes.c_void_p
        create.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint,
                           ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_uint]
        bitmap = create(dc, header, 0, ctypes.byref(bits), None, 0)
        if not bitmap:
            raise ctypes.WinError()
        old = gui.SelectObject(dc, bitmap)

        def stage(image):
            if image.size != size:
                raise ValueError('Unexpected overlay dimensions')
            # The DIB holds premultiplied BGRA. Staging alone does not change
            # the window's last published pixels.
            ctypes.memmove(bits, image.tobytes('raw', 'BGRA'), 4*w*h)

        def publish():
            gui.UpdateLayeredWindow(hwnd, 0, (x, y), size, dc, (0, 0), 0, (0, 0, 255, 1), 2)
            gui.PumpWaitingMessages()

        stage(Image.new('RGBA', size))
        publish()
        gui.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        yield stage, publish
    finally:
        if old:
            gui.SelectObject(dc, old)
        if bitmap:
            gui.DeleteObject(bitmap)
        if dc:
            gui.DeleteDC(dc)
        if gui.IsWindow(hwnd):
            gui.DestroyWindow(hwnd)


@contextmanager
def _record(ffmpeg, output, rect, guard):
    """Capture the visible viewport in real time, without microphone or playback rendering."""
    if output is None:
        yield
        return
    x, y, right, bottom = rect
    w, h = (right-x)//2*2, (bottom-y)//2*2
    partial = output.with_suffix('.partial.mp4')
    command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-n', '-f', 'gdigrab',
               '-framerate', '30', '-draw_mouse', '0', '-offset_x', str(x), '-offset_y', str(y),
               '-video_size', f'{w}x{h}', '-i', 'desktop', '-an', '-c:v', 'libx264',
               '-preset', 'veryfast', '-crf', '15', '-pix_fmt', 'yuv420p',
               '-movflags', '+faststart', str(partial)]
    guard()
    with subprocess.Popen(command, stdin=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as encoder:
        try:
            for _ in range(11):
                time.sleep(.05)
                guard()
            if encoder.poll() is not None:
                raise RuntimeError('Could not start viewport recording')
            yield
        finally:
            if encoder.poll() is None:
                try:
                    encoder.communicate(b'q\n', timeout=10)
                except subprocess.TimeoutExpired:
                    encoder.terminate()
                    encoder.wait()
    if encoder.returncode or not partial.is_file() or not partial.stat().st_size:
        raise RuntimeError('Viewport recording failed')
    partial.rename(output)


class Grip:
    """Cache the historical hand at slight, nib-centred lift angles only."""

    def __init__(self, sprite, width):
        with Image.open(sprite) as raw:
            self.size = width, max(1, round(width*raw.height/raw.width))
            hand = raw.resize(self.size, Image.Resampling.LANCZOS)
        self.pad = math.ceil(width*.06)
        padded = Image.new('RGBA', tuple(n+2*self.pad for n in self.size))
        padded.paste(hand, (self.pad, self.pad))
        pivot = tuple(self.pad+n*d for n, d in zip(NIB, self.size))
        self.poses = []
        for i in range(17):
            pose = padded.rotate(2.4*i/16, Image.Resampling.BICUBIC, center=pivot)
            mask = pose.getchannel('A')
            pose.putalpha(255)
            self.poses.append((pose, mask))

    def paint(self, image, tip, lift=0., opacity=8):
        pose, mask = self.poses[round(16*lift)]
        if opacity < 8:
            mask = mask.point(lambda v: round(v*opacity/8))
        origin = tuple(x-self.pad for x in place_hand(tip, self.size))
        image.paste(pose, origin, mask)


def run_live(client, scene, plan, symbol, sprite, width, ffmpeg=None, output=None, base=(),
             dpi_request='host setting'):
    import pywintypes
    import win32api
    import win32gui as gui
    from swarm_draw import illustrator_window

    owner = illustrator_window()
    try:
        gui.SetForegroundWindow(owner)
    except pywintypes.error:
        pass
    client.execute_jsx('app.activeDocument.activate(); "activated";')
    time.sleep(.5)
    dpi = _dpi_info(owner, dpi_request)
    window, rect, paper, view = _viewport(client, owner, scene, width, dpi)
    def guard():
        if (gui.GetForegroundWindow() != owner or not gui.IsWindowVisible(window)
                or not same_viewport(rect, gui.GetWindowRect(window))):
            raise InterruptedError(f'Keep Illustrator active and stationary. Foreground matches: '
                                   f'{gui.GetForegroundWindow() == owner}, canvas visible: '
                                   f'{gui.IsWindowVisible(window)}, viewport {rect} -> {gui.GetWindowRect(window)}')
        if win32api.GetAsyncKeyState(27) & 0x8001:
            raise InterruptedError('Pen Mode cancelled')

    win32api.GetAsyncKeyState(27)
    return present(client, scene, plan, symbol, sprite, width, base, rect, paper, view, dpi,
                   guard, _surface(owner, rect), _record(ffmpeg, output, rect, guard), bool(output))


def present(client, scene, plan, symbol, sprite, width, base, rect, paper, view, dpi,
            guard, overlay, recording, hold):
    """Both platforms use the same grip, motion, native commits and verified handoff."""
    size = (rect[2]-rect[0], rect[3]-rect[1])
    sx, sy = paper[2]/scene['width'], paper[3]/scene['height']

    def pixel(p):
        return (round(paper[0]+p[0]*sx), round(paper[1]+p[1]*sy))

    hand = Grip(sprite, max(1, round(width*sx)))

    warnings, commits, clears = [], [], []
    texts = sum(scene['items'][i]['kind']=='text' for i in base)

    def commit(indices, done):
        guard()
        before = time.perf_counter()
        result = client.execute_jsx(commit_script(symbol, indices, view))
        commits.append(round(time.perf_counter()-before, 4))
        if result.startswith('VIEW_CHANGED|'):
            raise InterruptedError(f'Illustrator view changed at object {done}: {result}. '
                                   f'Initial zoom and bounds={view}. Keep zoom and pan fixed.')
        if not result.startswith(f'OK|{done}|{texts}|'):
            raise RuntimeError(result)
        if result.split('|',3)[3]:
            warnings.append(result.split('|',3)[3])

    if base:
        commit(base, len(base))
    guard()
    with overlay as (stage, publish), recording:
        ink = Image.new('RGBA', size)

        def prepare(tip, opacity=8, lift=0.):
            guard()
            surface = ink.copy()
            hand.paint(surface, pixel(tip), lift, opacity)
            stage(surface)

        start = time.perf_counter()
        prepare(plan[0]['previous'])
        publish()
        for done, mark in enumerate(plan, len(base)+1):
            item = scene['items'][mark['index']]
            texts += item['kind']=='text'
            color = tuple(mark['rgb'])+(255,)
            weight = max(1, mark['width']*sx)
            deadline = time.perf_counter()
            for frame in gesture_frames(mark):
                if mark['width'] and frame['phase'] != 'lift':
                    extend_ink(ink, [pixel(p) for p in frame['vertices']], color, weight)
                prepare(frame['tip'], lift=frame.get('lift', 0.))
                publish()
                if frame['phase'] == 'commit':
                    # Use the final frame's time budget to prepare the identical
                    # grip without ink. Leave the last stroke on screen until OK.
                    ink.paste((0, 0, 0, 0), (0, 0, *size))
                    prepare(frame['tip'])
                # Do not burst through several positions after a slow desktop refresh.
                now = time.perf_counter()
                deadline = max(deadline+1/LIVE_FPS, now)
                delay = deadline-now
                if delay > 0:
                    time.sleep(delay)
            commit([mark['index']], done)
            clearing = time.perf_counter()
            guard()
            publish()
            clears.append(round(time.perf_counter()-clearing, 4))
            print(f'{done}/{len(scene["items"])} {item["id"]}', flush=True)
        for i, (x, y, _) in enumerate(exit_motion(frame['tip'], width), 1):
            prepare((x, y), 8-i)
            publish()
            time.sleep(1/24)
        elapsed = time.perf_counter()-start
        if hold:
            for _ in range(20):
                guard()
                time.sleep(.05)
    return dict(live_elapsed_seconds=round(elapsed, 2), commit_seconds=commits,
                clear_seconds=clears, dpi=dpi, view_zoom=view[0], view_bounds=view[1],
                viewport_size=size, artboard_in_view=paper, hand_size=hand.size, warnings=warnings)
