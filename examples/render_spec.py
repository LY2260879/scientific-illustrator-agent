"""Render Agent-authored JSON; this CLI itself does not call a vision/language model."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from models.figure_spec import FigureSpec
from renderer.backend import add_backend, select_backend


def main() -> int:
    """Validate or render one FigureSpec JSON to a unique set of outputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--delivery-plan", type=Path, help="Verify saved AI and write delivery-audit.json")
    add_backend(parser)
    args = parser.parse_args()
    backend = select_backend(parser, args)
    try:
        spec = FigureSpec.parse_raw(args.spec.read_text(encoding="utf-8-sig"))
        if backend == "svg":
            from renderer.svg_renderer import render_figure_svg
            output = args.output or ROOT / "outputs" / f"{args.spec.stem}_{datetime.now():%Y%m%d_%H%M%S_%f}.svg"
            print(json.dumps(render_figure_svg(spec, None if args.validate_only else output)))
            return 0
        if args.validate_only:
            from layout.base import compute_layout
            scene = compute_layout(spec)
            print(f"Valid: mode={spec.mode}; canvas={scene['width']} x {scene['height']} pt")
            return 0
        output = args.output or ROOT / "outputs" / f"{args.spec.stem}_{datetime.now():%Y%m%d_%H%M%S_%f}.ai"
        from renderer.illustrator_renderer import render_figure_spec
        (ROOT / "logs").mkdir(exist_ok=True)
        logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                            format="%(asctime)s %(levelname)s %(message)s",
                            handlers=[logging.StreamHandler(), logging.FileHandler(
                                ROOT / "logs" / "illustrator.log", encoding="utf-8")])
        result = render_figure_spec(spec, output)
        print(result, flush=True)
        if args.delivery_plan:
            from verify_delivery import run_delivery
            from layout.base import compute_layout
            observed = json.loads(Path(result['registry']).read_text(encoding='utf-8'))['observed_objects']
            heads = {'SCI_EDGE_'+edge['id'] for edge in compute_layout(spec)['edges'] if edge['style']['head']}
            bindings = {}
            for name, kind in observed.items():
                if kind == 'TextFrame':
                    bindings[name] = ['native_text']
                elif name.startswith('SCI_NODE_'):
                    bindings[name] = ['native_primitives']
                elif name.startswith('SCI_EDGE_'):
                    bindings[name] = ['geometric_arrows' if name in heads else 'native_primitives']
            return run_delivery(Path(result['ai']), args.delivery_plan, entry='figure_spec', bindings=bindings)
        return 0
    except Exception as exc:
        logging.error("Figure render failed (%s): %s", args.spec, exc, exc_info=args.debug)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
