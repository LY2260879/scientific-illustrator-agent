"""Parametric laboratory illustrations for Artwork. Local screen units, y down.

The oblique elevation supplies a common receding direction for instrument faces.
Physical dimensions are not inferred. The model-space solvers remain in
component_geometry and solid_geometry for dimensioned orthographic sources.
"""
from __future__ import annotations
from .solid_geometry import Camera
from dataclasses import dataclass, replace
from math import cos, sin, radians, isfinite, hypot

from .component_geometry import _radial_gradient

INK = "#132E46"
EDGE = "#52697D"
WHITE = "#FFFFFF"
STEEL = ("#53677B", "#B4C5D1", "#F8FDFF", "#DCE6ED", "#A9B9C8", "#778A9B", "#C4D1DA")
POLISH = ("#405160", "#D3E2EB", "#FFFFFF", "#93A8B7", "#4C6274")
DARK = ("#425769", "#25384B", "#15283B")
GLASS = ("#6CACC9", "#F9FFFF", "#AFDCEC", "#D6F7FF", "#5797AF")
LIQUID = ("#368CA8", "#9FE7EE", "#4EC0CC", "#2687AA")
LIGHT = ((-0.32, -0.38), ((0, 0.94), (24, 0.48), (60, 0.04), (91, -0.38), (100, -0.19)))


def tint(rgb, factor):
    return "#" + "".join(
        f"{round(v+(255-v)*factor if factor>=0 else v*(1+factor)):02X}" for v in bytes.fromhex(rgb[1:])
    )


SUBSCRIPTS = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+-"))
SUPERSCRIPTS = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-"))


SUBSCRIPTS.update(dict(zip("ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ", "aehijklmnoprstuvx")))
SUPERSCRIPTS.update(dict(zip("ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ", "abcdefghijklmnoprstuvwxyz")))


def scientific_text(text: str, size: float) -> tuple[str, list]:
    """Preserve literal digits. Only explicitly scripted characters change baseline."""
    chars, runs = [], []
    for c in text.replace("\r\n", "\n").replace("\r", "\n"):
        if c in SUBSCRIPTS or c in SUPERSCRIPTS:
            shift = size * (-0.20 if c in SUBSCRIPTS else 0.37)
            runs.append(dict(start=len(chars), length=1, size=size * 0.68, shift=shift))
            c = SUBSCRIPTS.get(c, SUPERSCRIPTS.get(c))
        chars.append(c)
    return "".join(chars), runs


