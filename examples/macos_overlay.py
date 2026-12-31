"""Optional AppKit surface for swarm_draw. All window events stay local."""
from __future__ import annotations

from functools import lru_cache
import math
import os
import subprocess
import time
from types import SimpleNamespace

import AppKit as ak
import Quartz as cg
import objc

from swarm_overlay import SwarmOverlay, perimeter


@lru_cache(maxsize=64)
def _color(value):
    if value == 'white':
        return ak.NSColor.whiteColor()
    rgb = bytes.fromhex(value.lstrip('#'))
    return ak.NSColor.colorWithSRGBRed_green_blue_alpha_(*(v / 255 for v in rgb), 1.0)


def _paint(path, fill='', outline='', width=1, dash=None, **unused):
    if fill:
        _color(fill).setFill()
        path.fill()
    if outline:
        _color(outline).setStroke()
        path.setLineWidth_(width)
        if dash:
            path.setLineDash_count_phase_(dash, len(dash), 0)
        path.stroke()


def _poly(coords):
    path = ak.NSBezierPath.bezierPath()
    path.moveToPoint_(coords[:2])
    for i in range(2, len(coords), 2):
        path.lineToPoint_(coords[i:i+2])
    return path


class _Canvas:
    """The drawing operations used by the shared cursor and progress HUD."""

    def create_rectangle(self, x, y, right, bottom, **style):
        rect = ((x, y), (right - x, bottom - y))
        _paint(ak.NSBezierPath.bezierPathWithRect_(rect), **style)

    def create_oval(self, x, y, right, bottom, **style):
        rect = ((x, y), (right - x, bottom - y))
        _paint(ak.NSBezierPath.bezierPathWithOvalInRect_(rect), **style)

    def create_polygon(self, *coords, **style):
        path = _poly(coords)
        path.closePath()
        _paint(path, **style)

    def create_line(self, *coords, fill, width, **unused):
        _paint(_poly(coords), outline=fill, width=width)

    def create_text(self, x, y, text, fill, font, anchor='center', **unused):
        face = ak.NSFont.boldSystemFontOfSize_ if 'bold' in font else ak.NSFont.systemFontOfSize_
        attrs = {ak.NSFontAttributeName: face(font[1]+2), ak.NSForegroundColorAttributeName: _color(fill)}
        label = ak.NSString.stringWithString_(text)
        width, height = label.sizeWithAttributes_(attrs)
        label.drawAtPoint_withAttributes_((x if anchor == 'w' else x-width/2, y-height/2), attrs)


def _label_sweep(job, item, width, height):
    """Animate along the label direction without changing the rendered object."""
    if item['kind'] != 'text':
        return job
    x, y, right, bottom = job['bounds']
    cx, cy = (x+right)/2, (y+bottom)/2
    angle = math.radians(item.get('rotation', 0))
    dx, dy = math.cos(angle), -math.sin(angle)
    half = min((right-x)*width/max(1e-9, abs(dx)), (bottom-y)*height/max(1e-9, abs(dy)))/2
    return dict(job, trace=[[cx+s*dx/width, cy+s*dy/height] for s in (-half, half)])


def _preview_job(job, scene):
    """Use the native planner's individual strokes, including each label's own box."""
    if scene is None:
        return job
    items, width, height = scene['items'], scene['width'], scene['height']
    if not job.get('strokes'):
        return _label_sweep(job, items[job['indices'][-1]], width, height)
    from layout.artwork import item_bounds
    strokes = []
    for index, trace in zip(job['indices'], job['strokes']):
        item = items[index]
        if item['kind'] == 'text':
            label = {'bounds': item_bounds(item, width, height)}
            trace = _label_sweep(label, item, width, height)['trace']
        strokes.append(trace)
    return dict(job, strokes=strokes, trace=strokes[0])


