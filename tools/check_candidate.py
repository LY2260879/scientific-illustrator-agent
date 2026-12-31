# -*- coding: utf-8 -*-
"""Verify contents and render from a clean extraction, including paths with spaces."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from build_candidate import MANIFEST, SLUG


def smoke(out):
    manifest = json.loads((out/"manifest.json").read_text("utf8"))
    archive = out/manifest["archive"]
    expected = {SLUG+"/"+n for n in MANIFEST.read_text("utf8").splitlines()}
    if hashlib.sha256(archive.read_bytes()).hexdigest() != manifest["sha256"]:
        raise ValueError("ZIP digest mismatch")
    with tempfile.TemporaryDirectory(prefix="安装 test ") as folder:
        with zipfile.ZipFile(archive) as z:
            if set(z.namelist()) != expected or len(z.namelist()) != len(expected):
                raise ValueError("ZIP file list mismatch")
            for n in expected:
                if hashlib.sha256(z.read(n)).hexdigest() != manifest["files"][n]["sha256"]:
                    raise ValueError("Member digest mismatch: "+n)
            z.extractall(folder)
        root = Path(folder)/SLUG
        env = dict(os.environ, PYTHONPATH="", PYTHONUTF8="1")
        for entry, src, deps in (("artwork", "component_process", ["-S"]),
                                 ("artwork", "projected_solids", ["-S"]),
                                 ("spec", "pm25_workflow", [])):
            dest = root/"outputs"/(src+".svg")
            subprocess.run([sys.executable, "-B", *deps, "examples/render_"+entry+".py",
                            "examples/specs/"+src+".json", "--backend", "svg", "--output", str(dest)],
                           cwd=root, env=env, check=True)
            svg = ET.parse(dest)
            if svg.findall(".//{*}image") or not svg.findall(".//{*}text") or not svg.findall(".//{*}path"):
                raise ValueError("Missing native vector content in "+src)
        print("Verified extracted Skill", manifest["version"], len(expected))


if __name__ == "__main__":
    smoke(Path(sys.argv[1]))
