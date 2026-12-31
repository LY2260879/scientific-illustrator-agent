"""Compare trusted local backend_cases outputs using desktop PNGs and headless Chromium."""
import argparse
import base64
import html
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageDraw, ImageStat
from backend_cases import HERE, cases
from layout.artwork import validate_scene
from renderer.delivery_evidence import file_hash, read_json
from renderer.reference_checks import compare_reference
from renderer.svg_renderer import render_artwork_svg

# Decode as an image for pixel evidence. Independently measure SVG text in the DOM.
# Only consume bytes regenerated from this repository's own case builders.
_PAGE = """<!doctype html><meta charset=utf-8><body><script>
const raw = 'BASE64', image = new Image();
image.onload = async () => {
  const source = new TextDecoder().decode(Uint8Array.from(atob(raw), c => c.charCodeAt(0)));
  const root = new DOMParser().parseFromString(source, 'image/svg+xml').documentElement;
  document.body.append(root);
  await document.fonts.ready;
  const canvas = document.createElement('canvas'), ctx = canvas.getContext('2d');
  canvas.width = WIDTH; canvas.height = HEIGHT;
  ctx.fillStyle = 'white'; ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  let boxes = {}, advances = {};
  for (const t of root.querySelectorAll('text')) {
    advances[t.dataset.sourceId] = Array.from(t.children, line => line.getComputedTextLength());
    const b = t.getBoundingClientRect(), v = root.getBoundingClientRect();
    const s = root.viewBox.baseVal.width/v.width;
    boxes[t.dataset.sourceId] = [(b.x-v.x)*s, (b.y-v.y)*s, b.width*s, b.height*s];
  }
  const output = document.createElement('pre'); document.body.replaceChildren(output);
  output.textContent = JSON.stringify({boxes, advances, png:canvas.toDataURL().split(',')[1],
    browser:navigator.userAgent});
};
image.src='data:image/svg+xml;base64,'+raw;
</script>"""


