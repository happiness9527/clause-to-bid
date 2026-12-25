# M2 数据契约

`project.json` 登记 scope=M1_M2、stage、inputs（source_id、只读源路径、sha256、派生提取JSON相对路径），可引用公司资料根。阶段或批准字段不是人工审批。

派生资料建议存 `analysis/`，原件保持原位。`execution-log.md` 记录宿主、工具链、输入/输出版本、检查范围、缺口和授权边界。

## 可追溯提取

提取JSON包括源SHA-256、部件清单、段落records和未完全解析对象/关系提示。每条record有part、paragraph_id、locator、xml_path、text、style、table_path。locator（如word/document.xml#p000123）只在源hash匹配时有效，不代表页码。

范围包括正文和表格内段落、页眉页脚、文本框段落、脚注尾注、批注；不解释图片像素、嵌入文件内容、字段计算或宏。修订和字段存在须提示人工核对。

## 响应矩阵 CSV

UTF-8 BOM，字段：clause_id,source_id,source_locator,source_quote,requirement,mandatory_level,score_id,score_points,planned_section,evidence_refs,status,risk,confirmation_needed。

- clause_id：项目唯一ID。
- source_locator：固定段落locator，跨段落用分号列出。
- source_quote：至少一个可核验的原文片段，不用改写冒充原文。
- mandatory_level：substantive / scored / required / reference / uncertain，实质效力须原文支持。
- score_id：评分映射ID，可分号列多个；不擅自分摊复合项分值。
- planned_section：模板标题；若建议新增须明确不是已有章节。
- evidence_refs：分析时列已提供的证据，未知写“待提供”。终审前在新版本中逐项换成实际证据 ID 并用半角分号连接。证据替代和适用性变更保留原始记录，见 release.md。
- status：pending_response / needs_confirmation / out_of_scope_link / not_applicable，最后一项必须有理由；M2不使用complied/approved等已满足状态。
- confirmation_needed：具体事实/材料及责任角色。

`评分项映射.csv` 字段：score_id,category,source_id,source_locator,source_quote,item,points,clause_ids,planned_section,notes。category 区分 price / business / technical；project.json 登记 score_totals，供分值核对。包括技术和关联评分因素，区分资格/商务依赖。不能只检查已识别行就宣称零遗漏。

`scripts/check_matrix.py PROJECT_ROOT` 只读检查来源hash/mtime、从原件重新提取并对比保存索引、locator及原文引文、ID/状态、评分双向引用和分类分值。不会把CSV/JSON自报的hash当作正文真实的证明。校验结果仅证明本次索引与矩阵内部一致，不能判断摘要是否完整正确、能力证据是否充分、条款效力或投标符合性；这些仍需原文独立核对及人工确认。

## 报告与问题

报告区分事实、解释和待确认；列出覆盖范围、评分、实质性条款、技术要求、附件/模板、核对记录及停止边界。问题包含ID、来源、影响及需要谁提供什么。证据不足不阻止解析，但阻止把相应事实当已证实承诺。敏感内容不得进入通用模板、测试或Git。
