"""Point text mapped to editable SVG labels, with positive scientific shifts upwards."""
from itertools import groupby
import math
import re
from xml.etree.ElementTree import SubElement

from layout.artwork import text_alignment


def num(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"Expected finite number, got {value!r}")
    return format(value, ".13g")


def color(value):
    if not isinstance(value, str) or not re.fullmatch("#[0-9a-fA-F]{6}", value):
        raise ValueError(f"Expected #RRGGBB, got {value!r}")
    return value


_CJK = "Microsoft YaHei, PingFang SC, Noto Sans CJK SC, WenQuanYi Zen Hei, sans-serif"
_FONTS = {
    "MicrosoftYaHei": ("Microsoft YaHei", "PingFang SC, Noto Sans CJK SC, sans-serif"),
    "SimHei": ("SimHei", _CJK),
    "SimSun": ("SimSun", "Songti SC, Noto Serif CJK SC, serif"),
    "NotoSansCJKsc": ("Noto Sans CJK SC", _CJK),
    "PingFangSC": ("PingFang SC", _CJK),
    "Arial": ("Arial", "Liberation Sans, sans-serif"),
    "TimesNewRomanPS": ("Times New Roman", "Liberation Serif, serif"),
    "PalatinoLinotype": ("Palatino Linotype", "Palatino, serif"),
    "Helvetica": ("Helvetica", "Arial, sans-serif"),
    "MyriadPro": ("Myriad Pro", "Arial, sans-serif"),
}


def font_attrs(name, warnings, default="sans-serif"):
    if not isinstance(name, str) or not re.fullmatch(r"[\w .+-]+", name):
        raise ValueError(f"Unsupported font name {name!r}")
    face = re.fullmatch(r"(.+?)(?:-(BoldItalic|Bold|Italic|Regular|Oblique|BoldOblique))?(?:MT)?", name)
    family, variant = face.groups()
    if family not in _FONTS:
        warnings.add(f"Check installed font and fallback for {name}")
    family, fallback = _FONTS.get(family, (family, default))
    variant = variant or ""
    stack = ", ".join(dict.fromkeys([family, *fallback.split(", ")]))
    return {"font-family": stack, "data-font": name,
            "font-weight": "bold" if "Bold" in variant else "normal",
            "font-style": "italic" if variant.endswith(("Italic", "Oblique")) else "normal"}


# Approximate advances for common scientific labels, in em. SVG consumers
# still perform shaping. In particular, never force a textLength or stretch.
_SYMBOLS = {"→": 1, "←": 1, "−": .584, "×": .584, "±": .55, "∑": .71,
            "/": .278, "+": .584, "=": .584, "°": .4, "·": .278}


def _advance(line, size, font):
    # Approximate character advances only for block alignment and overflow warnings.
    # SVG viewers still shape and center each line with their actual fonts.
    serif = font.startswith(("Times", "Palatino"))
    def em(c):
        if ord(c) >= 0x2E80:
            return 1
        if c in _SYMBOLS:
            return _SYMBOLS[c]
        if c == "-":
            return .33
        if not serif and c in "LJPFT":
            return .556 if c == "L" else .5 if c == "J" else .667 if c == "P" else .611
        if not serif and c in "ilft":
            return .22 if c in "il" else .28
        if c in " ilI.,:!'·":
            return .26 if serif else .28
        if c in "MW@mw":
            return .8
        if c in "()frt":
            return .33
        if "α" <= c <= "ω":
            return .54
        if c.isupper():
            return .68
        if serif:
            return .4 if c in "acesz" else .5
        return .56
    return size * sum(map(em, line)) * (1.055 if "Bold" in font else 1)


def line_widths(item, styles):
    offset = 0
    for line in item["text"].replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        yield sum(_advance(c, style.get("size", item["size"]), style.get("font", item["font"]))
                  for c, style in zip(line, styles[offset:offset+len(line)]))
        offset += len(line) + 1


def _vertical_bounds(lines, styles, size, leading):
    """Approximate font extents about the middle baseline before rotation."""
    top, bottom = math.inf, -math.inf
    offset = 0
    for n, line in enumerate(lines):
        baseline = (n - (len(lines)-1)/2)*leading
        for style in styles[offset:offset+len(line)] or [{}]:
            em = style.get("size", size)
            y = baseline - style.get("shift", 0)
            top = min(top, y - .9*em)
            bottom = max(bottom, y + .22*em)
        offset += len(line) + 1
    return top, bottom


def label(parent, item, attrs, warnings):
    text = item["text"].replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    size = item["size"]
    if size <= 0 or item.get("align") not in (None, "left", "center", "right"):
        raise ValueError("Invalid text size or alignment")
    leading = item.get("leading") or 1.2 * size
    width, height = item["width"], item["height"]
    rotation = -item.get("rotation", 0)
    styles = [{} for _ in text]
    for run in item.get("runs", []):
        if run.keys() - {"start", "length", "color", "shift", "size", "font"}:
            raise ValueError("Unsupported scientific text run")
        style = {k: v for k, v in run.items() if k not in ("start", "length")}
        for i in range(run["start"], run["start"] + run["length"]):
            styles[i].update(style)
    fraction, paragraph = text_alignment(item)
    block = max(line_widths(item, styles))
    top, bottom = _vertical_bounds(lines, styles, size, leading)
    block_height = bottom - top
    angle = math.radians(rotation)
    projected = abs(math.cos(angle))*block + abs(math.sin(angle))*block_height
    x = item["x"] + width*fraction + (.5-fraction)*projected
    y = item["y"] + height/2
    if not rotation and (block > width + 1 or (len(lines)-1)*leading+size > height + 1):
        warnings.add("Check text bounds (estimate): " + item["id"])
    if len(lines) == 1:
        paragraph = .5 if rotation else fraction
    anchor = {0: "start", .5: "middle", 1: "end"}[paragraph]
    tx = x + (paragraph-.5)*block
    if rotation:
        attrs["transform"] = f"rotate({num(rotation)} {num(x)} {num(y)})"
    attrs.update(font_attrs(item["font"], warnings))
    attrs.update({"text-anchor": anchor, "font-size": num(size), "fill": color(item["fill"]),
                  "xml:space": "preserve", "aria-label": text})
    element = SubElement(parent, "text", attrs)
    if rotation and any("size" in s or s.get("shift") for s in styles):
        # Center the measured envelope locally, then rotate around the fixed box anchor.
        y -= (top + bottom) / 2
    else:
        shifts = [0] + [s.get("shift", 0) for s in styles]
        y += (min(shifts) + max(shifts)) / 2
        y += (.25 if attrs["font-weight"] == "bold" else .27) * size
    offset = 0
    for n, line in enumerate(lines):
        baseline = y + (n - (len(lines)-1)/2)*leading
        row = SubElement(element, "tspan", x=num(tx), y=num(baseline))
        previous = 0
        for style, chars in groupby(range(offset, offset + len(line)), key=styles.__getitem__):
            span = {}
            if "color" in style:
                span["fill"] = color(style["color"])
            if "size" in style:
                span["font-size"] = num(style["size"])
            if "font" in style:
                span.update(font_attrs(style["font"], warnings, attrs["font-family"]))
            shift = style.get("shift", 0)
            if previous != shift:
                span["dy"] = num(previous-shift)
            previous = shift
            content = "".join(text[i] for i in chars)
            if not span and not len(row):
                row.text = content
            else:
                SubElement(row, "tspan", span).text = content
        offset += len(line) + 1
    return element
