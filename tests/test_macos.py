"""Cross-platform offline bridge checks and explicitly opted-in Mac desktop tests."""
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
from urllib.parse import quote

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from illustrator.com_client import IllustratorClient, IllustratorError, jsx_literal
from illustrator.macos import _export_png
from illustrator.macos import AppleScriptSession
from models.figure_spec import FigureSpec
from renderer.illustrator_renderer import render_figure_spec


def test_windows_dispatch_still_uses_com(monkeypatch):
    pythoncom, win32 = Mock(), Mock()
    monkeypatch.setitem(sys.modules, 'pythoncom', pythoncom)
    monkeypatch.setitem(sys.modules, 'win32com', win32)
    monkeypatch.setitem(sys.modules, 'win32com.client', win32.client)
    app = win32.client.Dispatch.return_value
    app.Version = '26.3.1'
    app.DoJavaScript.return_value = '26.3.1'
    with patch.object(sys, 'platform', 'win32'), patch('subprocess.run') as run:
        with IllustratorClient() as client:
            assert client.health_check() == {'version': '26.3.1', 'jsx_version': '26.3.1'}
            client.create_document()
            client.execute_jsx('app.activeDocument.name;')
            app.ActiveDocument.Activate.assert_called_once()
        win32.client.Dispatch.assert_called_once_with('Illustrator.Application')
        pythoncom.CoUninitialize.assert_called_once()
        run.assert_not_called()


