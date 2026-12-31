"""Build a native Artwork scene and a matching edit plan from Figure 1."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples")]
from layout import lab
from layout.lab import Part, WHITE, INK, EDGE


def scene(spec: dict) -> dict:
    items = []

    def part(name, x=0, y=0, s=1, layer="Equipment"):
        return Part(items, name, x, y, s, layer)

    def label(name, x, y, w, size, text, color=INK, leading=None):
        part(name, layer="Labels").label("Caption", x, y, w, size, text, color, leading=leading)

    (red, feed), (purple, wet), (blue, product), (green, aux) = spec["streams"]
    flow, temp, current, voltage = spec["readings"]
    back = part("Backdrop", layer="Paper")
    back.box("White", 0, 0, 2112, 1261, WHITE)
    for key, x, y, rx, ry in [
        ("Rack", 274, 863, 235, 25),
        ("GC", 1810, 1130, 209, 17),
        ("Heater", 752, 1165, 250, 19),
        ("Display", 1450, 1198, 120, 9),
    ]:
        back.oval(key, x, y, rx, ry, "#497091", opacity=8)
    ports = {}
    bottles = {row[0]: row[1:] for row in spec["bottles"]}
    # Each hose is independent of the instrument. The hidden runs are schematic.
    for name, (x, y, w, h, color, gas) in bottles.items():
        ports[name + "/valve"] = lab.gas_bottle(
            part(name, x, y, layer="Bank"), w, h, color, gas, right_exit=name == "Helium"
        )
    ctrl = lab.controller(part("Controller", 317, 662), flow, vents=0, sockets=True)
    # Visible paths follow Fig. 1. The controller does not disclose internal plumbing.
    curves = {
        "Hydrogen": (
            [(20, 235, 17, 380, 110, 401), (224, 430, 339, 405, 418, 524)],
            (438, 555, 443, 607),
        ),
        "Air": ([(153, 176, 175, 315, 271, 374), (362, 428, 430, 437, 452, 508)], (466, 554, 466, 609)),
        "Carbon": (
            [(274, 293, 278, 406, 367, 466), (410, 490, 452, 503, 473, 551)],
            (487, 581, 489, 609),
        ),
        "Helium": (
            [(560, 164, 568, 212, 579, 282), (601, 389, 590, 437, 555, 447)],
            (521, 455, 512, 574),
        ),
    }
    for i, (name, (bends, controls)) in enumerate(curves.items()):
        inlet = "Controller/in" + str(i + 1)
        ports[inlet] = ctrl["inputs"][i]
        lab.route(
            items,
            name + "Supply",
            ports,
            name + "/valve",
            inlet,
            bends,
            lab.tint(bottles[name][4], -0.20),
            layer="Bank",
            tangent=controls,
        )
    bank = [
        "Helium",
        "HeliumSupply",
        "AirSupply",
        "Air",
        "HydrogenSupply",
        "Hydrogen",
        "CarbonSupply",
        "Carbon",
    ]
    items.sort(key=lambda obj: bank.index(obj["group_path"][0]) if obj["layer"] == "Bank" else len(bank))
    relations = [
        dict(back="Air_Tank_BodyWall", front="HydrogenSupply_Pipe"),
        dict(back="Helium_Tank_BodyWall", front="HeliumSupply_Pipe"),
        dict(back="Helium_Tank_BodyWall", front="AirSupply_Pipe"),
        dict(back="Helium_Tank_BodyWall", front="CarbonSupply_Pipe"),
        dict(back="HydrogenSupply_Pipe", front="Carbon_Tank_BodyWall"),
        dict(back="HydrogenSupply_Pipe", front="Hydrogen_Tank_BodyWall"),
        dict(back="AirSupply_Pipe", front="Carbon_Tank_BodyWall"),
    ]
    pos, neg = lab.power_supply(part("Power", 659, 212), current, voltage)
    lamp = lab.uv_lamp(part("Lamp", 1316, 250))
    q = part("Electric", layer="Cables")
    q.wire("Negative", [neg, (967, 387, 1031, 280, 1064, 156), (1106, 13, 1290, 62, *lamp[1])], INK, 4)
    q.wire(
        "Positive",
        [
            pos,
            (752, 445, 946, 451, 997, 314),
            (1056, 168, 1048, 42, 1214, 65),
            (1262, 71, 1291, 104, *lamp[0]),
        ],
        red,
        4,
    )
    bed_sites = [
        (-46, -20, 6),
        (-33, -22, 6),
        (-20, -22, 5),
        (-8, -23, 5),
        (3, -24, 6),
        (15, -23, 5),
        (26, -23, 6),
        (39, -25, 5),
        (51, -24, 6),
        (-51, -13, 5),
        (-39, -14, 6),
        (-27, -12, 6),
        (-15, -16, 5),
        (-3, -14, 6),
        (9, -14, 5),
        (19, -13, 6),
        (31, -15, 5),
        (43, -16, 6),
        (-36, -6, 5),
        (-24, -5, 5),
        (-13, -8, 6),
        (-1, -5, 5),
        (12, -6, 6),
        (25, -8, 5),
    ]
    entry, exit_, bed = lab.reactor(part("Reactor", 949, 366), 686, 232, bed=bed_sites)
    beam = part("Beam", layer="Optics")
    beam.path(
        "UV",
        [(1222, 259), (1394, 259), (1394, 352), (1205, 352)],
        ("#A3DDFF", "#62CDFF", "#ACEEFF"),
        angle=90,
        opacity=32,
    )
    inlet, outlet = lab.bubbler(part("Bubbler", 758, 918), temp, red, purple)
    gc, gas_in = lab.chromatograph(part("GC", 1641, 844), handle=False)
    lab.monitor(part("Readout", 1255, 939, 1.115), spec["trace"], "Signal", nested=True)
    q = part("Routes", layer="Flows")
    q.flow("Feed", [ctrl["feed"], (663, 718), (676, 718, 676, 726, 676, 733), inlet], red)
    q.flow(
        "Wet",
        [outlet, (804, entry[1] + 18), (804, entry[1], 804, entry[1], 822, entry[1]), entry],
        purple,
    )
    q.flow(
        "Product",
        [exit_, (gc[0] - 17, exit_[1]), (gc[0], exit_[1], gc[0], exit_[1], gc[0], exit_[1] + 17), gc],
        blue,
    )
    q.flow(
        "Aux",
        [
            ctrl["aux"],
            (442, 1198),
            (442, 1219, 442, 1219, 463, 1219),
            (gas_in[0] - 21, 1219),
            (gas_in[0], 1219, gas_in[0], 1219, gas_in[0], 1198),
            gas_in,
        ],
        green,
    )
    q.flow("Up", [(1038, 470), (1038, 411), (1090, 411)], purple, 3.6, 13)
    q.flow("Across", [(1179, 411), (1264, 411)], purple, 3.6, 13)
    q.flow("Leave", [(1371, 411), (1457, 411)], blue, 3.6, 13)
    q.flow("Down", [(1545, 411), (1575, 411), (1575, 471)], blue, 3.6, 13)

    # Schematic models based on stream labels, not atom counts or mechanistic claims.
    for i, (x, y, scale, species, angle) in enumerate(
        [
            (761, 583, 0.88, "H2O", 142),
            (783, 568, 0.9, "CO2", -48),
            (837, 569, 0.8, "H2O", 20),
            (855, 602, 0.94, "CO2", -36),
            (780, 618, 0.90, "CO2", -45),
            (825, 629, 0.82, "H2O", 50),
            (1110, 412, 0.66, "CO2", -52),
            (1131, 417, 0.63, "H2O", -30),
            (1150, 412, 0.65, "CO2", -60),
            (1127, 441, 0.64, "H2O", 93),
            (1307, 409, 0.66, "CO2", -48),
            (1344, 410, 0.66, "H2O", -110),
            (1485, 428, 0.65, "CH4", 13),
            (1511, 402, 0.65, "CH4", 62),
            (1530, 434, 0.65, "CH4", 100),
            (1800, 599, 0.95, "CH4", 25),
            (1873, 627, 0.98, "CH4", 77),
            (1805, 660, 0.98, "CH4", -12),
        ]
    ):
        lab.molecule_model(part("Cluster" + str(i), x, y, scale, "Microscale"), species, angle)
    x, y = bed
    lab.magnifier(part("Locator", x, y, 1, "Inset"), 36)
    inset = part("Enlargement", 1410, 654, layer="Inset")
    inset.box("Plate", -149, -102, 298, 204, lab.STEEL, EDGE, 1.5, 45, r=7)
    items[-1]["gradient"]["independent"] = True
    inset.box("Field", -141, -94, 282, 188, "#F3F8FA", r=3)
    gold, pearl = "#F3C436", "#D1E2E8"
    lab.lens_field(
        inset.at("Detail", 0, 0),
        98,
        [
            (4, -49, 38, gold, [(-21, -5), (16, -12), (8, 19)]),
            (-53, -13, 36, gold, [(-7, -28), (16, -9), (-19, 3)]),
            (43, -7, 39, pearl, [(0, -24), (26, 0), (5, 17)]),
            (-9, 5, 34, pearl, [(-16, -14), (2, 5)]),
            (12, 35, 38, gold, [(2, -17), (-17, 4), (15, 13)]),
            (-48, 39, 37, pearl, [(-3, -11), (-20, 14), (16, 17)]),
            (60, 47, 34, pearl, [(-14, -13), (12, -15), (-7, 11)]),
        ],
    )
    lab.magnifier(inset.at("Glass", 0, 0), 98, 0.94)
    label("Rack", 160, 941, 300, 36, "Gas bottles")
    label("PowerLabel", 755, 145, 274, 36, "Power\nSupply", leading=43)
    label("UV", 1520, 155, 235, 36, "LEDS UV")
    label("ReactorLabel", 1597, 261, 221, 37, "Reactor")
    label("FlowMeter", 660, 545, 250, 33, "Flow\nController")
    label("Recipe", 1408, 829, 418, 35, "Catalyst\n" + spec["catalyst"])
    label("Bath", 1041, 853, 290, 34, "Bubbler\n" + spec["bath"], "#207689")
    for name, x, y, w, text, c in [
        ("Dry", 528, 865, 195, feed, red),
        ("Wet", 1000, 673, 363, wet, purple),
        ("Product", 1970, 683, 243, product, blue),
    ]:
        label(name, x, y, w, 34, "Flow\n" + text, c)
    label("Auxiliary", 1092, 1182, 374, 33, "Flow " + aux, green)
    part("BathLeader", layer="Labels").wire("Line", [(539, 1056), (646, 966)], EDGE, 2)
    for i, (x, y) in enumerate(
        [(57, 288), (316, 638), (532, 1057), (960, 353), (2042, 814), (1251, 946)], 1
    ):
        lab.badge(part("Stage" + str(i), x, y, 1, "Labels"), str(i))
    layers = ["Paper", "Bank", "Cables", "Equipment", "Optics", "Flows", "Microscale", "Inset", "Labels"]
    items.sort(key=lambda o: layers.index(o["layer"]))
    return dict(
        width=2112,
        height=1261,
        items=items,
        ports=ports,
        occlusions=relations,
        intent="scientific_redraw",
        capability_facts=spec["capability_facts"],
    )


def plan(art: dict) -> dict:
    """Use semantic subassemblies for move probes and individual ports/labels for editing."""
    from collections import defaultdict

    foreground = defaultdict(list)
    separate = set()
    for relation in art["occlusions"]:
        foreground[relation["back"]].append(relation["front"])
        separate.update(relation.values())
    by_id = {i["id"]: i for i in art["items"]}
    buckets = defaultdict(list)
    for item in art["items"]:
        # Keep all line and label contracts explicit. A lens and its mask move together.
        group = item["group"]
        if "Enlargement_Detail" in item["group_path"]:
            group = "Enlargement_Detail"
        if item["kind"] in ("text", "arrow") or item["id"] in separate or item.get("port_refs"):
            group = item["id"]
        buckets[group].append(item)
    parts = []
    for key, objects in buckets.items():
        first = objects[0]
        selectors = [("SCI_TEXT_" if i["kind"] == "text" else "SCI_PATH_") + i["id"] for i in objects]
        is_group = len(objects) > 1 and len(objects) == sum(key in o["group_path"] for o in art["items"])
        if is_group:
            selectors = ["SCI_GROUP_" + key]
        kind = first["kind"]
        caps = {"native_primitives"}
        if len(objects) > 1:
            geometry = "assembly"
        elif kind == "rect" and first.get("radius"):
            geometry = "curve"
        elif kind == "path":
            geometry = "curve" if "handles" in first or not first["closed"] else "polygon"
        else:
            geometry = kind
        text = geometry == "text"
        if text:
            caps = {"native_text"}
        if geometry == "arrow":
            caps = {"geometric_arrows"}
        if any("gradient" in i for i in objects):
            caps.add("native_gradients")
        if any(i.get("clipping") for i in objects):
            caps.add("native_clipping")
        if foreground.get(key):
            caps.add("declared_occlusion")

        def owner(ident):
            return by_id[ident]["group_path"][0] + "/" + ident

        parts.append(
            dict(
                entity_id=first["group_path"][0],
                part_id=key,
                geometry=geometry,
                build_strategy="native_text"
                if text
                else "composite"
                if len(objects) > 1
                else "primitive",
                strategy_rationale="Figure 1 elevation, independent " + key + " edit unit.",
                native_names=selectors,
                capabilities=sorted(caps),
                foreground_occluders=[owner(i) for i in foreground.get(key, [])],
                edit_operations=["move", "edit_text"] if text else (
                    ["move", "recolor"] if len(objects) == 1 and first.get("gradient") and first["id"] in separate
                    else ["move"]
                ),
                protected_features=[
                    dict(
                        native_name=selectors[0],
                        text=first["text"],
                        reason="Preserve transcribed label and line breaks.",
                    )
                ]
                if text
                else [],
            )
        )
    assemblies = {p["entity_id"]: ["move"] for p in parts}
    for name in ("Reactor", "Hydrogen", "Power"):
        if name in assemblies:
            assemblies[name].append("scale")
    return dict(version=1, entry="artwork", intent=art["intent"], parts=parts, assembly_probes=assemblies)


def build(out: Path) -> dict:
    from artwork_execution import prepare_artwork
    from hashlib import sha256

    spec = json.loads((HERE / "input.json").read_text(encoding="utf8"))
    art = scene(spec)
    out.mkdir(parents=True, exist_ok=False)
    record = {k: spec[k] for k in ("source", "doi", "license", "reference", "verification")}
    record.update(
        intent=art["intent"],
        ai_contribution="Reference interpretation, layout, vector geometry, code and testing assisted by AI.",
        limits="Schematic molecular projections, occluded hoses, port assignment and screen trace are visual reconstructions. Verify with author. See the case README for attribution and CC BY 4.0 terms.",
        changes="Modern materials and typography. Restored hose routes, molecular motifs, lens clipping and labels. No added canvas credits.",
    )
    for name, value in [("scene", art), ("plan", plan(art)), ("facts", art["capability_facts"])]:
        (out / (name + ".json")).write_bytes(json.dumps(value, ensure_ascii=False, indent=2).encode())
    record["scene_bytes_sha256"] = sha256((out / "scene.json").read_bytes()).hexdigest()
    prepared = prepare_artwork(art, out / "plan.json")
    record["source_sha256"] = prepared.source_sha256
    (out / "provenance.json").write_bytes(json.dumps(record, ensure_ascii=False, indent=2).encode())
    if prepared.applicability["issues"]:
        raise ValueError(prepared.applicability["issues"])
    return prepared.scene


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    print(len(build(args.out)["items"]), "objects prepared in", args.out)
