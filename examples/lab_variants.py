"""Two portable geometry fixtures. Letters identify parts, not measured data."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from layout import lab
from layout.lab import Part


def manifold():
    items = []
    a = lab.gas_bottle(
        Part(items, "Left", 90, 165, 0.88), 118, 316, "#127596", "A", needle=-30, right_exit=True
    )
    b = lab.gas_bottle(
        Part(items, "Right", 638, 184, 0.92, mirror=True), 151, 293, "#BE6735", "B", right_exit=True
    )
    meter = lab.controller(
        Part(items, "Meter", 505, 270, 1.06, mirror=True, slope=0.45),
        "A / B",
        channels=2,
        pitch=67,
        vents=3,
        sockets=True,
    )
    ports = {"A": a, "B": b, "inA": meter["inputs"][1], "inB": meter["inputs"][0]}
    for key, color in [("A", "#167994"), ("B", "#BC5422")]:
        x, y = ports["in" + key]
        lab.route(items, "Line" + key, ports, key, "in" + key, [], color, tangent=(x, 70, x, y - 82))
    return dict(width=750, height=480, items=items, ports=ports)


def bath_cell():
    items = []
    bath = lab.bubbler(
        Part(items, "Bath", 174, 289, 0.88, mirror=True),
        "",
        "#A93648",
        "#24528C",
        heated=False,
        level=0.43,
    )
    cell = lab.reactor(Part(items, "Cell", 424, 168, 0.76, slope=0.49), 455, 208, depth=74, port_y=0.86)
    ports = {"bath": bath[0], "cell": {"screen": cell[0]}}
    lab.route(
        items,
        "Transfer",
        ports,
        "bath",
        "cell",
        [(325, 67, 323, 132, 323, 187)],
        "#A93648",
        tangent=(323, cell[0][1], 331, cell[0][1]),
    )
    lab.lens_field(Part(items, "Lens", 705, 80), 57, [(33, 4, 41, "#CCA535", [(1, 6)])])
    Part(items, "Caption").label("Label", 543, 72, 180, 24, "H₂O\nCO₂", leading=28)
    return dict(width=860, height=415, items=items, ports=ports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    from render_artwork import render_artwork

    for fixture in [manifold, bath_cell]:
        scene = fixture()
        (args.out / (fixture.__name__ + ".json")).write_text(
            json.dumps(scene, indent=2), encoding="utf8"
        )
        print(
            json.dumps(
                render_artwork(scene, args.out / (fixture.__name__ + ".ai"), close_after_render=True)
            )
        )
