# Scientific Illustrator Agent

[English](README.md) · 简体中文 · [![Release](https://img.shields.io/github/v/release/LY2260879/scientific-illustrator-agent?label=Release&color=256573)](https://github.com/LY2260879/scientific-illustrator-agent/releases/latest) [![Windows offline tests](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml/badge.svg)](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml)

**在 Windows 和 macOS 版 Adobe Illustrator 中绘制可继续修改的科研图。** 从文字描述或参考图出发，智能助手按科学含义拆分对象，通过语义化矢量重建生成原生路径、编组和可编辑文字。

[绘图模式](#绘图模式与演示--drawing-modes--demonstrations) · [安装](#安装) · [第一张图](#第一张图) · [复现仪器图](#验收保存后的图稿) · [提示词库](docs/prompts.md) · [版本记录](CHANGELOG.md)

## 绘图模式与演示 · Drawing Modes & Demonstrations

[常规绘图](#常规绘图--standard-mode)适合直接交付可编辑图稿。要展示绘制过程，可选择多光标分批绘制，或让一只手逐笔描绘。点击下方画面打开或下载 Illustrator 2022 画布实录。

| Standard Mode | Multi-Cursor Mode | Pen Mode |
| :---: | :---: | :---: |
| [![绿色棱柱遮住水平箭头](docs/media/standard.webp)](docs/media/standard.mp4?raw=true) | [![六个光标分批绘制水处理设备](docs/media/multi-cursor.webp)](docs/media/multi-cursor.mp4?raw=true) | [![手握笔沿棱柱侧面描边](docs/media/pen.webp)](docs/media/pen.mp4?raw=true) |
| [▶ 棱柱与遮挡 · 7 s](docs/media/standard.mp4?raw=true) | [▶ 水处理示意图 · 20 s](docs/media/multi-cursor.mp4?raw=true) | [▶ 实时执笔 · 16 s](docs/media/pen.mp4?raw=true) |

三段视频均在 Windows 的 Illustrator 2022（26.3.1）录制。常规和多光标模式也支持 macOS，已有 [Illustrator 2026（30.2.1）实测记录](macos_compatibility_report.md)。请使用当前源码，按[安装说明](#安装)设置 PowerShell 的 `$py`，每次换用新输出路径。在 [Mac 终端](docs/macos.md)运行前两条命令时，将 `& $py` 换成 `"$py"`。

### 常规绘图 · Standard Mode

一次绘制原生对象并导出 AI 和 PNG。视频额外隐藏并恢复粒子和棱柱，让你看清下方的完整箭头。命令只生成成品并核对参考点。[场景与遮挡检查](docs/occlusion.md) · [正式交付与编辑验收](docs/delivery_audit.md)

```powershell
& $py examples/render_artwork.py examples/specs/occluded_prism.json --reference examples/specs/occluded_prism_reference.png --output outputs/standard.ai --preview-scale 200
```

### 多光标集群 · Multi-Cursor Mode

单个工作进程分批创建对象，2–30 个彩色光标标出当前绘制位置。示例使用 6 个光标，生成 29 条路径和 8 个文字对象。Windows 上请最大化 Illustrator 并固定视图。按 Esc 可在批次间停止，Mac 上需让演示窗口获得焦点。[光标控制](docs/swarm_demo.md) · [Mac 定位与权限](docs/macos.md#cursor-presentation) · [Windows DLL 排错](docs/validation.md#pywin32) · [旧版 SOC 实录](https://github.com/user-attachments/assets/ee5a36a9-d238-44db-8cca-ce4f40893d63)

```powershell
& $py examples/swarm_draw.py --scene-json examples/specs/component_process.json --output-dir outputs/multi --cursors 6 --duration 9 --start-delay 1
```

### 单手执笔 · Pen Mode

**Experimental / Windows Preview** · 预绘背景后，手形在透明窗口中跟随笔尖。每个对象画完后，Illustrator 创建原生矢量。手形和临时线不写入图稿。保持视图不动。下方命令只现场展示，将 `--live-only` 换为 `--record-live` 可用 FFmpeg 录制画布区域。请先移开敏感内容。macOS 无实时执笔支持。[操作、验证与回放区别](docs/pen_mode.md)

```powershell
& $py examples/draw_scene_with_pen.py examples/specs/occluded_prism.json --reference examples/specs/occluded_prism_reference.png --output-dir outputs/pen --seconds 12 --base-items 1 --live-only
```

示例只演示绘制与编辑。科研人员须核实数据、科学含义和来源授权，记录 AI 实际参与并查阅目标期刊政策。可编辑性和演示录像不能证明作者身份或投稿合规。

## Design Philosophy · 设计理念

> **To make complex scientific ideas clearly understood and expressed with beauty and creativity.**
>
> **让复杂的科学思想既能被准确理解，又能以富有美感和创造力的方式呈现。**

## How It Works · 工作原理

```mermaid
flowchart TD
    A[宿主理解需求与参考图] --> B[确定可编辑部件和几何结构]
    B --> F[FigureSpec · 布局]
    B --> G[Artwork · 投影和端口]
    B --> S[SVG · 校验与声明式轮廓检查]
    F --> N[原生绘制]
    G --> N
    G --> W[可选多光标分批执行]
    G --> H[可选单手逐对象绘制]
    H --> X
    S --> W
    S --> I[即时或逐元素导入]
    N --> X[Python · COM / AppleScript · JSX]
    W --> X
    I --> X
    X --> D[Illustrator · AI 与 PNG]
    B --> P[正式任务的计划与预检]
    P --> V[重开副本并测试编辑]
    D --> V
    E[外部 AI 与证据] --> V
    V --> R[核对回执与适用的原始场景绑定]
```

正式任务先准备并预检编辑计划，快速预览可省略。原生多光标任务要保留展开前的输入，另存展平后的场景。SVG 显隐演示仍需复核。

几何检查核对受支持的对象结构，选配的参考图探针比较对齐画面的指定像素，交付验收检查声明的编辑操作与文件身份。视觉保真度和科学含义仍需人工复核。命令行没有内置 OCR 或语言模型，截图无法可靠恢复原始测量数据。

[选择绘图入口](docs/input_modes.md) · [几何和参数](docs/artwork_geometry.md) · [科研绘图库](docs/knowledge/README.md) · [测试说明](docs/validation.md)

## 最小充分对象表达 · Minimum Sufficient Object Representation

先弄清研究者下一步要改什么。面板的填色和描边可以交给同一条闭合路径，多行标签可以放在一个文字框里。颗粒、孔洞、投影面和引出线可能各有科学意义，需要分别保留。保持曲线连续，按遮挡关系分层和编组。复杂边界需要时可局部辅助描摹。[重复轮廓如何处理](docs/semantic_geometry.md)
在[水处理装置示例](#验收保存后的图稿)中，接头与管线分层绘制。隐藏或移动接头后，两只容器之间的管线仍是一条完整的贝塞尔曲线，只有两个锚点。

## 案例与能力范围

| 任务 | 示例 | 能力边界 |
| --- | --- | --- |
| 设计技术路线或复刻简单布局 | [PM2.5](examples/specs/pm25_workflow.json) · [参考图定位](examples/specs/reference_demo.json) | FigureSpec 支持横向或纵向相邻节点自动布局，以及按画布比例定位。 |
| 重建复杂科研插图 | [SOC 图形摘要与原图](examples/soc_graphical_abstract/README.md) | 宿主理解参考图，Artwork 保留可编辑文字、路径和渐变。SOC 案例的曲线与纹理为视觉近似。 |
| 绘制立体投影和遮挡 | [弧形箭头](examples/specs/projected_curved_arrow.json) · [棱柱](docs/occlusion.md) | 直箭头、平面内圆弧箭头和长方体共享相机，跨对象遮挡需明确指定。 |
| 组合仪器与颗粒 | [容器](examples/specs/component_water.json) · [晶格](examples/specs/component_materials.json) | 正交投影圆柱壳体、等径球和端口间单段三次曲线。变更参数后重新生成，管端才会跟随更新。 |
| 整理已有 SVG | [逐元素绘制](docs/progressive_svg.md) | 支持部分矢量 SVG。可从导入副本中清理已确认的重复轮廓，有歧义的标记需复核。 |

## 安装

**macOS** 请用包含 AppleScript 接口的源码，按 [Mac 安装与运行说明](docs/macos.md) 在终端执行。原 v0.5.0 发布包还没有该接口。详见[兼容性报告](macos_compatibility_report.md)。

**Windows** 准备 Windows 10/11、已激活并完成首次启动的 Illustrator 和 Python 3.9 或更新版本。原 Windows 桌面实测环境为 Illustrator 2022（26.3.1）和 Python 3.9.13。Windows 离线测试矩阵覆盖 Python 3.9、3.12。Windows 上的 Illustrator 2020 及其他版本尚未验证。

**使用 Codex 或其他智能助手**时，宿主需要能加载 Skill、在本机执行命令并访问当前交互桌面。可以直接复制下面的请求。

> 请从 https://github.com/LY2260879/scientific-illustrator-agent 安装完整仓库到当前助手能加载的 Skill 目录。保留已有副本，告诉我实际选用的 SKILL.md 路径和版本。在该目录创建 .venv，安装 requirements.txt 并检查 Illustrator 连接。用同一环境运行两次自带的 PM2.5 示例，每次生成新文件。

只有远程对话权限的助手无法直接控制本机桌面。手动安装时，将完整文件夹放入宿主识别的目录，例如 Codex 的 `~/.agents/skills/scientific-illustrator-agent/`，必要时重新加载宿主。只启用一份副本，核对 [SKILL.md](SKILL.md) 与 [pyproject.toml](pyproject.toml) 版本一致。复制单个 Markdown 文件会缺少绘图资源。

**没有智能助手也能运行示例。** [下载当前源码 ZIP](https://github.com/LY2260879/scientific-illustrator-agent/archive/refs/heads/main.zip) 并解压。[v0.5.0 发布包](https://github.com/LY2260879/scientific-illustrator-agent/releases/tag/v0.5.0) 可以运行绘图程序，但最初的压缩包尚未包含[水处理验收计划](docs/examples/water.plan.json)。完整复现本页请用当前源码。

以下为 Windows 命令。进入同时包含 `SKILL.md` 和 `requirements.txt` 的目录，在文件夹空白处右键打开 PowerShell。逐行运行，出现错误先停下。虚拟环境只需创建一次。以后重新打开终端，在同一目录重新执行 `$py` 赋值行即可继续。

```powershell
python -m venv .venv
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py -m pip install -r requirements.txt
& $py -m pip check
& $py examples/hello_illustrator.py --connect-only
```

看到 Illustrator 版本、JSX 版本和 `Illustrator connected successfully` 即连接成功。COM 可能自动启动 Illustrator，这一步不会新建图稿。

## 第一张图

```powershell
& $py examples/render_spec.py examples/specs/pm25_workflow.json --validate-only
& $py examples/render_spec.py examples/specs/pm25_workflow.json
```

先看是否显示 `Valid`，再按终端打印的路径到 `outputs/` 打开 AI 和 PNG。本例实测 21 个可编辑对象，其中 8 个文字框。可以用文字工具试改一个标签。重复运行会生成新文件。此 FigureSpec 示例还会保存输入规格、对象清单和 JSX 日志，供排错使用。

**试试自己的任务**　“请画一张从采样、过滤、分析到报告的纵向流程图。每个标签都要能独立修改，另存 AI 和 PNG。” [九类绘图和改稿提示词](docs/prompts.md)

## 验收保存后的图稿

在同一 PowerShell 窗口运行。[源场景](examples/specs/component_process.json) 和 [编辑计划](docs/examples/water.plan.json) 配套使用。再次运行请将 `water` 换成新的目录名。预检有疑点时，先解决再绘图。

```powershell
$scene = 'examples/specs/component_process.json'
$plan = 'docs/examples/water.plan.json'
$ai = 'outputs/water/artwork.ai'
& $py examples/verify_delivery.py plan $plan --scene $scene
& $py examples/render_artwork.py $scene --output $ai --preview-scale 200 --delivery-plan $plan
& $py examples/verify_delivery.py check $ai $plan --scene $scene
```

- **自己试改。** 在 AI 副本的图层面板里隐藏 `SCI_PATH_Collar` 和 `SCI_PATH_CollarDetail`，选中 `SCI_PATH_Transfer`，检查整条曲线的两个锚点。恢复接头，再用文字工具试改 `SCI_TEXT_ColumnLabel`。
- **核对记录。** 实测 37 个原生叶对象全部映射到 18 个部件，执行了 40 项移动、缩放、改色、改字和隐藏探针。计划保护 8 个文字框的原文。例如 Adsorption 指吸附，Absorption 指吸收，一字之差就改变了科学含义。
- **保留输入。** 原始场景、计划、AI 和 `delivery-audit.json` 放在一起保存。`check` 读取既有证据，不重新执行桌面编辑。修改后需重新验收。只有状态为 `PASSED` 且核对成功才能正式交付。遇到 `REVIEW_REQUIRED` 或 `FAILED` 请查看具体原因。[验收说明](docs/delivery_audit.md)

## 常见问题

| 现象 | 处理建议 |
| --- | --- |
| 缺少模块或版本不符 | 运行 `& $py -c "import sys; print(sys.executable)"` 和 `& $py -m pip check`。确认实际加载目录，用同一解释器重装依赖。 |
| COM 不可用或应用忙 | 回到本机已登录的 Windows 交互桌面，完成首启并处理弹窗。Dispatch 失败时检查 COM 注册，再运行连接测试。 |
| 缺字、PARM 或 JSX 报错 | 核对字体支持范围，保存自己的工作并查看日志。失败可能留下未完成的文档，避免重复写入。 |
| 输出已存在或回执过期 | 使用新目录和配套场景、计划，重新生成并核对保存后的文件。 |

## 后续方向与反馈

优先评估陌生参考图、复杂轮廓和视觉差异检查。任意 AI 原地修改、自动全图质检、MCP、通用 PDF/SVG 导出尚未覆盖。[架构与路线](docs/design_architecture.md) · [能力记录](docs/capability_audit.md)

反馈问题时请附操作系统、Python、Illustrator 版本和最小复现示例。分享文件前清除保密科研内容和凭据。

## 授权说明

项目尚未选定开源许可证。仓库公开本身不授予再分发或商业复用代码的许可。原声明如下。

No open-source license has been selected yet. Public repository visibility does not itself grant a license to redistribute or commercially reuse the code.

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=LY2260879/scientific-illustrator-agent&type=Date)](https://www.star-history.com/#LY2260879/scientific-illustrator-agent&Date)
