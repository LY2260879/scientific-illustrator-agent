# macOS · Illustrator automation

Use the v0.6.0 Skill ZIP or a full checkout with `src/illustrator/macos.py`, scripts and assets. Complete Illustrator's first launch in a signed-in graphical session. The Python client selects the platform and sends local JSX files through Apple events to the Illustrator bundle registered with macOS. No separate MCP server, hardcoded application path or Windows COM package is needed.

## Setup · 安装

Open Terminal at the folder containing `SKILL.md`. Use an isolated Python 3.9+ environment. On Apple silicon prefer native arm64 Python. If you already have a project environment, set `py` to its interpreter and skip environment creation. Check the reported Illustrator version if multiple copies are installed.

在含有 `SKILL.md` 的目录打开终端。下列命令使用专用虚拟环境，已有开发环境时只需把 `py` 设为该环境的 Python 路径。首次运行请本人确认自动化权限。连接检查不会新建文档。

```sh
python3 -m venv .venv
py="$PWD/.venv/bin/python"
"$py" -m pip install -r requirements.txt
"$py" -m pip check
"$py" examples/hello_illustrator.py --connect-only
```

If macOS asks, allow the calling application (for example Terminal or your agent host) to control Illustrator. On error `-1743` check **System Settings → Privacy & Security → Automation**. Respect a denial. Leave SIP and Gatekeeper enabled. No Accessibility permission is needed for the AppleScript bridge. If startup or a modal dialog blocks an event, inspect Illustrator first. A timeout may leave a completed or partial operation. Never blindly repeat the command.

遇到权限提示时，在「系统设置 → 隐私与安全性 → 自动化」核对实际调用方。绘制时保持目标文档在前台。切换文档会中止写入。超时后先检查现有图稿，保留现场，再决定是否用新文件重试。

## First figure · 首次绘制

```sh
"$py" examples/render_spec.py examples/specs/pm25_workflow.json --validate-only
"$py" examples/render_spec.py examples/specs/pm25_workflow.json \
    --output "outputs/PM2.5 demo.ai"
```

Use a fresh basename. Keep each formal audit in a separate directory. The original CLI writes AI, PNG, the input specification and the object registry. Local previews use a private temporary file because Illustrator on Mac may replace spaces in the PNG name. Once the AI is saved, the PNG comes from a disposable copy to keep the master clean. Live animation frames include unsaved objects.

生成新文件时请选择新名称。AI 是可编辑母版。预览来自保存文件的临时副本，避免污染母版的保存状态。绘制中间帧使用实时画板。正式验收沿用[原项目的交付检查](delivery_audit.md)。

## Cursor presentation

The Windows and Mac swarm commands take the same arguments. The requirements install PyObjC only on macOS. Run an Artwork sample in an unused directory. For SVG use `--source-svg file.svg` in place of the scene argument. For validation only, pass `--validate-only` and a separate directory.

```sh
"$py" examples/swarm_draw.py --scene-json examples/specs/projected_solids.json \
    --output-dir outputs/mac-swarm --cursors 4 --duration 12
```

| Alignment | When to use it |
|---|---|
| Default | Track the artboard when moving or resizing the Illustrator window on the primary display. Requires Accessibility permission for the calling app. |
| `--artboard-rect X Y WIDTH HEIGHT` | Specify a fixed artboard rectangle in logical points, measured from the top left of the primary display. |
| `--manual-align` | Drag over the visible artboard from top left to bottom right. Keep the window and zoom fixed. |

The program only checks Accessibility permission. Grant it in **System Settings → Privacy & Security → Accessibility** or use either fixed mode. Neither mode requires that permission. The cursor overlay itself needs no screen recording access. It does not move the system pointer. Use Esc while the presentation has keyboard focus to cancel between batches.

Tracking uses the existing Illustrator view transform with a matching Accessibility frame. It can fit the new presentation document when the viewport would crop its artboard. An ambiguous initial match stops the run with a message. While the window moves, the overlay translates the last confirmed artboard on each frame. A resize can change the zoom, so the cursors hide until Illustrator confirms the new coordinates. Zoom or panel changes can briefly lag while the worker polls the view. Keep the whole artboard on the primary display.

Mac cursors stagger their strokes and give long contours more time. While Illustrator commits a batch, a cursor with a job in the next batch glides toward its next starting point. It leaves the current trace in place until the next batch starts. The drawing order and the single JSX worker stay the same.

Mac 上的光标错开起笔和收笔，长轮廓会分到更多时间。Illustrator 写入当前批次时，有下一笔的光标会保留当前轨迹，提前移向下一处起点。下一批开始后才描画新轨迹。实际绘制顺序和单线程写入方式保持不变。