@dataclass
class Part:
    items: list
    name: str
    x: float = 0
    y: float = 0
    s: float = 1
    layer: str = "Equipment"
    mirror: bool = False
    slope: float = 0.68
    font: str = "Arial-BoldMT"
    parents: tuple = ()
    metal: tuple = STEEL
    panel: tuple = DARK

    def __post_init__(self):
        if not all(map(isfinite, (self.x, self.y, self.s, self.slope))) or min(self.s, self.slope) <= 0:
            raise ValueError("Expected finite origin and positive scale")

    def at(self, name: str, x: float, y: float, scale: float = 1) -> Part:
        a, b = self.xy(x, y)
        return replace(
            self,
            name=self.name + "_" + name,
            x=a,
            y=b,
            s=self.s * scale,
            parents=self.parents + (self.name,),
        )

    def xy(self, x: float, y: float) -> list[float]:
        return [self.x + (-x if self.mirror else x) * self.s, self.y + y * self.s]

    def add(self, key, kind, paint=None, stroke=None, weight=1, angle=0, **kw):
        obj = dict(
            id=self.name + "_" + key,
            group=self.name,
            group_path=[*self.parents, self.name],
            layer=self.layer,
            kind=kind,
            **kw,
        )
        if paint is STEEL:
            paint = self.metal
        if paint is DARK:
            paint = self.panel
        if isinstance(paint, (tuple, list)):
            a = radians(angle)
            obj["gradient"] = dict(
                start=[0, 0],
                end=[100 * cos(a), 100 * sin(a)],
                stops=[dict(offset=i * 100 / (len(paint) - 1), color=c) for i, c in enumerate(paint)],
            )
        elif paint:
            obj["fill"] = paint
        if stroke:
            obj.update(stroke=stroke, stroke_width=weight * self.s)
        self.items.append(obj)
        return obj

    def box(self, key, x, y, w, h, *args, r=0, kind="rect", **kw):
        if min(w, h) <= 0 or not 0 <= r <= min(w, h) / 2:
            raise ValueError(key + " invalid dimensions")
        a, b = self.xy(x + w if self.mirror else x, y)
        return self.add(
            key, kind, *args, x=a, y=b, width=w * self.s, height=h * self.s, radius=r * self.s, **kw
        )

    def oval(self, key, x, y, rx, ry, *args, **kw):
        return self.box(key, x - rx, y - ry, rx * 2, ry * 2, *args, kind="ellipse", **kw)

    def path(self, key, nodes, *args, closed=True, kind="path", **kw):
        """A cubic segment is (cx1,cy1,cx2,cy2,x,y). Allow a curved close."""
        points, handles = [], []
        for node in nodes:
            if len(node) not in (2, 6) or (not points and len(node) != 2):
                raise ValueError(key + " invalid segment")
            if len(node) == 6:
                handles[-1]["right"] = self.xy(*node[:2])
            handles.append({"left": self.xy(*node[2:4])} if len(node) == 6 else {})
            points.append(self.xy(*node[-2:]))
        if closed and points[0] == points[-1]:
            points.pop()
            handles[0].update(handles.pop())
        if any(handles):
            kw["handles"] = handles
        return self.add(key, kind, *args, points=points, closed=closed, **kw)

    def wire(self, key, nodes, color, width=3, **kw):
        return self.path(key, nodes, None, color, width, closed=False, **kw)

    def flow(self, key, nodes, color, width=4, head=15):
        return self.wire(
            key,
            nodes,
            color,
            width,
            kind="arrow",
            arrow_backend="geometry",
            arrowheads=dict(start=0, end=7, end_width=0.87 * head, end_length=head, align=0),
        )

    def label(
        self,
        key: str,
        x: float,
        y: float,
        w: float,
        size: float,
        text: str,
        color: str = INK,
        font: str | None = None,
        *,
        leading: float | None = None,
        paragraph_align: str = "center",
        runs: list | None = None,
    ) -> dict:
        """Center an editable label. Explicit runs use local point units."""
        content, spans = scientific_text(text, size * self.s)
        for run in runs or []:
            spans.append({k: v * self.s if k in ("size", "shift") else v for k, v in run.items()})
        spacing = leading if leading is not None else size * 1.22
        height = size * 1.6 + spacing * content.count("\n")
        a, b = self.xy(x, y - height / 2)
        return self.add(
            key,
            "text",
            color,
            x=a - w * self.s / 2,
            y=b,
            width=w * self.s,
            height=height * self.s,
            text=content,
            font=font or self.font,
            size=size * self.s,
            align="center",
            leading=spacing * self.s,
            paragraph_align=paragraph_align,
            runs=spans,
        )


def sphere(p: Part, key: str, x: float, y: float, r: float, color: str) -> dict:
    obj = p.oval(key, x, y, r, r)
    obj["gradient"] = _radial_gradient(LIGHT, color, p.xy(x, y), r * p.s)
    return obj


def ring(p, key, x, y, r, depth, color=EDGE, weight=1.4):
    return p.oval(key, x, y, r, depth, None, color, weight)


def cylinder(p, key, x, y, r, h, paint=STEEL, cap="#DBE6EC", ratio=0.19, opacity=100):
    """Top centre, radius and axial length. Optionally translucent."""
    d = r * ratio
    if min(r, h, d) <= 0:
        raise ValueError("Cylinder dimensions must be positive")
    p.path(
        key + "Wall",
        [
            (x - r, y),
            (x - r, y + h),
            (x - r, y + h + 4 * d / 3, x + r, y + h + 4 * d / 3, x + r, y + h),
            (x + r, y),
            (x + r, y + 4 * d / 3, x - r, y + 4 * d / 3, x - r, y),
        ],
        paint,
        opacity=opacity,
    )
    p.oval(key + "Cap", x, y, r, d, cap, opacity=opacity)