def chromium(browser, data, size):
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "check.html"
        page.write_text(_PAGE.replace("WIDTH", str(size[0])).replace("HEIGHT", str(size[1]))
                        .replace("BASE64", base64.b64encode(data).decode()), encoding="utf8")
        proc = subprocess.run([str(browser), "--headless", "--no-first-run", "--disable-background-networking",
                               "--disable-extensions", "--user-data-dir="+str(page.parent / "profile"),
                               "--virtual-time-budget=3000", "--dump-dom", page.as_uri()],
                              capture_output=True, timeout=60, check=True,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        match = re.search(rb"<pre>(.*?)</pre>", proc.stdout)
        if not match:
            raise ValueError("Chromium did not load SVG: " + proc.stderr.decode(errors="replace")[-500:])
        result = json.loads(html.unescape(match[1].decode()))
        return Image.open(io.BytesIO(base64.b64decode(result.pop("png")))).convert("RGB"), result


def pixel_size(points, scale):
    return tuple(math.floor(d * scale + .5) for d in points)


def pixel_metrics(reference, actual, points, scale, output=None, *, boxes=None):
    """Compare white-paper RGB at a fixed origin. Only native rounding is allowed."""
    expected = pixel_size(points, scale)
    if actual.size != expected or min(expected) <= 0:
        raise ValueError(f"SVG canvas {actual.size} != expected {expected}")
    for pt, n, target in zip(points, reference.size, expected):
        choices = {math.floor(pt * scale), math.ceil(pt * scale),
                   math.ceil(pt) * scale, math.floor(pt) * scale}
        if n not in choices or abs(n - target) > 1:
            raise ValueError(f"Unexpected native canvas {reference.size} vs {expected}")
    size = tuple(map(max, reference.size, actual.size))

    def paper(image):
        sheet = Image.new("RGB", size, "white")
        sheet.paste(image, (0, 0), image.convert("RGBA").getchannel("A"))
        return sheet

    diff = ImageChops.difference(paper(reference), paper(actual))
    red, green, blue = diff.split()
    peak = ImageChops.lighter(red, ImageChops.lighter(green, blue))
    mask = peak.point(lambda value: 255 if value > 32 else 0)
    count = mask.histogram()[255]
    total = size[0] * size[1]
    # Diagnostic only. Count the union once. A misplaced label may also show
    # up outside its browser box, so never use this partition as an exemption.
    text_pixels = None
    if boxes is not None:
        region = Image.new("L", size)
        draw = ImageDraw.Draw(region)
        for x, y, width, height in boxes.values():
            draw.rectangle((math.floor(x*scale), math.floor(y*scale),
                            math.ceil((x+width)*scale)-1, math.ceil((y+height)*scale)-1), fill=255)
        inside = ImageChops.darker(region, mask).histogram()[255]
        text_pixels = dict(inside_dom_boxes=inside, outside_dom_boxes=count-inside)
    means = ImageStat.Stat(diff).mean
    if output:
        diff.point(lambda x: min(255, x * 4)).save(output)
    return dict(mae=sum(means) / 3, channel_mae=means, peak=peak.getextrema()[1],
                changed=count / total, changed_pixels=count, changed_by_region=text_pixels,
                changed_bounds=mask.getbbox(),
                legacy_luma=sum(diff.convert("L").histogram()[33:]) / total,
                canvas=dict(native=reference.size, svg=actual.size, points=points, scale=scale,
                            compared=size, padding="white right/bottom" if reference.size != actual.size else None))


def check_text(scene, root, boxes):
    labels = {i["id"]: i for i in scene["items"] if i["kind"] == "text"}
    if labels.keys() != boxes.keys():
        raise ValueError("Missing browser labels")
    overflow = {}
    for t in root.findall(".//{*}text"):
        key = t.get("data-source-id")
        item = labels[key]
        value = "\n".join("".join(line.itertext()) for line in t)
        if (value != item["text"].replace("\r\n", "\n").replace("\r", "\n") or
                t.get("data-font") != item["font"] or t.get("font-size") != format(item["size"], ".13g")):
            raise ValueError(f"Changed label: {key}")
        x, y, w, h = boxes[key]
        if min(w, h) <= 0 or min(x, y, scene["width"]-x-w, scene["height"]-y-h) < -1:
            raise ValueError(f"Clipped or empty label: {key} {boxes[key]}")
        if w > item["width"]+1 or h > item["height"]+1:
            overflow[key] = [round(w-item["width"], 2), round(h-item["height"], 2)]
    return overflow


def compare(name, source, native, svg, out, browser):
    folder = out / name
    folder.mkdir()
    ai = native / name / "drawing.ai"
    vector = svg / name / "drawing.svg"
    result = read_json(ai.with_name("result.json"))
    scene = validate_scene(source)
    # Compare via JSON so tuple coordinates and their JSON array form agree.
    for f in (ai, vector):
        saved = read_json(f.with_name("scene.json"))
        if json.loads(json.dumps(source)) != saved:
            raise ValueError(f"Scene mismatch: {f}")
    with tempfile.TemporaryDirectory() as directory:
        fresh = Path(directory) / "current.svg"
        render_artwork_svg(source, fresh)
        if fresh.read_bytes() != vector.read_bytes():
            raise ValueError(f"SVG differs from current source: {name}")
    root = ET.parse(vector).getroot()
    ids = [e.get("data-source-id") for e in root.iter() if "data-source-id" in e.attrib]
    if (sorted(ids) != sorted(o["id"] for o in scene["items"]) or len(ids) != result["objects"]
            or root.findall(".//{*}image")):
        raise ValueError("Missing, rasterized or duplicate objects")
    with Image.open(ai.with_suffix(".png")) as image:
        reference = image.convert("RGBA")
    points = scene["width"], scene["height"]
    if list(map(float, root.get("viewBox").split())) != [0, 0, *points]:
        raise ValueError("SVG viewBox differs from scene")
    actual, measurements = chromium(browser, vector.read_bytes(), pixel_size(points, 2))
    preview = folder / "browser.png"
    actual.save(preview)
    overflow = check_text(scene, root, measurements["boxes"])
    probes = {}
    for path in (ai.with_suffix(".png"), preview):
        if name == "occluded_prism":
            checks = compare_reference(scene, path, HERE/"specs/occluded_prism_reference.png")
            if not all(row["passed"] for row in checks):
                raise ValueError(str(checks))
            probes[path.stem] = checks
        if name == "photoreactor":
            from photoreactor.check_pixels import check_pixels
            probes[path.stem] = check_pixels(scene, path)
    metrics = pixel_metrics(reference, actual, points, 2, folder / "diff.png", boxes=measurements["boxes"])
    info = dict(name=name, objects=len(ids), labels=len(measurements["boxes"]), size=actual.size,
                **metrics, overflow=overflow,
                native_warnings=result["warnings"], probes=probes, **measurements,
                hashes={p.name: file_hash(p) for p in (ai, ai.with_suffix(".png"), vector,
                                                        vector.with_name("scene.json"), preview)})
    (folder / "checks.json").write_text(json.dumps(info, indent=2), encoding="utf8")
    print(name, info["mae"], info["changed"], overflow, flush=True)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("native", "svg", "out", "browser"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = """<!doctype html><html lang=zh><meta charset=utf-8><title>双后端实绘对照</title>
<style>body{font:16px/1.6 system-ui;color:#183347;background:#f2f6f8;margin:3vw}
section{background:white;padding:1.6vw;margin:2em 0}h2{margin:0}a{color:#086766}
div{display:grid;grid-template-columns:1fr 1fr;gap:1em}img{width:100%;display:block}
@media(max-width:760px){div{display:block}}</style><h1>同源场景 · 双后端实绘</h1>
<p>左图为 Illustrator 原生 PNG，右图为 Chromium 直接渲染。点击图片查看原尺寸。
差异图将每通道绝对差放大 4 倍。MAE 是平均通道绝对差，范围 0–255。任一 RGB 通道差超过 32 即计入占比。固定左上原点，导出舍入只在右侧或底部补白，详见记录。
技术比较不代表科学确认。光反应器改绘自 García-Santos 等，Nanomaterials (2024)，
<a href="https://doi.org/10.3390/nano14221809">图 1</a>，项目记录为
<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>，授权及转录待复核。
SOC 曲线为项目所有者提供的示意重建。折射图为本次 AI 辅助原创示意。仅供本地验证。</p>"""
    failed = []
    for name, source in cases():
        row = compare(name, source, args.native, args.svg, args.out, args.browser)
        def link(file):
            return html.escape(Path(os.path.relpath(file, args.out)).as_posix())
        ai = link(args.native/name/"drawing.ai")
        png = link(args.native/name/"drawing.png")
        svg = link(args.svg/name/"drawing.svg")
        report += f"""<section><h2>{name}</h2>{row['objects']} 个对象 · {row['labels']} 个文字块 ·
 MAE {row['mae']} · {row['changed']:.2%} · 字框待查 {len(row['overflow'])} ·
 <a href="{name}/checks.json">记录</a> · <a href="{ai}">AI</a> · <a href="{svg}">SVG</a>
 <div><a href="{png}">Illustrator<img src="{png}"></a>
 <a href="{name}/browser.png">SVG / Chromium<img src="{name}/browser.png"></a></div>
 <details><summary>查看差异</summary><img src="{name}/diff.png"></details></section>"""
        if row["mae"] > 5 or row["changed"] > .05:
            failed.append(name)
    (args.out/"index.html").write_text(report+"</html>", encoding="utf8")
    if failed:
        raise SystemExit(f"Large visual differences require review: {failed}")


if __name__ == "__main__":
    main()
