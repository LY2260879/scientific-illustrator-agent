"""Standalone SVG backend for shared Artwork and FigureSpec geometry (points, y down)."""
from __future__ import annotations

import math
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from layout.artwork import item_trace, prepare_arrow, validate_scene
from layout.occlusion import group_path
from .svg_text import color, label, num


def _xy(point):
    x, y = point
    return num(x) + " " + num(y)


def _path(points, handles=None, closed=False):
    # Preserve the incoming handle of the first anchor on a curved closing edge.
    handles = handles or [{} for _ in points]
    commands = ["M" + _xy(points[0])]
    for i in range(len(points) if closed else len(points)-1):
        j = (i+1) % len(points)
        a, b = points[i], points[j]
        p, q = handles[i].get("right", a), handles[j].get("left", b)
        if tuple(p) != tuple(a) or tuple(q) != tuple(b):
            commands.append("C" + " ".join(map(_xy, (p, q, b))))
        elif j:
            commands.append("L" + _xy(b))
    if closed:
        commands.append("Z")
    return " ".join(commands)


def _knots(knots, closed):
    return _path([k["anchor"] for k in knots], knots, closed)


def _stroke(o):
    if not o.get("stroke"):
        return {}
    width = o["stroke_width"]
    if width <= 0:
        raise ValueError("Expected positive stroke width")
    attrs = {"stroke": color(o["stroke"]), "stroke-width": num(width), "stroke-miterlimit": "4"}
    if o.get("dash"):
        if min(o["dash"]) < 0 or max(o["dash"]) == 0:
            raise ValueError("Invalid dash pattern")
        attrs["stroke-dasharray"] = " ".join(map(num, o["dash"]))
    return attrs


def _arrow(parent, o, attrs, geometry):
    ink = color(o["stroke"])
    if "outline" in geometry:
        return ET.SubElement(parent, "path", attrs, fill=ink, d=_knots(geometry["outline"], True))
    group = ET.SubElement(parent, "g", attrs)
    ET.SubElement(group, "path", _stroke(o), fill="none", d=_knots(geometry["shaft"], False))
    for head in geometry["heads"]:
        ET.SubElement(group, "path", fill=ink, d=_path(head, closed=True))
    return group


def _axis(o, gradient):
    # The native contract uses direction, not absolute endpoints. lab.Part uses
    # the same 100-point direction vector on both tiny fittings and large housings.
    points = item_trace(o)
    dx, dy = (b-a for a, b in zip(gradient["start"], gradient["end"]))
    length = math.hypot(dx, dy)
    dx, dy = dx/length, dy/length
    # Fit the gradient to the projection of the actual shape. A diagonal
    # handle can occupy only a small fraction of its bounding box.
    if o["kind"] == "ellipse":
        rx, ry = o["width"]/2, o["height"]/2
        center = (o["x"]+rx)*dx + (o["y"]+ry)*dy
        radius = math.hypot(rx*dx, ry*dy)
        lo, hi = center-radius, center+radius
    else:
        projected = [x*dx+y*dy for x, y in points]
        lo, hi = min(projected), max(projected)
    if hi <= lo:
        raise ValueError("Degenerate gradient projection")
    x, y = points[0]
    offset = x*dy-y*dx
    return dict(x1=num(lo*dx+offset*dy), y1=num(lo*dy-offset*dx),
                x2=num(hi*dx+offset*dy), y2=num(hi*dy-offset*dx))


def _gradient(defs, o, ident):
    g = o["gradient"]
    radial = g.get("type") == "radial"
    allowed = {"type", "stops", "independent"} | ({"center"} if radial else {"start", "end"})
    if g.keys() - allowed:
        raise ValueError("Unknown gradient fields")
    if radial:
        cx, cy = g["center"]
        paint = ET.SubElement(defs, "radialGradient", cx=num(cx), cy=num(cy), r=num(o["width"]/2))
    else:
        paint = ET.SubElement(defs, "linearGradient", _axis(o, g))
    paint.set("gradientUnits", "userSpaceOnUse")
    paint.set("id", ident)
    for stop in g["stops"]:
        if stop.keys() - {"color", "offset", "opacity"}:
            raise ValueError("Unsupported gradient stop")
        ET.SubElement(paint, "stop", {"offset": num(stop["offset"]/100),
                                     "stop-color": color(stop["color"]),
                                     "stop-opacity": num(stop.get("opacity", 100)/100)})
    return f"url(#{ident})"