def housing(
    p, w, h, depth, face=DARK, top=("#D8E1E8", "#8396A7"), side=("#52677B", "#22374B"), *, face_angle=90
):
    if min(w, h, depth) <= 0:
        raise ValueError("Invalid housing")
    d = depth
    t = d * p.slope
    p.path("Top", [(0, 0), (d, -t), (w + d, -t), (w, 0)], top, angle=90)
    p.path("Side", [(w, 0), (w + d, -t), (w + d, h - t), (w, h)], side, angle=70)
    p.box("Front", 0, 0, w, h, face, angle=face_angle)
    p.wire("Seam", [(0, 0), (w, 0), (w + d, -t)], WHITE, 1.4, opacity=68)


def fitting(p: Part, length: float = 58, r: float = 12, right: bool = True) -> list:
    p.box("Barrel", 0, -r, length, 2 * r, POLISH, angle=90)
    for i, x in enumerate([0.19 * length, 0.69 * length]):
        p.box("Band" + str(i), x, -1.23 * r, 0.12 * length, r * 2.46, STEEL, EDGE, 0.65, 90, r=1)
    x = length if right else 0
    p.oval("Rim", x, 0, 0.42 * r, r, STEEL, EDGE, 0.8)
    p.oval("Bore", x, 0, 0.26 * r, 0.72 * r, INK)
    return p.xy(x, 0)


def gauge(p: Part, needle: float = 42) -> None:
    p.oval("Case", 3, -2, 32, 32, POLISH, INK, 1, 50)
    p.oval("Bezel", 0, 0, 31, 31, STEEL, EDGE, 0.85, 80)
    p.oval("Face", 0, 0, 26.5, 26.5, ("#CFD9E0", WHITE, WHITE, "#DCE7ED"), INK, 1.25, 64)
    for i in range(13):
        a = radians(140 + i * 21.6)
        r = 16 if i % 3 == 0 else 19
        p.wire(
            "Tick" + str(i),
            [(r * cos(a), r * sin(a)), (22 * cos(a), 22 * sin(a))],
            INK,
            1.75 if i % 3 == 0 else 1,
        )
    u, v = cos(radians(needle)), -sin(radians(needle))
    p.path(
        "Needle",
        [(21 * u, 21 * v), (-5 * u + 2.1 * v, -5 * v - 2.1 * u), (-5 * u - 2.1 * v, -5 * v + 2.1 * u)],
        "#C62835",
    )
    sphere(p, "Pivot", 0, 0, 3, INK)


def valve(p: Part, color: str = "#106582", *, needle: float = 42, right_exit: bool = False) -> list:
    cylinder(p, "Stem", 0, -51, 11, 51, POLISH)
    cylinder(p, "Nut", 0, -14, 16, 10, STEEL)
    p.box("StemTop", -7, -103, 14, 58, POLISH)
    cylinder(
        p,
        "Wheel",
        0,
        -111,
        20,
        19,
        (tint(color, -0.4), tint(color, 0.35), color, tint(color, -0.5)),
        color,
    )
    for i in range(-3, 4):
        x = i * 5.4
        p.wire("Flute" + str(i), [(x, -108), (x, -91)], INK, 1.35, opacity=58)
    ring(p, "WheelRim", 0, -111, 17, 3, INK, 1)
    fitting(p.at("Outlet", 4, -37), 48, 10)
    p.oval("Knob", 53, -37, 16, 18, DARK)
    sphere(p, "Dial", 55, -37, 12, "#25384B")
    gauge(p.at("Gauge", 0, -63), needle)
    return p.xy(55, -22) if right_exit else p.xy(-18, -48)


