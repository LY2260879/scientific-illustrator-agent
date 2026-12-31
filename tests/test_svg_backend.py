"""Offline parity and refusal tests. Never open a desktop or require an SVG engine."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree as ET

import pytest
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"examples")]
from backend_cases import cases, refraction
from layout.artwork import prepare_arrow, validate_scene
from layout.occlusion import group_path
from models.figure_spec import FigureSpec
from renderer.svg_renderer import render_artwork_svg, render_figure_svg

NS = "{http://www.w3.org/2000/svg}"
INK = "{http://www.inkscape.org/namespaces/inkscape}"


def check_segments(pen, points, handles, closed):
    handles = handles or [{} for _ in points]
    op, coords = pen.pop(0)
    assert op == "moveTo" and coords[0] == pytest.approx(points[0], abs=1e-8)
    for i in range(len(points) if closed else len(points)-1):
        j = (i+1) % len(points)
        p = handles[i].get("right", points[i])
        q = handles[j].get("left", points[j])
        op, coords = pen.pop(0)
        if tuple(p) == tuple(points[i]) and tuple(q) == tuple(points[j]):
            assert op == "lineTo"
        else:
            assert op == "curveTo"
            assert coords[0] == pytest.approx(p, abs=1e-8)
            assert coords[1] == pytest.approx(q, abs=1e-8)
        assert coords[-1] == pytest.approx(points[j], abs=1e-8)
    assert pen.pop(0)[0] == ("closePath" if closed else "endPath")


@pytest.mark.parametrize("name,source", cases())
def test_shared_scene_geometry(name, source, tmp_path):
    before = deepcopy(source)
    scene = validate_scene(source)
    file = tmp_path/"out.svg"
    report = render_artwork_svg(source, file)
    assert source == before
    root = ET.parse(file).getroot()
    assert root.tag == NS+"svg"
    assert set(e.tag[len(NS):] for e in root.iter()) <= {
        "svg", "g", "defs", "clipPath", "rect", "ellipse", "path", "text", "tspan",
        "linearGradient", "radialGradient", "stop"}
    ids = [e.get("id") for e in root.iter() if "id" in e.attrib]
    assert len(ids) == len(set(ids))
    parents = {child: parent for parent in root.iter() for child in parent}
    objects = {e.get("data-source-id"): e for e in root.iter() if "data-source-id" in e.attrib}
    assert len(objects) == report["objects"] == len(scene["items"])
    order = list(objects)
    for relation in scene.get("occlusions", []):
        assert order.index(relation["back"]) < order.index(relation["front"])
    for o in scene["items"]:
        e = objects[o["id"]]
        ancestor = parents[e]
        if o.get("clipping"):
            assert ancestor.tag == NS+"clipPath"
            ancestor = root.find(f".//*[@clip-path='url(#{ancestor.get('id')})']")
        for label in reversed([o["layer"], *group_path(o)]):
            assert ancestor.get(INK+"label") == label
            ancestor = parents[ancestor]
        assert ancestor == root
        assert float(e.get("opacity", "1")) == pytest.approx(o.get("opacity", 100)/100)
        if o["kind"] in ("path", "arrow"):
            pen = RecordingPen()
            parse_path(e.get("d"), pen)
            if o["kind"] == "arrow":
                outline = prepare_arrow(o)["geometry"]["outline"]
                check_segments(pen.value, [k["anchor"] for k in outline], outline, True)
                assert e.get("fill") == o["stroke"]
            else:
                check_segments(pen.value, o["points"], o.get("handles"), o.get("closed"))
                if o.get("hole"):
                    assert e.get("fill-rule") == "evenodd"
                    check_segments(pen.value, closed=True, **o["hole"])
            assert not pen.value
        if o["kind"] == "text":
            assert e.tag == NS+"text"
            assert "\n".join("".join(r.itertext()) for r in e) == o["text"].replace("\r\n", "\n")
            assert e.get("data-font") == o["font"]
        if "gradient" in o:
            grad = root.find(f".//*[@id='{e.get('fill')[5:-1]}']")
            assert len(grad) == len(o["gradient"]["stops"])
            for stop, spec in zip(grad, o["gradient"]["stops"]):
                assert stop.get("stop-color") == spec["color"]
                assert float(stop.get("offset")) == pytest.approx(spec["offset"]/100)
                assert float(stop.get("stop-opacity")) == pytest.approx(spec.get("opacity", 100)/100)
        elif o["kind"] != "arrow" and o.get("fill"):
            assert e.get("fill") == o["fill"]
        if o.get("stroke") and o["kind"] != "arrow":
            assert e.get("stroke") == o["stroke"]
            assert float(e.get("stroke-width")) == pytest.approx(o["stroke_width"])


def test_cli_without_site_packages_or_illustrator(tmp_path):
    cmd = [sys.executable, "-S", "-c", """import sys, runpy
