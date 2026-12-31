"""Offline pen geometry regressions, plus an opt-in real Illustrator round trip."""
import copy
import json
import math
import os
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'examples'), str(ROOT/'src')]
from christmas_tree import build_tree
from draw_scene_with_pen import SPRITE, draw, make_replay, replay_canvas
from layout.occlusion import compile_spatial
from pen_motion import FPS, NIB, gesture_frames, pen_plan, _outline
from pen_live import Grip, LIVE_FPS, extend_ink, fit_view, place_hand, same_viewport
from swarm_primitives import validate_scene

PRISM = ROOT/'examples/specs/occluded_prism.json'


def scene(*items):
    return dict(width=300, height=400, items=list(items))


def line(*points):
    return dict(kind='path', points=points, stroke='#ABCDEF', stroke_width=.7)


def test_curved_contour_and_exact_corner_retention():
    curve = dict(line([0, 0], [100, 0], [101, 1], [101, 0]),
                 handles=[dict(right=[0, 300]), dict(left=[100, 300]), {}, {}])
    outline = _outline(curve)
    assert len(outline) > 20
    assert max(y for x, y in outline) == pytest.approx(225)
    mark, = pen_plan(scene(curve), 3, 50)
    frames = list(gesture_frames(mark))
    vertices = [p for f in frames if 'vertices' in f for p in f['vertices'][1:]]
    assert [100, 0] in vertices and [101, 1] in vertices
    assert frames[-1]['tip'] == [101, 0]
    assert mark['width'] == .7
    assert sum(f['phase'] == 'commit' for f in frames) == 1


def test_rounded_rect_follows_arcs_and_closes():
    rect = dict(kind='rect', x=0, y=0, width=50, height=100, radius=8)
    outline = _outline(rect)
    assert outline[0] == outline[-1] == (8, 0)
    assert (0, 0) not in outline and (50, 8) in outline


def test_lift_hole_and_touching_paths():
    ring = dict(line([0, 0], [80, 0], [80, 80], [0, 80]), closed=True,
                hole=dict(points=[[10, 10], [10, 30], [30, 30]], handles=[{}, {}, {}]))
    mark, = pen_plan(scene(ring), 5, 50)
    outer, hole = mark['strokes']
    assert outer['start'] == [0, 80]  # nearest to the initial tip
    assert hole['approach'][-1] == hole['start']
    frames = list(gesture_frames(mark))
    assert all('vertices' not in f for f in frames if f['phase'] == 'lift')
    assert sum(f.get('begin', False) for f in frames) == 2
    assert sum(f['phase'] == 'commit' for f in frames) == 1
    a, b = pen_plan(scene(line([2, 4], [6, 8]), line([6, 8], [6, 8], [10, 9])), 3, 70)
    assert not b['strokes'][0]['approach']
    assert b['previous'] == list(gesture_frames(a))[-1]['tip'] == [6, 8]


def test_text_is_one_placement_and_directional_arrows_stay_authored():
    text = dict(kind='text', x=285, y=20, width=14, height=12)
    arrow = dict(line([0, 0], [250, 26]), kind='arrow')
    a, b = pen_plan(scene(text, arrow), 6, 60)
    assert a['strokes'][0]['steps'] == [[[285, 26]]]
    assert b['strokes'][0]['start'] == [0, 0]
    assert sum(len(list(gesture_frames(m))) for m in (a, b)) == 6*FPS


def test_spatial_order_and_immutable_original():
    compiled = compile_spatial(json.loads(PRISM.read_text(encoding='utf8')))
    before = copy.deepcopy(compiled)
    marks = pen_plan(compiled, 9, 116)
    assert [m['index'] for m in marks] == compiled['stack_order']
    assert compiled == before


def test_no_hover_for_a_lone_label_or_a_tiny_stroke():
    text = dict(kind='text', x=30, y=305, width=14, height=12)
    a, b = pen_plan(scene(text, line([30, 311], [30.1, 311])), 120, 60)
    assert len(list(gesture_frames(a))) <= 7
    assert len(list(gesture_frames(b))) <= 6


def test_open_path_with_coincident_ends_keeps_its_seam():
    path = line([250, 0], [25, 310], [60, 10], [250, 0])
    mark, = pen_plan(scene(path), 3, 50)
    assert mark['strokes'][0]['start'] == [250, 0]


def test_grip_keeps_historical_nib_and_steady_contact():
    with Image.open(SPRITE) as source:
        assert tuple(round(n*d) for n,d in zip(NIB, source.size)) == (87, 636)
        assert source.getpixel((87,636))[3] > 120
    hand = Grip(SPRITE, 304)
    pos = (135, 220)
    origin = place_hand(pos, hand.size)
    for x, n, d, p in zip(origin, NIB, hand.size, pos):
        assert abs(x+n*d-p) <= .5
    for i in range(17):
        frame = Image.new('RGBA', (500, 450))
        hand.paint(frame, pos, i/16)
        left, top, right, bottom = frame.getchannel('A').point(lambda v: 255 if v>100 else 0).getbbox()
        assert abs(left-pos[0]) < 2
        assert frame.getpixel((pos[0]+1,pos[1]))[3] > 90
        assert right-left > 250 and bottom-top > 180


