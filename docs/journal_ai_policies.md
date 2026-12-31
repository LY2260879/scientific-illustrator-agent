# 科研绘图诚信与期刊 AI 政策参考

[科研绘图知识库](knowledge/README.md) · [Skill 工作流](../SKILL.md#scientific-integrity-and-publication) · [文件技术验收](delivery_audit.md) · [逐图版记录](#执行和复核记录)

> AI assists the drawing process, while scientists retain full control over scientific content.

**最近一次核查尝试为 2026-12-20。** 下表和各条目均采用此日期。对未能读取的页面，该日期仅表示尝试访问的时间。个案日期、历史资料年份另列。适用对象为准备投稿的作者，范围限于所列期刊、出版机构、图件用途和可查条款。本页不提供合规保证，不代表编辑部批准，也不改变 [v0.6.0 研发计划](design_architecture.md)。

## 如何使用

先确定目标期刊、稿件类型和每个图版的用途，再按制作步骤记录人和工具的实际贡献。逐项核查期刊作者须知、出版商政策、图像完整性规范及图文摘要或封面征稿说明。**披露不能解除禁令，技术验收不能代替科学审核。** 投稿前重查原文。换刊、改变用途或修改制作方法时重新核查。

- **已核**表示读到了所列官方政策，结论限于明确覆盖的事项。**局部**表示仅有特定期刊、公告、社论或个案的一手证据。**待核**表示未能核实现行官方条款，旧资料仅供定位。
- **未明**表示已读材料没有单独确认该用途。**待核**和**未明**均不能当作许可或禁令。总则仍可能适用。条款冲突、版本不清、链接失效或例外需审批时，列出疑点，请作者向编辑部书面确认并保存答复。
- 已确认禁止某操作时，不用该操作制作目标投稿图。需要事先许可时先核对许可范围。政策不明时可以整理作者已有资料、列出待核事项，不把结果标成可投稿。内部草稿无需预设投稿期刊。

## 两个需要分开记录的维度

| 图件用途 | 识别及核对重点 |
| --- | --- |
| 说明性示意图 | 机制、装置、流程和概念关系。逐项核对标签、方向、分支及证据，避免把假设画成事实、相关性画成因果。 |
| 数据可视化 | 由数据及计算过程产生的曲线、统计图、热图等。保留原始数据版本、变换、绘图脚本、轴尺度、单位、误差及色标。截图估读值不得冒充原始测量值。 |
| 原始实验图像 | 显微、凝胶、电镜、临床影像及遥感观测等直接证据。保留原始文件和元数据。不得生成、补绘、移除或美化证据。研究方法中的模型输出单独标明来源、处理和验证，不冒充原图。 |
| 图文摘要 | Graphical Abstract、TOC 图等。核对栏目专门规定、授权和披露位置。正文允许的元素移入摘要时重查。 |
| 期刊封面 | 核对征稿要求、编辑及出版商预先许可、素材授权和署名。区分装饰元素与实证内容。 |

一张图可同时有多种用途。例如图文摘要嵌入显微图时，同时核对摘要规则和原始证据规则，按面板保留来源。图件分类不代表本项目有对应的图像处理能力。

| 实际参与方式 | 建议记录的证据 |
| --- | --- |
| 人工定义内容 | 科研人员给出的数据、草图、标签、关系、比例及确认版本。单独标注来自第三方参考图的内容和授权。 |
| 确定性程序化渲染 | 由既定规范经 Python、JSX、COM 等绘制。保留输入、参数、代码来源和版本。核对规范、脚本和素材是否有上游 AI 参与。 |
| AI 辅助布局或转写 | 记录模型如何从作者材料提取文字、安排版式、重建几何、编写 JSON 或绘图代码，以及人工校对的差异。分别核查代码和图件条款。 |
| AI 自主生成内容 | 记录模型提出或生成的构图、图标、文字和关系，区分候选、采用与弃用。不得自行生成科学事实、数据、参考文献或结论。无证据的解释标为待核实。 |

上述方式可在同一任务中并存。作者给草图、Agent 写 FigureSpec、Illustrator 渲染属于三个不同环节。辅助绘图与创意绘图是工作方式，不是期刊许可类别。**禁止通过矢量化、描摹、重绘、转码、人工修改或删改记录隐瞒生成式 AI 的实际参与。** 原生可编辑的 `.ai` 文件只能说明交付格式。

## 12 家期刊及出版机构速查

各格讨论 AI 参与对应图件的情形。表中“有条件”须结合下文的证据、披露及例外阅读。“总则”只表示有覆盖多种内容的规则，不表示已获单项许可。

| 对象与核查状态 | 说明性示意图 | 数据可视化 | 原始实验图像 | 图文摘要 / TOC | 期刊封面 |
| --- | --- | --- | --- | --- | --- |
| Nature Portfolio · 已核 | 有条件，须有来源 | 有条件，须可复核 | 须守图像完整性规范 | 专项未明 | 专项未明 |
| Science / AAAS · 待核 | 待核 | 待核 | 待核 | 待核 | 待核 |
| PNAS · 局部 | 禁用 AI 创建图形¹ | 脚本边界待核¹ | 创建受限¹ | 专项待核 | 专项待核 |
| ACS · 局部 | 有披露要求² | 许可待核 | 许可待核 | 待核，见个案 | 待核 |
| Copernicus · 已核 ACP、GMD | 允许并声明 | 未明 | 未明 | 未明 | 未明 |
| Elsevier · 已核 | 有条件 | 须数据直出且可复现 | 禁止生成或修改原始证据 | 禁用通用生成式 AI | 须事先许可 |
| RSC · 待核 | 待核 | 待核 | 待核 | 待核 | 待核 |
| AGU · 待核 | 待核 | 待核 | 待核 | 待核 | 待核 |
| IEEE · 已核 | 生成内容须披露 | 图及代码受披露总则约束 | 披露总则，许可未明 | 专项未明 | 专项未明 |
| Wiley · 已核 | 有条件 | 有条件 | 禁止生成、修改或增强证据图像 | 专项未明 | 专项未明 |
| OUP · 局部 | 披露示例² | 图和代码披露示例² | 许可待核 | 待核 | 待核 |
| BMJ · 已核 | 披露并由编辑评估 | 同左 | 同左，另核图像规范 | 专项未明 | 专项未明 |

¹ PNAS 依据撤稿声明中引用的规则，含研究对象例外。不得把未细分的图件视为豁免。

² 仅在下列具体期刊材料中核实。不能推广至同一出版商旗下全部期刊。

## 来源、适用范围与披露

### Nature Portfolio

[期刊 AI 总则](https://www.nature.com/nature-portfolio/editorial-policies/ai)链接至 Springer Nature 的[稿件准备政策](https://www.springernature.com/gp/policies/editorial-policies/ai-manuscript-preparation)和[研究实践政策](https://www.springernature.com/gp/policies/editorial-policies/using-ai-in-research)。同时检查[图像完整性规范](https://www.nature.com/nature-portfolio/editorial-policies/image-integrity)。

- 可独立核查且归属清楚的数据、作者自拟材料、计算输出或经作者验证的代码所产生的图件可有条件考虑。须人工验证处理和代码，准确呈现证据并满足版权要求。不得仅凭文字提示生成无可验证依据的视觉内容，或将合成结果冒充实测。
- 非生成式机器学习分析或增强已有图像须可归因、不失真并披露以供编辑评估。生命科学稿件的凝胶和 Western blot 另有未处理原图提交要求。这不授予生成式修补原图的许可。
- 在稿件 AI 声明中写明系统或模型、目的和参与程度，在相应图注或图例具体披露。按所投期刊再查专门要求。

### Science / AAAS

[Science Journals Editorial Policies](https://www.science.org/content/page/science-journals-editorial-policies)及[政策变更说明](https://www.science.org/content/blog-post/change-policy-use-generative-ai-and-large-language-models)本次均未能读取。**现行要求待核。** [2023 年 KJR 对照表](https://pmc.ncbi.nlm.nih.gov/articles/PMC10400373/)曾引述未经编辑明确许可不得采用相关工具生成的图形、图像等。该引文可能已过期。投稿前核查具体刊物的限制、编辑许可、代码范围、投稿信及正文披露位置，不凭旧引文批准或拒绝某种流程。

### PNAS

[2026-07-06 编辑部撤稿声明全文](https://pmc.ncbi.nlm.nih.gov/articles/PMC13367832/) · [声明 DOI](https://doi.org/10.1073/pnas.2621866123) · [期刊政策入口，当前正文待核](https://www.pnas.org/author-center/editorial-and-journal-policies)。

- 声明确认作者用 Copilot 将 PMID 转成参考文献后未核实，并使用生成式 AI 创建图 1。声明引用的政策要求作者全面核查输出，禁止用 AI 工具创建图像或图形，除非该软件本身是研究对象。
- 声明未给出通用编辑特批例外，也未单独判定 AI 编写绘图脚本、单纯排版或重绘的适用性。投稿前复核现行政策、具体图类和披露位置。不得用披露代替禁令或以程序化渲染推定豁免。

### ACS Publications

[ACS 2026-06-22 更新公告](https://axial.acs.org/publishing/acs-refreshes-its-guidelines-to-the-ethical-publication-of-chemical-research)确认修订涉及图件与 AI。[JACS Au 编辑部问答](https://pmc.ncbi.nlm.nih.gov/articles/PMC12848719/)要求投稿时披露在研究、生成文字或图件中的 AI 使用。其链接的 [ACS AI 细则](https://researcher-resources.acs.org/publish/aipolicy)和[伦理指南](https://researcher-resources.acs.org/publish/ethical_guidelines)本次未取到正文，链接可能已迁移。

[2026 年 JCIM 文章致谢](https://pmc.ncbi.nlm.nih.gov/articles/PMC13715480/)披露曾用 ChatGPT 和 Codex 制作部分 TOC 图。单篇文章不能证明一般许可，也不能说明具体用法、审批或政策版本。**ACS 全刊 TOC 禁令、封面例外、正文示意图许可和图注位置均待核。** 投 ES&T 等刊须另查当期作者指南。

### Copernicus Publications

已逐页核对 [Atmospheric Chemistry and Physics (ACP)](https://www.atmospheric-chemistry-and-physics.net/policies/ai_policy.html) 和 [Geoscientific Model Development (GMD)](https://www.geoscientific-model-development.net/policies/ai_policy.html) 的作者义务，仅适用于这两份已查文本。

- 允许生成插画和示意图，须在方法或致谢中注明具体工具、目的、程度，并在稿件注册时确认已声明。语法、标点等辅助性校对例外不能套用到作图。
- 不得使用生成式 AI 生成正文或科学解释，不得包含虚构或不可核验的数据。示意图许可不自动涵盖其他图类、科学解释或全部 Copernicus 期刊。

### Elsevier

[期刊 AI 政策及 FAQ](https://www.elsevier.com/about/policies-and-standards/generative-ai-policies-for-journals)按用途区分。投稿前另查具体期刊的 Guide for Authors。稿件准备中需披露的用途在参考文献前单列声明，说明工具、目的和作者监督。研究方法中的使用另外按可复现标准报告。

| 用途 | 明确要求 |
| --- | --- |
| 说明性示意图 | 可辅助制作流程图、概念图等。作者核对准确性及原创性，逐图注明工具、版本、用途，并在全文 AI 声明中披露。 |
| 数据可视化 | 仅限直接源于数据、方法可复现的图。方法中写明流程、工具或模型、版本和开发者等。禁止编造结果、改造底层数据或输出失真图件。 |
| 原始实验图像 | 禁用 AI 生成或改动原始证据。作为研究方法的 AI 成像、分析等单独处理，方法中说明可复现流程，不得据此润饰结果。 |
| 图文摘要 | FAQ 禁用通用生成式 AI 工具制作。使用具备出版许可的专业工具，并在图注注明。由通用模型设计再经 Illustrator 绘制，不能仅凭渲染器认定可用。 |
| 封面或装饰性图稿 | 投稿前须获期刊编辑和出版商双方许可，取得第三方材料所需授权并正确署名。 |

### Royal Society of Chemistry (RSC)

[出版伦理入口，待核](https://www.rsc.org/journals-books-databases/author-and-reviewer-hub/ethics-responsibilities/)本次未能读取，路径可能已变更。[BMJ 2024 年调查](https://pmc.ncbi.nlm.nih.gov/articles/PMC10828852/)在 2023 年采集的部分 RSC 期刊记录中涉及致谢披露，无法确认现行图件条款。**待核**事项包括非数据示意图是否允许、数据图和原图限制、TOC 与封面例外，以及投稿信、方法、致谢和图注是否分别适用。不得把“四处同时披露”写成已证实的统一规则。

### American Geophysical Union (AGU)

[AGU 作者政策入口，待核](https://www.agu.org/publications/authors/policies)本次未能读取。GRL、JGR 等期刊的五类图件、AI 代码或布局许可、例外和披露位置均须查目标刊及 AGU 的现行说明。不要从 Wiley 通则直接推定 AGU 已许可。另查到的 [Eos 投稿说明](https://eos.org/submit)明确限制用 AI 撰写提案或文章，适用范围为 Eos，不能转作 AGU 学术期刊的图件政策。

### IEEE

[IEEE Author Center 期刊投稿政策](https://journals.ieeeauthorcenter.ieee.org/become-an-ieee-journal-author/publishing-ethics/guidelines-and-policies/submission-and-peer-review-policies/)的 *Guidelines for Artificial Intelligence (AI)-Generated Content* 覆盖文章中的文本、图、图像和代码等。

- 在致谢中指出 AI 系统、具体涉及的部分和生成程度。生成的图和代码分别核查。内部用过但未作为文章内容提交的脚本是否适用须另查。
- 通常的编辑和语法改进一般无需强制披露，仍建议说明。不得直接把绘图归入这一例外。此处是披露规则，未据此确认五类图件都获准使用。

### Wiley

[出版伦理指南](https://authors.wiley.com/ethics-guidelines/index.html) · [作者 AI 指南中的披露和图件问答](https://www.wiley.com/publishing/article/ai-guidelines)。最终判断由具体期刊编辑或政策负责人作出。

- 可基于研究者数据制作可视化，也可生成或编辑研究示意图。作者须核验准确性、权利和许可。不得生成、修改或增强作为证据的图像，不允许 AI 修饰研究照片。照片作为研究方法的分析可在方法中说明所用软件和流程。
- 投稿时披露。出现在稿件中的 AI 生成或编辑的视觉内容在图注中说明工具及版本、使用时间、工具作用、作者指导及复核。科研方法用途另在方法中说明。
- 指南区分未采用的构思探索和进入成稿的元素，并列举完全用常规软件重新创作的探索情形。保留真实过程，按实际采用程度判断。不得将沿用 AI 构图的描摹、转绘或局部修改直接称为独立重创。

### Oxford University Press (OUP)

[OUP 期刊伦理页，待核](https://academic.oup.com/pages/for-authors/journals/preparing-and-submitting-your-manuscript/ethics)本次未能读取。[Environmental Epigenetics 2024 年社论](https://pmc.ncbi.nlm.nih.gov/articles/PMC11317365/)所载该刊规则要求在投稿信及稿件方法或致谢中披露包括生成图像、写代码、处理数据等 AI 用途，AI 不具备作者资格。**属单刊历史材料**，不能据此认定 OUP 现行统一许可、禁令、例外或披露位置。另核所投期刊五类图件条款，勿套用图书政策。

### BMJ

[BMJ Author Hub 的 AI use](https://authors.bmj.com/policies/ai-use/)覆盖 BMJ 期刊各种投稿内容，包括摘要、数据、图表、照片与其他图像。编辑评估用途是否适当，披露不足或使用情形不当可能导致拒稿或发表后处理。

- 在书面材料的贡献者部分说明技术名称、原因及任务。研究中使用时在方法中详述。尽所知披露与投稿有关的支撑工作及关键引用来源的 AI 使用，可补充输入、输出和人工复核摘要。
- 不接受 AI 署名。人类作者对准确性、归属和避免抄袭负责。该页并未给出五类图件逐项豁免。医学影像另查患者同意、去标识化及图像完整性要求。

## 执行和复核记录

这些政策是按场景检索的知识。仅在特定投稿、复用、披露要求或实质性风险出现时检查适用项。常规绘制、SVG 导入、多光标和[单手执笔](pen_mode.md)本身不触发专项核查。未经用户明确授权不将记录、声明、DOI 或水印写入画布，强制披露先协商呈现位置。演示中的手形、临时描边和视频属于展示步骤。另行记录谁决定了内容、构图、路径和颜色，是否采用了生成式 AI 提议以及如何生成脚本。不要把演示画面作为人工执笔或独立创作的证据。

以下是项目的人工核查建议，供 [Skill](../SKILL.md) 与[交付验收](delivery_audit.md)配合使用。现有 CLI 没有期刊合规判定功能。普通绘图按需简记。投稿任务可将以下信息随版本保存在本地，不把机密资料、未经授权的原图或患者信息上传至外部工具或公开仓库。

| 记录项 | 填写内容 |
| --- | --- |
| 适用范围 | 期刊、文章类型、图号及面板、用途、版本、预定提交日期 |
| 证据和权利 | 作者输入及版本、可核实来源、许可与署名、引用原文及支持的论断。即使只做格式转换，也要逐条核对书目信息和标识符 |
| 制作过程 | 按步骤记录工具、可确认的模型和版本、日期、输入输出、人工与 AI 分工、采用与弃用内容、规范和几何参数、编辑记录 |
| 期刊核查 | 当前官方 URL、核查日期、适用条文、禁止事项、许可条件及证据、披露位置、冲突与待询问题 |
| 分开记录结论 | 文件技术验收结果、科研人员确认的具体版本和未决项、政策核查状态与待办。科学内容变化后重新确认 |

只根据真实记录拟写披露，不预填“完全人工绘制”“未使用生成式 AI”“已由作者逐项核验”或未能确认的工具版本。作者承担最终责任。无法确认的事项标为待核实。

**例**　作者给出装置草图和流向，Agent 生成布局及 JSX，Illustrator 输出可编辑矢量图。可记录“作者提供装置和流向。使用［工具和版本］将草图转写为布局与绘图脚本，经 Illustrator 渲染。［人工复核范围及结果，待作者填写］”。若箭头方向不清，保留疑点。即使文件验收通过，也不替作者确认流向或声称符合期刊政策。