def test_windows_calibration_and_cursor_still_use_tk(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from swarm_overlay import KEY, SwarmOverlay
    overlay = SwarmOverlay.__new__(SwarmOverlay)
    ui = Mock()
    overlay.root, overlay.canvas, overlay.click_through = ui.root, ui.canvas, ui.click
    overlay.set_calibration(True)
    overlay.set_calibration(False)
    assert ui.mock_calls == [
        call.canvas.configure(bg='#111827'), call.root.attributes('-alpha', .28), call.click(False),
        call.canvas.delete('calibration'), call.root.attributes('-alpha', 1),
        call.canvas.configure(bg=KEY), call.click(True)]
    overlay.screen, overlay.rectangle = (0, 0, 1440, 900), (100, 150, 1000, 500)
    overlay.wave_start, overlay.wave_seconds = 0, 1
    overlay.origins, overlay.positions = {}, {}
    job = dict(agent=0, bounds=[.2, .1, .4, .9], trace=[(.2, .1), (.4, .9)])
    overlay.draw_cursor(job, 1)
    ui.canvas.create_line.assert_called_once()
    ui.canvas.create_polygon.assert_called_once()
    ui.canvas.create_text.assert_called_once()
    assert ui.canvas.create_text.call_args.kwargs['text'] == 'DRAW 01'


def test_mac_session_uses_private_files_and_preserves_text():
    text = '测量 "µm" | C:\\data\nH₂O\rCO₂\r\n' + 'x' * 180000
    paths = []

    def run(argv, **options):
        assert argv[:2] == ['osascript', '-']
        source = Path(argv[2])
        assert source.is_file() and text not in options['input']
        paths.append(source)
        program = source.read_text(encoding='ascii')
        if len(paths) == 2:
            assert jsx_literal(text) in program
        data = 'ok\r30.2' if len(paths) == 1 else 'encoded\r' + quote(text)
        source.with_name('response.txt').write_bytes(data.encode('utf-8-sig'))
        return SimpleNamespace(returncode=0)

    with patch.object(sys, 'platform', 'darwin'), patch('subprocess.run', side_effect=run):
        with IllustratorClient() as client:
            with pytest.raises(IllustratorError, match='owned'):
                client.execute_jsx('throw Error()')
            assert client.execute_jsx(text, owned_document=False) == text
    assert len(paths) == 2 and paths[0].parent != paths[1].parent
    assert all(not path.parent.exists() for path in paths)


@pytest.mark.parametrize('number, code', [
    (-1743, 'MAC_AUTOMATION_DENIED'), (-1712, 'ILLUSTRATOR_COMMAND_TIMEOUT'),
    (-10814, 'MAC_ILLUSTRATOR_UNAVAILABLE'), (-600, 'MAC_APPLE_EVENT_FAILED')])
def test_apple_errors_do_not_resubmit(number, code):
    session = AppleScriptSession(60)
    with patch('subprocess.run', return_value=SimpleNamespace(returncode=1, stderr=f'error ({number})')) as run:
        with pytest.raises(IllustratorError) as failure:
            session.execute('test')
        assert failure.value.code == code
        with pytest.raises(IllustratorError, match='stopped'):
            session.execute('test')
        run.assert_called_once()
        assert not Path(run.call_args.args[0][-1]).exists()


def test_transport_timeout_fits_inside_worker_deadline():
    with patch('subprocess.run', side_effect=subprocess.TimeoutExpired('osascript', 10)) as run:
        with pytest.raises(IllustratorError) as failure:
            AppleScriptSession(30).execute('test')
    assert failure.value.code == 'ILLUSTRATOR_COMMAND_TIMEOUT'
    assert run.call_args.kwargs['timeout'] < 30
    assert not Path(run.call_args.args[0][-1]).exists()


def test_missing_response_fails_closed():
    with patch('subprocess.run', return_value=SimpleNamespace(returncode=0)):
        with pytest.raises(IllustratorError) as failure:
            AppleScriptSession(60).execute('test')
    assert failure.value.code == 'MAC_INVALID_RESPONSE'


def test_export_refuses_existing_path(tmp_path):
    file = tmp_path / '已有 文件.png'
    file.write_bytes(b'keep')
    client = Mock()
    with pytest.raises(FileExistsError):
        _export_png(client, file, 100)
    assert file.read_bytes() == b'keep'
    client.execute_jsx.assert_not_called()


desktop = pytest.mark.skipif(
    sys.platform != 'darwin' or os.environ.get('ILLUSTRATOR_INTEGRATION') != '1',
    reason='Requires an opted-in Mac Illustrator desktop')


@desktop
def test_document_switch_and_script_error():
    with IllustratorClient() as first, IllustratorClient() as second:
        first.create_document(100, 100)
        first.lock_active_document()
        try:
            second.create_document(90, 90)
            try:
                with pytest.raises(IllustratorError) as failure:
                    first.execute_jsx('app.activeDocument.layers.add();')
                assert failure.value.code == 'ILLUSTRATOR_DOCUMENT_CHANGED'
                assert second.execute_jsx('app.activeDocument.layers.length;') == '1'
                with pytest.raises(IllustratorError, match='intentional'):
                    second.execute_jsx("throw Error('intentional');")
            finally:
                second.execute_jsx("app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); 'closed';")
        finally:
            first.execute_jsx("app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); 'closed';")


@desktop
def test_figure_preview_preserves_saved_ai_and_spaced_filename(tmp_path):
    spec = FigureSpec.parse_raw((ROOT / 'examples/specs/reference_demo.json').read_text(encoding='utf8'))
    ai = tmp_path / '测试 figure.ai'
    adjacent = tmp_path / '测试-figure.png'
    adjacent.write_bytes(b'untouched')
    try:
        outputs = render_figure_spec(spec, ai)
        assert adjacent.read_bytes() == b'untouched'
        assert Path(outputs['png']).read_bytes().startswith(b'\x89PNG')
        assert ai.stat().st_size > 0
    finally:
        if ai.is_file():
            with IllustratorClient() as client:
                result = client.execute_jsx("""(function (path) {
                    var doc = app.activeDocument;
                    if (doc.fullName.fsName !== new File(path).fsName || !doc.saved) return 'changed';
                    doc.close(SaveOptions.DONOTSAVECHANGES);
                    return 'closed';
                })(""" + jsx_literal(ai.as_posix()) + ');', owned_document=False)
                assert result == 'closed'


def test_mac_console_check_needs_foreground_session():
    from illustrator.guarded_client import _check_window
    with patch.object(sys, 'platform', 'darwin'), patch('os.getuid', return_value=501, create=True), \
            patch('os.stat', return_value=SimpleNamespace(st_uid=501)) as stat:
        assert _check_window()['session'] == 'console'
        stat.return_value.st_uid = 502
        with pytest.raises(IllustratorError) as error:
            _check_window()
        assert error.value.code == 'DESKTOP_SESSION_UNAVAILABLE'


@pytest.mark.parametrize('flags', [[], ['--artboard-rect', '21', '30', '500', '320'], ['--manual-align']])
def test_macos_swarm_preserves_alignment_modes(tmp_path, monkeypatch, flags):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    import swarm_draw
    folder = tmp_path / 'waves'
    argv = ['swarm_draw', '--scene-json', str(ROOT / 'examples/specs/projected_solids.json'),
            '--output-dir', str(folder), '--duration', '1', *flags]
    alignment, overlay = Mock(), Mock()
    with patch.object(sys, 'argv', argv), patch.object(sys, 'platform', 'darwin'), \
            patch.dict(sys.modules, {'macos_alignment': alignment, 'macos_overlay': overlay, 'win32gui': None}), \
            patch.object(swarm_draw, 'render') as worker:
        def complete(args, prepared, units, events, ready, cancel, result, artwork):
            assert units > 0
            result['report'] = {'status': 'complete'}
        worker.side_effect = complete
        overlay.MacSwarmOverlay.return_value.rectangle = [21, 30, 500, 320]
        overlay.MacSwarmOverlay.return_value.samples = {1: dict(frames=8, visible_frames=6, visited=[0])}
        assert swarm_draw.main() == 0
        assert alignment.check_access.call_count == int(not flags)
        overlay.MacSwarmOverlay.assert_called_once()
        worker.assert_called_once()


def test_automatic_alignment_denied_before_desktop_mutation(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    import swarm_draw
    alignment = Mock()
    alignment.check_access.side_effect = PermissionError('not trusted')
    argv = ['swarm_draw', '--output-dir', str(tmp_path / 'denied')]
    with patch.object(sys, 'argv', argv), patch.object(sys, 'platform', 'darwin'), \
            patch.dict(sys.modules, {'macos_alignment': alignment}), patch.object(swarm_draw, 'render') as worker:
        with pytest.raises(SystemExit) as failure:
            swarm_draw.main()
        assert failure.value.code == 2
        assert '--manual-align' in capsys.readouterr().err
        worker.assert_not_called()


def test_cursor_alignment_flags_are_mutually_exclusive(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    import swarm_draw

    monkeypatch.setattr(sys, 'platform', 'darwin')
    out = tmp_path / 'unused'
    monkeypatch.setattr(sys, 'argv', ['swarm_draw', '--output-dir', str(out), '--manual-align',
                                      '--artboard-rect', '20', '50', '800', '420'])
    with pytest.raises(SystemExit) as error:
        swarm_draw.main()
    assert error.value.code == 2
    assert not out.exists()


def test_logical_points_do_not_apply_retina_scale(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from swarm_overlay import SwarmOverlay

    overlay = SwarmOverlay.__new__(SwarmOverlay)
    overlay.screen = (0, 0, 1440, 900)
    overlay.rectangle = (100, 150, 1000, 500)
    assert overlay.point(0, 0) == (100, 150)
    assert overlay.point(.5, .5) == (600, 400)
    assert overlay.point(1, 1) == (1100, 650)


def test_mac_overlay_visibility_and_cancel(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object, NSEventTypeKeyDown=10),
                                  'Quartz': Mock(kCGWindowListOptionOnScreenOnly=1,
                                                 kCGWindowListExcludeDesktopElements=16),
                                  'objc': Mock()}):
        # Re-import against this test's framework doubles. patch.dict restores the cache.
        sys.modules.pop('macos_overlay', None)
        import macos_overlay
        overlay = macos_overlay.MacSwarmOverlay.__new__(macos_overlay.MacSwarmOverlay)
        overlay.window, overlay.view, overlay.workspace = Mock(), Mock(), Mock()
        overlay.showing, overlay.deadline, overlay.receive = True, None, Mock()
        overlay.ready, overlay.cancel, overlay.finished = Mock(), Mock(), False
        overlay.illustrator_pid = 100001
        overlay.jobs, overlay.wave = [dict(agent=0)], 1
        overlay.samples = {1: dict(frames=0, visible_frames=0, visited=[])}
        overlay.first_show = False
        overlay.rectangle, overlay.surface, overlay.calibrating = [100, 150, 800, 400], None, False
        front = overlay.workspace.frontmostApplication.return_value
        front.processIdentifier.return_value = 100002
        overlay.tick()
        overlay.window.orderOut_.assert_called_once_with(None)
        overlay.window.displayIfNeeded.assert_not_called()
        front.processIdentifier.return_value = overlay.illustrator_pid
        overlay.window.isVisible.return_value = False
        window = dict(kCGWindowOwnerPID=100001, kCGWindowLayer=0, kCGWindowNumber=12,
                      kCGWindowBounds=dict(X=20, Y=30, Width=1100, Height=700))
        covering = dict(kCGWindowOwnerPID=100002, kCGWindowLayer=0, kCGWindowNumber=34,
                        kCGWindowBounds=dict(X=0, Y=0, Width=400, Height=350))
        listing = macos_overlay.cg.CGWindowListCopyWindowInfo
        listing.return_value = [covering, window]
        overlay.tick()
        overlay.window.orderWindow_relativeTo_.assert_called_once_with(macos_overlay.ak.NSWindowAbove, 12)
        assert overlay.surface[2] == [(20, 30, 380, 320)]
        overlay.window.displayIfNeeded.assert_called_once()
        assert overlay.samples[1] == dict(frames=2, visible_frames=1, visited=[])
        listing.return_value = [covering]  # Illustrator is minimized
        overlay.window.isVisible.return_value = True
        overlay.tick()
        assert overlay.surface is None
        assert overlay.window.orderOut_.call_count == 2
        overlay.handle(SimpleNamespace(type=lambda: 10, keyCode=lambda: 53))
        overlay.cancel.set.assert_called_once()
        overlay.ready.set.assert_called_once()


def test_mac_alignment_remeasures_and_rejects_ambiguous_geometry(monkeypatch):
    import contextlib
    import queue

    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(), 'ApplicationServices': Mock(),
                                  'objc': SimpleNamespace(autorelease_pool=contextlib.nullcontext)}):
        sys.modules.pop('macos_alignment', None)
        import macos_alignment as mac
        client = Mock()
        client.execute_jsx.return_value = '0,100,200,0|-50,125,250,-25|2'
        canvas = mac.MacCanvas.__new__(mac.MacCanvas)
        canvas.client, canvas.app, canvas.primary = client, object(), (1440, 900)
        events = queue.Queue()
        history = [[200, 250, 400, 200]]
        with patch.object(mac, '_attribute', side_effect=[object(), True]):
            canvas.refresh(events, history)
            client.execute_jsx.assert_not_called()
        with patch.object(mac, '_attribute', side_effect=[object(), False, object(), False]), \
                patch.object(mac, '_frame', return_value=[20, 20, 800, 600]), \
                patch.object(mac, '_viewport', return_value=(200, 100, 800, 400)):
            canvas.refresh(events, history)
            canvas.refresh(events, history)
            assert events.get_nowait() == {'type': 'alignment', 'rectangle': [300, 150, 400, 200],
                                           'frame': [20, 20, 800, 600]}
            assert events.empty() and len(history) == 2
        with patch.object(mac, '_viewport', return_value=None), patch.object(mac.time, 'sleep'):
            with pytest.raises(RuntimeError, match='manual-align'):
                canvas.locate()
        assert all('fitin' not in call.args[0] for call in client.execute_jsx.call_args_list)
        mac.ax.AXIsProcessTrusted.return_value = False
        with pytest.raises(PermissionError):
            mac.check_access()


