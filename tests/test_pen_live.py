"""Live pen regressions, independent of the legacy replay and the swarm renderer."""
from contextlib import nullcontext
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

from PIL import Image
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'examples'), str(ROOT/'src')]
import pen_live as live
from illustrator.guarded_client import GuardedIllustratorClient
from pen_motion import pen_plan
from swarm_primitives import installation_script


def test_ink_matches_premultiplied_coverage_at_edges_and_overlaps():
    pixels = Image.new('RGBA', (96, 60))
    color = (111, 164, 142, 255)
    live.extend_ink(pixels, [(5, 9), (88, 40)], color, 3.2)
    edges = [p for p in pixels.getdata() if 0 < p[3] < 255]
    assert len(edges) > 50
    for *rgb, alpha in edges:
        assert rgb == pytest.approx([v*alpha/255 for v in color[:3]], abs=.51)
    live.extend_ink(pixels, [(5, 25), (88, 25)], (255, 60, 20, 128), 4)
    assert pixels.getpixel((8, 25)) == (128, 30, 10, 128)
    assert all(max(p[:3]) <= p[3] for p in pixels.getdata())


@pytest.mark.parametrize('scale', [1, 1.25, 1.5, 2])
def test_viewport_needs_one_unambiguous_physical_match(scale):
    rect = (-1600, 100, -1600+int(800*scale), 100+int(440*scale))
    expected = (800*scale, 440*scale)
    dpi = {'awareness':'per-monitor', 'window_dpi':round(96*scale)}
    assert live.match_viewport([(42,rect)], expected, dpi) == (42,rect)
    with pytest.raises(RuntimeError, match='Ambiguous'):
        live.match_viewport([(42,rect), (43,(0,0,*expected))], expected, dpi)


def test_scaled_ruler_and_missing_viewports_are_diagnosed():
    for candidates in ([], [(1,(0,0,1200,750))], [(2,(8,8,788,488))]):
        with pytest.raises(RuntimeError) as error:
            live.match_viewport(candidates, (800,500), {'awareness':'system', 'window_dpi':144})
        text = str(error.value)
        assert all(word in text for word in ('800', '500', 'system', '144', 'rulers', 'scaling'))
        if candidates:
            assert str(candidates[0][1]) in text and 'scale=' in text


def test_pen_wrapper_leaves_the_shared_renderer_redraw_in_place():
    code = live.commit_script('session', [2], (1., [0, 100, 200, 0]))
    assert code.count('s.draw(') == 1 and 'app.redraw(' not in code
    assert code.index("drift('before')") < code.index('s.draw(') < code.index("drift('after')")
    shared = installation_script(dict(items=[], width=100, height=100), 'test')
    assert re.search(r'app\.redraw\(\);\s*return "OK\|"\s*\+\s*leafCount', shared)


@pytest.mark.parametrize('result', ['OK|1|0|', 'ERROR|draw failed', 'VIEW_CHANGED|after|zoom=2'])
def test_clean_hand_is_published_only_after_verified_commit(monkeypatch, result):
    # Exercise the synchronous handoff without Win32, Illustrator or video encoding.
    rect = (0,0,100,60)
    gui = MagicMock()
    gui.GetForegroundWindow.return_value = 8
    gui.GetWindowRect.return_value = rect
    api = SimpleNamespace(GetAsyncKeyState=lambda key: 0)
    for name, value in [('pywintypes', MagicMock()), ('win32gui',gui), ('win32api',api),
                        ('swarm_draw', SimpleNamespace(illustrator_window=lambda: 8))]:
        monkeypatch.setitem(sys.modules, name, value)
    monkeypatch.setattr(live, '_dpi_info', lambda *_: {})
    monkeypatch.setattr(live, '_viewport', lambda *_: (42,rect,rect,(1.,[0,60,100,0])))
    monkeypatch.setattr(live, 'time', SimpleNamespace(sleep=lambda _: None, perf_counter=lambda: 1.))
    events = []
    staged = None

    def stage(image):
        nonlocal staged
        staged = image

    def publish():
        events.append(staged)

    def execute(script):
        if 's.draw(' in script:
            events.append('commit')
            return result
        return 'activated'

    monkeypatch.setattr(live, '_surface', lambda *_: nullcontext((stage,publish)))
    source = ROOT/'examples/assets/cartoon_stylus.png'
    scene = dict(width=100, height=60, items=[dict(kind='path', id='stroke', stroke='#FF0000',
                                                points=[[10,30],[60,30]], stroke_width=4)])
    plan = pen_plan(scene, 3, 24, live.LIVE_FPS)
    args = (SimpleNamespace(execute_jsx=execute), scene, plan, 's', source, 24)
    if not result.startswith('OK|'):
        error = InterruptedError if result.startswith('VIEW_CHANGED|') else RuntimeError
        with pytest.raises(error, match=re.escape(result)):
            live.run_live(*args)
        assert events[-1] == 'commit' and events.count('commit') == 1
        return
    report = live.run_live(*args)
    index = events.index('commit')
    before, after = events[index-1], events[index+1]
    assert before.getpixel((20,30)) == (255,0,0,255)
    assert after.getpixel((20,30)) == (0,0,0,0)
    grip = (64,10,90,44)
    assert after.crop(grip).getbbox()
    assert before.crop(grip).tobytes() == after.crop(grip).tobytes()
    assert len(report['clear_seconds']) == 1


@pytest.mark.skipif(os.environ.get('ILLUSTRATOR_INTEGRATION') != '1', reason='Interactive Illustrator')
def test_real_view_drift_rejected_without_repeating_draw():
    with GuardedIllustratorClient() as client:
        client.create_document(400, 230)
        client.lock_active_document()
        try:
            raw = client.execute_jsx('var v=app.activeDocument.views[0];v.zoom+"|"+v.bounds.join(",");')
            zoom, bounds = raw.split('|')
            view = float(zoom), list(map(float,bounds.split(',')))
            # The test uses only view changes in an empty, owned document.
            stub = '({draw:function(){throw Error("unexpected draw");}})'
            client.execute_jsx('var v=app.activeDocument.views[0];v.zoom*=1.2;app.redraw();"zoomed";')
            assert client.execute_jsx(live.commit_script(stub,[0],view)).startswith('VIEW_CHANGED|before|')
            raw = client.execute_jsx('var v=app.activeDocument.views[0];v.zoom+"|"+v.bounds.join(",");')
            zoom, bounds = raw.split('|')
            view = float(zoom), list(map(float,bounds.split(',')))
            pan = """({draw:function(){
                var v=app.activeDocument.views[0], c=v.centerPoint;
                v.centerPoint=[c[0]+10,c[1]];app.redraw();return 'OK|1|0|';
            }})"""
            assert client.execute_jsx(live.commit_script(pan,[0],view)).startswith('VIEW_CHANGED|after|')
        finally:
            if client.available:
                client.execute_jsx('app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); "closed";')
                client.release_active_document()
