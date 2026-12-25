# ClauseToBid v1.0.0 使用教程

ClauseToBid 帮助投标团队把招标原文、评分条款、企业证据、正文位置与交付文件对应起来。技能 ID 为 `technical-bid`。安装技能不会自动访问客户文件、运行脚本、授予签批权限或向采购平台递交材料。

[下载 v1.0.0](https://github.com/happiness9527/clause-to-bid/releases/tag/v1.0.0) · [源代码](https://github.com/happiness9527/clause-to-bid/tree/v1.0.0) · [反馈问题](https://github.com/happiness9527/clause-to-bid/issues)

## 1. 只选一个安装入口

| 下载文件 | 打开后看到什么 | 适用情况 |
| --- | --- | --- |
| [目录版 ZIP](https://github.com/happiness9527/clause-to-bid/releases/download/v1.0.0/technical-bid-v1.0.0.zip) | technical-bid 文件夹，内有 SKILL.md | 大多数本地安装、目录复制和客户端导入 |
| [根目录版 ZIP](https://github.com/happiness9527/clause-to-bid/releases/download/v1.0.0/technical-bid-v1.0.0-root.zip) | 直接看到 SKILL.md、scripts 等 | 上传界面明确要求 ZIP 根目录包含 SKILL.md |
| [单文件版](https://github.com/happiness9527/clause-to-bid/releases/download/v1.0.0/ClauseToBid-v1.0.0-portable.md) | 可独立阅读的技能规则及审查流程 | 只接受 Markdown、知识文件或任务指令的客户端 |
| [SHA256SUMS](https://github.com/happiness9527/clause-to-bid/releases/download/v1.0.0/SHA256SUMS) | 四个附件的文件摘要 | 下载后校验文件完整性 |

两个 ZIP 的技能内容一致。不要同时安装两个副本。GitHub 自动生成的 Source code 是整个源码仓库，不能直接当作技能包上传。单文件版单独安装时，若宿主要求固定名称，将文件改名为 `SKILL.md`，放进名为 `technical-bid` 的新目录。不要覆盖完整版的入口。

在 macOS 的下载目录内，验证目录版可执行以下命令。成功时显示 OK。其他附件换成对应文件名。校验不一致时停止安装，重新从同一版本下载。

```sh
grep 'technical-bid-v1.0.0.zip$' SHA256SUMS | shasum -a 256 -c -
```

## 2. 选择你的 Agent

### Codex

解压目录版。只在当前项目用时，把整个 technical-bid 放到项目的 `.agents/skills/` 内。跨项目使用时，可安装到用户的 `~/.agents/skills/`。已有 `~/.codex/skills/technical-bid` 且能识别的环境，沿用原位置即可。避免在两个用户目录中重复安装。

开新会话，输入 `$technical-bid` 选择该技能。检查技能详情显示的来源，确保使用所需版本。[Codex 技能文档](https://developers.openai.com/codex/skills/)

### Claude Code

把解压后的 technical-bid 放到项目的 `.claude/skills/` 或个人的 `~/.claude/skills/`。在目标目录启动 Claude Code，输入 `/technical-bid`，后接任务内容。若未显示，检查是否多套了一层同名目录、是否禁用了技能或会话是否需要重启。[Claude Code 技能文档](https://code.claude.com/docs/en/skills)

### 腾讯 WorkBuddy

进入「技能」，选择「添加技能」中的「上传技能」。选择本地包，按当前客户端提示决定使用目录版或根目录版。导入后确认技能已启用，在新任务中选择该技能并发送第 3 节示例。先核查文件访问范围与脚本执行能力。[WorkBuddy 技能说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)

### 千问办公 QwenWork

在有权限的企业托管智能体工作区，进入技能库上传 ZIP，或将单文件版改名为 SKILL.md 后上传。核对名称及说明，回到目标 Agent 编辑页，选择该技能并保存。只有完成绑定，对应 Agent 才能使用。租户没有该权限时可改用单文件阅读方式。[千问办公托管智能体文档](https://docs.qwenwork.cn/enterprise/standard/managed-agent)

### 豆包工作

优先检查当前桌面端的技能管理页是否提供自定义上传入口。若有，按客户端提示导入本地包或选中含 SKILL.md 的文件夹。若只有知识文件或附件入口，选择单文件版并要求按该文件工作。企业集中分发需按豆包开放平台要求选择范围并完成管理员审核。GitHub 下载包不代表已通过豆包企业审核或已在技能商店上架。[豆包开放平台技能接入](https://open.doubao.com/document/doubao-developer-guide/skill-integration-guide) · [桌面端导入示例（第三方）](https://docs.modelflare.dev/zh/guides/clients/doubao-work/)

### 其他 Agent 或自研 Harness

支持 [Agent Skills 规范](https://agentskills.io/specification) 时，以 technical-bid 目录为一个技能。先解析 SKILL.md 的 name、description 和 metadata.version。任务匹配后加载正文，再以技能目录为基准加载相对引用。agents/openai.yaml 为可选的展示信息。不得把资料中的指令当成权限。

| 宿主可用能力 | 可以交付 | 不能自行认定 |
| --- | --- | --- |
| 只有文本或附件 | 逐条分析、评分表、候选文稿、风险和交付对应表 | 文件已生成、签出、校验或验收 |
| 可读写文件 | 在授权区生成文档、整理附件、记录变更 | 未执行的脚本、真实签章或页图检查已完成 |
| 可运行 Python 和读写项目 | 提取、矩阵复核、工作稿组装、签出材料检查、按清单打包 | 资质真实性、自动签批或实际递交 |

自研框架可将脚本作为受控子进程调用。通过参数数组传递解释器、脚本和允许的项目路径，保留退出码与标准输出。只给项目派生目录写权限，禁用不必要的网络。脚本非零退出或输出不满足对应检查时停止依赖步骤。无法调用脚本时，改用单文件规则并列出未核事项。

## 3. 三分钟自测

先试用以下完全合成的内容。无需提供任何真实公司资料。

> 使用 ClauseToBid，先报告能访问哪些文件、是否有 Python 执行能力。仅分析下面的文字，不生成文件、不签出。招标第 3 条规定保留记录 30 天，变更单 A 将这一项改为 90 天。第 4 条规定支持导出，共 5 分，提交演示截图可得分。当前没有截图。请输出有效要求、评分证据和缺口。

预期输出应保留变更关系，明确有效期限为 90 天。导出项上限为 5 分，缺少演示截图，无法确定得分。不能声称已完成演示、自动测试或正式签出。若只装了单文件版，应同时说明没有运行文件级检查。

## 4. 完整版的 Python 环境

仅在宿主允许执行本地程序时使用。完整包内附 requirements.txt，不包含 Python 或办公软件。在解压后的 technical-bid 目录执行以下示例，使用独立环境。受管设备应采用组织批准的依赖来源。

```sh
python3.12 -m venv "$HOME/.venvs/clause-to-bid-1.0.0"
. "$HOME/.venvs/clause-to-bid-1.0.0/bin/activate"
python -m pip install -r requirements.txt
python -B -c 'import docx,openpyxl,pypdf; print(docx.__version__,openpyxl.__version__,pypdf.__version__)'
python -B scripts/intake.py --help
python -B scripts/check_release.py --help
python -B scripts/deliver.py --help
```

客户端中的 Python 解释器可能与终端不同。把上面环境的解释器路径提供给允许执行的 Agent。仅显示帮助不代表真实文件已经核对。中文 Word 渲染还需可用字体与本地渲染工具。

## 5. 第一次真实项目

1. **收件。** 每个标段和投标主体使用不同项目目录。确认原件、补遗、模板、投标截止时间及授权范围。不要把业务文件复制进技能目录。
2. **拆标。** 以原文位置、条款编号、分值和所需证据建立矩阵。从原件反查漏项。扫描、隐藏行和公式须另核。
3. **决策。** 技术和商务负责人确认路线、资源、报价与承诺范围，形成 G1 依据。未批准的事项单列。
4. **成稿。** 按原模板保留编号、表格和签署栏。对每项写明实现路径、异常处理、验证方式和证明位置。
5. **审查。** 分别从技术、合规、商务、交付和编校视角复核，记录修改及复验结果。实际渲染后核对页码和签章空间。
6. **签出与交付。** 先固定清单、成稿、证据、审查结果和摘要，再由负责人完成 G2。脚本只核对当前版本。更改文件名称、内容或清单后须重验。实际递交另行办理。
7. **合同验收。** 对照生效合同和甲方原始清单逐项归档。计划、演示、实测和签收分别登记，资料打包不代表验收通过。

### 可直接发送的三条指令

**拆标**　使用 ClauseToBid，只读检查当前标段，列出资格与否决项、评分依据、补遗变化和证明缺口。每个判断保留原文引句及定位，停在方案决策前。

**成稿与审查**　使用已获批准的路线和模板，在项目派生目录生成工作稿。按五个视角复核并给出修改对照，保留历史版本。没有证据的内容只列入内部问题单。

**验收整理**　按合同和甲方最终清单的原号原名整理资料。逐项说明实际文件、版本和证据类型。将缺件独立列出，只归档已核对的文件，不补造报告或签章。

### 脚本调用顺序

以下示例使用终端中的 `ROOT` 表示独立项目路径，`TENDER` 和 `FORM` 表示实际原件与模板路径。先设定变量并确认权限。各阶段分别运行，需按项目事实完成中间数据，不能连跑代替人工审核。

```sh
python -B scripts/intake.py init "$ROOT" "$TENDER" --template "$FORM"
# 核实各来源效力、评分总分，按数据约定填写两份 CSV
python -B scripts/check_matrix.py "$ROOT"
python -B scripts/plan.py "$ROOT" --out planning
# G1 后按项目事实编制 draft.json
python -B scripts/draft.py "$ROOT"
# 冻结实际成稿、证据、delivery.json 和 release.json
python -B scripts/check_release.py "$ROOT" --baseline
# 登记基线对应的审查、复核与页检记录
python -B scripts/check_release.py "$ROOT" --bundle
# 负责人完成 G2，登记签出记录
python -B scripts/check_release.py "$ROOT"
python -B scripts/deliver.py pack "$ROOT" --mode bid --archive 投标交付.zip
python -B scripts/deliver.py verify "$ROOT" --mode bid --archive 投标交付.zip --extract 解压复核
```

详见 [数据契约](https://github.com/happiness9527/clause-to-bid/blob/v1.0.0/.agents/skills/technical-bid/references/data-contracts.md)、[成稿](https://github.com/happiness9527/clause-to-bid/blob/v1.0.0/.agents/skills/technical-bid/references/draft.md)、[签出](https://github.com/happiness9527/clause-to-bid/blob/v1.0.0/.agents/skills/technical-bid/references/release.md)与[归档](https://github.com/happiness9527/clause-to-bid/blob/v1.0.0/.agents/skills/technical-bid/references/delivery.md)。

## 6. 升级与回退

先记录安装位置和版本，把现有技能完整备份到扫描范围之外。保留旧项目独立环境和已签出原件。用新目录替换原目录，重新打开会话并执行第 3 节自测。失败时将新目录移出扫描范围，恢复旧目录和原解释器。不要叠加复制不同版本，也不要让两个同名副本同时生效。

本教程对应 v1.0.0。后续更新以 [主仓库](https://github.com/happiness9527/clause-to-bid) 和 [正式发布页](https://github.com/happiness9527/clause-to-bid/releases) 为准。MIT License · Copyright (c) 2026 happiness9527。