def test_mac_auto_fit_is_bounded_and_only_for_a_clipped_view(monkeypatch):
    import contextlib

    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(), 'ApplicationServices': Mock(),
                                  'objc': SimpleNamespace(autorelease_pool=contextlib.nullcontext)}):
        import macos_alignment as mac
        canvas = mac.MacCanvas.__new__(mac.MacCanvas)
        canvas.app, canvas.primary, canvas.client = object(), (1440, 900), Mock()
        canvas.client.execute_jsx.return_value = '0,100,600,0|-50,125,250,-25|2'
        with patch.object(mac, '_viewport', return_value=(200, 100, 800, 400)), patch.object(mac.time, 'sleep'):
            with pytest.raises(RuntimeError, match='manual-align'):
                canvas.locate()
        assert sum('fitin' in call.args[0] for call in canvas.client.execute_jsx.call_args_list) == 1


def test_mac_path_cursor_follows_the_primitive_without_a_bounding_box(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object),
                                  'Quartz': Mock(), 'objc': Mock()}):
        from macos_overlay import MacSwarmOverlay
        overlay = MacSwarmOverlay.__new__(MacSwarmOverlay)
        overlay.canvas, overlay.screen, overlay.rectangle = Mock(), (0, 0, 800, 500), (100, 50, 500, 300)
        overlay.origins, overlay.positions = {}, {}
        overlay.wave_start, overlay.wave_seconds = 0, 1
        overlay.draw_cursor(dict(agent=0, trace=[[.1, .1], [.3, .2], [.5, .1]],
                                 bounds=[.1, .1, .5, .2]), .6)
        assert overlay.positions[0] == pytest.approx((.3, .2))
        overlay.canvas.create_line.assert_called_once()
        assert overlay.canvas.create_rectangle.call_count == 1
        assert 'dash' not in overlay.canvas.create_rectangle.call_args.kwargs


