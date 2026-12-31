# <img src="docs/media/monogram.webp" width="48" height="48" align="absmiddle" alt=""> Scientific Illustrator Agent

[English](README.md) · 简体中文 · [![Release](https://img.shields.io/github/v/release/LY2260879/scientific-illustrator-agent?label=Release&color=256573)](https://github.com/LY2260879/scientific-illustrator-agent/releases/latest) [![Windows offline tests](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml/badge.svg)](https://github.com/LY2260879/scientific-illustrator-agent/actions/workflows/windows-offline.yml)

**生成可编辑的 Illustrator 科研图或独立 SVG。** v0.6.0 的两个后端共用场景描述、布局和[科研组件库](docs/lab_components.md)。独立 SVG 无需安装或启动 Adobe 软件。

[安装](#安装) · [第一张图](#第一张图) · [复现仪器图](#验收保存后的图稿) · [提示词库](docs/prompts.md) · [版本记录](CHANGELOG.md)

## 多鼠标集群绘制演示

https://github.com/user-attachments/assets/ee5a36a9-d238-44db-8cca-ce4f40893d63

这段实录展示了 Illustrator 如何分批绘制 SOC 图形摘要。彩色光标标出各区域的绘制进度，生成的路径和文字都可以单独编辑。[运行演示](#多鼠标绘制演示)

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
    F --> T[独立 SVG · Python]
    G --> T
    F --> N[原生绘制]
    G --> N
    G --> W[可选多光标分批执行]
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

## 语义化矢量重建 · Semantic Vector Reconstruction

Scientific Illustrator Agent 根据参考图中各部件的科学含义、连接方式和遮挡关系，确定哪些元素应当连成一体，哪些需要独立编辑，再将它们重建为可编辑的矢量对象。

**最小充分对象表达**从科研人员的编辑需求出发。一个面板的填色和描边可以用同一条闭合路径表达，多行标签可以放在一个文字框里。颗粒、孔洞、投影面和引出线如果各自承载科学含义，就应分别保留。重建时应保持曲线连续和原有的遮挡顺序，必要时可对复杂边界做局部描摹。[重复轮廓如何处理](docs/semantic_geometry.md)

在[水处理装置示例](#验收保存后的图稿)中，接头与管线分层绘制。隐藏或移动接头后，两只容器之间的管线仍是一条完整的贝塞尔曲线，只有两个锚点。

## 案例与能力范围
**严格矢量复刻（Strict Reconstruction）** 保留参考图的可见细节。**科研美化重绘（Scientific Redesign）** 在保留科学含义的前提下改进排版。**自主设计（Autonomous Construction）** 根据已知事实和约束构建完整图稿。三种意图均可选择两个后端，演示方式单独决定。

使用可复用端口连接仪器、反应器和流体管路，将贝塞尔路径、渐变、透明度、裁剪和分组与可编辑公式、上下标组合。共享相机把受支持的立体结构投影到二维矢量图，能力范围限于科研图形表达，不提供通用三维建模。[双后端使用说明](docs/svg_backend.md) · [版本说明](RELEASE_NOTES.zh-CN.md)

| 任务 | 示例 | 能力边界 |
| --- | --- | --- |
| 设计技术路线或复刻简单布局 | [PM2.5](examples/specs/pm25_workflow.json) · [参考图定位](examples/specs/reference_demo.json) | FigureSpec 支持横向或纵向相邻节点自动布局，以及按画布比例定位。 |
| 重建复杂科研插图 | [SOC 图形摘要与原图](examples/soc_graphical_abstract/README.md) | 宿主理解参考图，Artwork 保留可编辑文字、路径和渐变。SOC 案例的曲线与纹理为视觉近似。 |
| 绘制立体投影和遮挡 | [弧形箭头](examples/specs/projected_curved_arrow.json) · [棱柱](docs/occlusion.md) | 直箭头、平面内圆弧箭头和长方体共享相机，跨对象遮挡需明确指定。 |
| 组合仪器与颗粒 | [容器](examples/specs/component_water.json) · [晶格](examples/specs/component_materials.json) | 正交投影圆柱壳体、等径球和端口间单段三次曲线。变更参数后重新生成，管端才会跟随更新。 |
| 整理已有 SVG | [逐元素绘制](docs/progressive_svg.md) | 支持部分矢量 SVG。可从导入副本中清理已确认的重复轮廓，有歧义的标记需复核。 |

### Drawing Modes（绘制模式）

先按[安装说明](#安装)在 PowerShell 中设置 `$py`。以下示例可单独运行，每次请换用新的输出路径。三种模式均可在 Mac 上运行。请参阅 [Mac 安装和光标设置](docs/macos.md)及[实时执笔说明](docs/pen_mode.md#run-on-macos)。

#### 常规模式 · Standard Mode

常规出图可[直接渲染 Artwork 场景](docs/occlusion.md)。要逐元素展示绘制过程，可按 SVG 源文件顺序添加图形。下面的示例每次添加一个图形或编组，依次画出背景、输入框、箭头和结果节点，文字仍可编辑。[逐元素绘制说明](docs/progressive_svg.md)

```powershell
& $py examples/progressive_svg.py `
  --source-svg examples/specs/progressive_demo.svg `
  --output-dir outputs/sequence_01 --mode progressive `
  --batch-size 1 --duration 8 --start-delay 1 --live-only
```

<a name="多鼠标绘制演示"></a>

#### 多鼠标集群 · Multi-Cursor Mode

单个工作进程分批创建原生对象，2–30 个彩色光标标出绘制位置。下面用 4 个光标绘制投影几何体。Windows 上请最大化 Illustrator 并保持视图不变。按 Esc 可在批次间停止，Mac 上需让演示窗口获得焦点。[Mac 定位与权限](docs/macos.md#cursor-presentation)

```powershell
& $py examples/swarm_draw.py `
  --scene-json examples/specs/projected_solids.json `
  --output-dir outputs/swarm_01 --cursors 4 --duration 5 --start-delay 1
```

[观看 SOC 绘制录像](https://github.com/user-attachments/assets/ee5a36a9-d238-44db-8cca-ce4f40893d63) · [光标控制说明](docs/swarm_demo.md) · [Windows DLL 排错](docs/validation.md#pywin32) · [SOC 静态预览](examples/soc_graphical_abstract/preview.png)

#### 单手执笔演示 · Pen Mode

**实验性功能** · 先绘制背景，再由一只手沿轮廓逐笔描绘棱柱。Illustrator 生成可编辑的原生对象，手形和临时笔迹不写入成品。请保持画布不动。

```powershell
& $py examples/draw_scene_with_pen.py examples/specs/occluded_prism.json `
  --reference examples/specs/occluded_prism_reference.png `
  --output-dir outputs/pen --seconds 12 --base-items 1 --live-only
```

[执笔说明与实录](docs/pen_mode.md#单手执笔) · 已在 Windows 的 Illustrator 2022 和 Mac 的 Illustrator 30.2.1 实测。详见 [Mac 运行方法](docs/pen_mode.md#run-on-macos)。

科研图件须记录来源和 AI 参与情况，核查使用授权，并由科研人员复核内容及目标期刊政策。

## 安装
**独立 SVG** · 解压 `scientific-illustrator-agent-v0.6.0.zip`，进入 Skill 根目录，用 Python 3.9+ 运行下方命令生成可编辑的水处理装置图。Artwork 仅需标准库。FigureSpec 另需 `pydantic>=1.10,<3`。仅生成 SVG 可跳过 Illustrator 安装和连接步骤。

```sh
python -S examples/render_artwork.py examples/specs/component_process.json --backend svg --output outputs/water.svg
```

**Adobe Illustrator Native Backend** 仍是默认后端。选择 `--backend illustrator` 可保留原生对象与整框公式编辑。重新导入 SVG 时 Illustrator 可能拆分混排文字。

**macOS** 请按 [Mac 安装说明](docs/macos.md) 设置 AppleScript 桥接和权限。

**Windows** 准备 Windows 10/11、已激活并完成首次启动的 Illustrator 和 Python 3.9 或更新版本。原 Windows 桌面实测环境为 Illustrator 2022（26.3.1）和 Python 3.9.13。Windows 离线测试矩阵覆盖 Python 3.9、3.12。Windows 上的 Illustrator 2020 及其他版本尚未验证。

**使用 Codex 或其他智能助手**时，宿主需要能加载 Skill、在本机执行命令并访问当前交互桌面。可以直接复制下面的请求。

> 请从 https://github.com/LY2260879/scientific-illustrator-agent 安装完整仓库到当前助手能加载的 Skill 目录。保留已有副本，告诉我实际选用的 SKILL.md 路径和版本。在该目录创建 .venv，安装 requirements.txt 并检查 Illustrator 连接。用同一环境运行两次自带的 PM2.5 示例，每次生成新文件。

只有远程对话权限的助手无法直接控制本机桌面。手动安装时，将完整文件夹放入宿主识别的目录，例如 Codex 的 `~/.agents/skills/scientific-illustrator-agent/`，必要时重新加载宿主。只启用一份副本，核对 [SKILL.md](SKILL.md) 与 [pyproject.toml](pyproject.toml) 版本一致。复制单个 Markdown 文件会缺少绘图资源。

**没有智能助手也能运行示例。** 使用完整 Skill ZIP 或[下载源码](https://github.com/LY2260879/scientific-illustrator-agent/archive/refs/heads/main.zip)。Wheel 只含 Python 库及随库资源。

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

优先评估陌生参考图、复杂轮廓和视觉差异检查。任意 AI 原地修改、自动全图质检、MCP、通用 PDF 导出尚未覆盖。[架构与路线](docs/design_architecture.md) · [能力记录](docs/capability_audit.md)

反馈问题时请附操作系统、Python、Illustrator 版本和最小复现示例。分享文件前清除保密科研内容和凭据。

## 授权说明

项目尚未选定开源许可证。仓库公开本身不授予再分发或商业复用代码的许可。原声明如下。

No open-source license has been selected yet. Public repository visibility does not itself grant a license to redistribute or commercially reuse the code.

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=LY2260879/scientific-illustrator-agent&type=Date)](https://www.star-history.com/#LY2260879/scientific-illustrator-agent&Date)