def _shape(parent, o, attrs):
    if o["kind"] == "path":
        attrs["d"] = _path(o["points"], o.get("handles"), o.get("closed"))
        if o.get("hole"):
            attrs["d"] += " " + _path(**o["hole"], closed=True)
            attrs["fill-rule"] = "evenodd"
        return ET.SubElement(parent, "path", attrs)
    x, y, w, h = (o[k] for k in ("x", "y", "width", "height"))
    if min(w, h) <= 0:
        raise ValueError("Expected positive shape dimensions")
    if o["kind"] == "ellipse":
        return ET.SubElement(parent, "ellipse", attrs, cx=num(x+w/2), cy=num(y+h/2),
                             rx=num(w/2), ry=num(h/2))
    radius = o.get("radius", 0)
    if radius < 0:
        raise ValueError("Negative corner radius")
    return ET.SubElement(parent, "rect", attrs, x=num(x), y=num(y), width=num(w),
                         height=num(h), rx=num(min(radius, w/2, h/2)))


_COMMON = set("id kind layer group group_path opacity svg".split())
_PAINT = set("fill stroke stroke_width dash gradient clipping".split())
_BOX = set("x y width height".split())
_FIELDS = {
    "rect": _BOX | _PAINT | {"radius"},
    "ellipse": _BOX | _PAINT | {"radius"},
    "path": _PAINT | set("points handles closed hole completion port_refs".split()),
    "arrow": _PAINT | set("points handles closed arrowheads arrow_backend completion".split()),
    "text": _BOX | set("font fill size text runs rotation align leading paragraph_align".split()),
}


class _Document:
    def __init__(self, width, height):
        w, h = num(width), num(height)
        self.root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                               width=w+"pt", height=h+"pt", viewBox=f"0 0 {w} {h}",
                               **{"xmlns:inkscape": "http://www.inkscape.org/namespaces/inkscape"})
        self.defs = ET.SubElement(self.root, "defs")
        self.groups = {(): self.root}
        self.ids = set()
        self.warnings = set()
        self.count = 0

    def ident(self, name):
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
        candidate = base
        counter = 1
        while candidate in self.ids:
            counter += 1
            candidate = f"{base}_{counter}"
        self.ids.add(candidate)
        return candidate

    def group(self, path, name=None):
        if path not in self.groups:
            is_layer = len(path) == 1
            prefix = "SCI_LAYER_" if is_layer else "SCI_GROUP_"
            attrs = {"id": self.ident(name or prefix+path[-1]), "inkscape:label": path[-1]}
            if is_layer:
                attrs["inkscape:groupmode"] = "layer"
            self.groups[path] = ET.SubElement(self.group(path[:-1]), "g", attrs)
        return self.groups[path]

    def draw(self, o, parent=None, name=None, geometry=None):
        kind = o["kind"]
        extra = o.keys() - _COMMON - _FIELDS[kind]
        if extra:
            raise ValueError(f"Unsupported SVG fields {sorted(extra)}")
        if parent is None:
            parent = self.group((o["layer"], *group_path(o)))
        ident = self.ident(name or ("SCI_TEXT_" if kind == "text" else "SCI_PATH_") + o["id"])
        attrs = {"id": ident, "data-source-id": o["id"]}
        self.count += 1
        if "opacity" in o:
            if not 0 <= o["opacity"] <= 100:
                raise ValueError("Invalid opacity")
            attrs["opacity"] = num(o["opacity"]/100)
        ext = o.get("svg", {})
        if not isinstance(ext, dict) or ext.keys() - {"matrix", "linecap", "linejoin", "mask"}:
            raise ValueError("Unsupported SVG appearance")
        if o.get("dash") and not o.get("stroke"):
            raise ValueError("A dash pattern requires a stroke")
        if "matrix" in ext:
            a, b, c, d, e, f = ext["matrix"]
            if a*d == b*c or o.get("port_refs") or o.get("completion"):
                raise ValueError("Singular or disconnected SVG transform")
            parent = ET.SubElement(parent, "g", transform="matrix(" + " ".join(map(num, (a,b,c,d,e,f))) + ")")
        for key, choices in (("linecap", ("butt", "square", "round")), ("linejoin", ("miter", "bevel", "round"))):
            if key in ext:
                if not o.get("stroke") or kind == "arrow" or ext[key] not in choices:
                    raise ValueError("Unsupported stroke " + key)
                attrs["stroke-"+key] = ext[key]
        if kind == "text":
            if "mask" in ext:
                raise ValueError("Text masks are unsupported")
            return label(parent, o, attrs, self.warnings)
        if kind == "arrow":
            if o.get("fill"):
                raise ValueError("Arrow ink is defined by stroke only")
            options = o.get("arrowheads", {})
            if options.keys() - {"align", "start", "end", "start_length", "end_length", "start_width",
                                 "end_width", "start_scale", "end_scale"}:
                raise ValueError("Unknown arrowhead fields")
            if ("mask" in ext or o.get("arrow_backend") == "native" or
                    any(options.get(key, 0) not in (0, 7) for key in ("start", "end"))):
                raise ValueError("SVG needs geometric triangle arrows (0/7), without a mask")
            return _arrow(parent, o, attrs, geometry or prepare_arrow(o)["geometry"])
        if o.get("clipping") or "mask" in ext:
            clip = bool(o.get("clipping"))
            key = "clip-path" if clip else "mask"
            if (not group_path(o) or key in parent.attrib or "matrix" in ext or
                    (clip and ("mask" in ext or o.get("opacity", 100) != 100)) or
                    (not clip and (ext["mask"] is not True or not (o.get("gradient") or o.get("fill"))))):
                raise ValueError("Expected one grouped shape per mask type, in canvas coordinates")
            ref = self.ident("def_"+ident)
            parent.set(key, f"url(#{ref})")
            if clip:
                container = ET.SubElement(self.defs, "clipPath", id=ref, clipPathUnits="userSpaceOnUse")
                return _shape(container, o, attrs)
            parent = ET.SubElement(self.defs, "mask", id=ref, maskContentUnits="userSpaceOnUse")
        attrs.update(_stroke(o))
        attrs["fill"] = (_gradient(self.defs, o, self.ident("paint_"+ident)) if o.get("gradient")
                         else color(o["fill"]) if o.get("fill") else "none")
        return _shape(parent, o, attrs)

    def finish(self, output):
        # Avoid indentation inside text. Whitespace there becomes real editable content.
        for group in self.groups.values():
            if "mask" in group.attrib and not len(group):
                raise ValueError("Mask has no target")
            for child in group:
                child.tail = "\n"
        data = ET.tostring(self.root, encoding="utf-8", xml_declaration=True)
        parsed = ET.fromstring(data)
        if len(self.ids) != sum("id" in e.attrib for e in parsed.iter()):
            raise ValueError("SVG identifier mismatch")
        result = dict(backend="svg", objects=self.count, warnings=sorted(self.warnings),
                      text_blocks=len(parsed.findall(".//{*}text")))
        if output is not None:
            path = Path(output).expanduser().absolute()
            if path.suffix.lower() != ".svg":
                raise ValueError("Choose a new .svg path")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            result["svg"] = str(path)
        return result


