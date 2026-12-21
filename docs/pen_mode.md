# Pen Mode · Experimental / Windows Preview

[Pen Mode example](../README.md#pen-mode--experimental--windows-preview) · [中文说明](#单手执笔) · [Prism recording](media/pen.mp4?raw=true) · [Scene](../examples/specs/occluded_prism.json)

Use this optional presentation for an Artwork scene. The Windows overlay animates a single hand, then Illustrator creates each finished object in the scene’s stacking order. For formal delivery use the [standard workflow](delivery_audit.md). The pen command has no `--delivery-plan` option.

## Run on Windows

Use the current checkout and follow [installation](../README.md#installation). In the same PowerShell session, choose **one** command per run and a fresh directory. Maximize Illustrator on an interactive desktop. Keep the new document in front. Do not zoom, pan, switch windows or move the canvas.

```powershell
& $py examples/draw_scene_with_pen.py examples/specs/occluded_prism.json --reference examples/specs/occluded_prism_reference.png --output-dir outputs/prism-live --seconds 12 --base-items 1 --live-only
```

**Before recording**, remove sensitive material and silence notifications. Anything that covers the viewport can appear in the video. Recording needs FFmpeg on PATH with gdigrab and libx264. For a stage replay only the encoder is needed.

```powershell
& $py examples/draw_scene_with_pen.py examples/specs/occluded_prism.json --reference examples/specs/occluded_prism_reference.png --output-dir outputs/prism-record --seconds 12 --base-items 1 --record-live
```

| Choice | What happens | Video |
| --- | --- | --- |
| `--live-only` | Separate Windows overlay. No hand or temporary trace in the document. No FFmpeg dependency. | None |
| `--record-live` | Same overlay. Captures the visible canvas region, including any overlapping windows. | `live-pen.mp4`, 30 fps, silent |
| Neither flag | A temporary hand and trail appear **inside** Illustrator. They are removed before saving. A disposable copy supplies stage images for compositing. | `single-pen.mp4`, 24 fps replay, plus hand snapshots |

For a replay, omit both live options and the live-only settings `--base-items` and `--hand-scale`. An interrupted in-document run can leave temporary objects in the unsaved document. The [previous macOS report](../macos_compatibility_report.md) covered the earlier replay example. **There is no macOS live overlay or live capture.** This revision's desktop tests used Windows.

## What to check

- Open `drawing.ai` to edit the original vectors. Compare `final.png` with your reference. Inspect `process.json` for `saved_copy_verified`, `path_items`, `verified_occlusions`, `reference_probes`, `warnings`, `presentation` and `video`.
- The example paints one background object before the hand enters. Omit `--base-items` to start on white. At least one object must remain. `--hand-scale` is a fraction of board width (0.10–0.40, default 0.29), capped at 0.51 times board height.
- `--seconds` (3–120) sets the target motion budget. Live motion targets 48 fps. Desktop load and synchronous commits affect actual timing. `live_elapsed_seconds` excludes the initial batch and saving. `commit_seconds` includes an initial batch if requested. `clear_seconds` measures the overlay update after successful commits, excluding monitor latency.
- [Motion planning](../examples/pen_motion.py) subdivides cubics for the temporary trace and preserves corners. Lifted travel deposits no ink. The [overlay](../examples/pen_live.py) pivots the [bundled hand](../examples/assets/cartoon_stylus.png) about the tip. Temporary ink is premultiplied for Windows. The last frame without ink is prepared in advance and displayed after Illustrator confirms the commit. A brief outline can still be visible while the windows refresh independently.
- Fills, arrowheads, dash styling and editable text appear at commit. Temporary ink sits above the canvas. The native renderer uses the authored geometry and stacking order. A recording cannot establish manual authorship, scientific accuracy or journal compliance. Retain sources, permissions and actual AI contributions for human review.

## Alignment and cancellation

Press Esc to stop at a guard check. An interrupted capture may leave a partial video. The live preview needs a single matching visible canvas. If alignment fails, inspect the reported viewport rectangles, expected pixels, scale ratios and DPI. Untile documents, hide rulers and check scaling. Try the primary display at 100% for diagnosis. Mixed DPI, moving between monitors, 4K performance and recording at negative desktop coordinates remain unverified.

A unique match within three pixels on both dimensions is required. During motion only a one-pixel change at the right or bottom edge is tolerated. Each commit checks zoom and view bounds before and after drawing. Panning during a stroke may only be detected at the next commit. `VIEW_CHANGED|before` stops before drawing that batch. With `VIEW_CHANGED|after` the batch may already exist. Inspect the document before attempting a new run. Do not retry an uncertain mutation.

## Desktop verification and media

Windows, Illustrator 2022 (26.3.1), Python 3.9.13, 120 DPI. The prism passed eight occlusion checks and nine color probes. The saved copy contained seven editable paths, including two geometric arrows, with no placed or raster items. The live and standard PNGs matched pixel for pixel. Reopened vectors and probe checks are technical tests only.

| Recording | Source and scope |
| --- | --- |
| [Standard](media/standard.mp4?raw=true) | [Prism](../examples/specs/occluded_prism.json) rendered in one pass. The recording also toggles the particle and prism off and back on before verification. This visibility demonstration is separate from the standard CLI. |
| [Multi-Cursor](media/multi-cursor.mp4?raw=true) | [Illustrative water treatment scene](../examples/specs/component_process.json), six cursors, 27 batches, 29 paths and eight text frames. The trailing idle hold was shortened. |
| [Pen](media/pen.mp4?raw=true) | Same prism, one prepainted background and six live commits. Direct Windows capture from the verified preview. No hand was added in post-production. |

The clips use project examples already in the repository. Thumbnails are frames from those clips. See the [repository license notice](../README.md#license) before reuse.

```powershell
& $py -m pytest tests/test_pen_live.py tests/test_pen_motion.py -q
```

With pytest installed, the default checks are offline. Set `ILLUSTRATOR_INTEGRATION=1` only in a dedicated Windows test session with Illustrator and FFmpeg to include real zoom/pan interruption and a saved replay round trip. Restore the previous environment setting afterwards.

## 单手执笔

**Experimental / Windows Preview**。按[安装说明](../README.zh-CN.md#安装)设置 `$py`，在交互式 Windows 桌面运行[上方示例](#run-on-windows)。每次使用新目录，保持 Illustrator 前台、画布位置和缩放不变。实时透明窗口及录屏均不支持 macOS。

- `--live-only` 仅现场展示，无需 FFmpeg。示例先绘制背景，再用手形描绘其余 6 个对象。去掉 `--base-items 1` 可从白画板开始。临时线和手形留在文档外。原生对象提交后才显示填充、虚线和箭头等细节。
- `--record-live` 另存 30 fps 无声实录 `live-pen.mp4`。先移开敏感信息并关闭通知。录制范围内的其他窗口也可能入镜。按 Esc 可在安全检查时停止。
- 省略实时开关及 `--base-items`、`--hand-scale` 时，文档内会临时置入手形，保存前移除。通过副本阶段图合成的 `single-pen.mp4` 是 24 fps 回放。两种视频输出均需 FFmpeg。
- 找不到唯一视口时，检查报错里的预期尺寸、候选矩形和 DPI，取消平铺、隐藏标尺，必要时用主屏 100% 缩放排查。实测为 125%，未验证混合 DPI 或负坐标副屏录制。长笔画期间的平移可能到提交时才被发现。若报告 `VIEW_CHANGED|after`，该对象可能已写入，请先检查文档，避免重复提交。
- 实时调度目标为 48 fps，提交仍会有短暂停顿，两层独立刷新时边缘偶尔会重叠一帧。请打开 `drawing.ai` 修改矢量，查看 `final.png` 和 `process.json` 复核结果。棱柱重开后有 7 条路径、0 个置入或栅格对象，8 组遮挡及 9 个参考点通过。

本入口用于演示。正式交付按[验收说明](delivery_audit.md)核对计划、原稿和回执。记录图件来源、授权和 AI 参与范围，交由科研人员核实科学含义及目标期刊要求。
