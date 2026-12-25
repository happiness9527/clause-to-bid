# M3/M4 正式投标前只读核对

本工具只核对已登记材料及人工记录的一致性。它不授予 G1、不代签、不生成成稿、不上传或递交。以下命令从技能目录运行，ROOT 替换为项目目录。使用带有 pypdf 的 Python，缺少解析器、文件不可读或数据异常时阻断。

```sh
python -B scripts/check_release.py ROOT --baseline
python -B scripts/check_release.py ROOT --bundle
python -B scripts/check_release.py ROOT

```

1. 参照 [示例](../assets/release.example.json) 准备 ROOT/release.json。填完材料和问题清单，第一步可保留 `"records": {}`。示例中的摘要占位符必须换成实际文件字节的 SHA-256 小写十六进制串。
2. `--baseline` 先校验 M2、响应、成稿、证据及问题清单，输出 `baseline`。把它写入每份独立人工记录，按下文登记文件路径及摘要。早期 G1 需有对当前版本的确认记录。
3. `--bundle` 核对签出前的所有记录，允许 `signoff` 暂为 `{}`。负责人核实后在签出记录中同时引用返回的 `baseline` 和 `bundle`，最后登记签出文件的实际摘要。
4. 无选项 CLI 与 `validate(root)` 均返回 `{"passed":true,"files":{"final/bid.docx":"…"},"errors":[]}` 形式的结果。失败返回 `passed=false`、`files={}` 和首个阻断原因，CLI 退出码为 1。有正式交付清单时校验结果另含 `delivery_sha256`，归档工具用它核对实际读取的清单字节。两个摘要命令成功均只输出摘要，不能用作通过凭据。

## 项目及追溯

- 使用 UTF-8 JSON，字段按示例给全，禁止重复键、空伪值及占位。所有文件须在 ROOT 内，按用途分别登记，禁止绝对路径、反斜杠、链接和 `..`。唯一例外是 M2 的 `inputs[].source`，优先用项目相对路径，也可用 ROOT 内的原生绝对路径。程序不扫描目录。
- 先检查路径，再调用同目录 `check_matrix.validate(root)`。沿用 [M2 契约](data-contracts.md) 的 `project.json`、`matrix` 和 `scoring_map`，缺省时读 analysis 下的技术响应矩阵和评分项映射。项目 ID 必须一致。project 与 release 必须同时登记一致的 company_id。正式核验前，无论新旧项目均需登记投标日 bid_date，逐份核实 inputs 中的 effect（effective 有效、reference 参考、superseded 已替代）。
- `deliverables` 只列最终 DOCX 或 PDF。每个文件都要有正文锚点。DOCX 必须另给 `render` 指向供逐页核验的 PDF。证据、渲染件与审查记录不进入返回的 `files`。
- 从 M2 原件摘要、`source_id/source_locator/source_quote` 追到 `clause_id`，再查同名 `responses` 键。每条必须给出具体 `strategy`、`kind`、`anchor`、`scores` 与 `evidence`。每条的 `scores` 键恰为该条全部评分 ID，无评分写 `{}`。复合评分涉及的各条分别核对，不能用总数替代。
- 每个条款和评分锚点都要给 `path, locator, quote`。DOCX 用正文含表格内的 M2 段落定位，如 `word/document.xml#p000001`，引文还须出现在渲染件中（忽略空白）。PDF 用 `page:1` 起算的实际页。引文须是该段或该页提取文本的连续子串。正文和渲染件含 TODO、待补、占位符等会阻断，不做 OCR。

## 来源效力和签署栏

- 先按 [收件规则](intake.md) 核对每份来源。有效招标文件和有效补遗都要有矩阵或评分引文。参考件、已整体废止或被局部替代的定位不得继续作要求依据。遇有 needs_confirmation 或 uncertain 时先完成事实复核，在新的矩阵版本更新分类和状态。
- 批注、未处理的正文修订、嵌入文件和页眉页脚的占位符会阻断。图片、字体、页码、隐藏文字、外链和模板表格仍需人工逐项看。旧版原件和整改前后记录保留在内部目录。
- 如甲方模板要求签署位置保留下划线，按实际情况在 project.json 顶层登记 `signature_fields` 数组。每项必须给出有效原模板、原段落、最终文件、最终段落及 PDF 物理页。例如

