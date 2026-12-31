# Reproducing the checks · 复现验证

[Pen Mode 测试与已知限制](pen_mode.md) · [科研绘图诚信与期刊 AI 政策](journal_ai_policies.md)

验证结果只覆盖实际测试的技术范围。区分作者原始输入、参考依据、Agent 提议及脚本，按需在画布外保留未决项和人工复核记录。技术通过不能代替作者确认或投稿政策核查。

[Installation](../README.md#installation) · [安装](../README.zh-CN.md#安装) · [Desktop workflow](delivery_audit.md)

For macOS, see [Mac desktop tests](macos.md#validation). The commands below target Windows.

Run in PowerShell at the Skill root after installing requirements. Only maintainers running the tests need pytest. Use pytest for both function-based and unittest-style tests. The [Windows CI workflow](../.github/workflows/windows-offline.yml) creates an isolated runner for each interpreter.

在 Skill 根目录完成安装后运行。普通绘图无需安装 pytest。维护者用 pytest 统一收集函数式测试与 unittest 测试类。旧里程碑中的命令仅是当时的记录。

[科研装置回归](lab_components.md)覆盖双通道歧管、水浴与反应池两种构型，以及正式的十二光标绘制。区分 `--validate-only` 离线构建、真实桌面测试、保存副本验收与原始场景回执比对。若 Illustrator 26 在读取副本时返回 `PARM`，只读探针会记录局部重读或关闭副本后再检查一次。不会重放已提交的绘图或编辑步骤。重复失败必须查验回执中的错误。

[独立 SVG 与原生同源对照](svg_backend.md)包括无桌面运行、浏览器像素、文字框和矢量编辑器导入检查。[版本说明](../RELEASE_NOTES.zh-CN.md)列出验证范围。

## Offline · 离线

```powershell
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py -m pip install "pytest>=7,<9"
$env:ILLUSTRATOR_INTEGRATION = '0'
& $py -m pytest -q
```

Desktop skips are expected here. Record the actual counts, durations and environment. The test count can change across revisions.

离线运行会跳过桌面用例。请记录当前版本的实际数量、用时与运行环境。

## Projection replay

Windows and macOS use the same projection calculations. A scene with camera-based solids or components is compiled again when you run the full delivery check with `--scene`. Keep the original source JSON, AI, plan, receipt, project revision and Python environment together.

For the bundled water treatment example, point the verifier at the original geometry and the corresponding plan. In PowerShell use the following command from the checkout root. On macOS use the [equivalent shell commands](../macos_compatibility_report.md#reproduction-and-desktop-results).

```powershell
& $py examples/verify_delivery.py check outputs/water-mac/swarm.ai docs/examples/water.plan.json --scene examples/specs/component_process.json
```

This revision stabilizes vector lengths and dot products across the tested Python versions. Older builds can round a projected coordinate differently and report a `compiled_sha256` mismatch even when the previews look the same. First check the source, plan and AI. Recheck an archived result with its original checkout and runtime. Keep the old receipt. If a new delivery is needed, render and verify in a fresh directory. See [the tested combinations](../macos_compatibility_report.md#checking-an-existing-delivery-in-a-different-environment).

Windows 与 macOS 共用投影计算。复验立体图时请用最初的场景文件，并保留项目版本和 Python 环境记录。遇到旧图的投影校验值不一致时，先核对源文件、计划和 AI，再用生成时的项目和环境复验。需要重新交付时另用新目录，保留旧回执。

## Illustrator desktop · 实机

Save your work, finish first launch and use the interactive Windows desktop. Leave Illustrator idle while the tests run. Use a new folder for each cursor smoke test.

先保存用户文档并处理首次启动弹窗。请在交互桌面运行，测试期间不要切换或操作图稿。每次多光标冒烟测试使用新目录。

```powershell
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py examples/hello_illustrator.py --connect-only
$env:ILLUSTRATOR_INTEGRATION = '1'
try {
    & $py -m pytest -q
    if ($LASTEXITCODE) { throw "Desktop tests failed" }
} finally {
    $env:ILLUSTRATOR_INTEGRATION = '0'
}
& $py examples/swarm_draw.py --scene-json examples/specs/projected_solids.json --output-dir outputs/swarm_release_check --cursors 4 --duration 5 --start-delay 1
```

Before tagging, check Windows CI for the exact commit, account for every skip and require the full desktop run without skips. Inspect `swarm.ai`, `final.png` and the `complete` status in `process.json`. Record the commit, Python and Illustrator versions, warnings and outcomes.

发布前检查对应提交的 Windows CI，实机全量测试应无跳过。核对多光标生成的 AI、PNG 和过程记录，记录提交、宿主版本、警告与结果。

## Water example · 水处理示例

Run the [paired tutorial](../README.md#verify-a-saved-figure) or [中文教程](../README.zh-CN.md#验收保存后的图稿). Use the original input, including after a swarm run. Each formal job needs a separate folder. The bundled plan is input, never a pre-filled passing receipt.

| Observation / 核对项 | Expected for the included fixture / 本例预期 |
| --- | --- |
| Coverage / 覆盖 | 18 parts, 37 mapped leaves, no unmapped artwork |
| Native probes / 原生探针 | 18 moves, 8 text edits, 4 scales, 4 recolors, 6 visibility changes |
| Scientific labels / 科研标签 | All 8 original strings protected, including `Adsorption column` |
| Detail / 局部 | Two anchors on the pipe. Hide both coupling shapes, then restore them. |

**Negative control / 反例** · After a pass, run the following in the same PowerShell session. It deliberately supplies a different scene to a read-only check. Expect exit 1. The existing AI and receipt remain untouched.

通过后，在同一终端执行以下命令。故意传入错误场景，预期退出码为 1。原文件和回执不变。

```powershell
& $py examples/verify_delivery.py check $ai $plan --scene examples/specs/component_water.json
```

For a second control, duplicate the water scene, change only `Adsorption column` to `Absorption column` and repeat the paired tutorial in a fresh output folder with the original plan. A passing delivery would be a defect. An editable label can be changed during a probe and restored, but its saved scientific content must match the plan.

第二个反例可复制水处理场景，仅将吸附的英文改为吸收，保持原计划不变，在全新目录重复验收。此时不得判为通过。文字可以试改并恢复，保存时原文仍受保护。

### Figure provenance · 图示来源

The three water PNGs in [examples](examples/) come from the project's [conceptual diagram](../examples/specs/component_process.json) rendered in Illustrator 26.3.1. The full preview uses 200% export. The details use the same area at 400% with two visibility states. They contain no paper figures or measured data. The [SOC case](../examples/soc_graphical_abstract/README.md) documents its separate provenance and approximations. Public examples do not extend rights to third-party material.

水处理全图及两张局部图来自本项目概念场景的实机导出。全图导出比例为 200%，两张局部图使用同一区域、400% 比例和不同可见状态。示意图未使用论文图片或实测数据。SOC 来源和近似范围另见案例说明。

## pywin32

If an Anaconda-based v0.5.0 environment reports a DLL import error for `win32gui` or `win32api`, check which runtime is loaded. Launch the same multi-cursor example with the environment's `pywintypes` loaded first. Keep the output folder new. Leave the system DLLs and global PATH alone.

如果基于 Anaconda 的虚拟环境出现上述错误，可以在同一进程先加载虚拟环境的 pywintypes，再启动多光标示例。第一条命令显示运行库位置。无需复制系统 DLL 或改全局 PATH。

```powershell
& $py -c "import pywintypes, win32api, win32gui; print(pywintypes.__file__)"
& $py -c "import pywintypes, sys; sys.path.insert(0, 'examples'); import swarm_draw; sys.exit(swarm_draw.main())" --scene-json examples/specs/projected_solids.json --output-dir outputs/swarm_dll --cursors 4 --duration 5 --start-delay 1
```
