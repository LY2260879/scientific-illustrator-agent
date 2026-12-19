# Artwork 三维几何与原生文字

After installation, run PowerShell at the Skill root. Set `$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path` in each terminal.

## 入口与坐标

用 `examples/render_artwork.py` 渲染 [最小场景](../examples/specs/projected_solids.json)。原有 `items` 仍使用以点为单位、原点在画板左上角的二维坐标。可选的 `solids` 使用统一的右手模型空间。保存源 JSON 以便调整三维尺寸、姿态、机位和灯光，AI 文件内各可见面可继续用 Illustrator 路径工具编辑。

| 字段 | 含义 |
| --- | --- |
| `camera.eye`、`target`、`up` | 世界坐标中的视点、目标、向上方向。默认 `up = [0, 0, 1]` |
| `camera.projection`、`center`、`scale` | `orthographic` 或 `perspective`。`center` 是主点。正交用点/模型单位，透视用焦距点数 |
| `camera.near` | 透视近裁平面距离，默认 `0.01`，穿过或位于其后时预检会失败 |
| `solid.id`、`kind`、`layer`、`fill` | 稳定 ID、`arrow` 或 `cuboid`、图层、RGB 基色 |
| `solid.origin`、`axis`、`normal` | 尾端中心、前进方向、用于确定绕轴旋转的法向提示。长度沿轴增加，宽度和厚度关于轴对称 |
| `solid.length`、`width`、`thickness` | 正数模型尺寸。箭头增加 `head_length < length` 和 `head_width > width` |
| `solid.turn_degrees` | 箭头轴身转向角，默认 0 表示直线。正负值分别向局部左右侧弯曲，绝对值为 0.1–150°。轴身弧长为 `length - head_length`，箭头沿轴身终点切线延伸，弯曲半径须大于半个箭头头宽 |
| `lighting.direction`、`ambient` | 世界空间中从表面指向光源的方向，及 `(0, 1]` 的环境光。各面共用该设置 |
| `occlusions[].back`、`front` | 可引用实体或现有二维对象的 ID；组级冲突会在绘图前报错 |

直线和弧形箭头由统一轮廓挤出。两个端盖共享轴身与箭头的边界拓扑。弧形轴身按至多 5° 的步长采样圆弧，再投影成闭合的矢量面。编译器用相机方向判定可见面，用投影重叠区域的深度排序同一实体的侧面。输出是具名分组下的闭合、无描边填色面。完全或局部遮挡时，后方已投影路径仍保留完整锚点。移动或隐藏前景可恢复其可见性。[透视弧形箭头样例](../examples/specs/projected_curved_arrow.json)

跨对象次序由 `occlusions` 声明。一个实体需有可行的整组次序。存在穿插、局部次序反转或透明材质时，需要专门的面级构造或手工蒙版。后向面保留在由源参数生成的模型中。当前三维弧形箭头位于任意姿态的单一平面。任意空间曲线扫掠、平滑曲面、隐藏线图示、三维相交裁剪和 Artwork 原生剪切编译待实现。二维 Bézier 箭头继续使用 `items`。

## 语义标签

一个标签使用一个 `kind: "text"` 的 Artwork item 或一个 FigureSpec `label`。使用 LF、CRLF 或 CR 表示换行，统一写入 Illustrator 的原生段落分隔符。

```json
{"text": "Recycled\nnutrients", "leading": 20, "paragraph_align": "center"}
```

Artwork 的 `align` 定位整块文字，`paragraph_align` 作用于框内各段。字号、字体、颜色与行距作用于同一 TextFrame。富文本 runs 使用换行归一化后的字符位置。使用 Illustrator 的 PostScript 字体名，字体回退以渲染警告报告。保持标签为文字对象，独立标签使用独立 ID。编辑时应能跨行移动光标、删除段落分隔符并继续输入。

SVG 输入支持将同一 `<text>` 内仅含显式 `x`、`y` 且等距的 `<tspan>` 合为一个文本对象。不同语义使用独立 `<text>`。对于不规则基线、旋转或复杂富文本，使用 Artwork 文本或单独检查导入对象。相关说明见 [SVG 导入](progressive_svg.md)。

## 验收

离线验证坐标、方向、实体拓扑、投影深度、可见面和堆叠计划。桌面验证读取原生锚点和文字内容，随后移动或隐藏遮挡对象并复原。在保存重开后再次检查路径可编辑性和跨段编辑。导出图应检查清晰度、布局和颜色边界。
## Parameterized components

Artwork can define reusable orthographic shapes in `components.definitions` and place them with `components.instances`. Use the same world coordinates and `camera` as `solids`. Each placement has a unique `id`, a `definition` reference, a `layer` and optional `overrides`. Overrides replace individual fields. Arrays and dictionaries replace the corresponding field as a whole. Source dimensions must be finite and positive. The saved AI contains editable Illustrator groups and paths. Keep the scene JSON to adjust parameters and regenerate a new AI.

`overrides.site_fills` replaces the entire inherited site-to-color map. After reducing `counts`, supply a replacement with valid site IDs or use `{}` to clear it. Preflight rejects any remaining key for a site outside the resulting array. The same replacement semantics apply to `overrides.ports`.