sys.modules["illustrator"] = None
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0],run_name="__main__")""", str(ROOT/"examples/render_artwork.py"),
           str(ROOT/"examples/specs/component_process.json")]
    path = tmp_path/"new"/"test.svg"
    result = subprocess.run(cmd+["--output", str(path)], cwd=tmp_path, capture_output=True, check=True)
    assert json.loads(result.stdout)["objects"] == 37 and path.exists()
    for flags in (["--backend", "illustrator", "--output", "test.svg"], ["--output", "test.ai"],
                  ["--delivery-plan", "test.json"], ["--preview-scale", "50"], ["--reference", "x"]):
        args = flags if flags[1] == "illustrator" else ["--backend", "svg", *flags]
        result = subprocess.run(cmd+args, cwd=tmp_path, capture_output=True)
        assert result.returncode == 2 and b"ModuleNotFoundError" not in result.stderr
    with pytest.raises(FileExistsError):
        render_artwork_svg(refraction(), path)


@pytest.mark.parametrize("file,counts", [("reference_demo", (3, 1)), ("pm25_workflow", (21, 8))])
def test_figure_spec(tmp_path, file, counts):
    spec = FigureSpec.parse_file(ROOT/f"examples/specs/{file}.json")
    out = tmp_path/"figure.svg"
    result = render_figure_svg(spec, out)
    assert (result["objects"], result["text_blocks"]) == counts
    root = ET.parse(out).getroot()
    for edge in spec.edges:
        assert root.find(f".//*[@id='SCI_EDGE_{edge.id}']/{NS}path") is not None
    if file == "pm25_workflow":
        assert len(root.find(".//*[@id='SCI_TEXT_data']")) == 2
        assert root.find(".//*[@id='SCI_NODE_strategy']").get("fill") == "#D9EEE9"


def test_masks_transforms_and_escaping(tmp_path):
    common = dict(layer="A & B", group="g", kind="rect", x=0, y=0, width=50, height=25)
    scene = dict(width=200, height=100, items=[
        dict(common, id="a b", fill="#FFFFFF", svg={"mask": True}, opacity=60),
        dict(common, id="a_b", fill="#123456", stroke="#766576", stroke_width=2,
             svg=dict(matrix=[1, 0, 0, 1, 2, 3], linecap="round", linejoin="bevel")),
        dict(common, id="label", kind="text", text="α<&\r\nH2O", font="ArialMT", size=10,
             runs=[dict(start=5, length=1, shift=-2, size=7)], fill="#000000")])
    path = tmp_path/"test.svg"
    render_artwork_svg(scene, path)
    root = ET.parse(path).getroot()
    mask = root.find(".//{*}mask")
    assert mask[0].get("opacity") == "0.6"
    group = root.find(".//*[@id='SCI_GROUP_g']")
    assert group.get("mask") == f"url(#{mask.get('id')})"
    assert group[0].get("transform") == "matrix(1 0 0 1 2 3)"
    assert group[0][0].get("id") != mask[0].get("id")
    assert group[0][0].get("stroke-linejoin") == "bevel"
    assert group[1][0].text == "α<&"
    assert [span.get("dy") for span in group[1][1]] == ["2", "-2"]
    with pytest.raises(ValueError, match="SVG-specific"):
        validate_scene(scene)


def test_dashed_arrow_and_unsupported_effects(tmp_path):
    arrow = dict(id="A", layer="L", kind="arrow", points=[[3, 4], [70, 85]],
                 stroke="#333333", stroke_width=2, dash=[4, 3], arrowheads={"start": 7})
    scene = dict(width=120, height=100, items=[arrow])
    out = tmp_path/"arrow.svg"
    render_artwork_svg(scene, out)
    g = ET.parse(out).find(".//*[@data-source-id='A']")
    assert len(g) == 3 and g[0].get("stroke-dasharray") == "4 3"
    for invalid in [dict(arrow_backend="native"), dict(arrowheads={"end": 5}),
                    dict(filter="blur"), dict(svg={"matrix": [0]*6}), dict(opacity=101),
                    dict(stroke="url(https://example.org)"), dict(svg={"style": "display:none"})]:
        with pytest.raises(ValueError):
            render_artwork_svg(dict(scene, items=[dict(arrow, **invalid)]), tmp_path/"bad.svg")
        assert not (tmp_path/"bad.svg").exists()


def test_refraction_obeys_snell_and_reflection():
    rays = [i for i in refraction()["items"] if i["kind"] == "arrow"]
    def sine(o, index):
        x, y = o["points"][index]
        return abs(x-450)/math.hypot(x-450, y-297)
    assert sine(rays[0], 0) == pytest.approx(sine(rays[1], 1))
    assert sine(rays[0], 0) == pytest.approx(1.45*sine(rays[2], 1))


@pytest.mark.skipif(not os.getenv("SVG_TEST_BROWSER"), reason="Set SVG_TEST_BROWSER to Chromium")
def test_consumer_pixels_and_masks(tmp_path):
    from compare_backends import chromium
    from renderer.reference_checks import compare_reference
    browser = os.environ["SVG_TEST_BROWSER"]
    scene = dict(cases())["occluded_prism"]
    path = tmp_path/"prism.svg"
    render_artwork_svg(scene, path)
    img, _ = chromium(browser, path.read_bytes(), (800, 460))
    preview = path.with_suffix(".png")
    img.save(preview)
    probes = compare_reference(scene, preview, ROOT/"examples/specs/occluded_prism_reference.png")
    assert len(probes) == 9 and all(p["passed"] for p in probes)

    # Moving the red square must move its visible edge, without painting the mask.
    common = dict(kind="rect", layer="Paper", group="Test", x=0, y=0, width=60, height=60)
    scene = dict(width=100, height=60, items=[
        dict(common, id="ink", fill="#FF0000", svg={"matrix": [1, 0, 0, 1, 20, 0]}),
        dict(common, id="fade", fill="#FFFFFF", opacity=50, svg={"mask": True})])
    path = tmp_path/"mask.svg"
    render_artwork_svg(scene, path)
    img, _ = chromium(browser, path.read_bytes(), (100, 60))
    assert img.getpixel((10, 30)) == img.getpixel((70, 30)) == (255, 255, 255)
    assert img.getpixel((35, 30)) == pytest.approx((255, 127, 127), abs=1)
