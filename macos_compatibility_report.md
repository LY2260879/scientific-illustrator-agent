# macOS compatibility report

Tested on 19 December 2026 against [upstream main at 78a2564](https://github.com/LY2260879/scientific-illustrator-agent/commit/78a25649374e687a529c5c2e64fcf6b863464f3b). The published 0.5.0 archive predates these changes. Use a complete checkout and the [macOS setup and test instructions](docs/macos.md).

## What changed

The previous bridge used COM, an interactive Windows desktop check, Win32 window geometry and Tk presentation. Even a fixed presentation rectangle went through the Windows window lookup. The earlier [macos-preview](https://github.com/LY2260879/scientific-illustrator-agent/tree/eee5a7a0069d1c8bd3a6b5ece4ecc07f12b82c84) and [PR #3](https://github.com/LY2260879/scientific-illustrator-agent/pull/3) informed this port. It starts from current main and keeps the existing client, CLI, scene schema and single drawing worker.

- On macOS, use the Illustrator bundle identifier and Apple events through `osascript`. The worker checks the signed-in console session. Private files hold the JSX and UTF-8 response. Each owned mutation checks the active document against an ExtendScript reference in the same event. Uncertain operations are never replayed. The worker leaves Illustrator running. See [Adobe scripting](https://developer.adobe.com/illustrator/) and [Apple Automation settings](https://support.apple.com/guide/mac-help/allow-apps-to-automate-and-control-other-apps-mchl108e1718/mac).
- On this Mac, Illustrator rewrote spaces to hyphens when exporting PNGs and left a saved master marked modified. Use safe, temporary names, a disposable copy for saved previews, live exports for intermediate frames and exclusive creation at the destination. Assigning a copied SVG group's position caused half-stroke offsets. Translate the Mac copy between like geometric bounds.
- Reuse the original spatial waves, primitive traces, animation timing and document writes. AppKit presents the cursors on Mac. Automatic tracking pairs the Illustrator view and an Accessibility frame on the primary display. It translates the last confirmed geometry during a move, hides on a size mismatch and remeasures after resizing. A cropped presentation can fit its own artboard. Fixed coordinates and drag calibration remain available without Accessibility.
- Draw a representative path per active batch. On Mac, rotate a label sweep with the text. Read one bounded contour for each prepared SVG group when possible. The cursor animation is illustrative. The existing JSX creates all the actual artwork.
- Both platforms now use the same precision for camera-axis normalization and accurate summation for projection dot products. This addresses a failure when verifying a projected delivery across Python versions. It preserves the original CLI, scene format, receipt schema and strict comparisons.
- Keep Python 3.9 as the minimum. Only the Mac dependency set adds PyObjC ApplicationServices and permits Pillow 12 and 13. The Windows pywin32 and Pillow constraints are unchanged.

## Verification matrix

All local desktop observations use one Apple M6 Mac (arm64), macOS 27.2.1, Illustrator 2026 reporting 30.2.1 and one 1512 × 982 point Retina display. Python versions ran in separate environments. Each row includes a real connection and the bundled water treatment scene with six cursors and the original edit plan.

| CPython arm64 | Pillow | PyObjC | Offline tests | Illustrator desktop tests | Water receipt |
|---|---|---|---|---|---|
| 3.9.6 | 11.3.0 | 11.1 | 169 passed | Full suite, 203 passed | 40/40 passed |
| 3.10.22 | 12.3.0 | 12.2.2 | 169 passed | Full suite, 203 passed | 40/40 passed |
| 3.11.18 | 13.0.0 | 13.1 | 169 passed | Full suite, 203 passed | 40/40 passed |
| 3.12.14 | 13.0.0 | 13.1 | 169 passed | Full suite, 203 passed | 40/40 passed |
| 3.13.18 | 13.0.0 | 13.1 | 169 passed | Full suite, 203 passed | 40/40 passed |
| 3.14.11 | 13.0.0 | 13.1 | 169 passed | Full suite, 203 passed | 40/40 passed |

Offline runs skip 34 desktop cases. The full desktop run includes the offline tests. Test totals include simulated error and dispatch checks. They do not count individual JSX calls. The water runs completed 27 waves with 29 paths and eight text frames. Their decoded PNGs matched across all six environments. The Python 3.14 run also passed 31 subtests. With Pillow 12 and 13, two upstream image comparisons emitted deprecation warnings for Image.getdata(). Support for Pillow 14 needs a separate change.

| Other configurations | Evidence |
|---|---|
| Windows with Illustrator 2022 (26.3.1) and Python 3.9.13 | Historical upstream setup. COM dispatch, window alignment and Tk behavior were simulated for this change. A Windows desktop run is pending. |
| macOS CI on Python 3.12 and 3.14, Windows CI on 3.9 and 3.12 | Offline workflow definitions only. Hosted checks have not run for this branch. |
| Intel Mac | The transport and mapping use system APIs available on both architectures. Compatibility is theoretical. Native dependencies, Illustrator and the overlay need a hardware run. |
| Other Illustrator versions, external displays, separate full-screen Spaces and multiple main windows | Unverified. Keep the artboard on the primary display in a single Illustrator main window. |

### Checking an existing delivery in a different environment

The water treatment example uses `examples/specs/component_process.json` with `docs/examples/water.plan.json`. Before the shared fix, Python 3.9.6 and the other five interpreters disagreed on 122 numbers, with a maximum difference of 1.14 × 10⁻¹³ pt. Object structure and decoded pixels matched. Replaying the source with `--scene` correctly reported a different `compiled_sha256`. The same mismatch occurred in the unmodified upstream code.

The first mismatch occurred when normalizing the camera’s right vector. On the same inputs, Python 3.9.6 computed a length of 0.852207124612452 and the other five interpreters returned 0.8522071246124521. The [Python 3.10 change to math.hypot](https://docs.python.org/3/library/math.html#math.hypot) explains this boundary. In a controlled test, using the same length calculation on all six versions removed the discrepancy for this scene. A [Python 3.12 change to floating-point summation](https://docs.python.org/3/whatsnew/3.12.html) also affected other projection fixtures.

The change is confined to `_unit` and `_dot` in `src/layout/solid_geometry.py`. A power-of-two scale keeps large finite axes representable. The local 50-digit `Decimal` calculation rounds the vector length back to a float before division. The dot product uses `math.fsum`. These standard-library operations leave the caller’s decimal context unchanged. In a separate offline comparison all six interpreters agreed on 250 camera configurations across five fixtures and on 3,000 direction and point pairs. A deliberately modified scale in an input copy still failed source verification in every environment.

The two builds produced six real AI files each. All twelve deliveries passed their own 40 checks and produced identical decoded preview pixels. Each cell below summarizes a 6 × 6 grid of full source checks. We ran the offline checks with the corresponding geometry in both the upstream and Mac codebases.

| Generated with | Rechecked with | Matches | Mismatches |
|---|---|---|---|
| Earlier math | Earlier math | 26 / 36 | Both directions across Python 3.9 and 3.10+ |
| This revision | This revision | 36 / 36 | None in this sample |
| Earlier math | This revision | 30 / 36 | Six checks of the original 3.9.6 delivery |
| This revision | Earlier math | 30 / 36 | Six checks with the old 3.9.6 verifier |

The new reference reconstruction passed the full source check on all six Python versions with the original and updated code.

For existing deliveries, use the exact project revision, Python and dependencies used to create them. Keep the original AI and receipt. If you need a new delivery, generate it in a new directory with this revision and verify it with the same code. These controls cover one Mac and the inputs tested. Other operating systems, geometry libraries and trigonometric functions may differ.

## Reproduction and desktop results

Run from the repository root with `py` set as described in [the setup guide](docs/macos.md). Use a fresh output directory each time.

```sh
ILLUSTRATOR_INTEGRATION=0 "$py" -m pytest -q
ILLUSTRATOR_INTEGRATION=1 "$py" -m pytest -q
"$py" examples/swarm_draw.py --scene-json examples/specs/component_process.json \
    --delivery-plan docs/examples/water.plan.json --output-dir outputs/water-mac \
    --cursors 6 --duration 2 --start-delay 0.5
"$py" examples/verify_delivery.py check outputs/water-mac/swarm.ai \
    docs/examples/water.plan.json --scene examples/specs/component_process.json
```

### Rendering and geometry

- Compared seven CLI argument lists, 30 unchanged core files and seven shared functions with the base. Ran all nine repository fixtures and a new reference reconstruction on each interpreter. All 60 outputs matched upstream 3.14.11, normalizing only the checkout path of the identical arrow asset in generated JSX. Against upstream on the same Python version, 47 of 60 matched exactly. The other 13 were projected inputs on Python 3.9–3.11. Only floating-point values changed in the compiled scenes. All observed differences were at most 1.14 × 10⁻¹³ pt.
- Reproduced the saved-state and spaced-filename faults with the transport alone. The fixes kept the original document saved, including a filename with CJK characters and a space. Stroke widths of 0, 2, 4 and 8 pt originally produced 0, 1, 2 and 4 pt offsets per axis. All four measured zero after the change.
- Progressive SVG, swarm copy and reveal produced identical fixture PNGs. The sequential GIF decoded to three frames. The occluded prism passed nine reference probes. A bilingual workflow prompt was translated into FigureSpec and rendered with the stock CLI. The four layers contained seven paths and five text frames. All five strings were read back unchanged. The unmodified single-pen example produced seven editable paths and a decodable MP4 with a temporary FFmpeg 7.1 binary. Eight occlusion checks and nine reference probes passed.
- Verified a document switch and intentional script error in Illustrator. An intentionally delayed read-only event timed out, stopped the worker and allowed a fresh session to connect. Denied Automation permission, missing replies and an unavailable application were simulated. No privacy controls were disabled. Connections used a running copy of Illustrator to preserve other open documents. Cold launch remains untested.

### Cursor presentation

- A 55-wave test covered normal windows, moving and resizing, Illustrator's two internal full-screen modes and return to a normal window. Across eight sampled frames the median absolute artboard edge error was 0.5 logical points and the maximum was 1 point. These measurements cover 32 edges on this display.
- The cursors disappeared when another app took focus or Illustrator was minimized. They returned when Illustrator was restored. A separate overlapping test window remained uniformly colored over a 616 × 290 pixel sample. Fixed coordinates, AppKit drag events and automatic tracking produced identical final PNGs. Drag and Escape were exercised with local synthesized events. Physical mouse input remains unverified.
- With the worker held within one wave, 16 successive window movements matched the expected artboard within one logical point. The earlier wave-only update matched one of the 16. This measures alignment at sampled positions. End-to-end display latency was outside the test.
- Rounded rectangles remained automatically selected after creation on this Mac. Clear only the newly created rounded paths by slot and name. A desktop control kept an earlier selection intact. The 55-wave preview was byte-identical before and after this UI correction. Highlights may be briefly visible while a batch completes.
- The macOS full-screen accessibility attribute was readable and not settable on this installation. The nested menu entries exposed Illustrator's own two modes. Separate macOS full-screen Spaces remain unverified. Display mode changes may briefly hide the overlay. Escape requires local keyboard focus.

### Visual checks and limits

- The stock SOC example rendered 553 drawing units including 60 text frames. Six frame size warnings and missing glyphs in seven labels require visual review on this machine. A separate font test using Tinos rendered the seven formulas with the original Unicode text. No font or example substitutions are bundled. A local experimental edit plan for the SOC scene failed on ten shape signatures and flagged seven contour conflicts. The same inventory findings occurred with the base analyzer. This plan was not supplied by the author and its failure is separate from the passing water example.
- A separate reference reconstruction used new agent-authored Artwork, the stock swarm command and a declared edit plan. A first audit caught a dashed arrow mapped only to its shaft. The plan was corrected to cover the whole arrow. One text frame was given more height without changing its center. The PNG stayed identical. The upstream planner and verifier independently accepted all 72 batches and 923 source indices, and the receipt matched the original input and saved AI. The reopened document contained 889 paths and 35 live text frames, with no placed or raster items. All 144 declared parts and 924 native leaves were mapped. The verifier passed and reversed 300 edits on a copy.
- The reference preview met the declared color tolerance at 32 of 36 sample points. Small labels, strokes and colors differ. The audit measures editability and declared structure. It cannot establish scientific correctness or pixel-level fidelity. The example image, scene, recordings and user files stay outside the repository.
- Separate interoperability tests exported SVG, PDF and a 3× PNG from disposable copies of the saved AI using Illustrator. The SVG retained 35 text elements and no image element. The PDF contained a single page with the expected artboard size. All 35 text labels were recovered from the SVG and PDF after whitespace normalization. The AI digest stayed unchanged. These checks do not add export flags to the CLI.

## Risks and follow-up

The Windows COM implementation, original Windows CI and Windows dependency bounds remain in place. The guarded worker now receives its timeout. Tk initialization and shared event handling changed to accommodate AppKit. Simulated automatic and manual runs matched the original Windows call sequence, including Escape and foreground changes. Run the Windows desktop suite, particularly the worker timeout, Tk calibration and native arrows. The common projection correction can change the last digits recorded for older Windows deliveries. Include a new cross-version water replay on Windows and check an archived receipt with its original code. Run both hosted workflows and test Intel, other Illustrator builds, more display configurations and physical calibration before extending the support claims.

## Changed files

- `.github/workflows/macos-offline.yml`
- `README.md`
- `README.zh-CN.md`
- `SKILL.md`
- `docs/macos.md`
- `docs/swarm_demo.md`
- `docs/validation.md`
- `examples/macos_alignment.py`
- `examples/macos_overlay.py`
- `examples/macos_svg_traces.py`
- `examples/progressive_svg.py`
- `examples/swarm_alignment.py`
- `examples/swarm_draw.py`
- `examples/swarm_overlay.py`
- `macos_compatibility_report.md`
- `pyproject.toml`
- `requirements.txt`
- `src/illustrator/com_client.py`
- `src/illustrator/guarded_client.py`
- `src/illustrator/macos.py`
- `src/layout/solid_geometry.py`
- `src/renderer/illustrator_renderer.py`
- `tests/test_macos.py`
- `tests/test_solid_geometry.py`
