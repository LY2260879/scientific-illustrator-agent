"""Run milestones 1-2 on a supported desktop with local Illustrator installed."""

from __future__ import annotations

import argparse
from importlib import import_module
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from illustrator.com_client import IllustratorClient  # noqa: E402


def environment(root=ROOT):
    """Identify the actual copy and test imports without starting Illustrator."""
    print(f"Skill root: {root}\nPython: {sys.executable} ({sys.version.split()[0]})")
    project = (root / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version\s*=\s*"([^"]+)"', project, re.MULTILINE)
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    if not version or not re.search(r"^Version " + re.escape(version[1]) + r"\.", skill, re.MULTILINE):
        raise ValueError("Version mismatch between SKILL.md and pyproject.toml. Check the loaded Skill directory.")
    print(f"Skill version: {version[1]}")
    interpreter = ".venv/bin/python" if sys.platform == "darwin" else r".\.venv\Scripts\python.exe"
    if Path(sys.prefix).resolve() != (root / ".venv").resolve():
        print(f"Using a different environment. Recommended: {interpreter}", file=sys.stderr)
    platform_imports = ("win32com.client",) if sys.platform == "win32" else ()
    for module in platform_imports + ("pydantic", "PIL.Image", "fontTools", "shapely.geometry"):
        try:
            import_module(module)
        except (ImportError, OSError) as error:
            raise RuntimeError(f"Cannot load {module}: {error}. In the Skill root run "
                               f"{interpreter} -m pip install -r requirements.txt") from error
    print("Runtime imports OK")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Connect, create fresh editable artwork, verify objects, then save AI."""
    parser = argparse.ArgumentParser(description=__doc__)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--connect-only", action="store_true", help="Read version and probe JSX without creating artwork")
    checks.add_argument("--environment", action="store_true", help="Check Skill root, version and imports without COM")
    parser.add_argument("--output", type=Path, help="New .ai file; existing files are never overwritten")
    parser.add_argument("--debug", action="store_true", help="Include generated JSX in local logs")
    args = parser.parse_args(argv)
    if args.environment:
        try:
            environment()
        except (OSError, ValueError, RuntimeError) as error:
            print(error, file=sys.stderr)
            return 1
        return 0
    log_dir = ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(log_dir / "illustrator.log", encoding="utf-8")],
    )
    output = args.output or ROOT / "outputs" / f"hello_illustrator_{datetime.now():%Y%m%d_%H%M%S_%f}.ai"
    try:
        if not args.connect_only:
            if output.suffix.lower() != ".ai":
                raise ValueError("--output must end in .ai")
            if output.exists():
                raise FileExistsError(f"Refusing to overwrite: {output}")
        with IllustratorClient() as client:
            print(f"Illustrator version: {client.get_version()}", flush=True)
            print(f"JSX version: {client.health_check()['jsx_version']}", flush=True)
            if args.connect_only:
                print("Illustrator connected successfully", flush=True)
                return 0
            client.create_document()
            script = (ROOT / "src" / "illustrator" / "jsx" / "hello.jsx").read_text(encoding="utf-8")
            print(client.execute_jsx(script), flush=True)
            count = client.execute_jsx("app.activeDocument.layers.getByName('SCI_DEMO').pageItems.length;")
            if count != "3":
                raise RuntimeError(f"Expected 3 editable objects, received {count}")
            saved = client.save_document(output)
            print("Illustrator connected successfully", flush=True)
            print(f"Saved: {saved}", flush=True)
        return 0
    except Exception as error:
        if args.connect_only:
            desktop = "macOS desktop and Automation permission" if sys.platform == "darwin" else "Windows desktop"
            logging.error(f"Connection check failed: %s. Check the interactive {desktop}, "
                          "Illustrator activation and open dialogs. No drawing requested.", error,
                          exc_info=args.debug)
        else:
            logging.getLogger(__name__).exception("Demo failed. Any newly created document is left open for inspection.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
