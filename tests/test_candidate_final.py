# -*- coding: utf-8 -*-
"""Local and hosted pre-release contracts. Do not require archived audit inputs."""
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"examples")]
from layout.artwork import validate_scene
from layout.lab import route
from models.figure_spec import FigureSpec
from renderer.svg_renderer import render_artwork_svg
from renderer.svg_text import font_attrs


@pytest.mark.parametrize("field", [
    {"canvas": {"width": True}}, {"canvas": {"margin": False}},
    {"style": {"stroke_width": True}}, {"style": {"text": {"size": True}}},
    {"layout": {"spacing": False}}, {"title": False},
    {"nodes": [{"id": "a", "label": True}]},
    {"edges": [{"id": "c", "source": "a", "target": "b", "arrow_style": {"head": "false"}}]},
])
def test_no_coerced_booleans(field):
    data = dict(nodes=[dict(id="a"), dict(id="b")])
    with pytest.raises(ValueError, match="[Bb]oolean"):
        FigureSpec.parse_obj({**data, **field})
    data["edges"] = [dict(id="c", source="a", target="b", arrow_style={"head": False})]
    assert FigureSpec.parse_obj(data).edges[0].arrow_style.head is False


def path(**fields):
    item = dict(id="test", kind="path", stroke="#123456", stroke_width=1,
                layer="Ink", points=[[1, 1], [5, 5], [10, 10]])
    return dict(width=100, height=100, items=[{**item, **fields}])


@pytest.mark.parametrize("fields", [dict(dash=[0, 0]), dict(dash=[True]), dict(dash="12"),
                                    dict(points=[[0, 0], [5, 5], [5, 5]]), dict(closed="false"),
                                    dict(points=[[1, 2], [True, 2]])])
def test_path_contract(fields):
    for check in (validate_scene, render_artwork_svg):
        with pytest.raises(ValueError):
            check(path(**fields))
        check(path(points=[[1, 1], [1, 1]], handles=[{"right":[5, 4]}, {"left":[6, 3]}],
                   dash=[0, 2]))


def test_route_does_not_append_duplicate_after_cubic():
    ports = {"a": [1, 1], "b": [30, 30]}
    items = []
    route(items, "Tube", ports, "a", "b", [(5, 6, 20, 22, 30, 30)], "#225588")
    assert items[0]["points"] == [[1, 1], [30, 30]]
    assert items[0]["handles"] == [{"right": [5, 6]}, {"left": [20, 22]}]
    validate_scene(dict(width=100, height=100, items=items, ports=ports))


def test_geometry_arrow_selector():
    from verify_delivery import arrow_plan_hints
    scene = path(kind="arrow", arrow_backend="geometry", dash=[3, 2])
    plan = SimpleNamespace(parts=[SimpleNamespace(native_names=["SCI_PATH_test"])])
    assert "SCI_ARROW_test" in arrow_plan_hints(scene, plan)[0]
    scene["items"][0].pop("dash")
    assert not arrow_plan_hints(scene, plan)


def test_polyline_and_ring_require_actual_geometry():
    from renderer.delivery_geometry import primitive_signature
    def row(points, closed):
        return dict(kind="PathItem", paths=[dict(closed=closed, nodes=[[p, p, p] for p in points])])
    points = [[1, 1], [5, 6], [6, 3]]
    assert primitive_signature("polyline", [row(points, False)])
    assert not primitive_signature("polyline", [row(points, True)])
    assert not primitive_signature("polyline", [row(points + [points[-1]], False)])
    assert not primitive_signature("ring", [row(points, True)])


def rotated(angle=90):
    return dict(width=400, height=300, items=[dict(
        id="ion", kind="text", layer="Labels", text="X2 + y3", x=100, y=50,
        width=200, height=180, align="left", rotation=angle, size=12, font="ArialMT",
        fill="#123456", runs=[dict(start=1, length=1, size=8, shift=-8),
                              dict(start=6, length=1, size=20, shift=11)])])


def test_reset_shift_and_font_fallback(tmp_path):
    for font in ("NotoSansCJKsc", "PingFangSC"):
        stack = font_attrs(font, set())["font-family"].split(", ")
        assert len(stack) == len(set(stack))
    s = rotated()
    s["items"][0]["runs"].append(dict(start=1, length=1, shift=0))
    render_artwork_svg(s, tmp_path/"ion.svg")
    first = ET.parse(tmp_path/"ion.svg").find(".//{*}tspan/{*}tspan")
    assert first.text == "2" and first.get("dy") is None


@pytest.mark.skipif(not os.environ.get("SVG_TEST_BROWSER"), reason="Requires Chromium")
@pytest.mark.parametrize("angle", [90, 32, -47])
def test_rotated_script_envelope(angle, tmp_path):
    from compare_backends import chromium
    s = rotated(angle)
    filename = tmp_path/"ion.svg"
    render_artwork_svg(s, filename)
    image, dom = chromium(os.environ["SVG_TEST_BROWSER"], filename.read_bytes(), (800, 600))
    x, y, w, h = dom["boxes"]["ion"]
    assert abs(x-100) < 2 and abs(y+h/2-140) < 2
    assert image.crop((2*x, 2*y, 2*(x+w), 2*(y+h))).convert("L").getextrema()[0] < 100


@pytest.mark.skipif(os.environ.get("ILLUSTRATOR_INTEGRATION") != "1", reason="Illustrator desktop")
def test_native_zero_shift_after_override(tmp_path):
    from render_artwork import render_artwork
    from renderer.delivery_audit import DesktopProbe
    s = rotated()
    s["items"][0]["runs"].append(dict(start=1, length=1, shift=0))
    ai = tmp_path/"ion.ai"
    render_artwork(s, ai, close_after_render=True)
    probe = DesktopProbe(ai, tmp_path)
    with probe.client:
        try:
            row = probe.run("open", text_styles=True)["rows"][0]
            assert row["editable"] and row["styles"][1][2] == 0 and row["styles"][6][2] == 11
            assert abs(row["bounds"][0]-100) < .1
        finally:
            if probe.client.available:
                probe.run("close")
