"""Offline Mac live-pen adapter checks. Do not require a desktop or capture access."""
from contextlib import nullcontext
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'examples'), str(ROOT/'src')]


@pytest.fixture
def mac():
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object, NSObject=object),
                                  'ApplicationServices': Mock(), 'Quartz': Mock(),
                                  'objc': SimpleNamespace(autorelease_pool=nullcontext)}):
        for key in ('macos_alignment', 'macos_overlay', 'macos_pen', 'macos_recording'):
            sys.modules.pop(key, None)
        import macos_pen
        yield macos_pen


def test_mac_live_preflight_is_read_only(mac, monkeypatch):
    mac.ax.AXIsProcessTrusted.return_value = False
    with pytest.raises(PermissionError, match='Accessibility'):
        mac.prepare_desktop(False)
    mac.ax.AXIsProcessTrusted.return_value = True
    assert mac.prepare_desktop(False) == 'AppKit points'
    mac.cg.CGPreflightScreenCaptureAccess.assert_not_called()
    mac.cg.CGPreflightScreenCaptureAccess.return_value = False
    with pytest.raises(PermissionError, match='Screen Recording'):
        mac.prepare_desktop(True)
    mac.cg.CGRequestScreenCaptureAccess.assert_not_called()
    mac.cg.CGPreflightScreenCaptureAccess.return_value = True
    monkeypatch.setitem(sys.modules, 'ScreenCaptureKit', None)
    with pytest.raises(RuntimeError, match='pyobjc-framework-ScreenCaptureKit'):
        mac.prepare_desktop(True)


def test_mac_live_needs_no_encoder_and_checks_access_before_drawing(mac, monkeypatch, tmp_path):
    import draw_scene_with_pen as pen
    monkeypatch.setattr(pen.sys, 'platform', 'darwin')
    monkeypatch.setattr(pen.shutil, 'which', lambda _: None)
    client = Mock()
    monkeypatch.setattr(pen, 'GuardedIllustratorClient', client)
    mac.ax.AXIsProcessTrusted.return_value = False
    scene = dict(width=100, height=60, items=[dict(id='Line', kind='path', layer='Paths',
                 points=[[10, 30], [60, 30]], stroke='#FF0000', stroke_width=4)])
    folder = tmp_path/'unused'
    with pytest.raises(PermissionError, match='Accessibility'):
        pen.draw(scene, folder, 3, live_only=True)
    with pytest.raises(RuntimeError, match='FFmpeg'):
        pen.draw(scene, folder, 3, record_live=True)
    assert not folder.exists()
    client.assert_not_called()
    mac.cg.CGPreflightScreenCaptureAccess.assert_not_called()


def test_mac_live_waits_for_matching_primary_viewport(mac, monkeypatch):
    canvas = Mock(primary=(1000, 700))
    mac.ax.AXUIElementGetPid.return_value = (0, 123)
    monkeypatch.setattr(mac, 'MacCanvas', Mock(return_value=canvas))
    monkeypatch.setattr(mac, 'time', Mock())
    monkeypatch.setattr(mac, '_windows', lambda: [dict(kCGWindowOwnerPID=123, kCGWindowLayer=0,
        kCGWindowNumber=456, kCGWindowBounds=dict(X=0, Y=0, Width=1000, Height=700))])
    viewport = Mock(side_effect=[None, (40, 100, 680, 580)])
    monkeypatch.setattr(mac, '_viewport', viewport)
    client = Mock()
    desktop = mac._Desktop(client, (640, 480))
    assert desktop.owner == 456 and desktop.rect == (40, 100, 680, 580)
    assert viewport.call_count == 2
    viewport.side_effect = None
    viewport.return_value = None
    with pytest.raises(RuntimeError, match='No matching'):
        mac._Desktop(client, (640, 480))
    viewport.return_value = (500, 100, 1140, 580)
    with pytest.raises(RuntimeError, match='primary display'):
        mac._Desktop(client, (640, 480))
    client.execute_jsx.assert_not_called()


def test_mac_pen_interrupts_on_cover_minimize_move_and_escape(mac, monkeypatch):
    owner = dict(kCGWindowOwnerPID=123, kCGWindowLayer=0, kCGWindowNumber=456,
                 kCGWindowBounds=dict(X=20, Y=30, Width=900, Height=600))
    blocker = dict(kCGWindowOwnerPID=789, kCGWindowLayer=0, kCGWindowNumber=123,
                   kCGWindowBounds=dict(X=15, Y=30, Width=300, Height=150))
    desktop = mac._Desktop.__new__(mac._Desktop)
    desktop.pid, desktop.owner = 123, 456
    desktop.canvas, desktop.expected = Mock(), (640, 480)
    desktop.rect = (40, 100, 680, 580)
    front = mac.ak.NSWorkspace.sharedWorkspace().frontmostApplication()
    front.processIdentifier.return_value = 123
    mac.cg.CGEventSourceKeyState.return_value = False
    windows = Mock(return_value=[owner])
    viewport = Mock(return_value=desktop.rect)
    monkeypatch.setattr(mac, '_windows', windows)
    monkeypatch.setattr(mac, '_viewport', viewport)
    desktop.guard()
    for hidden in ([], [blocker, owner], [dict(owner, kCGWindowNumber=12)]):
        windows.return_value = hidden
        with pytest.raises(InterruptedError, match='visible'):
            desktop.guard()
    windows.return_value = [owner]
    viewport.return_value = (41, 100, 681, 580)
    with pytest.raises(InterruptedError, match='stationary'):
        desktop.guard()
    front.processIdentifier.return_value = 1
    with pytest.raises(InterruptedError, match='front'):
        desktop.guard()
    mac.cg.CGEventSourceKeyState.return_value = True
    with pytest.raises(InterruptedError, match='cancelled'):
        desktop.guard()


def test_mac_recording_requires_both_windows_and_excludes_everything_else(mac):
    import macos_recording as capture
    mac.cg.CGMainDisplayID.return_value = 7
    display = Mock()
    display.displayID.return_value = 7
    content, sc = Mock(), Mock()
    content.displays.return_value = [display]
    windows = [Mock() for _ in range(3)]
    for index, window in enumerate(windows):
        window.windowID.return_value = index+1
        window.owningApplication().processID.return_value = (789, 123, os.getpid())[index]
    select = sc.SCContentFilter.alloc().initWithDisplay_includingWindows_
    for missing in (windows[:1], windows[1:]):
        content.windows.return_value = missing
        with pytest.raises(RuntimeError, match='isolate'):
            capture._filter(sc, content, 1, 3, 789)
    select.assert_not_called()
    content.windows.return_value = windows
    with pytest.raises(RuntimeError, match='isolate'):
        capture._filter(sc, content, 1, 3, 123)
    windows[0].owningApplication.return_value = None
    with pytest.raises(RuntimeError, match='isolate'):
        capture._filter(sc, content, 1, 3, 789)
    select.assert_not_called()
    windows[0].owningApplication.return_value = Mock()
    windows[0].owningApplication().processID.return_value = 789
    capture._filter(sc, content, 1, 3, 789)
    select.assert_called_once_with(display, [windows[0], windows[2]])