def presentation_waves(waves, scene):
    """Prepare marker timings and pen-up destinations without changing JSX jobs."""
    previews = []
    previous = {}
    for number, wave in enumerate(waves):
        jobs = []
        for job in wave:
            if 'agent' not in job:  # Execution-only jobs have no presentation cursor.
                continue
            job = _preview_job(job, scene)
            agent, trace = job['agent'], job.get('trace')
            if trace:
                start = trace[0]
                length = sum(math.dist(a, b) for path in job.get('strokes') or [trace]
                             for a, b in zip(path, path[1:]))
            else:
                box = job['bounds']
                start = perimeter(box, 0)
                length = 2 * (box[2] - box[0] + box[3] - box[1])
            # Stagger lanes deterministically. Long contours use more of the wave.
            phase = (agent * .618034 + number * .381966) % 1
            arrival = .12 + .16 * phase
            finish = .68 + .16 * phase + .16 * length / (.12 + length)
            jobs.append(dict(job, timing=(arrival, finish)))
            if agent in previous:
                prior = previous[agent]
                if prior.get('strokes'):
                    end = prior['strokes'][-1][-1]
                else:
                    end = prior['trace'][-1] if prior.get('trace') else perimeter(prior['bounds'], .98)
                distance = math.dist(end, start)
                prior['destination'] = start
                prior['glide_seconds'] = .18 + .30 * distance / (.12 + distance)
        previews.append(jobs)
        previous = {job['agent']: job for job in jobs}
    return previews