def test_mac_svg_contour_follows_imported_curve_in_wave_order(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from macos_svg_traces import add_svg_traces
    client = Mock()
    client.execute_jsx.return_value = '10,120,210,20;0,10,20,10,20,10,120,210,20,210,120,210,20;'
    jobs = [[dict(index=1, bounds=[.2, .4, .8, .6])], [dict(index=0, bounds=[0, 0, 1, 1])]]
    assert add_svg_traces(client, 'demo', jobs, 2) == 1
    assert client.execute_jsx.call_args.kwargs == {'owned_document': False}
    assert jobs[0][0]['trace'] == [[.2, .5], [.8, .5]]
    trace = jobs[1][0]['trace']
    assert tuple(trace[0]) == (0, 1) and tuple(trace[-1]) == (1, 1)
    assert trace[len(trace)//2] == pytest.approx([.5, .25])


def test_mac_svg_contour_integrity(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from macos_svg_traces import add_svg_traces
    client = Mock()
    jobs = [[dict(index=0, bounds=[0, 0, 1, 1])]]
    client.execute_jsx.return_value = '0,100,100,0;1,0,100,0,100,0,100,100,0,100,0,100,0'
    assert add_svg_traces(client, 'demo', jobs, 1) == 1
    assert jobs[0][0]['trace'] == [[0, 0], [1, 1], [0, 0]]
    for malformed in ('0,100,100,0', '0,100,0,0;', '0,100,100,0;1,20',
                      '0,100,100,0;0,0,100,0,100,0,100,100,0,100,0,100,nan'):
        client.execute_jsx.return_value = malformed
        with pytest.raises(ValueError):
            add_svg_traces(client, 'demo', jobs, 1)


@desktop
def test_svg_copy_preserves_stroked_bezier_and_cursor(tmp_path, monkeypatch):
    from uuid import uuid4
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from macos_svg_traces import add_svg_traces
    from swarm_draw import prepare_svg, source_info, plan_waves, create_slots, copy_wave, finish_svg_copy, verify_svg_copy

    source = tmp_path / 'curve.svg'
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
                      '<path d="M10 80 C10 10 190 10 190 80" fill="none" stroke="#228877" '
                      'stroke-width="4"/></svg>', encoding='utf-8')
    prepared = tmp_path / 'prepared.svg'
    assert prepare_svg(source, prepared) == 1
    key = 'SCI_TEST_' + uuid4().hex
    with IllustratorClient() as client:
        try:
            width, height, _, _, bounds = source_info(client, prepared, key)
            waves = plan_waves(bounds, 2)
            assert add_svg_traces(client, key, waves, 1) == 1
            trace = waves[0][0]['trace']
            assert trace[len(trace)//2] == pytest.approx([.5, .275], abs=.001)
            client.create_document(width, height)
            try:
                create_slots(client, 1)
                assert copy_wave(client, key, waves[0]) == (1, 0)
                finish_svg_copy(client, 1)
                verify_svg_copy(client, key, 1)
            finally:
                client.execute_jsx("app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); 'closed';")
        finally:
            client.execute_jsx(f"var s=$.global.{key}; if(s) s.close(SaveOptions.DONOTSAVECHANGES);"
                               f"delete $.global.{key}; 'closed';", owned_document=False)


@desktop
def test_round_rect_handles_leave_earlier_selection_alone(monkeypatch):
    from uuid import uuid4
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from swarm_draw import _clear_mac_rectangle_handles
    from swarm_primitives import initialize_scene, draw_primitive_wave, verify_scene

    key = 'SCI_TEST_' + uuid4().hex
    source = '$.global[' + jsx_literal(key) + ']'
    scene = dict(width=180, height=100, items=[
        dict(id=name, layer='Boxes', group=name, kind='rect', radius=5, x=x, y=10,
             width=55, height=60, fill='#336699') for x, name in [(10, 'first'), (90, 'second')]])
    with IllustratorClient() as client:
        client.create_document(scene['width'], scene['height'])
        try:
            initialize_scene(client, scene, key)
            draw_primitive_wave(client, scene, key, [0], 1, 0)
            draw_primitive_wave(client, scene, key, [1], 2, 0)
            # Exercise this even on versions that do not select new paths.
            client.execute_jsx('var s=' + source + '.slots; s[0].pathItems[0].selected=true;'
                               's[1].pathItems[0].selected=true; "ready";')
            _clear_mac_rectangle_handles(client, key, scene, [1])
            assert client.execute_jsx('var s=' + source + '.slots; [s[0].pathItems[0].selected,'
                                      's[1].pathItems[0].selected].join(",");') == 'true,false'
            assert verify_scene(client, scene)['path_items'] == 2
        finally:
            client.execute_jsx('var s=' + source + '; if(s && s.releaseArrows)s.releaseArrows();'
                               'delete ' + source + '; app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); "closed";')


def test_cursor_traces_rotation_without_changing_the_drawing(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object),
                                  'Quartz': Mock(), 'objc': Mock()}):
        from macos_overlay import _label_sweep
        job = {'bounds': [.1, .2, .4, .8], 'indices': [0], 'trace': [[0, 0], [1, 1]]}
        assert _label_sweep(job, {'kind': 'ellipse'}, 200, 100) is job
        for angle in (0, 90, -90, 45, 180):
            text = dict(kind='text', rotation=angle)
            start, end = _label_sweep(job, text, 200, 100)['trace']
            assert [start[0]+end[0], start[1]+end[1]] == pytest.approx([.5, 1])
            if angle == 90:
                assert start == pytest.approx([.25, .8]) and end == pytest.approx([.25, .2])
            if angle == -90:
                assert end == pytest.approx([.25, .8])
            if angle == 45:
                assert start == pytest.approx([.1, .8]) and end == pytest.approx([.4, .2])
        assert job['trace'] == [[0, 0], [1, 1]]


def test_hide_during_view_transition_recover_and_propagate_document_errors(monkeypatch):
    import contextlib
    import queue

    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(), 'ApplicationServices': Mock(),
                                  'objc': SimpleNamespace(autorelease_pool=contextlib.nullcontext)}):
        import macos_alignment as mac
        canvas = mac.MacCanvas.__new__(mac.MacCanvas)
        canvas.app = object()
        rect = [100, 40, 600, 300]
        events, history = queue.Queue(), [rect]
        canvas.locate = Mock(side_effect=[mac._UnstableView(), rect, IllustratorError('changed')])
        with patch.object(mac, '_attribute', return_value=False), patch.object(mac, '_frame', return_value=None):
            canvas.refresh(events, history)
            assert events.get_nowait() == {'type': 'alignment', 'rectangle': None, 'frame': None}
            canvas.refresh(events, history)
            assert events.get_nowait() == {'type': 'alignment', 'rectangle': rect, 'frame': None}
            with pytest.raises(IllustratorError, match='changed'):
                canvas.refresh(events, history)
        assert history == [rect, None, rect]


