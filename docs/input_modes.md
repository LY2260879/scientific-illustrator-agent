# 选择输入与执行方式

[安装和首图](../README.zh-CN.md#安装) · [提示词库](prompts.md) · [验收教程](../README.zh-CN.md#验收保存后的图稿)

自然语言和参考图是用户提供的输入。宿主助手理解科学含义和版式，按任务选择下面的执行入口。命令行本身不调用视觉模型、语言模型或 OCR。

| 任务 | 入口 | 先确认 |
| --- | --- | --- |
| 简单流程、已知节点位置 | [FigureSpec](../examples/render_spec.py) | 自动布局按顺序横排或竖排，连线只支持相邻节点。参考定位使用归一化坐标 |
| 仪器、曲线、投影、局部渐变和遮挡 | [Artwork](../examples/render_artwork.py) | 先列科学部件与编辑需求，复用[组件、投影和端口](artwork_geometry.md)。在原始场景修改参数，再生成新文件 |
| 独立生成 SVG | [双后端说明](svg_backend.md) | 在前两种输入上指定 `--backend svg` 或新的 `.svg` 路径。无需 Illustrator，保留源文件供改稿。 |
| 已有矢量 SVG | [即时或逐元素导入](progressive_svg.md) | 仅支持规定子集，按[声明和几何证据](semantic_geometry.md)处理碎边。保护引线和有意义的独立标记 |
| 需要展示过程 | [多鼠标](swarm_demo.md) 或 [单手执笔](pen_mode.md) | 多光标适用于原生场景和支持的 SVG。Windows 和 macOS 均可实时演示 Artwork 执笔，现场展示无需 FFmpeg，录制或合成回放需要 FFmpeg。Mac 实录另需[录制权限和组件](pen_mode.md#run-on-macos) |
| 投稿、披露或复用 | [科研绘图诚信与期刊 AI 政策](journal_ai_policies.md) | 根据用途只核查适用的授权、披露或期刊要求，独立记录 |
| 正式文件交付 | [统一验收](delivery_audit.md) | 绘制前选能力和编辑单元，预检计划。保存后重开副本，核对原始资料和回执。普通预览不等于验收 |

## 分别选择意图、输入与展示

宿主先按描述判断，只有歧义会改变科学内容或交付效果时才询问。计划可省略 `intent` 以兼容旧版。CLI 校验显式选择，不推测自然语言。

| 意图 | 可变部分 | 必须保留 |
| --- | --- | --- |
| `strict_reconstruction` 严格矢量复刻 | 可编辑路径实现、被遮挡的连续几何 | 原图的可见内容、布局、署名及标识，不增删或自动修正疑点 |
| `scientific_redraw` 科研美化重绘 | 布局、字形、材质、可读性及示意投影 | 数据编码、方向、装置关系、科学标签和已知边界 |
| `original_illustration` 原创科学绘图 | 在有依据的科学内容上设计构图和样式 | 已确认事实，未证实机制不得当成结论 |

三种意图均可使用独立 SVG。用户要求原生绘图时保持 Illustrator，缺少原生环境时说明限制。未要求原生且没有 Illustrator 时，宿主可直接选 SVG。CLI 不探测或启动桌面以决定格式。

再选择 FigureSpec、Artwork（可经 3D 投影或[装置组件](lab_components.md)构建）或 SVG。最后选择入口支持的直接绘制、逐元素、Pen 或 Swarm。展示不赋予修改内容的权限，最终文件沿用相同编辑和保真要求。原图标识保留，新增声明或出处须经明确授权。

## FigureSpec 参考定位

将形状、文字和相对关系写入 `mode: reconstruct`。位置和宽高用画布的 0–1 比例，字号和线宽用 pt。矩形、圆角矩形、椭圆、独立文本、折线和箭头可在此表达。复杂曲线与插图优先评估 Artwork，照片与缺失数据不能靠导入位图变成可编辑对象。

**文字完整性是默认要求：**

- 原图的一段标题、段落或标签，映射为一个 `NodeSpec.label`，最终只有一个 `TextFrame`。
- 多行内容使用字符串内部换行，不能拆成每行一个 NodeSpec，更不能按字生成文本框。
- 参考模式保持识别到的原始换行，关闭自动折行；单个文本块统一字体、字号和颜色。
- 不对文字创建轮廓，不将文字栅格化。文字与背景可以编组，但编组不能代替单一文本框。
- 仅将原图中独立的标签分为不同对象。识别不清的文字记录疑点，不擅自补写科研结论。
- 当前为一个可编辑的点文本对象，支持内部换行；尚非可拖动文本区域后自动重排的 area text。
- FigureSpec 支持行距和段落对齐。Artwork 的部分行内样式与上下标见[文字契约](artwork_geometry.md)，不保证任意富文本公式原样导入。

原生渲染器会读回 Illustrator 的 `textFrames`，逐一核对名称、完整内容和数量。参考图文字块数量应与生成的文本框数量一致。

示例：

```json
{
  "id": "method_description",
  "shape": "text",
  "label": "Data preprocessing\nQuality control and aggregation",
  "position": {"x": 0.1, "y": 0.2},
  "width": 0.8,
  "height": 0.2
}
```

以上是一个节点、一个文本对象、两行文字。

## FigureSpec 自动流程

将步骤、相邻连线、布局方向和样式写入 `mode: create`。布局引擎计算坐标，复杂分支和环路需要另行设计。请在根目录按[安装说明](../README.zh-CN.md#安装)创建环境。

```powershell
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py examples/render_spec.py examples/specs/reference_demo.json --validate-only
& $py examples/render_spec.py examples/specs/pm25_workflow.json --validate-only
& $py examples/render_spec.py examples/specs/reference_demo.json
& $py examples/render_spec.py examples/specs/pm25_workflow.json
```

预期每次创建新文档，生成 AI、PNG、输入 spec、对象 registry 和 JSX 步骤日志。输出使用唯一文件名；任何目标已存在就拒绝覆盖。报错时检查 `logs/illustrator.log` 及输出旁的 `.jsx.log`。宿主崩溃不是 JSX try/catch 可以回滚的，必须先保存需要保留的文档并恢复 Illustrator，再重新运行到新的路径。

当前对象 registry 是从实际文档读回并保存的名称映射；尚未提供跨会话的对象修改接口。