def gas_bottle(
    p: Part,
    diameter: float,
    height: float,
    color: str,
    label: str,
    *,
    needle: float = 42,
    wheel: str = "#106582",
    right_exit: bool = False,
) -> list:
    """Origin at shoulder crown. Total height below crown is independent of width."""
    if not isinstance(label, str) or not label.strip():
        raise ValueError("Gas label must contain visible text")
    if not all(isfinite(v) and v > 0 for v in (diameter, height)):
        raise ValueError("Invalid bottle size")
    longest = max(map(len, label.splitlines()))
    if longest > 13:
        import warnings
        warnings.warn("Small gas label. Consider explicit line breaks.", UserWarning, stacklevel=2)
    q = p.at("Tank", 0, 0, diameter / 140)
    h = height / q.s * p.s
    if h < 190:
        raise ValueError("Insufficient space for neck and label")
    cylinder(q, "Foot", 0, h - 33, 69, 20, DARK)
    cylinder(q, "Body", 0, 79, 70, h - 101, STEEL)
    q.wire("Rim", [(-69, h - 31), (-69, h - 13, 69, h - 13, 69, h - 31)], WHITE, 1.45, opacity=67)
    q.path(
        "Shoulder",
        [(-70, 81), (-70, 17, -48, 0, 0, 0), (48, 0, 70, 17, 70, 81), (70, 107, -70, 107, -70, 81)],
        (tint(color, -0.35), color, tint(color, 0.38), color, tint(color, -0.46)),
    )
    q.path("Sheen", [(-58, 43), (-51, 9, -12, 2, 19, 6), (-21, 13, -39, 26, -58, 43)], WHITE, opacity=44)
    q.wire("Lip", [(-69, 81), (-69, 106, 69, 106, 69, 81)], tint(color, -0.34), 1.4)
    q.label("Gas", 0, min(145, h - 49), 126, min(37, 160 / longest, 90 / len(label.splitlines())), label)
    cylinder(q, "Collar", 0, 1, 24, 10, POLISH)
    return valve(p.at("Valve", 0, 0, diameter / 140), wheel, needle=needle, right_exit=right_exit)


def display(p: Part, w: float, h: float, text: str, size: float) -> None:
    p.box("Rim", 0, 0, w, h, ("#12212D", "#8799A7"), INK, 1.5, 90, r=5)
    p.box("LCD", 5, 5, w - 10, h - 10, ("#B7D8C5", "#EDFFF2", "#D2ECDA"), angle=90, r=2)
    p.label("Reading", w / 2, h / 2, w - 12, size, text, "#153A32")


def knob(p: Part, r: float = 12, color: str = "#34485C") -> None:
    p.oval("Mount", 0, 0, r + 2, r + 2, POLISH, INK, 0.8, 55)
    sphere(p, "Button", 0, 0, r, color)
    p.wire("Index", [(0, -0.39 * r), (-r * 0.38, -0.81 * r)], WHITE, 1.85)


def controller(
    p: Part, reading: str, *, channels: int = 4, vents: int = 6, pitch: float = 23, sockets: bool = False
) -> dict:
    if (type(channels) is not int or type(vents) is not int or not 1 <= channels <= 12
            or not 0 < pitch <= 132 or (channels - 1) * pitch > 132 or not 0 <= vents <= 8):
        raise ValueError("Invalid channel spacing or vent count")
    offsets = [126 + pitch * i for i in range(channels)]

    housing(p, 267, 144, 34)
    display(p.at("Meter", 25, 18), 217, 68, reading, 31)
    for i in range(2):
        knob(p.at("Trim" + str(i), 44 + 39 * i, 114), 11, "#B2BECA")
    for i in range(vents):
        p.box("Vent" + str(i), 159 + i * 13, 104, 6, 19, "#0F2132", r=3)
    if sockets:
        for i, x in enumerate(offsets):
            cylinder(p, "Inlet" + str(i), x, -34 * p.slope - 6, min(pitch * 0.36, 7), 13, POLISH)
    return dict(
        feed=p.xy(301, 56),
        aux=p.xy(125, 144),
        inputs=[p.xy(x, -34 * p.slope - (6 if sockets else 0)) for x in offsets],
    )


