# Changelog

## 0.6.0 · Shared drawing core and standalone SVG

- Added standalone SVG for Artwork and FigureSpec using the same scientific components, layouts, paths, projections and editable labels as the Illustrator route. Native AI remains the default.
- Added [macOS live Pen Mode](docs/pen_mode.md#run-on-macos) and optional viewport recording. Mac cursors follow each stroke in a batch while retaining window tracking and smooth transitions.
- Preserved native editing, sequential drawing, multi-cursor presentation and Pen Mode on Windows. Native delivery probes can recover once from a verified host error on a disposable copy, including a failed rollback.
- Refined mixed-font and rotated labels, scientific scripts, arrow guidance, open paths, pipe endpoints and input validation. Added RGB difference checks and a portable Skill archive with a file allowlist.
- SVG viewers supply fonts. Reimporting into Illustrator may split labels or lose baseline shifts. Illustrator 2022 can intermittently return PARM during gradient creation. Recovery is bounded and persistent errors remain visible. See [release notes](RELEASE_NOTES.md) for platform scope.
- Scientific content, source permissions and publication review remain with the author. The full integrity roadmap is future work.

## 0.5.0 · Semantic Vector Reconstruction

- Added native projected cylinder shells, particle clusters, lattice arrays, instance overrides, shared ports, outlines and radial highlights.
- Added a semantic delivery plan and a verifier that reopens the saved AI, maps native objects, checks protected features and runs edit probes on a copy.
- Added preflight capability recommendations, original scene checks and runtime evidence for Artwork and multi-cursor drawing.
- Added detection of suspect traced contours, residual foreground paint and shared linework. Uncertain findings remain open for review.
- Added desktop diagnostics and bounded recovery for supported text and save failures.
- Switched Windows CI to pytest so both function-based tests and unittest cases run.

- Added declared semantic outlines to the shared SVG import workflow. Geometry checks remove confirmed trace edges, report retained candidates, and verify single editable Illustrator paths before saving. Artwork QA now checks basic shape topology and explicit path anchors.
- Added Windows offline CI for Python 3.9 and 3.12. Documented the interactive Illustrator checks required before tagging a release.
- Clarified the initial 62-test capability audit and the 63-test v0.4.0 release verification.

## 0.4.0 · 2026-11-29

### Added

- Artwork scenes can build straight and circular-bend extruded arrows and cuboids from dimensions and local axes. Solids share an orthographic or perspective camera and directional lighting. Illustrator receives named groups of editable paths for the visible faces. Keep the scene JSON to change the model or camera and regenerate the artwork.
- Occlusion rules accept solid IDs and existing Artwork item IDs. Face visibility, depth ordering within an individual solid, and explicit stacking between object groups preserve the projected paths behind foreground objects. The prism regression checks that hiding a foreground object reveals the original geometry.
- Native FigureSpec and Artwork labels use one editable Illustrator TextFrame per semantic label. Newlines become native paragraphs. Checks cover text contents, object type, editability, and save/reopen. The desktop regression removes and reinserts a line break and appends text in the same frame.
- The research drawing library includes case studies, primitives, composite objects, styles, design patterns, and quality guidance. Initial entries link to the SOC graphical abstract, the prism occlusion case, and their source fixtures or verification records.

### Fixed

- Addressed an intermittent Illustrator 2022 `PARM` error that stopped label rendering. Both renderers now create point text at its target position and compose the story before assigning character styles. A desktop regression renders the PM2.5 FigureSpec workflow in three consecutive documents and checks native label styles and counts.

### Validation

- The Windows regression suite covers 2D arrows, gradient direction, SVG preparation, 3D projection and topology, occlusion, and native multiline text. Illustrator desktop tests cover native objects, save/reopen and visibility restoration. The verified desktop configuration is Illustrator 2022 (26.3.1) with Python 3.9.13 on Windows.
- The multi-cursor workflow retains one Illustrator COM drawing worker and multiple presentation cursors. The four-cursor Artwork smoke test exercises planning, drawing, and AI/PNG output.

### Known limits

- Curved 3D arrows use a circular bend in one oriented plane. The renderer creates projected vector faces. General non-planar sweeps, smooth 3D surfaces, and automatic cross-object intersection and clipping remain open.
- Inter-object stacking requires scene authoring. Complex rich text in imported SVGs requires individual review. Illustrator 2020 remains unverified. The separate `macos-preview` branch is an opt-in preview outside this Windows release.

### Roadmap

- Validate non-planar arrow sweeps and editable clipping groups on scientific figures with alternating occlusion.
- Use multiple reference cases to validate a versioned semantic scene graph. The seven-layer autonomous-drawing architecture and its implementation phases are documented in [the roadmap](docs/design_architecture.md).
