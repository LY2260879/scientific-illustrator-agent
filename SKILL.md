---
name: scientific-illustrator-agent
description: Create and verify editable scientific diagrams with standalone SVG or Adobe Illustrator on Windows or macOS via local Python and ExtendScript. Use for reference reconstruction, projected vessels, particle arrays and lattices, connected equipment, native labels and arrows, and multi-cursor demonstrations.
---

# Scientific Illustrator Agent

Version 0.6.0. Resolve relative paths against this skill directory. Native rendering uses the bundled Python CLI and local desktop Illustrator. Windows selects COM and macOS selects AppleScript by platform.

## Prepare

Choose the backend before checking desktop dependencies. For explicit SVG requests or a machine without Illustrator and no native requirement, use standalone SVG. For explicit native AI, Stroke panel presets, sequential import, Pen or Swarm, keep the existing Illustrator workflow. Report missing desktop support for a native request. Never silently substitute another format or retry a failed native drawing as SVG.

**Choose native AI for single-frame editing in Illustrator.** Use `--backend illustrator` when mixed fonts, line breaks or scientific baseline shifts must remain in one Illustrator TextFrame. SVG keeps each label editable as one `text` with styled `tspan` children. Illustrator 2022 may split those spans on import or lose baseline shifts. Keep the source and render directly to AI when needed. See [text layout and verification](docs/svg_backend.md).

**Standalone SVG.** Run from this directory with Python 3.9+. Artwork needs only the standard library. FigureSpec also requires the project's Pydantic dependency. Skip the Illustrator environment and connection checks below. Use the same scientific intent, source review, layout, components and editable units for both backends.

```sh
python examples/render_artwork.py examples/specs/component_process.json --backend svg --output outputs/water.svg
python examples/render_spec.py examples/specs/pm25_workflow.json --backend svg --output outputs/workflow.svg
```

Use a fresh target. Inspect actual browser rendering, fonts, scientific shifts, stacking, paths and warnings. Keep the source for revisions. SVG validation does not issue an AI receipt. See [compatibility and testing](docs/svg_backend.md). The restricted SVG import workflow below remains separate.

**Native Illustrator setup.** Use Python 3.9+ with the project's dependencies in an isolated environment. Install `requirements.txt` there if needed. Only Windows requires pywin32. Preserve existing environments. See [Mac setup](docs/macos.md) for shell commands, permissions and desktop checks.

Run `python "<skill-directory>/examples/hello_illustrator.py" --connect-only` to check Illustrator. This may launch Illustrator. If macOS asks, have the user authorize the calling app under Privacy & Security → Automation. Stop if authorization is denied. This does not guarantee the window is foreground. Never terminate Illustrator or repeatedly retry a failed mutation.

## Route requests

Read [input modes](docs/input_modes.md). Choose FigureSpec for simple layouts, Artwork for projected or structured scenes and supported SVG import for existing vectors. Preserve semantic units and uncertainty. For a revision, keep the original and regenerate from its source into a fresh directory. Do not promise arbitrary in-place AI editing.

Select Strict Reconstruction, Scientific Redesign or Autonomous Construction from the request. Preserve visible content and composition for `strict_reconstruction`, preserve meaning while refining presentation for `scientific_redraw`, or design from supported facts for `original_illustration`. Ask only when ambiguity materially changes the science or deliverable. Select input route and presentation separately. For instrument elevations, routed hoses and molecular motifs see [lab components](docs/lab_components.md).

## Canvas integrity and publication

Keep existing signatures and marks. In strict reconstruction neither add nor omit visible content. Never add credits, DOI, references, AI notices, watermarks, safety messages or audit annotations to artwork without explicit authorization. Keep necessary attribution, permissions and AI history in separate records. If disclosure is mandatory, explain its scope and agree on placement before modifying the canvas. For ordinary low-risk work proceed directly. Consult only the relevant guidance when a real risk or applicable rule arises.

Scientists control scientific content. Preserve originals and distinguish author inputs, licensed references and agent proposals. Never invent data, citations, labels, mechanisms or causal links. Flag unclear items for author review. Protect scale, units, uncertainty and arrow direction. Do not generate or retouch primary evidence. Check attribution, permission and confidentiality before reusing material.

For a specific submission, reuse or disclosure issue, consult the [journal AI policy reference](docs/journal_ai_policies.md). For publication, identify the journal, article type and affected panels. Check current official rules for the actual workflow, including layout, code and image generation. Record sources, dates, permissions and unresolved questions. Respect prohibitions and prior approval requirements. If unclear, flag for editorial confirmation. Routine drafts do not require a journal choice.