def _intersect(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    w = min(a[0]+a[2], b[0]+b[2]) - x
    h = min(a[1]+a[3], b[1]+b[3]) - y
    return (x, y, w, h) if w > 0 and h > 0 else None


def _surface(windows, owner, rectangle, measured=None):
    """WindowServer reports front first. Read only IDs and geometry, never pixels or titles."""
    above = []
    for info in windows:
        pid = info.get('kCGWindowOwnerPID')
        # Higher levels already occlude this normal-level window. Some are
        # transparent system surfaces spanning the entire display.
        if pid == os.getpid() or info.get('kCGWindowLayer') != 0 or info.get('kCGWindowAlpha', 1) <= 0:
            continue
        b = info['kCGWindowBounds']
        box = tuple(b[k] for k in ('X', 'Y', 'Width', 'Height'))
        if pid == owner and min(box[2:]) >= 80:
            display = rectangle
            if measured and rectangle:
                # A translation preserves the viewport. A resize may also
                # change zoom, so wait for Illustrator to confirm that mapping.
                if tuple(measured[2:]) != box[2:]:
                    above.append(box)
                    continue
                display = (rectangle[0] + box[0] - measured[0],
                           rectangle[1] + box[1] - measured[1], *rectangle[2:])
            if display is None or _intersect(box, display) == tuple(display):
                blockers = [area for other in above if (area := _intersect(box, other))]
                return info['kCGWindowNumber'], box, blockers, display
        above.append(box)
    return None


class SIAPresentationWindow(ak.NSWindow):
    def canBecomeKeyWindow(self):
        return True


class SIAPresentationView(ak.NSView):
    def isFlipped(self):
        return True

    def isOpaque(self):
        return False

    def drawRect_(self, rect):
        # Explicitly erase the previous frame, including the old name tags.
        if self.overlay is None:
            return
        try:
            ak.NSRectFillUsingOperation(rect, ak.NSCompositingOperationClear)
            self.overlay.paint()
        except Exception as exc:
            # Do not let Python exceptions escape a native drawing callback.
            self.overlay.paint_error = exc
            self.overlay.close()


class MacSwarmOverlay(SwarmOverlay):
    """A click-through window in logical points, with optional drag calibration."""

    outline_traces = False
    measured_window = None

    def setup_window(self):
        self.app = ak.NSApplication.sharedApplication()
        self.app.setActivationPolicy_(ak.NSApplicationActivationPolicyAccessory)
        self.app.finishLaunching()
        frame = ak.NSScreen.screens()[0].frame()
        self.screen = (0, 0, *frame.size)
        self.showing = False
        self.workspace = ak.NSWorkspace.sharedWorkspace()
        if self.rectangle:
            x, y, w, h = self.rectangle
            if min(x, y) < 0 or x+w > frame.size.width or y+h > frame.size.height:
                raise ValueError('Specify an artboard within the primary display in logical points')
        self.window = SIAPresentationWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, ak.NSWindowStyleMaskBorderless, ak.NSBackingStoreBuffered, False)
        self.window.setReleasedWhenClosed_(False)
        self.surface = None
        self.window.setLevel_(ak.NSNormalWindowLevel)
        self.window.setCollectionBehavior_(ak.NSWindowCollectionBehaviorMoveToActiveSpace |
                                           ak.NSWindowCollectionBehaviorFullScreenAuxiliary)
        self.window.setOpaque_(False)
        self.window.setHasShadow_(False)
        self.window.setBackgroundColor_(ak.NSColor.clearColor())
        self.window.setIgnoresMouseEvents_(True)
        self.view = SIAPresentationView.alloc().initWithFrame_(self.window.contentView().bounds())
        self.view.overlay = self
        self.window.setContentView_(self.view)
        self.canvas = _Canvas()
        self.drag_end = None
        self.closed = False
        self.first_show = True
        self.paint_error = None

    def show_owner(self):
        # Activate only at the start. Never steal focus back after a user switches apps.
        subprocess.run(['osascript', '-e', 'tell application id "com.adobe.illustrator" to activate'],
                       check=True, timeout=10)
        owners = [app.processIdentifier() for app in self.workspace.runningApplications()
                  if (app.bundleIdentifier() or '').lower() == 'com.adobe.illustrator']
        if len(owners) != 1:
            raise RuntimeError('Cannot bind the presentation to a unique Illustrator process')
        self.illustrator_pid = owners[0]
        self.showing = True

    def set_calibration(self, active):
        self.window.setIgnoresMouseEvents_(not active)
        self.drag_end = None

    def draw_cursor(self, job, now):
        if 'timing' not in job:
            return super().draw_cursor(job, now)
        arrival, finish = job['timing']
        elapsed = max(0, now - self.wave_start)
        phase = elapsed / self.wave_seconds
        # Returning lanes continue from the last painted position. Give new
        # cursors extra time to cross the board from the initial row.
        delay = 0
        if job['agent'] not in self.origins:
            delay = (arrival - .12) / 2
            arrival += .12
        travel = min(1, max(0, (phase - delay) / (arrival - delay)))
        stroke = min(1, max(0, (phase - arrival) / (finish - arrival)))
        # Keep the finished trace visible while Illustrator commits. Only the
        # marker approaches the next start, even if the write takes longer.
        glide = 0
        if phase > finish and 'destination' in job:
            t = (elapsed - finish * self.wave_seconds) / job['glide_seconds']
            glide = t*t / (1 + t*t)
        # The shared presenter uses 20% of each stroke for travel. Map the
        # first approach to the staggered Mac arrival, then follow every part.
        progress = None
        if job.get('strokes'):
            count = len(job['strokes'])
            part = count * stroke
            progress = (.2 * travel + .8 * part) / count if part < 1 else stroke
        elif 'index' in job and self.wave is not None:
            visited = self.samples[self.wave]['visited']
            if job['index'] not in visited:
                visited.append(job['index'])
        self._draw_stroke(job, travel, stroke, glide, wave_progress=progress)

    def draw_marker(self, worker, color, x, y, compact):
        # Keep labels on the board even when a lane reaches the bottom right.
        self.canvas.create_polygon(x, y, x+3, y+16, x+7, y+11, x+12, y+17,
                                   x+15, y+15, x+10, y+9, x+16, y+7,
                                   fill=color, outline='white', width=1.2)
        if not compact:
            left, top, w, h = self.rectangle
            tx = max(left, x-56) if x+68 > left+w else x+15
            ty = max(top, y-19) if y+31 > top+h else y+16
            self.canvas.create_rectangle(tx, ty, tx+52, ty+15, fill=color)
            self.canvas.create_text(tx+26, ty+7.5, text=f'DRAW {worker + 1:02d}',
                                    fill='#0f172a', font=('system', 7, 'bold'))

    def paint(self):
        if not self.surface:
            return
        # All point, trace and HUD calculations share the same live rectangle.
        # Never feed incremental movement back into the worker's measurement.
        original = self.rectangle
        try:
            _, bounds, blockers, self.rectangle = self.surface
            self._paint_surface(bounds, blockers)
        finally:
            self.rectangle = original

    def _paint_surface(self, bounds, blockers):
        ak.NSRectClip(ak.NSMakeRect(*bounds))
        for box in blockers:
            mask = ak.NSBezierPath.bezierPathWithRect_(ak.NSMakeRect(*bounds))
            mask.appendBezierPathWithRect_(ak.NSMakeRect(*box))
            mask.setWindingRule_(ak.NSEvenOddWindingRule)
            mask.addClip()
        if self.calibrating:
            ak.NSColor.colorWithWhite_alpha_(0.05, 0.25).setFill()
            ak.NSRectFill(self.view.bounds())
            if self.drag_start and self.drag_end:
                x, y = self.drag_start
                u, v = self.drag_end
                self.canvas.create_rectangle(min(x,u), min(y,v), max(x,u), max(y,v),
                                             outline='#38bdf8', width=3)
        elif self.rectangle:
            ak.NSGraphicsContext.saveGraphicsState()
            try:
                ak.NSRectClip(ak.NSMakeRect(*self.rectangle))
                now = time.perf_counter()
                for job in self.jobs:
                    self.draw_cursor(job, now)
            finally:
                ak.NSGraphicsContext.restoreGraphicsState()
        self.draw_hud()

    def handle(self, event):
        kind = event.type()
        if kind == ak.NSEventTypeKeyDown and event.keyCode() == 53:
            self.close()
        elif self.calibrating and kind in (ak.NSEventTypeLeftMouseDown, ak.NSEventTypeLeftMouseDragged,
                                           ak.NSEventTypeLeftMouseUp):
            x, y = self.view.convertPoint_fromView_(event.locationInWindow(), None)
            point = SimpleNamespace(x_root=round(x), y_root=round(y))
            if kind == ak.NSEventTypeLeftMouseDown:
                self.start_drag(point)
            elif kind == ak.NSEventTypeLeftMouseDragged:
                self.drag_end = (x, y)
            else:
                self.end_drag(point)
        else:
            self.app.sendEvent_(event)

    def tick(self):
        self.receive()
        if self.deadline and time.perf_counter() >= self.deadline:
            self.close()
        elif self.showing:
            front = self.workspace.frontmostApplication()
            surface = None
            if ((self.rectangle or self.calibrating) and front
                    and front.processIdentifier() in (os.getpid(), self.illustrator_pid)):
                windows = cg.CGWindowListCopyWindowInfo(cg.kCGWindowListOptionOnScreenOnly |
                                                        cg.kCGWindowListExcludeDesktopElements, 0)
                surface = _surface(windows or [], self.illustrator_pid, self.rectangle, self.measured_window)
                if surface and self.measured_window and _intersect(self.screen, surface[3]) != surface[3]:
                    surface = None
            if self.jobs and self.wave is not None:
                sample = self.samples[self.wave]
                sample['frames'] += 1
                sample['visible_frames'] += int(surface is not None)
            previous, self.surface = self.surface, surface
            if not surface:
                if self.window.isVisible():
                    self.window.orderOut_(None)
                return
            # Restoring a full-screen view can raise the same Illustrator
            # window above us without changing its ID or our visibility.
            ids = [entry['kCGWindowNumber'] for entry in windows]
            above = self.window.windowNumber() in ids[:ids.index(surface[0])]
            if not above or not previous or previous[0] != surface[0]:
                # Stay immediately above Illustrator, never above unrelated windows.
                self.window.orderWindow_relativeTo_(ak.NSWindowAbove, surface[0])
                if self.first_show:
                    self.first_show = False
                    self.window.makeKeyWindow()
                    self.app.activateIgnoringOtherApps_(True)
            self.view.setNeedsDisplay_(True)
            self.window.displayIfNeeded()

    def close(self):
        if not self.finished:
            self.cancel.set()
        self.ready.set()
        self.closed = True

    def run(self):
        try:
            while not self.closed:
                with objc.autorelease_pool():
                    event = self.app.nextEventMatchingMask_untilDate_inMode_dequeue_(
                        ak.NSEventMaskAny, ak.NSDate.dateWithTimeIntervalSinceNow_(.016),
                        ak.NSDefaultRunLoopMode, True)
                    if event:
                        self.handle(event)
                    if not self.closed:
                        self.tick()
            if self.paint_error is not None:
                raise self.paint_error
        finally:
            self.view.overlay = None
            self.window.close()