def test_live_view_and_prepaint_preserve_stacking():
    s = compile_spatial(json.loads(PRISM.read_text(encoding='utf8')))
    width = 116
    w,h,cx,cy = fit_view(s['width'], s['height'], width)
    for span, center, paper, nib, d in zip((w,h), (cx,cy), (400,230), NIB, (width,width*2/3)):
        assert center-span/2 < -nib*d
        assert center+span/2 > paper+(1-nib)*d
    plan = pen_plan(s, 12, width, LIVE_FPS, 1)
    assert [m['index'] for m in plan] == s['stack_order'][1:]
    for mark in plan:
        frames = list(gesture_frames(mark))
        assert frames[-1]['phase']=='commit'
        for i, frame in enumerate(frames):
            if frame['phase']=='lift':
                assert 0 <= frame['lift'] <= 1
            elif frame['begin'] and i:
                assert frames[i-1]['lift'] == 0
                assert frames[i-1]['tip'] == frame['vertices'][0]
    with pytest.raises(ValueError):
        pen_plan(s, 12, width, LIVE_FPS, len(s['items']))


def test_only_scrollbar_rounding_is_tolerated():
    rect = (92, 118, 1748, 999)
    assert same_viewport(rect, (92,118,1747,998))
    assert not same_viewport(rect, (91,118,1747,998))
    assert not same_viewport(rect, (92,118,1746,999))


def test_live_ink_is_antialiased_and_stops_at_lift():
    ink = Image.new('RGBA', (128, 128))
    color = (60, 150, 210, 255)
    extend_ink(ink, [(12, 24), (45, 37), (65, 91)], color, 3.2)
    assert ink.getpixel((65, 91)) == color
    assert any(0 < a < 255 for a in ink.getchannel('A').getdata())
    before = ink.tobytes()
    extend_ink(ink, [(91, 7), (91, 7)], color, 4)
    assert before == ink.tobytes()
    extend_ink(ink, [(92, 7), (150, 13)], color, 3)
    assert ink.getpixel((79, 49)) == (0, 0, 0, 0)


def test_tree_all_frames_continuous_even_under_short_budget():
    tree = build_tree()
    validate_scene(tree)
    assert len({item['layer'] for item in tree['items']}) == 6
    assert len({item['id'] for item in tree['items']}) == 243
    plan = pen_plan(tree, 3, 232)
    tip = plan[0]['previous']
    diagonal = math.hypot(tree['width'], tree['height'])
    for mark in plan:
        assert mark['previous'] == tip
        frames = list(gesture_frames(mark))
        assert frames[-1]['phase'] == 'commit'
        for frame in frames:
            if frame['phase'] == 'lift':
                assert math.dist(frame['tip'], tip) <= .055*diagonal
            else:
                assert frame['vertices'][0] == tip
                assert math.dist(frame['tip'], tip) <= .04*diagonal
            tip = frame['tip']


def test_dense_scene_all_frames_continuous_even_under_short_budget():
    art = scene(*(dict(line([10, y], [285, y+1]), id=f'line_{y}', layer='Lines')
                  for y in range(1, 380, 2)))
    validate_scene(art)
    plan = pen_plan(art, 3, 80)
    tip = plan[0]['previous']
    diagonal = math.hypot(art['width'], art['height'])
    for mark in plan:
        assert mark['previous'] == tip
        frames = list(gesture_frames(mark))
        assert frames[-1]['phase'] == 'commit'
        for frame in frames:
            if frame['phase'] == 'lift':
                assert math.dist(frame['tip'], tip) <= .055*diagonal
            else:
                assert frame['vertices'][0] == tip
                assert math.dist(frame['tip'], tip) <= .04*diagonal
            tip = frame['tip']


def test_replay_blank_start_edge_grip_and_clean_final_hold(tmp_path):
    # A full-bleed background used to crop the entire grip at the right edge.
    art = dict(width=100, height=100, items=[line([100, 0], [100, 100])])
    stage = Image.new('RGB', (100, 100), '#214161')
    stage.save(tmp_path/'stage-01.png')
    plan = pen_plan(art, 3, 30)
    encoder = MagicMock(returncode=0)
    with patch('draw_scene_with_pen.subprocess.Popen') as popen:
        popen.return_value.__enter__.return_value = encoder
        count = make_replay(art, tmp_path, 'ffmpeg', tmp_path, plan, 30)
    canvas, margin = replay_canvas(stage.size, 30)
    writes = encoder.stdin.write.call_args_list
    assert len(writes) == count+2*FPS

    def read_frame(i):
        return Image.frombytes('RGB', canvas.size, writes[i].args[0])

    board = (margin, margin, margin+100, margin+100)
    assert read_frame(0).crop(board).getcolors() == [(10000, (255, 255, 255))]
    outside = (margin+100, 0, canvas.width, canvas.height)
    landing = 1+len(plan[0]['strokes'][0]['approach'])
    assert read_frame(landing).crop(outside).tobytes() != canvas.crop(outside).tobytes()
    canvas.paste(stage, (margin, margin))
    assert all(call.args[0] == canvas.tobytes() for call in writes[count:])


@pytest.mark.skipif(os.environ.get('ILLUSTRATOR_INTEGRATION') != '1', reason='Desktop and FFmpeg')
def test_pen_saved_copy_and_reference(tmp_path):
    report = draw(json.loads(PRISM.read_text(encoding='utf8')), tmp_path/'pen', 9,
                  PRISM.with_name('occluded_prism_reference.png'))
    assert report['saved_copy_verified'] and report['path_items'] == 7
    assert report['verified_occlusions'] == 8
    assert all(p['passed'] for p in report['reference_probes'])
    assert (tmp_path/'pen/single-pen.mp4').stat().st_size > 0
