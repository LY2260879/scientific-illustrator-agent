"""Fixed, click-through AppKit surface for the shared live Pen Mode."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
import subprocess
import time

import AppKit as ak
import ApplicationServices as ax
import objc
import Quartz as cg

from macos_alignment import MacCanvas, _viewport, check_access
from macos_overlay import _intersect, _surface
from pen_live import fit_illustrator_view, present, same_viewport
from swarm_alignment import map_artboard


def prepare_desktop(record):
    """Check permissions before creating an Illustrator document. Never prompt."""
    check_access()
    if record:
        from macos_recording import check_recording
        check_recording()
    if not ak.NSThread.isMainThread() or not ak.NSScreen.screens():
        raise RuntimeError('Live Pen Mode needs the main thread of an interactive Mac desktop')
    return 'AppKit points'


def _validate_surface(windows, pid, rect, expected_window=None):
    x, y, right, bottom = rect
    area = (x, y, right-x, bottom-y)
    surface = _surface(windows, pid, area)
    if (not surface or (expected_window is not None and surface[0] != expected_window)
            or any(_intersect(area, box) for box in surface[2])):
        raise InterruptedError('Keep the Illustrator canvas visible and unobstructed')
    return surface[0]


def _windows():
    return cg.CGWindowListCopyWindowInfo(cg.kCGWindowListOptionOnScreenOnly |
                                          cg.kCGWindowListExcludeDesktopElements, 0) or []


class _Desktop:
    def __init__(self, client, expected):
        self.canvas = MacCanvas(client)
        self.expected = expected
        error, self.pid = ax.AXUIElementGetPid(self.canvas.app, None)
        if error:
            raise RuntimeError('Cannot identify the Illustrator window')
        # Illustrator can update its AX frame just after the fit event.
        for attempt in range(4):
            if attempt:
                time.sleep(.12)
            rect = _viewport(self.canvas.app, *expected)
            if rect:
                break
        else:
            raise RuntimeError(f'No matching Illustrator canvas for {expected} points. '
                               'Use one untiled document and hide rulers.')
        self.rect = tuple(round(v) for v in rect)
        x, y, right, bottom = self.rect
        width, height = self.canvas.primary
        if not (0 <= x < right <= width and 0 <= y < bottom <= height):
            raise RuntimeError('Keep the whole Illustrator canvas on the primary display')
        self.owner = _validate_surface(_windows(), self.pid, self.rect)

    def guard(self):
        with objc.autorelease_pool():
            if cg.CGEventSourceKeyState(cg.kCGEventSourceStateCombinedSessionState, 53):
                raise InterruptedError('Pen Mode cancelled')
            front = ak.NSWorkspace.sharedWorkspace().frontmostApplication()
            if not front or front.processIdentifier() != self.pid:
                raise InterruptedError('Keep Illustrator in front during live Pen Mode')
            _validate_surface(_windows(), self.pid, self.rect, self.owner)
            current = _viewport(self.canvas.app, *self.expected)
            if not current or not same_viewport(self.rect, current):
                raise InterruptedError('Keep the Illustrator canvas stationary during live Pen Mode')

    @contextmanager
    def overlay(self):
        x, y, right, bottom = self.rect
        size = w, h = right-x, bottom-y
        frame = ((x, self.canvas.primary[1]-bottom), size)
        window = ak.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, ak.NSWindowStyleMaskBorderless, ak.NSBackingStoreBuffered, False)
        window.setReleasedWhenClosed_(False)
        try:
            window.setOpaque_(False)
            window.setHasShadow_(False)
            window.setBackgroundColor_(ak.NSColor.clearColor())
            window.setIgnoresMouseEvents_(True)
            window.setCollectionBehavior_(ak.NSWindowCollectionBehaviorMoveToActiveSpace |
                                          ak.NSWindowCollectionBehaviorFullScreenAuxiliary)
            view = ak.NSImageView.alloc().initWithFrame_(window.contentView().bounds())
            window.setContentView_(view)
            window.orderWindow_relativeTo_(ak.NSWindowAbove, self.owner)
            self.overlay_id = window.windowNumber()
            space = cg.CGColorSpaceCreateWithName(cg.kCGColorSpaceSRGB)
            staged = None

            def stage(image):
                nonlocal staged
                if image.size != size:
                    raise ValueError('Unexpected overlay dimensions')
                with objc.autorelease_pool():
                    provider = cg.CGDataProviderCreateWithCFData(image.tobytes())
                    pixels = cg.CGImageCreate(w, h, 8, 32, 4*w, space,
                                              cg.kCGImageAlphaPremultipliedLast,
                                              provider, None, False, cg.kCGRenderingIntentDefault)
                    staged = ak.NSImage.alloc().initWithCGImage_size_(pixels, size)

            def publish():
                with objc.autorelease_pool():
                    view.setImage_(staged)
                    window.displayIfNeeded()
                    ak.NSRunLoop.currentRunLoop().runUntilDate_(ak.NSDate.dateWithTimeIntervalSinceNow_(.001))

            yield stage, publish
        finally:
            window.close()


def run_live(client, scene, plan, symbol, sprite, width, ffmpeg=None, output=None, base=(),
             dpi_request='AppKit points'):
    app = ak.NSApplication.sharedApplication()
    app.setActivationPolicy_(ak.NSApplicationActivationPolicyAccessory)
    app.finishLaunching()
    subprocess.run(['osascript', '-e', 'tell application id "com.adobe.illustrator" to activate'],
                   check=True, timeout=10)
    client.execute_jsx('app.activeDocument.activate(); "activated";')
    time.sleep(.5)
    board, bounds, zoom, expected = fit_illustrator_view(client, scene, width)
    desktop = _Desktop(client, expected)
    rect = desktop.rect
    x, y, w, h = map_artboard(board, bounds, rect)
    paper = (x-rect[0], y-rect[1], w, h)
    dpi = dict(request=dpi_request, backing_scale=ak.NSScreen.screens()[0].backingScaleFactor())
    recording = nullcontext()
    if output is not None:
        from macos_recording import record
        recording = record(desktop, ffmpeg, output)
    return present(client, scene, plan, symbol, sprite, width, base, rect, paper, (zoom, bounds),
                   dpi, desktop.guard, desktop.overlay(), recording, bool(output))