def test_window_translation_preserves_measurement_and_clips_other_windows(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object),
                                  'Quartz': Mock(), 'objc': Mock()}):
        import macos_overlay as mac
        previous = [10, 20, 800, 500]
        board = [70, 110, 650, 300]
        top = dict(kCGWindowOwnerPID=100002, kCGWindowLayer=0, kCGWindowNumber=34,
                   kCGWindowBounds=dict(X=0, Y=0, Width=400, Height=350))
        win = dict(kCGWindowOwnerPID=100001, kCGWindowLayer=0, kCGWindowNumber=12,
                   kCGWindowBounds=dict(X=170, Y=60, Width=800, Height=500))
        layer = mac.MacSwarmOverlay.__new__(mac.MacSwarmOverlay)
        layer.rectangle = board
        layer.surface = mac._surface([top, win], 100001, board, previous)
        assert layer.surface == (12, (170, 60, 800, 500), [(170, 60, 230, 290)], (230, 150, 650, 300))
        painted = []
        layer._paint_surface = lambda *_: painted.append(layer.rectangle)
        layer.paint()
        layer.paint()
        assert painted == [(230, 150, 650, 300)] * 2
        assert layer.rectangle is board and board == [70, 110, 650, 300]
        win['kCGWindowBounds']['Width'] = 900
        assert mac._surface([win], 100001, board, previous) is None
        win['kCGWindowBounds']['X'] = 20
        assert mac._surface([win], 100001, board)[3] == board