The overlay clips cursors to the artboard and masks normal windows above Illustrator. Illustrator may briefly select a new rounded rectangle. The Mac presentation clears only those handles from the current batch, leaving earlier selections alone. Switching apps or minimizing Illustrator hides the presentation. Rendering can continue in the background. Switching the active Illustrator document stops guarded writes. Use a single Illustrator main window.

多光标命令与原项目一致。在主屏使用默认自动跟随时，需要调用方有「辅助功能」权限。也可以使用原来的手动框选或指定位置模式，这两种模式下请保持画板位置和缩放不变。默认模式下移动窗口时光标会跟随。窗口尺寸改变时光标暂时隐藏，重新确认画板位置后恢复。切换到其他应用或最小化 Illustrator 时隐藏光标，后台可继续绘图。更换活动文档会中止受保护的写入。演示窗口获得键盘焦点时可按 Esc 停止。

### Reading the animation

Native scenes use the upstream spatial wave planner, primitive traces and index batches. Each active cursor follows the individual strokes in its batch. It lifts between disconnected paths. The single Illustrator worker writes the whole batch. For labels the Mac cursor travels along the text direction. For an imported SVG it samples one representative contour per group using the same Bézier sampler, with a limit of 64 nodes, eight levels and 128 anchors per path. Live text and empty contours use a single sweep. `svg_contours` counts sampled groups in `process.json`. These animations leave the artwork unchanged. Use native Artwork for individual paths and labels. Inspect the exported figure for font substitution and missing glyphs. A live text frame can retain the right Unicode characters even when the font lacks a subscript glyph. Select a font that covers the text or use the existing text runs for explicit size and baseline shift. Verify the visible result and confirm that any change to a scientific label is intentional.

文字能读回原字符，仍有可能显示缺字。请核对上下标和希腊字母。可指定包含相应字符的字体，也可在原有文字分段中设置字号和基线偏移。调整前确认需要保留的字符和科学含义。

The Mac overlay reports sampled object indices, frame counts and visible frame counts in `overlay_samples`. Fast waves or hidden windows can skip samples. Verify the actual artwork with the delivery checks below. On macOS the native renderer can replace a newly allocated gradient whose handle is already unreadable. It checks the active document, collection sizes and unique swatch identity before cleanup. A failed add or paint stops the job. Inspect recovery warnings before delivery.

When a verified inspection copy returns a path read error 1346458189 (MRAP), macOS can reopen the same copy up to three times. Each retry checks cancellation and the file digest. The audit records recovered errors in `inspection_retry`. This does not replay any drawing or editing command.

## Live Pen Mode

For a single stylus use the [Mac Pen Mode guide](pen_mode.md#run-on-macos). Keep the canvas in front and fixed for this mode. The swarm retains automatic window tracking.

多光标现在逐笔展示一批内的对象，换笔时不会在相隔的对象间画连线。`overlay_samples` 记录显示采样，切换应用或最小化时采样可能不全。原生对象以保存后的交付检查为准。Mac 在核验副本遇到路径读取错误 1346458189 时，最多重新打开三次。每次先核对副本内容，绘制和编辑操作不会重放。单手执笔请保持窗口和画布固定，详见[执笔说明](pen_mode.md#单手执笔)。

## Validation

Keep the original scene, plan, AI, receipt, project revision and Python environment together. Recheck Artwork with `verify_delivery.py check` and `--scene`. Windows and Mac use the same projection calculations. Earlier builds can produce slightly different coordinates. Keep old receipts and follow the [projection replay instructions](validation.md#projection-replay) for archived figures. See the [tested combinations](../macos_compatibility_report.md#checking-an-existing-delivery-in-a-different-environment).

请一起保留原始场景、计划、AI、回执、项目版本和 Python 环境。本版统一了 Mac 和 Windows 共用的投影计算。旧版生成的立体图可能有坐标末位差异，复验时请使用生成时的项目和环境，保留旧回执。

Run only the offline suite on CI. Run the command with ILLUSTRATOR_INTEGRATION=1 on an idle desktop after saving your work. It launches Illustrator and creates test documents. Only fixture documents are eligible for automatic closure. Inspect any left open after a failure. For formal deliveries follow the [saved-document audit](delivery_audit.md).

```sh
"$py" -m pip install "pytest>=7,<10"
ILLUSTRATOR_INTEGRATION=0 "$py" -m pytest -q
ILLUSTRATOR_INTEGRATION=1 "$py" -m pytest -q
```
