# Prompt gallery · 科研绘图提示词

[English guide](../README.md) · [中文指南](../README.zh-CN.md) · [Input modes](input_modes.md)

Use an agent with local access to Illustrator. Supply only material you can use. Ask for fresh outputs and keep the source scene. These are starting requests, not benchmark results.

请在能访问本机 Illustrator 的助手中使用，提供有权使用的资料。每次另存文件并保留源场景。下列示例用于发起任务，未作为九次独立盲测。

只在必要时澄清意图。复刻保留原图已有标识，美化保持科学含义，原创使用有依据的事实。疑点放在回复或独立记录中。展示方式单独选择。

## 1. Mechanism from notes · 从零设计

> Draw a conceptual diagram of water entering a packed bed, contacting the adsorbent and leaving the vessel. Use only processes supported by my notes. Mark uncertainties and omit unmeasured removal rates. Keep labels editable.

> 请画一张水进入固定床、接触吸附剂、流出容器的概念图。只使用我提供的资料能支持的过程，标出不确定项，不添加未测的去除率。标签保留为原生文字。

## 2. Reference layout · 参考图复刻

> Reconstruct the attached workflow in Illustrator. Preserve relative positions, colors, arrow directions and line breaks. Use one text frame per label. List unreadable words separately. Save AI and PNG.

> 请复刻附件中的流程图，保留相对位置、颜色、箭头方向和换行。每个标签使用一个文字框。认不清的字单独列出，输出 AI 和 PNG。

## 3. Complex illustration · 复杂科研插图

> Identify vessels, particles, connectors and labels before drawing. Preserve measured counts and units. Reuse projected geometry where supported. Trace only necessary local contours. Flag unknown depth and hidden structure for review.

> 先识别容器、颗粒、连接线和标注，保留有依据的数量与单位。适用时复用投影几何，必要时仅在局部辅助描摹。无法确认的深度或隐藏部分列为待复核。

## 4. Fragmented outlines · 破碎描边

> Inspect my SVG for duplicated outlines. On a copy, mark and clean only confirmed fragments. Preserve axes, leader lines, holes and individual particles. Report retained candidates and check for residual edges after moving the frame.

> 检查这份 SVG 的重复外框，在副本上标记并清理证据充分的碎边。保留坐标轴、引线、孔洞和独立颗粒。报告保留的候选项，移动外框检查残影。

## 5. Projected arrow · 立体箭头

> Use a shared camera for a cuboid and an extruded arrow bent along a circular arc. Place the middle of the arrow behind the cuboid. Hide and restore the cuboid to inspect the arrow. Keep the editable faces and source scene.

> 用同一相机投影长方体和沿平面圆弧弯折的立体箭头。让长方体遮住箭身中段，隐藏再恢复长方体检查完整性。保留可编辑投影面和源场景。

## 6. Instruments · 科研仪器

> Start from the [water scene](../examples/specs/component_process.json). In a second version change only the column radius to 1.04 in model units. Regenerate the pipe, inspect both endpoints and compare the unchanged reservoir and particle array.

> 以[水处理场景](../examples/specs/component_process.json)为起点，另存一版，只将吸附柱半径改为 1.04 个模型单位。重新生成管线，核对两处管端，并比较未修改的储罐和颗粒阵列。

## 7. Multi-cursor · 多鼠标演示

> Draw the bundled projected_solids example with four presentation cursors in Illustrator over about 30 seconds. Keep the view fixed, save to a new folder and report the final file paths and actual duration.

> 请在 Illustrator 用四个演示光标分批绘制自带的 projected_solids 示例，目标时长约 30 秒。保持视图固定，另存新目录，报告文件位置和实际耗时。

## 8. Targeted revision · 局部改稿

> Revise the original Artwork scene I supplied. Change only the specified instance’s outline color. Regenerate a new AI, compare the neighbors and check all scientific labels. If only a flattened preview or AI is available, explain the limits first.

> 请从原始 Artwork 场景另存新版本，只修改指定实例的描边色，重新生成 AI，比较邻近对象并核对科研标签。如果只有展平预览或 AI，先说明可验证范围。

## 9. Formal handoff · 正式验收

> Check the current AI, plan, original Artwork scene and receipt. If fresh verification is needed, test the declared edits on a copy. Report coverage, unmapped objects, protected labels and unresolved findings. Distinguish desktop evidence from scientific review.

> 核对当前 AI、计划、原始 Artwork 场景和回执。需要重新验证时在副本上实测声明的编辑操作。列出覆盖情况、未映射对象、受保护文字和疑点，区分桌面证据与科学内容复核。
