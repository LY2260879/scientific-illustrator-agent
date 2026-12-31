# 独立 SVG 与 Illustrator 后端

[English quick start](#english-quick-start) · [输入和意图](input_modes.md) · [组件](lab_components.md) · [版本说明](../RELEASE_NOTES.zh-CN.md)

**需要在 Illustrator 内整框精修公式或多行文字时，请直接用 `--backend illustrator`。** 标准 SVG 用一个 `text` 包含多个 `tspan`。Illustrator 2022 重新导入可能分成多个仍可编辑的文字框，并丢失基线偏移。保留场景源文件方便两端分别生成。

## English quick start

For v0.6.0, choose `--backend svg` or give an unused `.svg` filename. Artwork runs on Python 3.9+ with the standard library alone. FigureSpec also needs Pydantic (`>=1.10,<3`). Native AI remains the default. No Illustrator installation or connection check is needed for SVG.

```sh
python -S examples/render_artwork.py examples/specs/component_process.json --backend svg --output outputs/water.svg
python examples/render_spec.py examples/specs/reference_demo.json --output outputs/reference.svg
```

Keep the original scene. Inspect the result in a browser and in the intended editor. Edit scientific labels as one `text` with child `tspan` elements. Importing SVG into Illustrator can split multiline or styled text. Choose native drawing for a single Illustrator text frame, Stroke panel presets, live demonstrations or a saved-AI delivery audit. SVG output is independent of the restricted SVG-to-Illustrator importer.

## 选择后端

在含 `SKILL.md` 的开发目录执行。原生安装方法见[中文主页](../README.zh-CN.md#安装)。仅用 SVG 画装置、三维投影、原创案例时，可跳过虚拟环境、pywin32、连接检查和 JSX。只运行 FigureSpec 时在自己的虚拟环境安装 `python -m pip install "pydantic>=1.10,<3"` 即可。

| 需求 | 路由 |
| --- | --- |
| 用户要 SVG，或没有 Illustrator 且格式可选 | 显式 `--backend svg`。也可以只给新的 `.svg` 路径 |
| 用户要原生 AI、Stroke 面板或现场绘制 | `--backend illustrator` 或沿用原命令。缺少原生条件时说明原因，不能替换文件格式 |
| 没有后端选项和 SVG 文件名 | 保留原生默认。CLI 不探测桌面、不在失败后改用另一端 |
| 已有 SVG 需要导入或逐步展示 | 保留 [progressive_svg.py](progressive_svg.md) 的输入子集。独立后端的输出不保证可由该子集导入 |

`--validate-only --backend svg` 在内存中执行相同的编译、建树、序列化和 XML 解析，不写图，也不证明视觉质量。混用后缀、`--delivery-plan`、`--reference`、`--preview-scale` 等原生参数会报错。Artwork 渲染必须给新路径，FigureSpec 省略路径时使用带时间戳的文件。输出已存在则拒绝覆盖。SVG 命令只生成矢量文件，预览另用浏览器或对照工具生成。

## 从已有组件绘图

三种意图均由宿主解释。严格复刻保留可见内容、已知标记和不确定项，美化保留数据、标签、方向和连接，原创把假设与用户提供的事实分开。程序读取结构化输入，不自行识别截图或补齐机制。单位为 pt，画板左上角为原点，向下为正。

```sh
python -S examples/render_artwork.py examples/specs/component_materials.json --output outputs/materials.svg
python -S examples/render_artwork.py examples/specs/projected_curved_arrow.json --output outputs/arc.svg
python -S examples/render_artwork.py examples/specs/component_process.json --output outputs/process.svg
```

最后一条生成水处理装置图。在源码环境中把 `src` 放在 Python 模块路径上，也可以直接调用以下接口。

```python
from pathlib import Path
from layout.lab import Part, sphere
from renderer.svg_renderer import render_artwork_svg

items = []
part = Part(items, "Detail", 100, 80)
sphere(part, "Site", 0, 0, 36, "#328883")
part.label("Caption", 0, 66, 150, 16, "H₂O")
scene = dict(width=200, height=180, items=items)
report = render_artwork_svg(scene, Path("outputs/detail.svg"))
```

这里的球是示意标记。`render_figure_svg(spec, path)` 接受已校验的 `FigureSpec`。省略路径时两个接口均只预检。原生 Python API `render_artwork` 与 `render_figure_spec` 保持原有职责。组件参数、来源、授权与待核实项应随源场景在画板外保存。

## 能力边界

| 功能 | Illustrator | 独立 SVG |
| --- | --- | --- |
| 结构与层级 | Layer、GroupItem、原生叶对象 | 具名 `g`、图层标记、稳定 ID、`data-source-id`。特殊字符转义，ID 冲突追加序号 |
| 几何与投影 | 原生锚点、复合路径、正投影及透视面 | 同源 `rect`、`ellipse`、直线与三次曲线、偶奇填充孔洞。3D 是二维投影 |
| 箭头 | 整体轮廓、虚线组合、Stroke 原生预设 | 同源轮廓或虚线轴及独立三角头。只接受编号 0、7，拒绝强制 native 和其他端点 |
| 填充与描边 | RGB、透明度、渐变、虚线 | 保留色标和透明度。按对象单独定义渐变，无共享色板联动。线性渐变按方向投影到轮廓，曲线范围用采样估计。径向沿用圆心偏移和半径 |
| 文字 | 单一 TextFrame，使用宿主测量 | 每个语义标签一个 `text`，行与字区用 `tspan`。字区有字号、颜色和基线位移。映射常用 PostScript 字体，保留原名。字体不嵌入，浏览器可替换字体 |
| 变换与蒙版 | Part 局部变换、文字旋转、闭合裁切 | 共用上述能力，另支持下文的单对象矩阵、线端和组亮度蒙版 |
| 验收与展示 | 保存重开、编辑探针、回执、逐元素、集群、单笔 | 静态绘图、结构回归和单独的浏览器检查。没有 AI 回执或现场回放 |

`group_path` 从外到内，保留旧单层 `group`。被裁掉部分仍在组内，`clipping: true` 的无色闭合路径进入 `defs/clipPath`。组间遮挡由原有拓扑顺序决定。重复组名沿用无计划预检的歧义拒绝规则。参数化编辑请改源文件后重新生成，编辑器手动拖动没有端口重连或科学约束求解。

**SVG 附加外观**仅用于个别 Artwork 图元。线条可给 `"svg":{"linecap":"round","linejoin":"bevel"}`，单个图元可给 `"svg":{"matrix":[1,0,0,1,20,0]}`。矩阵作用于本地物体及其外观，不能用于已绑定端口、补全路径或蒙版本身。屏幕变换不重算空间约束。亮度蒙版在同组添加一个有填色的形状，给 `"svg":{"mask":true}`。白色保留，黑色隐藏，透明度可渐变。每组最多一条此类蒙版。原生预检拒绝这些附加字段。跨端场景请优先使用 Part 和共同裁切能力。未知图元、未知外观、外部颜色引用及不支持的箭头会报错。

### 文字布局契约

画板坐标向右、向下为正，`x, y, width, height` 给出定位框，单位为 pt。文字不自动缩放或剪切。行按换行符分隔，`leading` 是基线间距，缺省约为字号的 1.2 倍。`paragraph_align` 决定行在未旋转的最长行宽内如何排列，缺省左齐。整块绕中心旋转，正角逆时针，旋转后的外接框垂直居中。`align` 分别把外接框左边、中点、右边放到定位框相应位置，缺省居中。要让每行贴着框右边，两个参数均设为 `right`。单行只需 `align`。

字区按规范化换行后的零起点及长度索引，允许覆盖字号、字体、颜色、基线，正 `shift` 上移。粗斜体通过字体的 PostScript 名指定。原生以宿主实测为准，缺失字区字体会保留先前字体并报告对象及位置。SVG 使用字体族与粗斜体属性，常见中文字体映射到微软雅黑、苹方、Noto 等，未知字区优先回退到所属文字的字体栈并提示核查。明确映射不保证本机安装。旋转外接框和多行宽度仍有估算误差。用 `python examples/text_matrix.py` 查看含公式、中文和缺失字体的完整示例。

**编辑检查**先检查 SVG 本身，再检查目标软件。多行按原行距或 1.2 倍字号排版。基线与不等长段落的边界按字体近似，预警可能有误差。浏览器开发者工具可按 `data-source-id` 寻找对象，隐藏前景组、编辑文字、检查箭头方向、裁切内容与局部渐变。字形缺失、字距、公式重排和导入拆框需在目标软件人工检查。

### v0.6.0 输入与编辑边界

两端共用布局和组件。旋转文字用各行的字号和基线偏移估计局部上下边界，普通文字保留原有基线。重叠字区显式 `shift=0` 会清除先前偏移。长公式、替代字体与复杂字距仍需在目标查看器核对。开路径不能含真正零长的线段。端点重合但有非退化控制柄的曲线可以保留。虚线数组至少有一项正数，空数组表示实线。FigureSpec 需要真实布尔开关，不能用布尔值充当数字或文字。

## 复现实绘比较

先装项目依赖及 pytest。Windows PowerShell 中使用项目虚拟环境，选三个未使用的目录。原生步骤会连接或启动 Illustrator，按案例新建、保存、检查并仅关闭本次完成的文档。Chromium 只在验证时使用临时配置，页面不上传图稿。

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
$browser = "C:/Program Files/Google/Chrome/Application/chrome.exe"
& $py -S examples/backend_cases.py outputs/svg-run
& $py examples/backend_cases.py outputs/native-run --native
& $py examples/compare_backends.py outputs/native-run outputs/svg-run outputs/review-run $browser
$env:SVG_TEST_BROWSER = $browser
& $py -m pytest -q tests/test_svg_backend.py tests/test_backend_pixels.py tests/test_text_contract.py
```

打开 `outputs/review-run/index.html`。输入应出自同一工作树与同一平台，脚本严格核对源场景及 SVG 字节，防止拿不同稿件比较。跨平台另外核对 SVG 字节，数学库细微浮点差异可能让 JSON 不完全相同。`ILLUSTRATOR_INTEGRATION=1` 时可按[实机指南](validation.md)运行 `tests/test_svg_editor.py` 在临时副本中验证可编辑性。Linux、macOS 可单独执行 SVG 命令，用 `SVG_TEST_BROWSER` 指向本机 Chromium 可执行文件。

对照工具按场景点数与 200% 倍率确定 SVG 尺寸。原生预览只接受由点值或像素取整解释的至多一像素差，固定左上角，在右侧或底部补白。持续统计每通道绝对差及总体 MAE，`changed` 为任一通道差超过 32 的像素占比。`legacy_luma` 只供旧结果复算。MAE 超过 5 或占比超过 5% 需复核。文字框内外分区仅供定位，任何区域均参与判定。细线、局部箭头与文字含义须另查。

三平台 CI 需要可执行的 Chrome，缺失时明确失败。可移植测试使用现有 requirements.txt 和 pytest。本版原生读回、现场与注入实测使用 Windows 交互桌面和 `ILLUSTRATOR_INTEGRATION=1`。macOS 的原生桥接与权限参见 [Mac 指南](macos.md)，离线 CI 不会操作 Illustrator。无需新增运行依赖。