def render_artwork_svg(source, output=None):
    """Compile, validate and render. With no output, exercise the same serializer in memory."""
    known = {"width", "height", "items", "camera", "lighting", "components", "solids", "ports",
             "occlusions", "reference_probes", "note", "reference", "intent", "capability_facts",
             "capability_assessments", "stack_order", "metadata", "source_note", "provenance", "title"}
    if source.keys() - known:
        raise ValueError(f"Unsupported SVG scene fields: {sorted(source.keys() - known)}")
    scene = validate_scene(source, backend="svg")
    doc = _Document(scene["width"], scene["height"])
    if "title" in source:
        if not isinstance(source["title"], str):
            raise ValueError("Expected a string title")
        doc.root.insert(0, ET.Element("title"))
        doc.root[0].text = source["title"]
    for index in scene.get("stack_order", range(len(scene["items"]))):
        item = scene["items"][index]
        try:
            doc.draw(item)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"SVG item {item['id']}: {exc}") from exc
    return doc.finish(output)


def render_figure_svg(spec, output=None):
    """Consume the same laid-out boxes and precomputed edge silhouettes as render_scene.jsx."""
    from layout.base import compute_layout
    scene = compute_layout(spec)
    doc = _Document(scene["width"], scene["height"])
    for edge in scene["edges"]:
        key, style = edge["id"], edge["style"]
        parent = doc.group(("SCI_EDGES", key), "SCI_EDGE_"+key)
        doc.draw(dict(id=key, kind="arrow" if style["head"] else "path", points=edge["points"],
                      stroke=style["color"], stroke_width=style["width"]),
                 parent, geometry=edge.get("geometry"))
    for node in scene["nodes"]:
        key, style = node["id"], node["style"]
        parent = doc.group(("SCI_NODES", key))
        box = {k: node[k] for k in ("x", "y", "width", "height")}
        if node["shape"] != "text":
            doc.draw(dict(box, id=key, kind="ellipse" if node["shape"] == "ellipse" else "rect",
                          fill=style["fill"], stroke=style["stroke"] if style["stroke_width"] else None,
                          stroke_width=style["stroke_width"],
                          radius=style["radius"] if node["shape"] == "rounded_rectangle" else 0),
                     parent, "SCI_NODE_"+key)
        if node["label"]:
            text = dict(style["text"])
            doc.draw(dict(box, id=key, kind="text", text=node["label"], fill=text.pop("color"), **text), parent)
    if scene["title"]:
        margin = scene["margin"]
        text = dict(scene["title_style"], size=12)
        doc.draw(dict(id="title", kind="text", text=scene["title"], fill=text.pop("color"),
                      x=margin, y=margin, width=scene["width"]-2*margin, height=20, **text),
                 doc.group(("SCI_TITLE",)), "SCI_TITLE_text")
    return doc.finish(output)
