"""Local pixel metrics plus optional Chromium regressions. No Adobe process required."""
import os
from pathlib import Path
import sys

import pytest
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"examples")]
from backend_cases import cases
from compare_backends import chromium, pixel_metrics, pixel_size
from layout.artwork import validate_scene
from photoreactor.check_pixels import check_pixels
from renderer.svg_renderer import render_artwork_svg


@pytest.mark.parametrize("color", [(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 33), (0, 0, 32)])
def test_channel_threshold(color):
    a = Image.new("RGB", (10, 10))
    b = a.copy()
    b.putpixel((4, 5), color)
    m = pixel_metrics(a, b, a.size, 1)
    assert m["changed_pixels"] == int(max(color) > 32)
    assert m["mae"] == pytest.approx(sum(color) / 300)
    if color == (0, 0, 255):
        assert not m["legacy_luma"]


def test_thin_line_displacement_and_rounding():
    a = Image.new("RGB", (12, 10), "white")
    b = Image.new("RGB", (11, 10), "white")
    for y in range(10):
        a.putpixel((3, y), (255, 255, 0))
        b.putpixel((4, y), (255, 255, 0))
    m = pixel_metrics(a, b, (5.5, 5), 2, boxes={"label": (1.5, 0, .5, 5), "nested": (1.5, 0, .5, 1)})
    assert m["changed_by_region"] == {"inside_dom_boxes": 10, "outside_dom_boxes": 10}
    assert m["changed_pixels"] == 20 and m["changed_bounds"] == (3, 0, 5, 10)
    assert m["canvas"]["padding"]
    a.putpixel((11, 9), (0, 0, 0))
    assert pixel_metrics(a, b, (5.5, 5), 2)["changed_pixels"] == 21
    for wrong in [(5, 5), (6, 5), (5.5, 4)]:
        with pytest.raises(ValueError):
            pixel_metrics(a, b, wrong, 2)
    with pytest.raises(ValueError):
        pixel_metrics(Image.new("RGB", (13, 10)), b, (5.5, 5), 2)

def test_integer_canvas_cannot_claim_rounding():
    with pytest.raises(ValueError, match="native canvas"):
        pixel_metrics(Image.new("RGB", (9, 10)), Image.new("RGB", (10, 10)), (5, 5), 2)


def test_photoreactor_rejects_wrong_preview_scale(tmp_path):
    path = tmp_path / "wrong.png"
    Image.new("RGB", (2112, 1261), "white").save(path)
    with pytest.raises(ValueError, match="Photoreactor preview"):
        check_pixels(dict(cases())["photoreactor"], path)


@pytest.mark.skipif(not os.getenv("SVG_TEST_BROWSER"), reason="Requires Chromium")
def test_photoreactor_landmarks_and_clipping(tmp_path):
    source = dict(cases())["photoreactor"]
    scene = validate_scene(source)
    svg, png = tmp_path / "test.svg", tmp_path / "preview.png"
    render_artwork_svg(source, svg)
    size = pixel_size((scene["width"], scene["height"]), 2)

    def sample(data):
        image, _ = chromium(os.environ["SVG_TEST_BROWSER"], data, size)
        image.save(png)
        return check_pixels(scene, png)

    data = svg.read_bytes()
    checks = sample(data)
    assert len(checks) == 18 and all(row["passed"] for row in checks)
    # A missing stroke and a lost clipping mask affect few pixels globally.
    for attr, replacement, label in [
        (b'id="SCI_PATH_Routes_Feed"', b'display="none"', "Routes_Feed"),
        (b'clip-path="url(#def_SCI_PATH_Enlargement_Detail_Clip)"', b'', "Outside lens"),
    ]:
        assert data.count(attr) == 1
        with pytest.raises(ValueError, match=label):
            sample(data.replace(attr, replacement))