def power_supply(p: Part, current: str, voltage: str) -> tuple:
    housing(p, 174, 175, 28, ("#8194A5", "#455A6C"))
    for i, text in enumerate([current, voltage]):
        display(p.at("Screen" + str(i), 19, 14 + i * 48), 136, 42, text, 24)
    for i, color in enumerate(["#D92537", "#0F1B28"]):
        knob(p.at("Socket" + str(i), 93 + 48 * i, 149), 12, color)
        knob(p.at("Adjust" + str(i), 93 + 48 * i, 116), 7, "#BBC8D5")
    p.label("Switch", 34, 117, 60, 10, "OFF   ON", WHITE)
    knob(p.at("Toggle", 34, 148), 11)
    return p.xy(93, 149), p.xy(141, 149)


def uv_lamp(p: Part, fins: int = 12) -> tuple:
    if not 1 <= fins <= 32:
        raise ValueError("Invalid fin count")
    housing(p.at("Plate", -106, 0), 180, 9, 52)
    cylinder(p, "Sink", 0, -106, 61, 86, STEEL)
    for i in range(fins):
        a = (i + 0.5) * 3.141593 / fins
        x = 58 * cos(a)
        p.box("Fin" + str(i), x - 3, -106 + 11 * sin(a), 3 + 4 * sin(a), 82, DARK, r=1)
    p.oval("Centre", 0, -106, 49, 8, INK)
    ring(p, "Rim", 0, -106, 55, 10, WHITE, 1.2)
    return p.xy(-25, -113), p.xy(5, -114)


