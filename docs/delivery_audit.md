# AI 交付验收

这里的 AI 文件指 Illustrator 的 `.ai` 格式。验收只检查文件和计划的技术要求。遇到具体复用、投稿或披露要求时按[科研诚信与期刊政策复核表](journal_ai_policies.md#执行和复核记录)另记原始输入、授权、Agent 参与、待核实项、作者确认版本和目标期刊条款。重绘、可编辑性及回放均不能证明没有使用生成式 AI。

v1 允许可选 [`intent`](input_modes.md)。设置后会比对计划和回执，Artwork 源若同时声明须一致。展示模式不占用 `entry`。用 `assembly` 描述共同移动的原生路径集合，保持标签、端口、箭头和有独立编辑要求的零件可单独寻址。显式 `group_path`、裁切、字符基线和带端口的曲线由执行记录绑定，重开后核对。技术验收不会替作者判断化学机理或自动写入画布声明。

复杂装置可在计划顶层加入 `"assembly_probes": {"Reactor": ["move", "scale"]}`。键为部件的 `entity_id`。原生顶层 `SCI_GROUP_Reactor` 必须唯一、可编辑，所有后代叶对象恰好等于该实体名下的零件。探针在重开副本上移动或缩放整个组，检查其他顶层对象未移动及操作可还原。单个零件仍由 `parts` 唯一认领，局部改色使用 `edit_operations` 中的 `recolor`。标签组使用独立名称，例如 `ReactorLabel`。旧版计划可省略此字段。

新渐变仅在尚未绑定路径时允许对 `setStops` 的 PARM 进行两次重试，每次重新读取缺失色标数。单次色带分配不盲重试，路径着色和整波绘制不重放。新建 Artwork 的直接渲染、Swarm 和 Pen 先在空文档内准备色带，不预建作品。仅当初始化出现 PARM 且损坏句柄无法移除时，允许更换空白文档，最多共三份。失败文档通过会话引用定位，再次核查无对象后才回收。失败日志包含阶段、对象、次数与清理结果。共享资源和已有文档不在清理范围内。独立 JSX 保留单条色带的有限重试，不自行替换文档。

macOS 上，Illustrator 偶尔会在重开验收副本时拒绝读取部分渐变定义（错误 1346458189，MRAP）。验收器仅对此类读取失败补读同一副本，最多再打开 8 次。每次重开前检查取消请求和文件摘要，按色板名称、位置及当前路径的渐变引用核对身份。成功时，报告的 `native.gradient_readback` 记录重开次数和副本摘要。路径、渐变中心、半径和高光取自最终打开的文档。文件变化、色板身份不明或仍无法读取时验收失败。补读期间不重放绘制或编辑操作。

在根目录 PowerShell 运行，先按[安装说明](../README.zh-CN.md#安装)创建虚拟环境。每次新开终端设置 `$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path`。

本工作流适用于复杂复刻和其他正式 AI 文件交付。绘制接口继续用于预览和本地迭代。项目中的绘图入口通过共同验收器交付，Illustrator、操作系统和外部脚本仍可单独保存文件。 [Skill 工作流](../SKILL.md)

[完整可运行的水处理示例](../README.zh-CN.md#验收保存后的图稿) · [正反检查](validation.md)

## 选择能力与填写计划

```powershell
& $py examples/verify_delivery.py catalog
& $py examples/verify_delivery.py catalog --geometry arrow
& $py examples/verify_delivery.py plan docs/examples/water.plan.json --scene examples/specs/component_process.json
```

`catalog` 按类型列出既有实现、入口、适用条件及依赖。先决定用户要移动、换色或改字的单位，再选渲染器。用 JSON 建立轻量计划。`native_names` 选择唯一命名的 Illustrator 叶对象或组，组展开为所有后代叶对象。复合路径按一个原生对象归属，保留其子路径。实机读回记录组、路径、孔洞、锚点及控制柄。多个独立部件可共用 `entity_id`，每个 `entity_id/part_id` 与每个原生叶对象只有一个所有者。既有命名示例包括 `SCI_PATH_<id>`、`SCI_TEXT_<id>`、`SCI_NODE_<id>`、`SCI_EDGE_<id>` 和 SVG 包装 `SCIUNIT00000`。 [计划模型和能力表](../src/models/delivery_plan.py)

```json
{
  "version": 1,
  "entry": "artwork",
  "parts": [
    {
      "entity_id": "reactor",
      "part_id": "housing",
      "geometry": "rect",
      "build_strategy": "primitive",
      "strategy_rationale": "The measured housing is a plain rectangle with independent fill and stroke.",
      "native_names": ["SCI_PATH_housing"],
      "capabilities": ["native_primitives"],
      "foreground_occluders": [],
      "edit_operations": ["move", "recolor"],
      "protected_features": [
        {"native_name": "SCI_PATH_housing", "reason": "Color identifies the reference reactor", "fill": "#eeaa66"}
      ]
    }
  ]
}
```

- `entry` 取 `artwork`、`figure_spec`、`svg`、`jsx` 或 `custom_python`。`geometry` 区分普通矩形、椭圆、箭头、路径类型、文字、颗粒等。圆角框可用 `curve` 或表达它的复合结构。`build_strategy` 取 `primitive`、`composite`、`procedural`、`controlled_contour` 或 `native_text`。
- `foreground_occluders` 使用 `entity_id/part_id`。独立引线和前景箭头可标注 `"role": "annotation"`。同一角色、同色或视觉碰触本身不足以认定是重复描摹。
- 每个部件必须能 `move`。可额外声明 `recolor`、`scale` 或 `edit_text`，正式文字必须包含 `edit_text`。`scale` 在副本中对每个选中根对象进行等比缩放，核对边界、邻件及恢复情况。`protected_features` 可按名称核对存在性、颜色或文字，粒子形状、数量、隐蔽结构和来源的科学意义仍须按项目要求记录证据并人工复核。
- Artwork 参数化圆柱与球阵列分别用 `cylinder_shell`、`sphere_array` 声明整实例。验收核对可观察的壳体部件、复合孔或阵列圆形结构。实际生成入口会登记组与叶对象的能力调用证据。仅靠外部文件的外观或对象名，无法证明生成参数和执行过程。 [参数与原生映射](artwork_geometry.md#parameterized-components)
- 参数化连接使用 `curve` 与生成的 `SCI_PATH_<id>`，实际构建会记录 `component_connections`。只有描边的部件可声明 `recolor`。原生读回记录径向渐变的焦点、半径和色标，改色探针同时检查这些属性能否恢复。保留对无法可靠建模的渐变遮挡的复核策略。 [接头与管线契约](artwork_geometry.md#component-ports-and-connections)
- 对计划已声明的渐变遮挡，审计可用重开后读到的全不透明 RGB 色标、实际叠放顺序和填充／描边覆盖上界排除近共域残影。该路径沿用 35% 的候选阈值，并执行隐藏和恢复探针。覆盖上界无法排除残影、读回缺失、透明或顺序无法验证时仍进入复核。
- 存在可用的历史能力而走其他实现时，附 `reuse_exception`，字段为 `code` 和 `evidence`。证据指向相对计划的结构化清单，单有空文件、路径或通用说明不能放行。按下面的契约关联来源、候选历史能力、实际策略和重开后的原生叶对象。

### 复用例外证据

`p0.2` 支持对单个可核验原生叶对象以 `authored_source`（直接编写 SVG）或 `external_generator`（简单 JSX／Python COM 构造）提供替代路线证据。每个清单需包含 `version: 1`、`part`、`code`、`geometry`、`build_strategy`、`native_names`、完整适用的 `capability_ids` 和 `source`，其中 `source` 包含相对清单的 `path`、该文件的 `sha256` 和定位对象的 `selector`。SVG 使用实际绘制的元素 ID，脚本使用构造后赋给原生叶对象的字面名称。保留有明确技术用途的 `strategy_rationale`，清单不能覆盖结构违规。 [实测正反例](../tests/test_delivery_audit.py)

对 SVG，检查可见元素、原生名称及支持图元的尺寸比例。对脚本，仅接受能静态辨认的简单构造与命名绑定。注释、字符串中的伪代码和对象换绑无效。原生图元签名仍须匹配。`unsupported_geometry`、`preserve_mark` 可登记理由，但本轮没有能替它们自动消除复用疑点的独立证据类型。外部三维模型和复杂箭头可能需要复核。审计以 `execution_proven: false` 标注通过的外部来源例外，真实复用记录来自经验证的内置生成入口。

## 生成、检查和复核

普通 Artwork 与原生多鼠标入口都可用 `& $py examples/verify_delivery.py check artwork.ai delivery-plan.json --scene original.json` 核对展开前的原始场景。验收器按原始场景重新计算源和编译哈希、组件清单、端口、文字、适用性及能力映射，与既有运行记录逐项核对。此操作仅读取证据。涉及端口或组件时，常规回执检查也会比对重开后的管端坐标、端口引用和组件叶对象的实际归属。多鼠标生成的展平场景用于演示重放，请另存原始输入。

以下是不同任务的命令模板。请提供对应入口的场景和计划，分别使用新目录，不要按顺序执行整段。

```powershell
& $py examples/render_artwork.py scene.json --output output/artwork.ai --delivery-plan plan.json
& $py examples/render_spec.py figure.json --output output-flow/flow.ai --delivery-plan plan.json
& $py examples/progressive_svg.py --source-svg drawing.svg --output-dir output/import --mode instant --delivery-plan plan.json
& $py examples/verify_delivery.py verify output-custom/custom.ai plan.json
& $py examples/verify_delivery.py check output-custom/custom.ai plan.json
```

每份交付物建议单独目录，默认伴生 `delivery-audit.json`。单独验收可用 `--report` 选择另一路径，`--evidence-dir` 保留残影探针的局部导出。验收程序重开保存好的 AI 的临时副本，检查对象身份、可编辑性、计划覆盖、原生结构与保护项，执行位移、改色、改字和隐藏相关探针，然后丢弃副本。实际执行绑定来自本次内置渲染调用，独立验收只观察最终原生结果。发现违规、计划缺失或实机不可用时返回 `FAILED`（退出码 1）。待复核返回 `REVIEW_REQUIRED`（退出码 2），完成验收返回 `PASSED`（退出码 0）。

复核时按 finding 的部件、原生取样 ID 和证据去定位。先核对角色、来源、分件和遮挡关系，再在 Illustrator 副本中复现，保留相关的来源段、截图或独立对象测试记录。对已确认缺陷重建并重验。遇到证据不足的策略疑点，保持待复核状态并记录专家/用户意见，或者提供能澄清实际结构的可验证构建结果。P0 的 `verify` 和 `check` 没有可清除未解决 findings 的豁免选项。

`check` 校验 AI、计划和声明的复用证据是否仍然匹配，重新核对验收报告及其原生、操作证据。外部工具仍可绕开工作流、编辑 JSON，或保存图稿后不运行命令。报告是本次进程产生的、以哈希绑定内容的记录，P0 不提供签名和发布系统。需要不依赖历史记录的复查时，在可信环境重新执行验收。多画板和无法可靠分析的遮挡外观会进入待复核。 [验收实现](../src/renderer/delivery_audit.py)

`p0.2` 回执检查要求使用最新规则复验，`p0.1` 回执可留存为历史证据。验收须在 Illustrator 所在的交互式 Windows 输入桌面执行。线程位于受限桌面或服务会话时，报 `DESKTOP_SESSION_UNAVAILABLE`。仅在确认输入桌面后，本地窗口枚举遇到已知 0／126 错误才使用有超时的 COM 探针，所有原生和编辑检查仍须实际通过。COM 连接、绘图、可编辑性和已知文本 `PARM` 错误分开记录。 [窗口守护](../src/illustrator/guarded_client.py)

使用 P1.2 执行记录的回执标记为 `p1.2`，保留兼容的 `p0.2` 读取。运行绑定与已提交的完整绘制序列、源规格、计划、渲染模板和保存文件哈希关联。对重开的原生文件重新核查端口锚点和控制柄、组件映射、文字属性以及原有 P0 编辑探针。正式 Artwork 的适用性与遮挡映射问题会进入同一回执。缺少执行记录的 P1.2 回执无法通过 `check`。

已确认完成的保存 8700 才允许一次自有文档 SVG 恢复。回执记录 `recovery_mode: "editable_svg_snapshot"`、快照哈希与对比证据。比较使用从新保存 AI 复制并重新打开的原生文档。非文字区像素差异、字体未知或变更、文字框漂移大于 1.0 pt 均进入复核。保存超时保留未知完成状态。审计读取字体遇 `PARM` 时只重读一次。持续失败登记 `TEXT_FONT_READBACK_UNAVAILABLE` 并继续其他探针。

## 原生标签编辑与定位

在自有副本的 ExtendScript 作用域中载入 [scientific_text.jsx](../src/illustrator/jsx/scientific_text.jsx)，调用 `editScientificText(frame, start, length, replacement, runs)`。起点从零计，段落分隔符 CR 占一个位置。替换段按位置继承原格式，多出的字符采用附近正文格式。新增上下标用相对替换段的 `runs` 指定，例如追加带上标的单位可写 `editScientificText(t,t.contents.length,0," cm2",[{start:3,length:1,size:10,shift:4}])`。改动公式前核对字符位置和科学含义。整段改写若重新排列公式，需要提供新位置的 runs，必要时显式设 shift 为零。

适用对象是非空、非串接、字符与索引一一对应的原生科学标签。逐字符记录字体、字号、基线、填色、行距和段落对齐，写入后核对文字和排版，失败尝试恢复并抛出异常。请优先局部改动并在副本上保存重开检查。没有拦截 Illustrator 的 GUI 操作或第三方脚本，直接改 contents 或 insertionPoints 仍可能丢失格式。复杂排版、代理对字符和串接文本不在本轮验证范围。

跨作用域同名组仅在有计划、未按重名组寻址且其全部叶节点分别有唯一选择器覆盖时允许。整机探针仍要求唯一顶层组和完整子树。前景仅受蒙版裁切时可以用未裁切轮廓计算遮挡面积上界，背景、透明度、混合模式和虚线仍保留保守检查。

正式绘制仅在新建空稿预配色阶段隔离连续 setStops PARM。每个新渐变在同一句柄上最多尝试三次，清除成功或句柄清除失败均可换空稿，总计至多三份。只按本次记录的文档引用回收空稿。遇非 PARM、活动文档变化、已绘内容或不明状态则停止，不重放绘制。

## v0.6.0 交付边界

用 `verify_delivery.py plan PLAN --scene SCENE` 查看 `arrow_hints`。轴与箭头分离的几何箭头须整组选取 `SCI_ARROW_<id>`。实线轮廓、实际采用的原生描边仍选 `SCI_PATH_<id>`。自动模式注意核实最终回退。`polyline` 对应无曲柄的多段开放折线，`ring` 对应两个嵌套且边界不交的椭圆构成的复合路径。遮挡涉及半透明渐变仍需人工判断。

仅项目创建的可丢弃验收副本允许文字探针在确认 PARM 后关闭、不保存、核对哈希与对象身份，重开并从失败处继续一次。写入及回滚同时失败须两者都属于 PARM。混合错误和持续失败保留诊断，禁止在用户原稿上重放。
