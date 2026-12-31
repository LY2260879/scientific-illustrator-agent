"""Landmarks in this example's own 200% preview, not a paper-image comparison."""
from pathlib import Path

from PIL import Image, ImageColor


# Artboard points well inside the painted strokes. The feed, wet gas,
# product and auxiliary paths have different colours and may cross artwork.
_STROKES = {
    "Routes_Feed": (643, 718),
    "Routes_Wet": (804, 663),
    "Routes_Product": (1842, 720),
    "Routes_Aux": (1000, 1219),
    "Routes_Up": (1038, 446),
    "Routes_Across": (1215, 411),
    "Routes_Leave": (1420, 411),
    "Routes_Down": (1575, 443),
    "HydrogenSupply_Pipe": (195, 416),
    "AirSupply_Pipe": (464, 579),
    "CarbonSupply_Pipe": (428, 500),
    "HeliumSupply_Pipe": (521, 521),
    "Readout_Plot_Trace": (1422, 1044),
}


def check_pixels(scene, path):
    """Require visible streams, hose layering, light, trace and lens clipping."""
    path = Path(path)
    objects = {item["id"]: item for item in scene["items"]}
    checks = []
    with Image.open(path) as image:
        size = (scene["width"] * 2, scene["height"] * 2)
        if image.size != size:
            raise ValueError(f"Photoreactor preview {image.size} != {size}")
        pixels = image.convert("RGBA")

    def check(label, point, matches, expected):
        x, y = point
        *rgb, alpha = pixels.getpixel((2*x, 2*y))
        if alpha != 255 or not matches(*rgb):
            raise ValueError(f"{path.name}: {label} at {point} expected {expected}, got {rgb}, alpha {alpha}")
        checks.append(dict(label=label, point=point, actual=rgb, expected=expected, passed=True))

    def solid(label, point, color):
        target = ImageColor.getrgb(color)
        check(label, point, lambda *rgb: max(abs(a-b) for a, b in zip(rgb, target)) <= 12, color)

    for name, point in _STROKES.items():
        solid(name, point, objects[name]["stroke"])
    # A wing outside the shaft catches a line drawn without its arrowhead.
    solid("Product arrowhead", (1449, 408), objects["Routes_Leave"]["stroke"])
    # The carbon cylinder hides the green air hose. Do not pin exact RGBs
    # for gradients and translucent layers to one rasterizer's interpolation.
    check("Carbon over air hose", (335, 408), lambda r, g, b: r > max(g, b) + 60, "red cylinder")
    check("UV beam", (1304, 319), lambda r, g, b: b > g > r + 20 and r > 140, "pale blue")
    check("Lens particle", (1405, 613), lambda r, g, b: r > g > b + 60, "gold")
    # Carrier 6 extends beyond the circular mask at this point.
    solid("Outside lens", (1500, 705), objects["Enlargement_Field"]["fill"])
    return checks
