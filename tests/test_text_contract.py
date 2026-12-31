"""Actual consumers plus failure boundaries shared by local and CI runs."""
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"examples")]
from backend_cases import cases
from compare_backends import chromium, check_text
from layout.artwork import validate_scene, validate_arrow
from renderer.svg_renderer import render_artwork_svg
from text_matrix import matrix

BROWSER = pytest.mark.skipif(not os.getenv("SVG_TEST_BROWSER"), reason="Requires Chrome")
DESKTOP = pytest.mark.skipif(os.getenv("ILLUSTRATOR_INTEGRATION") != "1", reason="Illustrator desktop")


def check_position(item, bounds, tolerance):
    left, top, width, height = bounds
    fraction = {"left": 0, "center": .5, "right": 1}[item["align"]]
    assert abs(left + width*fraction - item["x"] - item["width"]*fraction) < tolerance
    assert abs(top + height/2 - item["y"] - item["height"]/2) < tolerance


def test_matrix_structure(tmp_path):
    d = tmp_path/"matrix.svg"
    result = render_artwork_svg(matrix(), d)
    assert result["text_blocks"] == 33
    assert any("AbsentFixtureFace" in w for w in result["warnings"])
    assert not any("MicrosoftYaHei" in w for w in result["warnings"])
    root = ET.parse(d)
    assert len(root.findall(".//{*}text")) == 33
    assert "PingFang SC" in root.find(".//*[@data-source-id='Mixed']").get("font-family")
    assert root.find(".//*[@data-font='TimesNewRomanPS-ItalicMT']").get("font-style") == "italic"


@BROWSER
@pytest.mark.parametrize("name", ["text_matrix", "refraction", "component_process"])
def test_browser_text_and_paint(name, tmp_path):
    from PIL import ImageStat
    scene = matrix() if name == "text_matrix" else dict(cases())[name]
    path = tmp_path/"case.svg"
    render_artwork_svg(scene, path)
    scene = validate_scene(scene)
    img, m = chromium(os.environ["SVG_TEST_BROWSER"], path.read_bytes(),
                      (2*scene["width"], 2*scene["height"]))
    check_text(scene, ET.parse(path), m["boxes"])
    assert m["boxes"]
    for item in scene["items"]:
        if item["kind"] == "text":
            x, y, w, h = m["boxes"][item["id"]]
            if item["id"].startswith("Cell"):
                check_position(item, (x, y, w, h), 3)
                crop = img.crop((2*x, 2*y, 2*(x+w), 2*(y+h)))
                assert min(crop.convert("L").getextrema()) < 150
    if name == "refraction":
        # Blue water field is a gradient, away from rays and labels.
        assert img.getpixel((95, 640)) != img.getpixel((95, 960))
        assert ImageStat.Stat(img).stddev[0] > 10


@DESKTOP
def test_saved_matrix_styles_and_positions(tmp_path):
    from render_artwork import render_artwork
    from renderer.delivery_audit import DesktopProbe
    ai = tmp_path/"matrix.ai"
    result = render_artwork(matrix(), ai, close_after_render=True)
    assert "AbsentFixtureFace" in result["warnings"]
    probe = DesktopProbe(ai, tmp_path)
    with probe.client:
        try:
            rows = probe.run("open", text_styles=True)["rows"]
        finally:
            if probe.client.available:
                probe.run("close")
    labels = {r["name"][9:]: r for r in rows if r["kind"] == "TextFrame"}
    assert len(labels) == 33
    for item in matrix()["items"]:
        if item["kind"] != "text":
            continue
        label = labels[item["id"]]
        assert label["editable"] and label["text"].replace("\r", "\n") == item["text"]
        if item["id"].startswith("Cell"):
            x, y, right, bottom = label["bounds"]
            check_position(item, (x, y, right-x, bottom-y), .25)
    styles = labels["Formula"]["styles"]
    assert styles[6] == ["TimesNewRomanPS-ItalicMT", 26, 0, "#ac3652"]
    assert styles[1][2] == -5 and styles[7][2] == 9
    assert styles[11][0] == "Arial-BoldMT"
    assert labels["Mixed"]["styles"][5][0] == "TimesNewRomanPS-BoldItalicMT"
    assert labels["Fallback"]["styles"][0][0] == "ArialMT"


@pytest.mark.parametrize("field", ["opacity", "width", "x", "stroke_width", "size", "rotation"])
def test_invalid_numbers(field):
    scene = matrix()
    scene["items"][1][field] = True
    with pytest.raises(ValueError):
        validate_scene(scene)


def test_numeric_limits_and_metadata(tmp_path):
    s = matrix()
    s["title"] = "α < β"
    render_artwork_svg(s, tmp_path/"test.svg")
    assert ET.parse(tmp_path/"test.svg").find("{*}title").text == s["title"]
    s["items"][-1]["runs"][0]["shift"] = False
    with pytest.raises(ValueError):
        validate_scene(s)
    arrow = dict(stroke="#333333", stroke_width=2, points=[[0, 0], [1, 1], [1, 1], [2, 2]])
    with pytest.raises(ValueError):
        validate_arrow(arrow)
    validate_arrow(dict(arrow, handles=[{}, {"right": [1, 2]}, {"left": [2, 2]}, {}]))


@pytest.mark.parametrize("backend", ["svg", "illustrator"])
def test_cli_bom_and_invalid_json(tmp_path, backend):
    path = tmp_path/"input.json"
    cmd = [sys.executable, str(ROOT/"examples/render_spec.py"), str(path),
           "--backend", backend, "--validate-only"]
    path.write_bytes(b"\xef\xbb\xbf" + (ROOT/"examples/specs/pm25_workflow.json").read_bytes())
    subprocess.run(cmd, check=True, capture_output=True)
    path.write_bytes(b"{")
    p = subprocess.run(cmd, capture_output=True)
    assert p.returncode == 1 and b"Figure render failed" in p.stderr and b"Traceback" not in p.stderr