def test_drag_during_measurement_and_same_rectangle_after_resize(monkeypatch):
    import contextlib
    import queue

    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(), 'ApplicationServices': Mock(),
                                  'objc': SimpleNamespace(autorelease_pool=contextlib.nullcontext)}):
        import macos_alignment as mac
        canvas = mac.MacCanvas.__new__(mac.MacCanvas)
        canvas.app = object()
        rect, initial, resized = [110, 100, 500, 250], [10, 20, 750, 400], [30, 40, 760, 405]
        events, history = queue.Queue(), [rect]
        canvas.locate = Mock(return_value=rect)
        with patch.object(mac, '_attribute', return_value=False), \
                patch.object(mac, '_frame', side_effect=[initial, resized, resized, resized]):
            canvas.refresh(events, history)
            assert events.empty()
            canvas.refresh(events, history)
            assert events.get_nowait() == {'type': 'alignment', 'rectangle': rect, 'frame': resized}
            assert history == [rect]


def test_presentation_timings_follow_lane_and_length_without_mutating_jobs(monkeypatch):
    from copy import deepcopy
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object),
                                  'Quartz': Mock(), 'objc': Mock()}):
        from macos_overlay import presentation_waves
        short = dict(agent=0, trace=[[.1, .1], [.15, .1]], indices=[0])
        long = dict(short, trace=[[.1, .1], [.8, .1]])
        waves = [[short, dict(short, agent=1)], [dict(long, agent=1)], [long]]
        original = deepcopy(waves)
        preview = presentation_waves(waves, None)
        assert preview == presentation_waves(waves, None)
        assert waves == original
        first, second = preview[0]
        assert first['timing'][0] != second['timing'][0]
        assert first['timing'][1] < presentation_waves([[long]], None)[0][0]['timing'][1] <= 1
        assert second['destination'] == long['trace'][0]
        assert 'destination' not in first  # No lane 0 in the next wave.
        assert 'destination' not in preview[-1][0]