def chromatograph(p: Part, display_text: str = "GC", *, handle: bool = True, keys: int = 9) -> tuple:
    if not 0 <= keys <= 9:
        raise ValueError("Invalid keypad size")
    housing(p, 360, 266, 51)
    p.box("Door", 18, 18, 203, 229, STEEL, INK, 2, 42, r=6)
    p.box("Inner", 27, 27, 185, 211, ("#8194A5", "#C0CAD4", "#9AAEBD"), angle=45, r=4)
    if handle:
        p.box("Handle", 180, 73, 18, 114, POLISH, EDGE, 1, r=6)
    display(p.at("Control", 238, 18), 106, 74, display_text, 32)
    for i in range(keys):
        p.box("Key" + str(i), 243 + i % 3 * 35, 112 + i // 3 * 25, 26, 16, STEEL, INK, 0.9, 90, r=3)
    for i in range(2):
        knob(p.at("Trim" + str(i), 261 + 58 * i, 220), 18)
    return p.xy(201, -51 * p.slope), p.xy(176, 266)


def vessel(p: Part, r: float, h: float, level: float = 0.6) -> None:
    if not 0 < level < 1:
        raise ValueError("Liquid level is a fraction between zero and one")
    cylinder(p, "Glass", 0, 0, r, h, GLASS, "#CEF4FF", opacity=42)
    cylinder(p, "Liquid", 0, h * (1 - level), r * 0.97, h * level - 3, LIQUID, "#A5EDF1", opacity=69)
    for i, y in enumerate([0, h]):
        ring(p, "Edge" + str(i), 0, y, r, 0.19 * r, "#599DB5", 1.8)
    ring(p, "Surface", 0, h * (1 - level), r * 0.97, 0.184 * r, "#298EAB", 1)
    p.box("Glint", -0.85 * r, 0.15 * r, 0.055 * r, h * 0.79, WHITE, opacity=77)


def bubbler(
    p: Part, reading: str, in_color: str, out_color: str, *, level: float = 0.69, heated: bool = True
) -> tuple:
    """Bath with bent immersion tube and separate collection bulb."""
    if heated:
        housing(p.at("Base", -210, 148), 358, 92, 99, ("#2D668D", "#10395A"))
        housing(p.at("Plate", -207, 134), 352, 14, 96, STEEL, ("#F9FBFC", "#CDD8DF"))
        display(p.at("Control", -190, 167), 120, 56, reading, 31)
        for i in range(2):
            knob(p.at("Dial" + str(i), -9 + 98 * i, 195), 22)
    vessel(p.at("Bath", 0, -33), 149, 125, level)
    pipe = [(-82, -177), (-82, 43), (-82, 91, 46, 91, 46, 45)]
    for i, (weight, color) in enumerate([(18, "#427994"), (14, "#83CBE0"), (7, "#E3FAFF")]):
        p.wire("GlassTube" + str(i), pipe, color, weight, opacity=76)
    p.box("Stem", 37, -177, 18, 110, GLASS, "#548A9E", 1, opacity=83)
    for i, x in enumerate([-82, 46]):
        p.oval("Mouth" + str(i), x, -177, 11, 3, "#376B83", "#A5D6DE", 2)
    q = p.at("Bulb", 46, 0)
    q.path(
        "Glass",
        [
            (-10, -75),
            (-11, -59, -51, -79, -51, -16),
            (-51, 28, -28, 50, 0, 50),
            (28, 50, 51, 28, 51, -16),
            (51, -79, 11, -59, 10, -75),
        ],
        GLASS,
        "#528FA8",
        1.4,
        opacity=71,
    )
    q.wire("Reflection", [(-18, -55), (-42, -51, -45, -17, -38, 3)], WHITE, 5, opacity=86)
    for i, (x, y, r) in enumerate([(-12, 25, 10), (12, 13, 7), (-10, 1, 6), (14, -14, 9), (-8, -33, 8)]):
        sphere(q, "Bubble" + str(i), x, y, r, "#B9EFFA")
    q.flow("Rise", [(0, 38), (0, -102)], out_color, 3.4, 12)
    p.flow("Dip", [(-82, -121), (-82, 32)], in_color, 3.4, 12)
    return p.xy(-82, -177), p.xy(46, -177)


def reactor(
    p: Part, w: float, h: float, depth: float = 94, *, bed: list | None = None, port_y: float = 0.78
) -> tuple:
    """Cutaway with separate near face, recess, tray and optical port."""
    if (not all(map(isfinite, (w, h, depth, port_y))) or w < 400 or h < 172
            or depth <= 36 or not 0.65 <= port_y <= 0.93):
        raise ValueError("Use Part scale for small cutaways")
    silver = ("#8193A5", "#C7D4DE", "#F4F9FB", "#B7C6D1", "#758A9F")
    housing(p, w, h, depth, silver, ("#F9FCFE", "#B6C6D5"), face_angle=0)

    p.box("Gasket", 0, h * 0.58, w, 10, INK)
    p.path(
        "Return",
        [
            (w, h * 0.58),
            (w + depth, h * 0.58 - depth * p.slope),
            (w + depth, h * 0.58 + 10 - depth * p.slope),
            (w, h * 0.58 + 10),
        ],
        INK,
    )
    for i, x in enumerate([23, w - 23]):
        for j, d in enumerate([14, depth - 14]):
            p.oval("Bolt" + str(i) + str(j), x + d, -d * p.slope, 11, 5, POLISH, EDGE, 0.6, 90)
            p.wire(
                "Slot" + str(i) + str(j), [(x + d - 5, -d * p.slope), (x + d + 5, -d * p.slope)], INK, 1
            )
    x = w * 0.5
    for key, y, d, paint in [
        ("Window", -12, depth - 36, ("#86ABCA", "#E7FBFF", "#91BDD7")),
        ("Tray", 0.5 * h, 42, STEEL),
    ]:
        if key == "Tray":
            p.box("Chamber", 30, 21, w - 60, h * 0.52 - 21, ("#102738", "#506574"), EDGE, 2, 90)
            recess = min(48, depth, (0.52 * h - 23) / p.slope)
            rear = 0.52 * h - recess * p.slope
            p.path(
                "Floor",
                [(32, 0.52 * h), (32 + recess, rear), (w - 32, rear), (w - 32, 0.52 * h)],
                ("#8293A1", "#4D6478"),
            )
            p.path("ReturnWall", [(32, 22), (32 + recess, 22), (32 + recess, rear), (32, 0.52 * h)], INK)
        a = x - 88
        p.path(
            key,
            [(a, y), (a + d, y - p.slope * d), (a + 172 + d, y - p.slope * d), (a + 172, y)],
            paint,
            EDGE,
            3,
        )
    grains = (
        bed
        if bed is not None
        else [(i * 16 - j * 6 - 39, -22 + 7 * j, 5 + (i + j) % 2) for j in range(3) for i in range(8)]
    )
    tray = p.at("Catalyst", x, h * 0.5)
    for i, (dx, dy, radius) in enumerate(grains):
        sphere(tray, "Bed" + str(i), dx, dy, radius, "#EDBC33")
    inlet = fitting(p.at("In", -60, port_y * h), 62, 12, False)
    # Keep the full barrel base on the projected side wall, including near the floor.
    setback = min(37, depth, (h - port_y * h - 12) / p.slope)
    outlet = fitting(p.at("Out", w + setback, port_y * h), 69, 12)
    return inlet, outlet, p.xy(x + 19, h * 0.5 - 15)


def molecule(p: Part, atoms: list, bonds: list) -> None:
    """Explicit schematic sites (x, y, radius, color) and indexed bonds."""
    for i, (a, b) in enumerate(bonds):
        if not 0 <= a < len(atoms) or not 0 <= b < len(atoms) or a == b:
            raise ValueError("Invalid bond")
        p.wire("Bond" + str(i), [atoms[a][:2], atoms[b][:2]], "#657C8F", min(atoms[a][2], atoms[b][2]))
    for i, (x, y, r, color) in enumerate(atoms):
        sphere(p, "Site" + str(i), x, y, r, color)


def magnifier(p: Part, r: float, handle: float = 1.1) -> None:
    d = r * 0.707
    end = d + handle * r
    p.path(
        "Handle",
        [
            (d - 10 * r / 100, d + 12 * r / 100),
            (end - 10 * r / 100, d + 12 * r / 100 + 0.58 * handle * r),
            (end + 9 * r / 100, d - 14 * r / 100 + 0.58 * handle * r),
            (d + 9 * r / 100, d - 14 * r / 100),
        ],
        POLISH,
        INK,
        1,
        120,
    )
    p.oval("Lens", 0, 0, r, r, "#CCF6FF", opacity=13)
    ring(p, "Frame", 0, 0, r, r, INK, r * 0.065)
    ring(p, "Trim", 0, 0, r, r, "#B3C7D2", r * 0.027)


def monitor(p: Part, trace: list, title: str, *, nested: bool = False, ink: str = "#1D4BC4") -> None:
    p.box("Stand", 155, 175, 41, 56, STEEL)
    p.oval("Base", 176, 228, 77, 11, POLISH, EDGE, 1, 90)
    p.box("Frame", 0, 0, 354, 190, STEEL, EDGE, 2, 45, r=10)
    p.box("Screen", 12, 12, 330, 166, WHITE, INK, 3, r=3)
    p.box("Bar", 14, 14, 326, 16, ("#3470A3", "#194467"), angle=90)
    p.box("Stop", 319, 17, 14, 10, "#E34042")
    if nested:
        window = p.at("Plot", 88, 49)
        window.box("Rim", 0, 0, 241, 115, STEEL, EDGE, 1.5, 42, r=3)
        window.box("Field", 5, 4, 231, 105, WHITE)
        window.box("Bar", 3, 2, 235, 18, ("#168ED7", "#145FAD"), angle=90)
        window.box("Stop", 214, 5, 15, 11, "#E34042")
        window.wire("Axes", [(17, 29), (17, 99), (213, 99)], INK, 2.6)
        window.label("Signal", 163, 44, 139, 29, title, "#153B81")
        window.wire("Trace", trace, ink, 3.2)
        return
    p.wire("Axes", [(42, 55), (42, 154), (315, 154)], INK, 2.6)
    p.wire("Trace", trace, ink, 3.5)
    # Compare the trace control hull under each candidate label, without editing the trace.
    def clearance(center):
        return min((y for row in trace for x, y in zip(row[::2], row[1::2])
                    if abs(x - center) <= 78), default=154)

    center = 247
    if clearance(center) < 90 and clearance(125) > clearance(center):
        center = 125
    p.label("Signal", center, 60 if clearance(center) < 90 else 68, 156, 30, title, "#153B81")


def route(
    items: list,
    name: str,
    ports: dict,
    start: str,
    end: str,
    bends: list,
    color: str,
    *,
    layer: str = "Equipment",
    width: float = 4,
    tangent=None,
) -> dict:
    """Connect named screen ports (or projected port records) as one editable path."""

    def position(key):
        port = ports[key]
        return port["screen"] if isinstance(port, dict) else port

    a, b = position(start), position(end)
    if tuple(a) == tuple(b) or type(width) not in (int, float) or not isfinite(width) or width <= 0:
        raise ValueError("Invalid pipe endpoints or width")
    last = (*tangent, *b) if tangent else b
    nodes = [a, *bends]
    # The last cubic may already include the destination port.
    if tuple(nodes[-1][-2:]) != tuple(b):
        nodes.append(last)
    elif tangent:
        raise ValueError("Final tangent requires a distinct preceding point")
    return Part(items, name, layer=layer).wire(
        "Pipe", nodes, color, width, port_refs=[start, end]
    )


def molecule_model(p: Part, species: str, angle: float = 0, *, view=(1, -7, 1.6), palette=None) -> None:
    """Illustrative sites. Rotation in screen degrees. Depth comes from the shared camera."""
    colors = palette or {"C": "#174595", "H": "#C84034", "O": "#758499"}
    if species == "CH4":
        camera = Camera.from_spec(dict(eye=view, target=[0, 0, 0], center=[0, 0], scale=10.7))
        sites = [(0, 0, 0), (1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
        local = [camera.to_view(v) for v in sites]
        coords = [camera.project(v) for v in local]
        order = sorted(range(5), key=lambda i: -local[i][2])
        kinds = "CHHHH"
    elif species in ("CO2", "H2O"):
        half = radians(90 if species == "CO2" else 52.25)
        coords = [(0, 0), (16 * cos(half), 16 * sin(half)), (16 * cos(half), -16 * sin(half))]
        order = [1, 2, 0]
        kinds = "COO" if species == "CO2" else "OHH"
    else:
        raise ValueError("Expected CO2, H2O or CH4")
    c, s = cos(radians(angle)), sin(radians(angle))
    xy = [(x * c - y * s, y * c + x * s) for x, y in coords]
    for i, end in enumerate(xy[1:], 1):
        p.wire("Bond" + str(i), [xy[0], end], "#657C8F", 5)
    for i in order:
        sphere(
            p,
            "Site" + str(i),
            *xy[i],
            10 if not i else (6.6 if kinds[i] == "H" else 8),
            colors[kinds[i]],
        )


def badge(p: Part, number: str, *, light: bool = False) -> None:
    p.oval("Halo", 0, 0, 36, 36, WHITE, EDGE, 1)
    if light:
        sphere(p, "Disk", 0, 0, 31, "#D4ECF9")
    else:
        p.oval("Disk", 0, 0, 31, 31, ("#335978", "#123655"), angle=90)
    p.label("Number", 0, 0, 50, 34, number, "#173DA1" if light else WHITE)


def lens_field(p: Part, radius: float, particles: list) -> None:
    """Particles and their marks remain whole behind a native circular mask."""
    p.oval("Field", 0, 0, radius, radius, "#F5FBFD")
    for i, (x, y, r, color, marks) in enumerate(particles):
        particle = p.at("Carrier" + str(i), x, y)
        sphere(particle, "Core", 0, 0, r, color)
        for j, (dx, dy) in enumerate(marks):
            sphere(particle, "Dot" + str(j), dx, dy, 0.19 * r, "#798E97")
    p.oval("Clip", 0, 0, radius, radius, clipping=True)