When reporting AI contributions, include actual work, including upstream work on specifications or scripts. Never conceal them through vectorization, redrawing or manual edits. Separate file verification, author review of the specific version and journal policy review. Never claim author approval or journal compliance from an audit or an editable `.ai` file.

## Plan and verify formal AI deliveries

Before drawing, run `python examples/verify_delivery.py catalog` from the Skill directory and select existing capabilities for the planned objects. For complex references identify each independently editable entity and part, the expected edit operations, protected scientific features, and foreground occluders. Prefer existing Artwork and FigureSpec geometry or a supported vector import. Record the reason and source evidence for any alternate route. Use local contour tracing only where the planned part needs it. An explanation in the plan cannot waive verification or clear a review finding.

Use a fresh directory per formal audit. Its receipt is named `delivery-audit.json`. For Artwork, assess the science before assigning primitive types. For example, ask whether a round vessel has a supported orthographic projection, whether sites are equal-radius and disjoint in model space, and whether a routed line can follow two observed surface ports as one cubic. Discover dependencies and examples with `catalog --capability component_connections`. Run `recommend FACTS.json` on the observations and retain them as `capability_facts` in the scene. Reuse a component only if the compatible representation preserves scientific details and editing needs. Mark uncertain projection, depth, or ports as uncertain. Use a precise supported exclusion code and source evidence for a justified alternative. Review is required when the authored geometry independently indicates a likely omitted candidate. [Assessment fields and examples](docs/artwork_geometry.md#capability-preflight)

Validate the plan with `python examples/verify_delivery.py plan <plan.json>`. Use `--delivery-plan <plan.json>` with `render_artwork.py`, `swarm_draw.py`, `render_spec.py` or `progressive_svg.py` to record actual renderer capabilities and verify the saved AI. For external generation routes such as custom Python or JSX, run `python examples/verify_delivery.py verify <artwork.ai> <plan.json>` on the final saved document. The same verifier reopens a disposable copy and records the native mapping and editing evidence. See [the plan and delivery contract](docs/delivery_audit.md).

Use `plan PLAN.json --scene SCENE.json` to preflight formal Artwork before opening Illustrator. Repair a closed path with a repeated first anchor before execution. Check cross-part occlusions and use `--delivery-plan` with `swarm_draw.py` for a formal native or SVG-copy presentation. The imported SVG reveal mode can produce a demonstration and carries a review status when a final audit is requested. Use a lightweight path when the request is only for a draft or demonstration.

Report a formal delivery only when `python examples/verify_delivery.py check <artwork.ai> <plan.json>` accepts the verifier-generated `delivery-audit.json`. For Artwork and native swarm jobs append `--scene <original-source.json>` to check source identity, component parameters, port references and runtime bindings. Preserve that original input alongside the plan, audit and AI. Record the project revision and Python environment. For an archived projection mismatch, [recheck with the original versions](docs/validation.md#projection-replay) and keep the old receipt intact. Swarm's emitted `scene.json` contains flattened drawing commands. Resolve `REVIEW_REQUIRED` findings with object-specific evidence or revised construction and rerun verification. Report a draft if real desktop evidence or a passing audit is unavailable.

## Overlapping objects and projected 3D references

For overlapping scientific objects, inspect the global projection and junctions before tracing local contours. Identify physical objects, group their parts, and record supported back/front relations. Use one full editable shape when supported by the evidence. Keep ambiguous fragments explicit. Read `docs/occlusion.md` for completion evidence, native stacking, reference probes and the prism regression fixture.

Use `examples/render_artwork.py` for structured native Artwork scenes or `examples/swarm_draw.py --scene-json` for a requested swarm. Inspect native object ancestry and anchors, compare the preview to the reference at both hidden and visible locations, and revise the evidence or ordering when they differ. Use the basic FigureSpec route below for conventional node-and-edge diagrams.

For a solid straight or circular-bend arrow or a cuboid, use the optional Artwork `solids` field and one shared camera. Use a model-space origin, direction, normal and dimensions. Declare supported whole-object front/back relations and retain the original JSON to regenerate at another view. Inspect the preview and temporarily hide a foreground object to check the complete paths behind it. See [the 3D and text contract](docs/artwork_geometry.md) and [the tested case library](docs/knowledge/README.md).

For repeated projected circular shells, equal-radius sphere clusters or lattices, use Artwork `components` with a shared orthographic camera. Keep model parameters in the reusable definition, give each instance a stable ID and change dimensions, positions or colors in its `overrides`. Map the instance or its independently edited leaves in the existing delivery plan. Preserve source-specific particle counts and measured geometry. See [the parameter and edit contract](docs/artwork_geometry.md#parameterized-components).

For pipes between these component instances, declare surface ports and use `components.connections` so projected endpoints and tangents follow parameter changes. For outlines or lighting, use native component strokes and radial fills on the existing paths. Inspect the rendered connections and run the same saved-AI delivery checks. See [component ports and connections](docs/artwork_geometry.md#component-ports-and-connections).

## Minimum Sufficient Object Representation

Identify the geometry and scientific role first, then use the fewest native objects that preserve meaning, appearance, and editability. A plain rectangular frame needs one closed PathItem with four anchors. Use a single editable path for simple circles, ellipses, polygons, and continuous Bézier curves. Reserve local tracing for boundaries that cannot be expressed faithfully with these primitives. In hybrid SVGs, classify and remove confirmed duplicate traces around a complete outline. Preserve separate scientific marks, projected faces, masks, and intentional compound paths by their role. Follow [semantic geometry and native QA](docs/semantic_geometry.md) to check object counts, continuity, and independent movement after reopening.

## Native text

For bilingual figures choose an installed font with the required glyphs. Specify the font on each styled node as node styles replace scene defaults. Check the rendered preview for glyph substitution and unexpected line breaks.

Create one editable TextFrame per semantic label. For a label such as `Recycled\nnutrients`, supply the complete string in one field. Keep independent labels separate. Specify paragraph leading and alignment when matching a reference. Confirm that all lines survive save and reopen in one frame, with the original font and placement. For SVG, encode supported lines in one authored `<text>` and keep independent `<text>` elements separate. See [the 3D and text contract](docs/artwork_geometry.md).

## Pen Mode · Experimental

Use [Pen Mode](docs/pen_mode.md) for an explicitly requested single-hand Artwork demonstration. Keep standard rendering and [delivery verification](docs/delivery_audit.md) as the default. The pen script has no `--delivery-plan` option.

```powershell
python examples/draw_scene_with_pen.py examples/specs/occluded_prism.json --reference examples/specs/occluded_prism_reference.png --output-dir outputs/pen --seconds 12 --base-items 1 --live-only
```

- On an interactive Windows or [Mac desktop](docs/pen_mode.md#run-on-macos), keep the new document in front and the view fixed. `--live-only` displays a separate hand and temporary ink while Illustrator creates the actual objects. Inspect `drawing.ai`, `final.png` and `process.json`.
- Only when a recording is requested, clear sensitive windows and notifications and replace `--live-only` with `--record-live`. Both platforms use FFmpeg for the silent `live-pen.mp4`. Mac preview needs Accessibility. Mac recording adds macOS 15+, Screen Recording permission and pyobjc-framework-ScreenCaptureKit. Stop if permission is denied.
- For a **composited replay**, omit the live flags, `--base-items` and `--hand-scale`. This temporarily places a hand in Illustrator and removes it before saving. FFmpeg assembles `single-pen.mp4` from stage exports and motion data. Label it as a replay.

Preserve sources and permissions, record actual AI contributions and ask the scientist to verify scientific claims and the applicable journal policy. Native objects and demonstrations do not establish authorship or compliance.

## Draw

1. Extract concepts, labels and relationships from the user's idea or reference. Read `docs/input_modes.md`, `src/models/figure_spec.py` and the relevant JSON under `examples/specs/` for the actual supported schema.
2. Write FigureSpec JSON to the user's output directory. For ideas use `mode: create` and horizontal or vertical layout; let the layout engine compute positions. For references use `mode: reconstruct` with normalized positions. Preserve uncertain text as a question or explicit uncertainty rather than inventing scientific content.
3. Keep one conceptual text block in one label, including embedded newlines; do not split words or lines into independent text objects. Use consistent semantic colors, generous whitespace and legible fonts. Prefer short labels and simple arrow topology.
4. Validate: `python "<skill-directory>/examples/render_spec.py" "<spec.json>" --validate-only`.
5. Render: `python "<skill-directory>/examples/render_spec.py" "<spec.json>" --output "<new-output.ai>"`. The renderer creates a new document and refuses existing output files. Preserve other open documents.
6. Inspect the exported PNG, report warnings and confirm editable object/text counts from the renderer. Revise the specification into a fresh output if needed. Deliver the AI and PNG paths.

## Scope and limitations

FigureSpec supports basic nodes, text and arrows, native AI with PNG preview, and standalone SVG. It does not call a language or vision model itself: the agent interprets the request and creates the spec. Do not claim pixel-exact reconstruction or original numerical data from a screenshot. Complex branched routing, full visual QC and MCP are not implemented in this CLI.

## Sequential element construction（逐元素叠加）

Use `examples/progressive_svg.py` for an existing vector SVG, including detailed vector artwork. This is an additional SVG entry point, not automatic bitmap tracing. It uses the local Illustrator bridge, opens a temporary SVG source, then copies actual graphical groups into a fresh destination document in order. It closes only the temporary source. No selection-dependent operation or raster reveal is used.

Always produce `progressive.ai` and `final.png`. Choose the mode from the user's intent:

- "一步生成", "直接出图": `--mode instant`; no intentional pauses or GIF.
- "逐元素叠加", "一个个画", "逐个出现": `--mode progressive --batch-size 1 --duration 30 --start-delay 5 --live-only`. Each step adds one top-level SVG graphical unit, which can contain several native paths and a complete text block.
- "逐步生成", "演示过程": `--mode progressive --duration 30 --batch-size 8 --start-delay 10 --live-only` for batched live construction.
- If a replay GIF is requested, omit `--live-only`; output includes `build.gif` and actual exported PNG frames.
- For an explicit per-group speed instead of a target duration, use `--delay-ms 80` or `--speed 快速|正常|慢速`. Never combine `--duration` with `--delay-ms`.

Example (paths are relative to the skill directory unless made absolute):

```powershell
python examples/progressive_svg.py --source-svg examples/specs/progressive_demo.svg --output-dir outputs/demo_new --duration 30 --batch-size 1 --start-delay 10
```

Use absolute paths when invoking from another directory. Select a fresh output directory every time. An element for this command means a top-level SVG graphical group, potentially containing many paths; retain compound paths to preserve holes. A 30-second target excludes source import, final saving and GIF encoding. If copying/redrawing/exporting takes longer, remaining waits are skipped; report the actual construction duration from `process.json`. GIF speed is independent (`--frame-ms`).

The importer accepts a restricted vector/text SVG subset. It rejects images, external resources, scripts, filters and CSS. See `docs/progressive_svg.md` for parameters and requirements. Other SVG features may require a separate conversion step. Private research examples are not part of this skill.

## Optional multi-cursor swarm presentation（多鼠标集群）

Use `examples/swarm_draw.py` when the user requests a mouse swarm, multiple
animated cursors, a group drawing presentation or a screen recording of that
effect. Continue using the standard Draw and progressive construction entry
points for their existing tasks. Read `docs/swarm_demo.md` for parameters and
COM calls, and `examples/soc_graphical_abstract/README.md` for the public case.

```powershell
python examples/swarm_draw.py --scene-json examples/soc_graphical_abstract/scene.json --output-dir outputs/soc_swarm_new --cursors 12 --duration 40
```

The optional mode accepts native primitive scenes and the existing SVG subset.
For a presentation of the same figure, plan an Artwork scene or preflight a supported SVG in a separate directory first. A FigureSpec JSON is not a swarm scene. A generated SVG may be outside the importer subset. Count the independently drawable units before promising a specific number of visible cursors.

One worker creates real vector objects in spatial waves. The scene and JSX
renderer are cached once, followed by small index-only drawing commands.
Windows uses Tk. The [Mac overlay](docs/macos.md#cursor-presentation) uses
AppKit and tracks the primary display by default with Accessibility permission.
Use `--manual-align` for drag calibration or `--artboard-rect X Y WIDTH HEIGHT`
for a known fixed rectangle in logical points. Neither fallback needs Accessibility.

Represent a connector as one semantic `kind: "arrow"`. Supply its full route and
any measured Bezier handles, head width and depth. Solid triangular arrows use
one closed filled Illustrator path through the shaft, shoulders and tip. Keep
the complete arrow in its planned slot beneath any foreground occluder. Inspect
both sides of each tip at high zoom and check the reopened path's anchors.
For an adjustable Stroke-panel arrow, use a supported bundled style with
`arrow_backend: "native"`. See `docs/swarm_demo.md` for dimensions, fallback
behavior and the desktop regression command.

Windows aligns once on supported Illustrator canvases. Keep the view fixed
unless using Mac tracking. Esc cancels between waves with the Mac overlay focused or during a Windows presentation. Each run needs a fresh output directory. Inspect
`final.png` and the verified object/text counts in `process.json`, then deliver
`swarm.ai`. Native scene mode also emits `commands.jsx` for direct COM replay.
