# <img src="docs/media/monogram.webp" width="48" height="48" align="absmiddle" alt=""> Scientific Illustrator Agent

English · [简体中文](README.zh-CN.md) · [![Release](https://img.shields.io/github/v/release/LY2260879/scientific-illustrator-agent?label=Release&color=256573)](https://github.com/LY2260879/scientific-illustrator-agent/releases/latest) [![Windows offline tests](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml/badge.svg)](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml)

**Draw editable scientific figures in Adobe Illustrator or as standalone SVG.** In v0.6.0, both backends use the same scene descriptions, layouts and [scientific components](docs/lab_components.md). SVG runs without Adobe software.

[Install](#installation) · [Draw your first figure](#first-figure) · [Try the water example](#verify-a-saved-figure) · [Prompt gallery](docs/prompts.md) · [Release notes](CHANGELOG.md)

## Multi-cursor swarm demo

https://github.com/user-attachments/assets/ee5a36a9-d238-44db-8cca-ce4f40893d63

Watch the SOC graphical abstract take shape in Illustrator. Colored cursors show where each batch is drawn. You can edit individual paths and text in the finished figure. [Run the demo](#optional-multi-cursor-demonstration)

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
    F --> T[Standalone SVG · Python]
    G --> T
    F --> N[Native drawing]
    G --> N
    G --> W[Optional multi-cursor batches]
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

## Semantic Vector Reconstruction

Scientific Illustrator Agent rebuilds a reference figure as editable vector objects. What each part represents and how it connects to or overlaps other parts guide how the agent draws and groups those objects.

**Minimum Sufficient Object Representation** starts with what the scientist needs to edit. One closed path can carry both the fill and the stroke of a panel. One text frame can hold a multiline label. Keep particles, holes, projected faces and leader lines separate when they carry distinct scientific meaning. Preserve continuous curves and stacking order. Trace complex boundaries locally when needed. [How duplicate outlines are handled](docs/semantic_geometry.md)

In the [water treatment example](#verify-a-saved-figure), the coupling sits above the pipe. Hide or move the coupling and the pipe still connects both vessels as a single Bézier curve with just two anchors.

## Gallery and capabilities
**Strict Reconstruction** preserves visible reference details. **Scientific Redesign** improves layout and readability while retaining the science. **Autonomous Construction** builds a new figure from supplied facts and constraints. Each intent can use either backend. Choose a presentation separately.

Build instruments, reactors and fluid lines with reusable ports. Combine Bézier paths, gradient fills, transparency, clipping and grouped objects with editable formulas and scientific scripts. The shared camera projects supported solids into 2D vector artwork. It does not provide general 3D modelling. [Backend guide](docs/svg_backend.md) · [Release notes](RELEASE_NOTES.md)

| Task | Example | Scope |
| --- | --- | --- |
| Plan a workflow or reconstruct a simple layout | [PM2.5](examples/specs/pm25_workflow.json) · [Reference diagram](examples/specs/reference_demo.json) | FigureSpec supports adjacent steps in horizontal or vertical auto-layout and normalized reference placement. |
| Rebuild a complex illustration | [SOC graphical abstract and reference](examples/soc_graphical_abstract/README.md) | The agent interprets the reference. Artwork retains editable labels, paths and gradients. The SOC curves and textures are visual approximations. |
| Project solids and preserve occlusion | [Curved arrow](examples/specs/projected_curved_arrow.json) · [Prism](docs/occlusion.md) | Straight or circular-bend arrows and cuboids use a shared camera. Author inter-object stacking explicitly. |
| Assemble instruments or particles | [Vessels](examples/specs/component_water.json) · [Lattices](examples/specs/component_materials.json) | Orthographic cylindrical shells, equal-radius spheres and one cubic per port connection. Regenerate from source to update connections after parameter changes. |
| Clean up an existing SVG | [Progressive drawing](docs/progressive_svg.md) | Supported vector subset only. Confirmed duplicate edges can be removed from the import copy. Check ambiguous marks manually. |

### Drawing Modes（绘制模式）

Follow the [installation steps](#installation) to set `$py` in PowerShell. Run any example on its own and choose a fresh output path each time. All three modes also run on macOS. See [Mac setup and cursor controls](docs/macos.md) and [live Pen Mode](docs/pen_mode.md#run-on-macos).

#### Standard Mode

For a finished figure, [render an Artwork scene directly](docs/occlusion.md). To show sequential drawing, add shapes in SVG source order. This example adds the background, input box, arrow and result node one at a time. Text stays editable. [Sequential drawing guide](docs/progressive_svg.md)

```powershell
& $py examples/progressive_svg.py `
  --source-svg examples/specs/progressive_demo.svg `
  --output-dir outputs/sequence_01 --mode progressive `
  --batch-size 1 --duration 8 --start-delay 1 --live-only
```

<a name="optional-multi-cursor-demonstration"></a>

#### Multi-Cursor Mode

One worker creates native objects in batches while 2–30 colored cursors show where each batch goes. This example uses four cursors to draw projected solids. On Windows, maximize Illustrator and keep the view fixed. Esc stops between batches and requires presentation focus on Mac. [Mac alignment and permissions](docs/macos.md#cursor-presentation)

```powershell
& $py examples/swarm_draw.py `
  --scene-json examples/specs/projected_solids.json `
  --output-dir outputs/swarm_01 --cursors 4 --duration 5 --start-delay 1
```

[Watch the SOC recording](https://github.com/user-attachments/assets/ee5a36a9-d238-44db-8cca-ce4f40893d63) · [Cursor controls](docs/swarm_demo.md) · [Windows DLL help](docs/validation.md#pywin32) · [SOC preview](examples/soc_graphical_abstract/preview.png)

#### Pen Mode · Experimental

After the background appears, a hand traces the prism one contour at a time. Illustrator creates editable objects while the hand and temporary ink stay out of the saved file. Keep the canvas still.

```powershell
& $py examples/draw_scene_with_pen.py examples/specs/occluded_prism.json `
  --reference examples/specs/occluded_prism_reference.png `
  --output-dir outputs/pen --seconds 12 --base-items 1 --live-only
```

[Pen Mode guide and recording](docs/pen_mode.md) · Live preview tested with Illustrator 2022 on Windows and 30.2.1 on [macOS](docs/pen_mode.md#run-on-macos).

For research figures, record sources and AI contributions, verify permissions and have the scientist check the content and journal policy.

## Installation
**Standalone SVG** · Extract `scientific-illustrator-agent-v0.6.0.zip` and open its Skill directory. With Python 3.9+, run the command below for an editable water-treatment diagram. Artwork needs only the standard library. FigureSpec also needs `pydantic>=1.10,<3`. Skip the Illustrator setup for SVG.

```sh
python -S examples/render_artwork.py examples/specs/component_process.json --backend svg --output outputs/water.svg
```

**Adobe Illustrator Native Backend** remains the default. Use `--backend illustrator` for native objects and single-frame formula editing. Illustrator can split styled SVG labels on import.

**macOS** · Follow the [Mac setup guide](docs/macos.md) for the AppleScript bridge and permissions.

**Windows** · Use Windows 10/11, a licensed local Illustrator with first launch complete, and Python 3.9+. The original Windows desktop checks used Illustrator 2022 (26.3.1) and Python 3.9.13. The Windows offline test matrix covers Python 3.9 and 3.12. Other Windows Illustrator versions, including 2020, remain unverified.

**With Codex** or another agent that can load a Skill and run local commands, try this request.

> Install the entire repository from https://github.com/LY2260879/scientific-illustrator-agent in your active Skill directory. Preserve any existing copy. Report the selected SKILL.md path and version, create a .venv there, install requirements.txt and check Illustrator. Use that environment to draw the included PM2.5 example twice with unique output names.

A remote chat alone cannot control your desktop. For a manual installation, put the whole extracted folder in your host’s Skill directory, for example `~/.agents/skills/scientific-illustrator-agent/` for Codex. Reload the host if needed. Keep one active copy. Compare the version in [SKILL.md](SKILL.md) with [pyproject.toml](pyproject.toml).

**Without an agent**, use the complete Skill ZIP or [download the source tree](https://github.com/LY2260879/scientific-illustrator-agent/archive/refs/heads/main.zip). The wheel contains only the Python library and its runtime assets.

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

Next priorities include evaluation on unfamiliar figures, complex contours and visual difference checks. General in-place editing of arbitrary AI documents, full automatic visual review, MCP and general PDF export remain outside this workflow. [Architecture and roadmap](docs/design_architecture.md) · [Capability audit](docs/capability_audit.md)

Please include OS, Python and Illustrator versions and a minimal reproducible example in issues. Remove confidential research content and credentials from shared files.

## License

No open-source license has been selected yet. Public repository visibility does not itself grant a license to redistribute or commercially reuse the code.

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=LY2260879/scientific-illustrator-agent&type=Date)](https://www.star-history.com/#LY2260879/scientific-illustrator-agent&Date)
