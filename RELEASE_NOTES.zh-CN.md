# Scientific Illustrator Agent v0.6.0

[English](RELEASE_NOTES.md) · [安装](README.zh-CN.md#安装) · [双后端说明](docs/svg_backend.md)

## 一份科研场景，两种独立渲染路径

**Standalone SVG Backend** 直接读取 Artwork 或 FigureSpec，复用科学布局、几何和组件，无需 Adobe 软件、Illustrator 会话或中间 AI 文件。Artwork 只需要 Python 3.9+ 标准库。FigureSpec 另需 Pydantic 1.10 或 2.x。

**Adobe Illustrator Native Backend** 仍为默认后端，保留原生路径、图层、可编辑文字框和描边面板箭头。Windows 通过 COM、macOS 通过 AppleScript 调用 ExtendScript。继续支持顺序绘制、多鼠标集群和现场单笔演示。集群由单个工作进程逐波创建真实对象。

## 三种科研绘图意图

- **严格矢量复刻（Strict Reconstruction）** 保留参考图中的内容、比例、标签与标记。
- **科研美化重绘（Scientific Redesign）** 改进布局和可读性，保留原数据和科学关系。
- **自主设计（Autonomous Construction）** 根据已知事实、约束和作者要求构建完整图稿。

复用[科研装置组件](docs/lab_components.md)，通过端口连接仪器、管路、流体系统与反应器。相机将受支持的立体结构、容器和粒子阵列投影为可编辑的二维矢量图，适用于科研示意，不提供通用三维建模。双端支持贝塞尔路径、分组、裁剪、渐变、透明度、科学符号和公式上下标。

## 从水处理装置开始

解压 `scientific-illustrator-agent-v0.6.0.zip`，进入 Skill 目录运行以下命令。每次请选择新输出路径。

```sh
python -S examples/render_artwork.py examples/specs/component_process.json --backend svg --output outputs/water.svg
```

使用原生后端时，在独立虚拟环境安装依赖，改用 `--backend illustrator --output outputs/water.ai`。正式原生交付再加 `--delivery-plan docs/examples/water.plan.json`。Wheel 安装 Python 库与运行资源，完整 Skill ZIP 还包含指令、示例和 CLI 工具。

## 兼容性和限制

- Windows Illustrator 2022（26.3.1）创建渐变时可能间歇报 PARM。仅针对符合条件的私有资源与空白文档有限恢复，持续失败会终止任务，重启前检查日志与文档。文字探针只在核验过的临时检查副本上重开一次。
- SVG 使用查看器字体。请在目标环境复核长公式与旋转文字。Illustrator 重新导入多行或混排 SVG 时可能拆框、丢失基线偏移。需要整框编辑时直接生成原生 AI。
- Windows 和 WSL Ubuntu 的 13 组 SVG 逐字节一致。托管测试覆盖离线代码和浏览器渲染，不涉及 macOS 真实 Illustrator。Mac 支持实时执笔，录制需要额外条件，详见[使用说明](docs/pen_mode.md#单手执笔)。本版未实测 Inkscape。
- 保留原始场景，复用前核对科学内容、来源授权及适用的期刊要求。
