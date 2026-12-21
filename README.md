# Scientific Illustrator Agent

English · [简体中文](README.zh-CN.md) · [![Release](https://img.shields.io/github/v/release/LY2260879/scientific-illustrator-agent?label=Release&color=256573)](https://github.com/LY2260879/scientific-illustrator-agent/releases/latest) [![Windows offline tests](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml/badge.svg)](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml)

**Create editable scientific figures in Adobe Illustrator on Windows and macOS.** With semantic vector reconstruction, your agent turns a description or reference into native paths, groups and text you can revise.

[Drawing modes](#drawing-modes--demonstrations) · [Install](#installation) · [Draw your first figure](#first-figure) · [Try the water example](#verify-a-saved-figure) · [Prompt gallery](docs/prompts.md) · [Release notes](CHANGELOG.md)

## Drawing Modes & Demonstrations

Choose [Standard Mode](#standard-mode) for editable artwork. To show construction, follow several regions at once or trace one contour at a time. Select a frame to open or download the Illustrator canvas recording.

| Standard Mode | Multi-Cursor Mode | Pen Mode |
| :---: | :---: | :---: |
| [![A green prism covering part of a horizontal arrow](docs/media/standard.webp)](docs/media/standard.mp4?raw=true) | [![Six colored cursors drawing a water treatment diagram](docs/media/multi-cursor.webp)](docs/media/multi-cursor.mp4?raw=true) | [![A hand tracing the side of the prism](docs/media/pen.webp)](docs/media/pen.mp4?raw=true) |
| [▶ Prism and occlusion · 7 s](docs/media/standard.mp4?raw=true) | [▶ Water treatment · 20 s](docs/media/multi-cursor.mp4?raw=true) | [▶ Live pen · 16 s](docs/media/pen.mp4?raw=true) |

All three recordings use Illustrator 2022 (26.3.1) on Windows. Standard and Multi-Cursor also support macOS. See [desktop tests on Illustrator 2026 (30.2.1)](macos_compatibility_report.md). Use the current checkout, set `$py` in PowerShell during [installation](#installation) and choose a fresh output path each time. In a [Mac terminal](docs/macos.md), replace `& $py` with `"$py"` for the first two commands.

### Standard Mode

Render the scene in one pass and save editable AI and PNG files. The video also hides and restores the particle and prism to reveal a single continuous arrow. The command renders the final figure and checks reference points. [Scene and occlusion checks](docs/occlusion.md) · [Formal delivery and edit tests](docs/delivery_audit.md)

```powershell
& $py examples/render_artwork.py examples/specs/occluded_prism.json --reference examples/specs/occluded_prism_reference.png --output outputs/standard.ai --preview-scale 200
```

### Multi-Cursor Mode

One worker creates native objects in batches. Between 2 and 30 colored cursors show where each batch goes. This six-cursor example produces 29 paths and eight text frames. Maximize Illustrator on Windows and keep the view fixed. Esc stops between batches and requires presentation focus on Mac. [Cursor controls](docs/swarm_demo.md) · [Mac alignment and permissions](docs/macos.md#cursor-presentation) · [Windows DLL help](docs/validation.md#pywin32) · [Earlier SOC recording](https://github.com/user-attachments/assets/ee5a36a9-d238-44db-8cca-ce4f40893d63)

```powershell
& $py examples/swarm_draw.py --scene-json examples/specs/component_process.json --output-dir outputs/multi --cursors 6 --duration 9 --start-delay 1
```

### Pen Mode

**Experimental / Windows Preview** · After the background, a hand follows the nib in a transparent window. Illustrator commits each completed object. The hand and temporary ink stay out of the artwork. Keep the view fixed. For a real canvas recording, replace `--live-only` with `--record-live` and install FFmpeg. Clear sensitive content first. Live Pen Mode is unavailable on macOS. [Controls, validation and replay differences](docs/pen_mode.md)

```powershell
& $py examples/draw_scene_with_pen.py examples/specs/occluded_prism.json --reference examples/specs/occluded_prism_reference.png --output-dir outputs/pen --seconds 12 --base-items 1 --live-only
```

These examples demonstrate drawing and editing. Researchers must verify the data, interpretation and permissions, document actual AI contributions and check the target journal’s policy. Editability and recordings cannot establish authorship or publication compliance.

## Design Philosophy · 设计理念

> **To make complex scientific ideas clearly understood and expressed with beauty and creativity.**
>
> **让复杂的科学思想既能被准确理解，又能以富有美感和创造力的方式呈现。**

## How It Works · 工作原理

```mermaid
flowchart TD
    A[Agent interprets request and reference] --> B[Select editable parts and geometry]
    B --> F[FigureSpec · layout]
    B --> G[Artwork · projections and ports]
    B --> S[SVG · validate and check declared outlines]
    F --> N[Native drawing]
    G --> N
    G --> W[Optional multi-cursor batches]
    G --> H[Optional single-pen commits]
    H --> X
    S --> W
    S --> I[Instant or progressive import]
    N --> X[Python · COM / AppleScript · JSX]
    W --> X
    I --> X
    X --> D[Illustrator · AI and PNG]
    B --> P[Formal plan and preflight]
    P --> V[Reopen copy and test edits]
    D --> V
    E[External AI and evidence] --> V
    V --> R[Check receipt and applicable source bindings]
```

Prepare the edit plan before formal rendering. A quick preview can omit that step. For native multi-cursor jobs retain the original input alongside the flattened scene. SVG reveal mode still requires review.

Geometry checks cover supported object structure. Optional reference probes compare selected pixels on aligned images. A passing delivery audit covers declared edits and file identity. Human review remains essential for scientific meaning and visual fidelity. The CLI has no built-in OCR or language model. Original measurements cannot be recovered reliably from a screenshot.

[Input modes](docs/input_modes.md) · [Geometry and parameters](docs/artwork_geometry.md) · [Research drawing library](docs/knowledge/README.md) · [Validation](docs/validation.md)

## Minimum Sufficient Object Representation

Start with what the scientist needs to change. A panel can be one closed path with a stroke and fill. A multiline label belongs in one text frame. Separate particles, holes, projected faces and leader lines may each carry meaning. Preserve them, the continuity of curves and the stacking order. Use local tracing when the boundary calls for it. [How duplicate outlines are handled](docs/semantic_geometry.md)
In the [water treatment example](#verify-a-saved-figure), the coupling sits above the pipe. Hide or move the coupling and the pipe still connects both vessels as a single Bézier curve with just two anchors.

## Gallery and capabilities

| Task | Example | Scope |
| --- | --- | --- |
| Plan a workflow or reconstruct a simple layout | [PM2.5](examples/specs/pm25_workflow.json) · [Reference diagram](examples/specs/reference_demo.json) | FigureSpec supports adjacent steps in horizontal or vertical auto-layout and normalized reference placement. |
| Rebuild a complex illustration | [SOC graphical abstract and reference](examples/soc_graphical_abstract/README.md) | The agent interprets the reference. Artwork retains editable labels, paths and gradients. The SOC curves and textures are visual approximations. |
| Project solids and preserve occlusion | [Curved arrow](examples/specs/projected_curved_arrow.json) · [Prism](docs/occlusion.md) | Straight or circular-bend arrows and cuboids use a shared camera. Author inter-object stacking explicitly. |
| Assemble instruments or particles | [Vessels](examples/specs/component_water.json) · [Lattices](examples/specs/component_materials.json) | Orthographic cylindrical shells, equal-radius spheres and one cubic per port connection. Regenerate from source to update connections after parameter changes. |
| Clean up an existing SVG | [Progressive drawing](docs/progressive_svg.md) | Supported vector subset only. Confirmed duplicate edges can be removed from the import copy. Check ambiguous marks manually. |

## Installation

**macOS** · Follow the [Mac setup and tests](docs/macos.md) in a checkout containing the AppleScript bridge. The original v0.5.0 archive predates this bridge. See [compatibility and test scope](macos_compatibility_report.md).

**Windows** · Use Windows 10/11, a licensed local Illustrator with first launch complete, and Python 3.9+. The original Windows desktop checks used Illustrator 2022 (26.3.1) and Python 3.9.13. The Windows offline test matrix covers Python 3.9 and 3.12. Other Windows Illustrator versions, including 2020, remain unverified.

**With Codex** or another agent that can load a Skill and run local commands, try this request.

> Install the entire repository from https://github.com/LY2260879/scientific-illustrator-agent in your active Skill directory. Preserve any existing copy. Report the selected SKILL.md path and version, create a .venv there, install requirements.txt and check Illustrator. Use that environment to draw the included PM2.5 example twice with unique output names.

A remote chat alone cannot control your desktop. For a manual installation, put the whole extracted folder in your host’s Skill directory, for example `~/.agents/skills/scientific-illustrator-agent/` for Codex. Reload the host if needed. Keep one active copy. Compare the version in [SKILL.md](SKILL.md) with [pyproject.toml](pyproject.toml).

**Without an agent**, [download the current source ZIP](https://github.com/LY2260879/scientific-illustrator-agent/archive/refs/heads/main.zip) and extract it. The [v0.5.0 release](https://github.com/LY2260879/scientific-illustrator-agent/releases/tag/v0.5.0) also runs the renderer. Its original ZIP predates the [water plan](docs/examples/water.plan.json). Use the current tree for the complete tutorial.

On Windows, open PowerShell in the folder containing `SKILL.md` and `requirements.txt`. Run each line in order and stop on errors. Create the environment once. In a new terminal, set `$py` again from this folder.

```powershell
python -m venv .venv
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py -m pip install -r requirements.txt
& $py -m pip check
& $py examples/hello_illustrator.py --connect-only
```

Look for the Illustrator and JSX versions and `Illustrator connected successfully`. COM can start Illustrator. No document is created by this check.

## First figure

For macOS use the [Terminal examples](docs/macos.md). The commands below use PowerShell.

```powershell
& $py examples/render_spec.py examples/specs/pm25_workflow.json --validate-only
& $py examples/render_spec.py examples/specs/pm25_workflow.json
```

Look for `Valid`, then open the AI and PNG paths printed under `outputs/`. Our sample produced 21 editable objects including eight text frames. Try editing just one label. Repeating the command creates fresh files. The specification, registry and JSX log next to the AI help diagnose this FigureSpec run.

**Try your own request** · “Draw a vertical workflow from sampling to filtration, analysis and reporting. Keep each label editable. Save a new AI and PNG.” [Nine prompts for drawing and revision](docs/prompts.md)

## Verify a saved figure

Run this in the same PowerShell session. The [source scene](examples/specs/component_process.json) and [edit plan](docs/examples/water.plan.json) are paired. Change the `water` folder name on repeat runs. Resolve any preflight findings before drawing.

```powershell
$scene = 'examples/specs/component_process.json'
$plan = 'docs/examples/water.plan.json'
$ai = 'outputs/water/artwork.ai'
& $py examples/verify_delivery.py plan $plan --scene $scene
& $py examples/render_artwork.py $scene --output $ai --preview-scale 200 --delivery-plan $plan
& $py examples/verify_delivery.py check $ai $plan --scene $scene
```

- **Inspect the drawing.** On a copy, hide `SCI_PATH_Collar` and `SCI_PATH_CollarDetail` in the Layers panel. Select `SCI_PATH_Transfer`. It has two anchors. Restore both shapes and edit `SCI_TEXT_ColumnLabel` with the Type tool.
- **Check the evidence.** Our run mapped 37 native leaves to 18 parts and ran 40 probes, including moves, scaling, recoloring, text edits and hiding foreground objects. The plan protects all eight text values. “Adsorption” and “Absorption” would describe different processes.
- **Keep the inputs.** Store the original scene, plan, AI and `delivery-audit.json` together. `check` reads evidence. It does not rerun desktop edits. Changed inputs require fresh verification. Only report a formal pass after `PASSED` and a successful check. Investigate `REVIEW_REQUIRED` or `FAILED`. [Delivery contract](docs/delivery_audit.md)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Missing module or wrong version | Run `& $py -c "import sys; print(sys.executable)"` and `& $py -m pip check`. Confirm the selected Skill folder and reinstall requirements there. |
| COM unavailable or busy | Use a signed-in interactive Windows desktop. Finish startup and modal dialogs. Check COM registration if Dispatch fails. Run the connection check again before drawing. |
| Missing glyphs, PARM or JSX error | Check font coverage, save your work and inspect the log. A failed operation may leave a partial document. Avoid repeated writes. |
| Existing output or stale audit | Use a new folder and the matching scene and plan. Regenerate and verify the saved document. |

## Roadmap and contributions

Next priorities include evaluation on unfamiliar figures, complex contours and visual difference checks. General in-place editing of arbitrary AI documents, full automatic visual review, MCP and general PDF/SVG export remain outside this workflow. [Architecture and roadmap](docs/design_architecture.md) · [Capability audit](docs/capability_audit.md)

Please include OS, Python and Illustrator versions and a minimal reproducible example in issues. Remove confidential research content and credentials from shared files.

## License

No open-source license has been selected yet. Public repository visibility does not itself grant a license to redistribute or commercially reuse the code.

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=LY2260879/scientific-illustrator-agent&type=Date)](https://www.star-history.com/#LY2260879/scientific-illustrator-agent&Date)
