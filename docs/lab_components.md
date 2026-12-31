# 科研装置组件与原生绘图

[选择输入和意图](input_modes.md) · [几何投影](artwork_geometry.md) · [交付契约](delivery_audit.md)

有尺寸和正投影约束时，用 `solid_geometry.Camera`、`component_geometry` 的壳体、球阵列与模型端口。只有装置示意图或混合视角时，[lab.py](../src/layout/lab.py) 用局部坐标生成标准 Artwork，复用已有径向高光、相机、遮挡、原生路径与验收。它不反推相机或内部管路。用 `verify_delivery.py catalog --capability lab_instruments` 查找组件。目录项表示可用建模工具，执行证据按实际绘制的路径、渐变、裁切和文字记录。

同一份 `items`、`ports` 和分组也可交给 `renderer.svg_renderer.render_artwork_svg(scene, path)`。用 `python -S examples/render_artwork.py examples/specs/component_process.json --output outputs/process.svg` 可直接生成水处理装置。末段已落在终点端口时，route 不会再次附加同一端点。SVG 本身保留裁切与独立渐变，导入第三方软件后需复核文字和字体。[兼容说明](svg_backend.md)

## 组合

```python
from layout import lab
items = []
rack = lab.Part(items, "Rack", 90, 160, .85)
a = lab.gas_bottle(rack, 120, 315, "#127596", "H₂", right_exit=True)
meter = lab.Part(items, "Meter", 480, 245, .9, mirror=True, slope=.5)
b = lab.controller(meter, "A", channels=1, sockets=True)["inputs"][0]
ports = {"rack/out": a, "meter/in": b}
lab.route(items, "Supply", ports, "rack/out", "meter/in", [], "#137994",
          tangent=(265, 60, b[0], 100))
scene = dict(width=540, height=450, items=items, ports=ports)
```

- 坐标单位为 pt，向下为正。`Part.at` 建立局部子装配，继承比例、镜像、字体、金属及面板色带。文字保持正读。`slope` 控制外壳退深斜率，不能旋转三维相机。
- 气瓶、阀门和表针可配尺寸、阀轮颜色、指针角度和出管侧。控制器可配通道数、间距、接座及散热槽。水浴支持液位和加热底座。反应器支持深度、催化床位置与端口高度。另有灯、电源、色谱仪和仪表窗口。布局见[两种迁移场景](../examples/lab_variants.py)。
- `route` 读取坐标或已投影的 `screen`。中间节点为端点或两控制点加端点，`tangent` 为末段两控制点。用同一条路径保留被遮挡部分，改变部件参数后重新构建路由。Illustrator 内手动拖动不会自动重连。已知两端三维表面与切线时优先使用已有 `component_connections`。
- `group_path` 从外到内，旧 `group` 字符串保持原子语义。堆叠在最低共同祖先处求序，冲突报错。跨仪器交错的软管可独立成组。一个裁切组指定一条未着色的闭合 `clipping` 路径，`lens_field` 保留完整颗粒。
- `label` 支持 `leading`、`paragraph_align` 和字符级 `runs`。显式上下标转成原生字号、基线，普通数字原样保留。换行按一个字符计数。一条语义标签一个点文本框。分子模板仅表示构型，不代表实测键长、动力学或反应证据。

## 局部编辑与投影边界

- 同一文档内相同类型、颜色、透明度和位置的渐变色标默认共享。直接编辑共享色标会改变所有引用对象。仅替换某一条路径的填充，或建模时给其渐变字典设置 `independent=True`，可保留独立色带。复用不合并路径、角度或径向焦点。镜像变换保持全局光源方向，确需连同材质镜像时显式传入 `180 - angle`。
- 气瓶标签须含可见文字。长标签建议用显式换行，组件按最长一行缩放，超过 13 个字符时提示检查可读性。单通道与多通道均要求间距在 (0, 132] 以内，总跨度不超过 132。反应器底板和侧壁共用斜率，出口高度不变，退深由侧壁和接管半径约束。修改参数后从返回端口重新布线。
- 未着色的裁切路径在单手执笔过程中只移动笔尖，最后照常提交原生路径并设置蒙版。SVG 复制绘制在全部波次完成后逐个拆除临时槽，保留源单元和层叠顺序。

## 从源码复现

在仓库根目录运行 `python examples/photoreactor/build.py outputs/reactor`，为场景、计划和出处记录选择新目录。使用 `python examples/render_artwork.py outputs/reactor/scene.json --backend svg --output outputs/reactor/drawing.svg` 检查独立渲染。原生交付可使用 `--backend illustrator`、新 AI 路径和 `--delivery-plan outputs/reactor/plan.json`。

[回归案例](../examples/photoreactor/input.json) 改绘自 García-Santos 等的图 1。作者、出处、改动及许可见[案例说明](../examples/photoreactor/README.md)。
