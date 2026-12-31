# Scientific Illustrator Agent v0.6.0

[简体中文](RELEASE_NOTES.zh-CN.md) · [Installation](README.md#installation) · [Backend guide](docs/svg_backend.md)

## One scientific scene, two renderers

**Standalone SVG Backend** renders Artwork and FigureSpec directly from the shared scene, layout and components. No Adobe installation, Illustrator session or AI file is involved. Artwork uses the Python 3.9+ standard library. FigureSpec also needs Pydantic 1.10 or 2.x.

**Adobe Illustrator Native Backend** remains the default. Keep native objects, layers, editable labels and Stroke-panel arrows. Windows uses COM and ExtendScript. macOS uses AppleScript and ExtendScript. Sequential construction, multi-cursor waves and live Pen Mode remain available for presentations. A single worker creates the art during a swarm.

## Three scientific drawing intents

- **Strict Reconstruction** preserves visible reference content, proportions, labels and markings.
- **Scientific Redesign** improves organization and legibility while preserving the scientific relationships and data.
- **Autonomous Construction** builds a new diagram from known facts, constraints and the author's requirements.

Connect [laboratory components](docs/lab_components.md) through ports, route pipes between instruments and reactors, and project supported solids, vessels and particle arrays into editable 2D geometry. The projection tools are scoped to scientific diagrams. Both backends support Bézier paths, grouped objects, clipping, gradients, transparency, scientific symbols and styled subscripts and superscripts.

## Start with a water-treatment figure

Extract `scientific-illustrator-agent-v0.6.0.zip` and run in its Skill directory. Choose a fresh output path each time.

```sh
python -S examples/render_artwork.py examples/specs/component_process.json --backend svg --output outputs/water.svg
```

For Illustrator, install the native dependencies in a dedicated virtual environment and use `--backend illustrator --output outputs/water.ai`. For a formal native delivery add `--delivery-plan docs/examples/water.plan.json`. The wheel installs the Python library and runtime assets. The ZIP also contains Skill instructions, example scenes and CLI tools.

## Compatibility and limits

- Windows Illustrator 2022 (26.3.1) can intermittently return PARM on gradient creation. Recovery is limited to eligible private resources and empty documents. Persistent errors stop the job. Check the log and document before restarting. Text probes can reopen a verified disposable copy once.
- SVG viewers provide fonts. Check long formulas and rotated labels in the intended viewer. Illustrator may split styled or multiline SVG labels and lose baseline shifts on import. Render native AI directly for single-frame editing.
- Windows and WSL Ubuntu produced byte-identical SVGs for 13 reference scenes. Hosted tests cover offline code and browser rendering. They do not exercise native macOS Illustrator. For Mac live preview and optional recording see [Pen Mode](docs/pen_mode.md#run-on-macos). Inkscape was not tested for this version.
- Retain the original scene and confirm scientific accuracy, permissions and applicable publication requirements before reuse.
