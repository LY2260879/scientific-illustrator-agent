# -*- coding: utf-8 -*-
"""Build the portable Skill ZIP from a checked-in, exact file list. No Git or network."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SLUG = "scientific-illustrator-agent"
MANIFEST = ROOT/"tools/release-files.txt"
PRIVATE = re.compile(r"(?i)(?:[a-z]:[\\/]+(?:users|documents and settings)[\\/]|/users/[^/]+/|/home/[^/]+/|file:///)")


def packaged_doc(name, text, files):
    """Keep source-only instructions out of the archive. Never modify the source docs."""
    if name == "docs/pen_mode.md":
        text = re.sub(r"(?ms)^## 2026-12-21 .*?^## 共用轨迹", "## 共用轨迹", text)
        text = re.sub(r"(?ms)^## 2026-12-20 .*?^## 使用边界", "## 使用边界", text)
    if name == "docs/svg_backend.md":
        text = text.split("## 复现实绘比较")[0]
    if name == "docs/lab_components.md":
        text = text.split("## 从源码复现")[0]

    def link(match):
        label, target = match.groups()
        path = target.split("#")[0]
        if not path or path.startswith(("https://", "http://")):
            return match[0]
        key = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
        if key.startswith("docs/media/") and key.endswith(".mp4?raw=true"):
            return f"[{label}](https://github.com/LY2260879/scientific-illustrator-agent/blob/main/{key})"
        if key in files:
            return match[0]
        # A reference to a source-only case, test or development record is not a local link.
        if key.startswith(("tests/", "docs/", "examples/", ".github/")) or key in {"AGENTS.md", "macos_compatibility_report.md"}:
            return label + " (source tree)"
        raise ValueError(f"{name}: unresolved local link {target}")

    return re.sub(r"!?\[([^][]+)\]\(([^)]+)\)", link, text).rstrip() + "\n"


def build(out):
    names = MANIFEST.read_text("utf8").splitlines()
    if not names or len(names) != len({n.casefold() for n in names}):
        raise ValueError("Invalid release list")
    version = re.search(r'^version = "([0-9.]+)"', (ROOT/"pyproject.toml").read_text("utf8"), re.M)[1]
    for file, token in [("SKILL.md", "Version "+version+"."), ("CHANGELOG.md", "## "+version+" "),
                        ("README.md", "v"+version), ("README.zh-CN.md", "v"+version)]:
        if token not in (ROOT/file).read_text("utf8"):
            raise ValueError("Version mismatch in "+file)
    members = {}
    for name in names:
        rel = PurePosixPath(name)
        p = ROOT/name
        if (not name or rel.is_absolute() or ".." in rel.parts or rel.as_posix() != name
                or "\\" in name or ":" in name or p.resolve() != p
                or rel.parts[0] in {"outputs", "tests", "logs", ".git", ".github", "tools"}
                or "__pycache__" in rel.parts or p.suffix not in {".md", ".py", ".toml", ".txt",
                                                                  ".png", ".webp", ".ai", ".jsx", ".json", ".svg"}):
            raise ValueError("Unsafe release member: "+name)
        data = p.read_bytes()
        if p.suffix not in {".png", ".webp", ".ai"}:
            text = data.decode("utf-8-sig").replace("\r\n", "\n")
            if p.suffix == ".md":
                text = packaged_doc(name, text, names)
            if PRIVATE.search(text):
                raise ValueError("Local path in "+name)
            data = text.encode("utf8")
        members[SLUG+"/"+name] = data

    out.mkdir(parents=True, exist_ok=True)
    path = out/f"{SLUG}-v{version}.zip"
    with zipfile.ZipFile(path, "x") as z:
        for name, data in sorted(members.items()):
            z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as z:
        if z.testzip() or sorted(z.namelist()) != sorted(members) or any(
                z.read(n) != data for n, data in members.items()):
            raise ValueError("Archive verification failed")
    listing = {k: dict(bytes=len(v), sha256=hashlib.sha256(v).hexdigest()) for k, v in members.items()}
    info = dict(version=version, archive=path.name, bytes=path.stat().st_size,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(), count=len(listing), files=listing)
    (out/"manifest.json").write_text(json.dumps(info, indent=2), encoding="utf8")
    print(path.name, info["count"], info["bytes"], info["sha256"])
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    build(parser.parse_args().out)