| Definition kind | Parameters in `params` | Native output and limits |
| --- | --- | --- |
| `cylinder_shell` | `origin` at the base center, `axis`, `height`, `radius`, `wall_fill`, `cap_fill`. Optional `inner_radius`, `interior_fill`, `wall_stops` | A complete visible side as one path, with a near cap or an annular compound path when the open end faces the camera. The away-facing cap is culled. An optional flat interior fill represents material visible at the aperture. Slightly curved walls keep cubic handles. Exact side-on and end-on views omit projected faces of zero area. |
| `sphere_array` | `origin`, `radius`, `fill`, and either `offsets` for a finite cluster or `counts` and three independent world-space `basis` vectors for a lattice. Optional `site_fills` by generated site ID | One complete 4-anchor native circle per site, ordered far-to-near within its group. Lattice IDs are `site_i_j_k` using zero-based indices. Cluster IDs are `site_i` in source order. Supports disjoint equal-radius spheres, up to 512 sites per instance. |

Provide RGB hex colors. A shell can inherit or override native linear gradient stops on the wall. Set inherited `inner_radius`, `interior_fill` or `wall_stops` to `null` to remove them. An interior fill requires an opening. Shells model a projected outline, near end and aperture. Interior depth, intersecting solids, perspective, and automatic interleaving across groups require a different construction.

Both families accept `stroke` and a positive `stroke_width` in artboard points. Set both to `null` to clear an inherited stroke. The shell applies the stroke to the visible wall and cap or rim. The interior's separate paint stays unoutlined. On a sphere, one circular path holds both stroke and fill.

For spheres, `radial_highlight` accepts a `focus` offset from the screen-circle center in radius units, with right and down positive. The focus must be inside the circle and defaults to `[-0.28, -0.34]`. Give strictly increasing `stops` spanning 0 to 100. Each stop's `mix` is in `[-1, 1]`, where −1 is black, 0 is that site's base fill, and 1 is white. Inherited defaults and per-site base colors both feed the same shading. Use `null` for a flat fill. This produces a native radial gradient per path.

Each instance renders as `SCI_GROUP_Component_<instance-id>`. A part renders as `SCI_PATH_<instance-id>__<part-id>`. Shell part IDs are `wall`, `cap`, `rim`, and `interior` when visible and applicable. Use an instance ID or a generated part ID in `occlusions`. Group-level relations map onto member leaves and use the existing stacking validator. Keep individual parts selectable and place connectors by explicit endpoints from the same model or measured projection.

### Component ports and connections

Declare a local `ports` map in a component's parameters. Cylinder side ports use `surface: "side"`, `axial_fraction` from 0 at the base to 1 at the other end, and a model-space `direction` that determines the azimuth after projection into the cylinder's radial plane. Cylinder center ports use `surface: "base"` or `"end"`. The opening of a hollow shell has no center surface for an end port. A sphere-array port uses `site` and a model-space `direction` from that sphere's center to its surface.

Optionally add `components.connections`. Each entry supplies `id`, `from` and `to` in `Instance/port` form, `layer`, `stroke`, `stroke_width` and optional positive `lead` in model units (default 1). The compiler projects both surface points with the same camera and uses the outward directions to form the two Bézier handles. Endpoints and tangents regenerate with updated dimensions, positions and orientations. A connection is a single stroked path, available as `SCI_PATH_<id>`. Use its ID in the existing `occlusions` field when another object covers it. The compiler requires distinct endpoints and visible projected tangents. Check the route visually for obstacle clearance. Illustrator edits to one object act on that object and parametric reattachment happens when you regenerate from the scene.

In the delivery plan, use `cylinder_shell` or `sphere_array` and the matching catalog capability for whole instances. For a part that needs its own move or recolor contract, use its native path selector and its appropriate geometry. Every native leaf has a single delivery-plan owner, so use either the assembly selector or a partition of its leaves. `scale` checks uniform resizing about each selected root's center on the reopened copy. The probe restores bounds and checks that witnesses stayed in place. The standard verifier also checks native ownership, declared occlusions and protected colors.

The provided [water-treatment](../examples/specs/component_water.json), [materials-characterization](../examples/specs/component_materials.json) and [connected packed-bed diagram](../examples/specs/component_process.json) illustrate the components. Use `examples/render_artwork.py --delivery-plan` for a hash-bound receipt and the native instance and connection mapping. Add `--preview-scale 400` to export a 4× PNG. The [integration tests](../tests/test_component_appearance_connections.py) provide plan, occlusion and parameter-replay examples.

## Capability preflight

Write source observations before deciding how to draw. Run `& $py examples/verify_delivery.py recommend facts.json`; use the same list as `capability_facts` in Artwork for formal delivery. The tool tests the facts you provide against existing component restrictions. Infer physical geometry only where source evidence supports it.

```json
[
  {"id":"Sleeve","family":"shell","projection":"orthographic","section":"circle",
   "axis_and_dimensions":true,"evidence":"Section A and the accompanying dimensioned orthographic drawing."},
  {"id":"Sites","family":"spheres","projection":"orthographic","radii":[1.8,1.8],
   "known_nonintersecting_sites":true,"evidence":"Two equal-radius sites are specified in the lattice inset."},
  {"id":"Link","family":"connection","segments":1,"two_known_surface_ports":true,
   "visible_projected_tangents":true,"evidence":"Both named ports and the tangent directions are visible."}
]
```

Use `plan plan.json --scene scene.json` after constructing the Artwork. Reverse checks look for shell-like combinations, sets of six or more equal-radius circles (including flat fills), and endpoint attachment. A justified fallback can use `capability_assessments` in the scene with `id`, `capability`, a supported `reason_code` and source `evidence`. Use `planar_marks` for clearly documented two-dimensional marks such as sampling sites. For `polydisperse_radii`, confirm different sizes among actual circles in the same layer and group. `catalog --capability NAME` lists exclusions and examples. Cross-part scene occlusions absent from the edit plan are reported for review.

Closed native paths omit the repeated terminal anchor. Preserve a curved closing segment with the last outgoing and first incoming handles.
