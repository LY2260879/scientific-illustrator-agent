"""Reproducible local comparison inputs. Native tests require an explicit --native."""
import argparse
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))
from layout.lab import Part, INK
from renderer.delivery_evidence import read_json


def refraction():
    """Original schematic for two isotropic transparent media. No measured quantities."""
    items = []
    paper = Part(items, "Field", layer="Media")
    paper.box("Page", 0, 0, 900, 550, "#FFFFFF")
    paper.box("Upper", 36, 96, 828, 201, ("#FFFFFF", "#F0F6FB"), angle=90)
    paper.box("Lower", 36, 297, 828, 217, ("#CCE7EF", "#EDF9F9"), angle=90)
    paper.wire("Boundary", [(36, 297), (864, 297)], "#3C6678", 2)
    diagram = Part(items, "Interface", 450, 297, layer="Geometry")
    diagram.wire("Normal", [(0, -174), (0, 196)], "#4B6575", 1.6, dash=[6, 5])
    a = math.radians(52)
    b = math.asin(math.sin(a) / 1.45)
    incident, transmitted, reflected = "#1369A8", "#007465", "#B15125"

    def polar(angle, radius):
        return radius*math.sin(angle), -radius*math.cos(angle)

    def ray(name, angle, length, ink, incoming=False):
        p = diagram.at(name, 0, 0)
        route = [(0, 0), polar(angle, length)]
        p.flow("Ray", route[::-1] if incoming else route, ink, 4, 16)
        start = math.pi if angle > math.pi/2 else 0
        k = 4/3 * math.tan((angle-start)/4)
        u, v = polar(start, 65)
        x, y = polar(angle, 65)
        p.wire("Angle", [(u, v), (u-k*v, v+k*u, x+k*y, y-k*x, x, y)], ink, 2)

    ray("Incident", -a, 232, incident, True)
    ray("Reflected", a, 232, reflected)
    ray("Transmitted", math.pi-b, 222, transmitted)
    captions = Part(items, "Labels", layer="Labels")
    captions.label("Heading", 264, 52, 460, 28, "Refraction at a plane interface")
    captions.label("Law", 735, 53, 260, 22, "n₁ sin θᵢ = n₂ sin θₜ", "#00695F")
    captions.label("Normal", 450, 110, 120, 15, "Normal", "#445F73", "ArialMT")
    captions.label("Top", 102, 269, 110, 20, "n₁")
    captions.label("Bottom", 102, 327, 122, 20, "n₂ > n₁")
    captions.label("Boundary", 791, 274, 132, 16, "Interface", "#395A68", "ArialMT")
    captions.label("Incoming", 206, 146, 140, 19, "Incident", incident)
    captions.label("Outgoing", 700, 146, 142, 19, "Reflected", reflected)
    captions.label("Transmission", 666, 473, 160, 19, "Refracted", transmitted)
    for name, theta, ink, text in [("I", -a/2, incident, "θᵢ"), ("R", a/2, reflected, "θᵣ"),
                                   ("T", math.pi-b/2, transmitted, "θₜ")]:
        x, y = polar(theta, 91)
        diagram.label(name, x, y, 44, 19, text, ink)
    return dict(width=900, height=550, items=items, intent="original_illustration")


def cases():
    from photoreactor.build import scene
    yield "refraction", refraction()
    for name in ("projected_solids", "component_materials", "component_process", "occluded_prism"):
        yield name, read_json(HERE / "specs" / (name + ".json"))
    yield "soc", read_json(HERE / "soc_graphical_abstract/scene.json")
    yield "photoreactor", scene(read_json(HERE / "photoreactor/input.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--native", action="store_true", help="Use desktop Illustrator instead of SVG")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    for name, source in cases():
        print(name, flush=True)
        folder = args.out / name
        folder.mkdir()
        (folder / "scene.json").write_bytes(json.dumps(source, ensure_ascii=False, indent=2).encode())
        if args.native:
            from render_artwork import render_artwork
            report = render_artwork(source, folder / "drawing.ai", close_after_render=True, preview_scale=200)
        else:
            from renderer.svg_renderer import render_artwork_svg
            report = render_artwork_svg(source, folder / "drawing.svg")
        (folder / "result.json").write_text(json.dumps(report, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
