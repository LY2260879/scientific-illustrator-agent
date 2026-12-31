"""Optional live capture of the Illustrator canvas and Pen overlay only."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import tempfile
import time

import AppKit as ak
import Quartz as cg


def check_recording():
    if not getattr(cg, 'CGPreflightScreenCaptureAccess', lambda: False)():
        raise PermissionError('Recording needs Screen Recording permission for the calling app. '
                              'Use --live-only to display without capturing.')
    try:
        from ScreenCaptureKit import SCRecordingOutput
        from CoreMedia import CMTimeMake
    except (ImportError, OSError) as exc:
        raise RuntimeError('Mac recording needs macOS 15+ and pyobjc-framework-ScreenCaptureKit '
                           'in this Python environment. Use --live-only for display only.') from exc


def _wait(done, action, timeout=10):
    deadline = time.monotonic() + timeout
    while not done():
        if time.monotonic() >= deadline:
            raise TimeoutError(f'ScreenCaptureKit timed out during {action}')
        ak.NSRunLoop.currentRunLoop().runUntilDate_(ak.NSDate.dateWithTimeIntervalSinceNow_(.01))


def _filter(sc, content, owner, overlay, pid):
    displays = [d for d in content.displays() if d.displayID() == cg.CGMainDisplayID()]
    # Check the owning processes as well as IDs in the shareable snapshot.
    expected = {owner: pid, overlay: os.getpid()}
    selected = []
    for window in content.windows():
        if window.windowID() in expected:
            app = window.owningApplication()
            if app and app.processID() == expected[window.windowID()]:
                selected.append(window)
    if (len(displays) != 1 or owner == overlay or len(selected) != 2
            or {w.windowID() for w in selected} != {owner, overlay}):
        raise RuntimeError('Cannot isolate Illustrator and the Pen overlay for recording')
    return sc.SCContentFilter.alloc().initWithDisplay_includingWindows_(displays[0], selected)


class SIAPenRecordingDelegate(ak.NSObject):
    started = finished = False
    error = None

    def recordingOutputDidStartRecording_(self, output):
        self.started = True

    def recordingOutput_didFailWithError_(self, output, error):
        self.error = error

    def recordingOutputDidFinishRecording_(self, output):
        self.finished = True


@contextmanager
def record(desktop, ffmpeg, output):
    check_recording()
    import ScreenCaptureKit as sc
    from CoreMedia import CMTimeMake

    desktop.guard()
    result = []
    sc.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(
        True, True, lambda content, error: result.append((content, error)))
    _wait(lambda: result, 'window discovery')
    content, error = result[0]
    if error or content is None:
        raise RuntimeError(f'Cannot obtain shareable windows: {error}')
    selection = _filter(sc, content, desktop.owner, desktop.overlay_id, desktop.pid)
    x, y, right, bottom = desktop.rect
    w, h = (right-x)//2*2, (bottom-y)//2*2
    config = sc.SCStreamConfiguration.new()
    config.setSourceRect_(((x, y), (w, h)))
    config.setWidth_(w)
    config.setHeight_(h)
    config.setShowsCursor_(False)
    config.setCapturesAudio_(False)
    config.setCaptureMicrophone_(False)
    config.setMinimumFrameInterval_(CMTimeMake(1, 30))
    stream = sc.SCStream.alloc().initWithFilter_configuration_delegate_(selection, config, None)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        raw = Path(folder)/'viewport.mp4'
        settings = sc.SCRecordingOutputConfiguration.new()
        settings.setOutputURL_(ak.NSURL.fileURLWithPath_(str(raw)))
        delegate = SIAPenRecordingDelegate.new()
        recorder = sc.SCRecordingOutput.alloc().initWithConfiguration_delegate_(settings, delegate)
        added, error = stream.addRecordingOutput_error_(recorder, None)
        if not added:
            raise RuntimeError(f'Cannot attach viewport recorder: {error}')
        start, stop = [], []
        desktop.guard()
        stream.startCaptureWithCompletionHandler_(lambda error: start.append(error))
        try:
            _wait(lambda: delegate.error or (start and (start[0] or delegate.started)), 'start')
            if delegate.error or start[0]:
                raise RuntimeError(f'Cannot start viewport recording: {delegate.error or start[0]}')
            desktop.guard()
            yield
        finally:
            stream.stopCaptureWithCompletionHandler_(lambda error: stop.append(error))
            _wait(lambda: stop and (stop[0] or delegate.error or delegate.finished), 'stop')
        if stop[0] or delegate.error or not raw.is_file() or not raw.stat().st_size:
            raise RuntimeError(f'Viewport recording failed: {delegate.error or stop[0]}')
        # ScreenCaptureKit may omit unchanged frames. Preserve the captured
        # timestamps when converting to the same silent 30 fps MP4 as Windows.
        encoded = Path(folder)/'live.mp4'
        subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-n', '-i', str(raw),
                        '-an', '-vf', 'fps=30', '-c:v', 'libx264', '-preset', 'veryfast',
                        '-crf', '15', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(encoded)],
                       check=True, timeout=180)
        # The temporary directory is on the output volume. Never replace a
        # file created by someone else during a long capture.
        os.link(encoded, output)