def test_lifted_cursor_keeps_current_trace_until_next_wave(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object),
                                  'Quartz': Mock(), 'objc': Mock()}):
        from macos_overlay import MacSwarmOverlay, presentation_waves
        overlay = MacSwarmOverlay.__new__(MacSwarmOverlay)
        overlay.canvas, overlay.screen, overlay.rectangle = Mock(), (0, 0, 800, 500), (100, 50, 500, 300)
        overlay.origins, overlay.positions = {}, {}
        overlay.wave_start, overlay.wave_seconds = 0, 1
        a = dict(agent=1, trace=[[.1, .1], [.3, .1]], bounds=[.1, .1, .3, .1], indices=[0])
        b = dict(a, bounds=[.6, .2, .8, .4], indices=[1])
        scene = dict(width=500, height=300, items=[dict(kind='path'), dict(kind='text', rotation=90)])
        (first,), (second,) = presentation_waves([[a], [b]], scene)
        assert first['destination'] == pytest.approx((.7, .4))
        last = .3
        for t in (1, 1.2, 1.5, 10):
            overlay.draw_cursor(first, t)
            x, y = overlay.positions[1]
            assert last < x < .7 and .1 < y < .4
            assert overlay.canvas.create_line.call_args.args == pytest.approx((150, 80, 250, 80))
            last = x
        overlay.origins = dict(overlay.positions)
        overlay.wave_start = 10
        overlay.draw_cursor(second, 10)
        assert overlay.positions == overlay.origins
        overlay.draw_cursor(second, 12)
        assert overlay.positions[1] == pytest.approx((.7, .2))


def test_batched_mac_cursor_tracks_each_path_and_rotated_label(monkeypatch):
    from copy import deepcopy
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from layout.artwork import item_bounds, item_trace
    with patch.dict(sys.modules, {'AppKit': Mock(NSView=object, NSWindow=object),
                                  'Quartz': Mock(), 'objc': Mock()}):
        from macos_overlay import MacSwarmOverlay, presentation_waves
        items = [dict(kind='path', points=[[0, 0], [20, 10]]),
                 dict(kind='text', x=40, y=30, width=10, height=40, rotation=90),
                 dict(kind='path', points=[[80, 20], [90, 30]])]
        scene = dict(width=100, height=100, items=items)
        strokes = [[[x/100, y/100] for x,y in item_trace(item)] for item in items]
        jobs = [[dict(agent=0, indices=[0, 1, 2], bounds=[0, 0, .9, .7],
                      strokes=strokes, trace=strokes[0])],
                [dict(agent=0, indices=[0], bounds=item_bounds(items[0], 100, 100),
                      strokes=strokes[:1], trace=strokes[0])]]
        original = deepcopy(jobs)
        (job,), (next_job,) = presentation_waves(jobs, scene)
        assert jobs == original
        assert job['destination'] == next_job['trace'][0]
        assert job['strokes'][1][0] == pytest.approx((.45, .7))
        assert job['strokes'][1][1] == pytest.approx((.45, .3))
        overlay = MacSwarmOverlay.__new__(MacSwarmOverlay)
        overlay.canvas, overlay.screen, overlay.rectangle = Mock(), (0, 0, 100, 100), (0, 0, 100, 100)
        overlay.origins, overlay.positions = {0: (0, 0)}, {}
        overlay.wave_start, overlay.wave_seconds = 0, 1
        overlay.wave, overlay.samples = 1, {1: dict(visited=[])}
        arrival, finish = job['timing']
        for t in (.1, .5, .9, 1):
            overlay.canvas.reset_mock()
            overlay.draw_cursor(job, arrival + t*(finish-arrival))
            if t == .5:
                assert overlay.positions[0][0] == pytest.approx(.45)
                assert .3 < overlay.positions[0][1] < .7
        assert overlay.samples[1]['visited'] == [0, 1, 2]
        # Pen lifts do not add connecting lines between disjoint contours.
        lines = overlay.canvas.create_line.call_args_list
        assert len(lines) == 3
        assert lines[0].args == pytest.approx((0, 0, 20, 10))
        assert lines[1].args == pytest.approx((45, 70, 45, 30))
        assert lines[2].args == pytest.approx((80, 20, 90, 30))
        assert overlay.positions[0] == pytest.approx((.9, .3))
        overlay.draw_cursor(job, 1.5)
        assert 0 < overlay.positions[0][0] < .9
        assert jobs == original


@desktop
def test_mac_jsx_line_endings_are_lossless():
    text = 'H₂O\rCO₂\nsecond\r\n%0D + %25'
    with IllustratorClient() as client:
        assert client.execute_jsx(jsx_literal(text) + ';', owned_document=False) == text