```json
{"source_id":"S002","source_locator":"word/document.xml#p000003","path":"final/bid.docx","locator":"word/document.xml#p000018","page":2}
```

原行须含签字、盖章等标识。DOCX 原文须相同，在指定 PDF 页须能唯一匹配完整一行，忽略空白。直接提交 PDF 时 locator 采用 page:2 等。此项只许可原位置的下划线。自造空行、价格空白、额外占位文字、页码错误都会阻断。扫描签章和复杂分行请交有权人按指定渠道复核，不更改原文规避检查。登记签署位置不代表已签章。

## 证据与问题

| 响应 kind | 核对条件 |
| --- | --- |
| fact | 至少引用一项 fact 事实证据 |
| planned | 至少一项 authorization 承诺授权或 decision 决策依据。实质项还须有 fact 支撑 |
| not_applicable | 仅允许无评分的 reference 条款，strategy 写明排除理由，仍给成稿引文，证据数组为空 |

证据 ID 必须双向对应 `clause_ids` 和响应引用。M2 的 `evidence_refs` 中以半角分号逐项列证据 ID。正式核验前将文字线索落实为项目证据 ID，所有 ID 必须同时在响应和证据索引中出现。合规排除的条款填“不涉及”。证据变更应在新版本记录原依据、替代理由和授权，并重做复核。每项核对项目、企业、文件摘要和闭区间 `valid_from` 至 `valid_until`，覆盖运行主机本地当天和 project.json 登记的 bid_date（投标日期，必填）。所有日期使用 YYYY-MM-DD。

`issues` 按问题 ID 登记发现角色 `role`、等级 `severity`（blocker、major、minor）、问题描述 `description` 和整改内容 `fix`。各级问题都要有逐项复核记录。无问题时 `issues`、`closures` 写 `{}`，五份审查记录仍须列出空 `issue_ids`。

## 独立记录文件

`records` 中各引用均为 `{"path":"review/g1.json","sha256":"…"}`。下表每个实际文件均为 JSON 对象，共有字段是 `stage, result, baseline, actor, date, detail`。actor 填责任人，detail 写具体审查依据、复核发现或签出说明。记录不可晚于当天，审查和页检不得早于 G1，复核不得早于相应审查，最终签出不得早于任一前序记录。

| 引用位置 | stage | result | 额外字段 |
| --- | --- | --- | --- |
| g1 | g1 | approved | 无 |
| reviews[角色] | review | reviewed | role 与键相同，issue_ids 列出本角色全部问题 |
| closures[问题ID] | recheck | closed | issue_id 与键相同，detail 说明整改后的复核结果 |
| pages[交付路径] | pages | verified | path 与键相同，observations 按实际页码逐页记录，例如 `{"1":"表头完整","2":"附录无截断"}` |
| signoff | signoff | signed | actor 为最终负责人，bundle 为前序记录摘要 |

五个角色固定为 technical 技术、business 商务、compliance 合规、delivery 交付、editorial 编校。页数由交付 PDF 或 DOCX 渲染 PDF 实际读取，页码从 1 连续到末页。

打包用的 delivery.json 必须先于基线登记；存在时也纳入散列冻结，基线阶段即校验交付件全集、摘要、目标名、依赖路径和材料内容，归档时再查一次。没有清单的材料复核结果不能用于打包。材料基线覆盖 release 中除 records 外的内容以及 M2 配置、原件、提取索引、两张 CSV、成稿、渲染件和证据的路径及文件摘要。改稿或更改材料后，原记录全部失效。bundle 覆盖除 signoff 外的前序引用及其摘要，替换记录后须重新签出。

人工仍须确认原文覆盖、引文与策略是否相符、证据真实性和授权范围、审查人身份、渲染件版本及逐页视觉质量。摘要只能发现相对登记值的变化，不能防止整套材料和记录被同时伪造。