@desktop
@pytest.mark.parametrize('failure', ['stale', 'other', 'add', 'ambiguous'])
def test_mac_only_replaces_identified_unreadable_new_gradients(monkeypatch, failure):
    """Exercise the real Illustrator collection, including a preexisting palette."""
    from uuid import uuid4
    monkeypatch.syspath_prepend(str(ROOT / 'examples'))
    from swarm_primitives import installation_script
    from layout.lab import Part
    scene = dict(width=180, height=80, items=[])
    Part(scene['items'], 'Fixture').box('Paint', 10, 10, 40, 55, ('#FFEEDD', '#778899', '#003344'))
    key = 'TestMacGradient' + uuid4().hex
    script = installation_script(scene, key)
    # Inject only into the private allocation step. Never patch the paint or commit.
    marker = 'gradient = doc.gradients.add();'
    assert script.count(marker) == 1
    attempt = '$.global[scene.session_key].attempts = ($.global[scene.session_key].attempts || 0) + 1;'
    if failure == 'add':
        attempt += 'throw Error("1346458189 synthetic add");'
    script = script.replace(marker, attempt + marker)
    message = 'invalid gradient' if failure == 'other' else '1346458189 synthetic MRAP'
    marker = 'if (gradient.gradientStops.length < 1)'
    assert script.count(marker) == 1
    script = script.replace(marker, 'if (!n) throw Error("' + message + '");' + marker)
    if failure == 'ambiguous':
        script = script.replace('if (match) throw err;', 'throw err;')
    state = '$.global["' + key + '"]'
    inventory = """(function(){
        var d=app.activeDocument, a=[d.gradients.length, d.swatches.length];
        for(var i=0;i<d.swatches.length;i++)a.push(d.swatches[i].name);
        return a.join('|');
    })();"""
    with IllustratorClient() as client:
        client.create_document(180, 80)
        client.lock_active_document()
        try:
            before = client.execute_jsx(inventory).split('|')
            client.execute_jsx(script)
            result = client.execute_jsx(state + '.draw([0]);')
            attempts = int(client.execute_jsx('String(' + state + '.attempts);'))
            after = client.execute_jsx(inventory).split('|')
            if failure == 'stale':
                assert result.startswith('OK|1|0|') and 'Recovered unreadable Mac gradient' in result
                assert attempts > 1
            else:
                assert result.startswith('ERROR|') and attempts == 1
            # An unproven or non-MRAP allocation must be left untouched.
            extra = 0 if failure == 'add' else 1
            assert [int(after[i])-int(before[i]) for i in (0, 1)] == [extra, extra]
            assert set(before[2:]) <= set(after[2:])
        finally:
            client.execute_jsx('delete ' + state + '; app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); "closed";')
            client.release_active_document()


@pytest.mark.parametrize('case', ['recover', 'persistent', 'windows', 'original', 'different', 'changed', 'cancel'])
def test_extra_mac_reads_are_bounded_and_only_for_unchanged_copies(tmp_path, monkeypatch, case):
    from renderer.delivery_audit import DesktopProbe, file_hash
    monkeypatch.setattr(sys, 'platform', 'win32' if case == 'windows' else 'darwin')
    ai = tmp_path/'inspection.ai'
    ai.write_bytes(b'original')
    probe = DesktopProbe(ai, tmp_path, disposable=case != 'original')
    probe.client = Mock(available=True)
    attempts = []
    failure = 'SCI_PATH_Fill read failure: 1346458189 (MRAP)'

    def execute(action, **options):
        attempts.append(action)
        if action == 'close':
            if case == 'changed' and attempts.count('close') == 2:
                ai.write_bytes(b'other')
            return
        assert action == 'open' and options == {'text_styles': True}
        if case == 'recover' and attempts.count('open') == 3:
            return {'reopened': True}
        raise IllustratorError('other' if case == 'different' else failure, code='ILLUSTRATOR_PARM')

    probe._once = execute

    def inspect():
        return probe.run('open', expected_hash=file_hash(ai), text_styles=True,
                         cancel=lambda: case == 'cancel' and attempts.count('close') == 2)

    if case == 'recover':
        result = inspect()
        assert result['reopened'] and result['inspection_retry'].count(failure) == 2
        assert attempts == ['open', 'close', 'open', 'close', 'open']
    elif case in ('changed', 'cancel'):
        with pytest.raises(ValueError if case == 'changed' else InterruptedError):
            inspect()
        assert attempts == ['open', 'close', 'open', 'close']
    else:
        with pytest.raises(IllustratorError):
            inspect()
        assert attempts == ['open', 'close'] * (3 if case == 'persistent' else 1) + ['open']
