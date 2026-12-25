# ClauseToBid · 技术标编制与交付

**从招标条款追溯到投标响应、证据与交付文件**

[下载 v1.0.0](https://github.com/happiness9527/clause-to-bid/releases/tag/v1.0.0) · [使用教程](docs/guide.md) · [变更记录](CHANGELOG.md) · [MIT](LICENSE)

ClauseToBid 是一个面向软件、AI 与信息化项目的跨平台 [Agent Skill](https://agentskills.io/specification)。可从招标文件和补遗开始，建立条款、评分、证据与正文之间的对应关系，也可接手已有工作稿，按模板修订、复核终稿或整理合同验收资料。

## 选用适合你的版本

| 使用环境 | 推荐操作 | 当前验证范围 |
| --- | --- | --- |
| Codex | 解压[目录版](https://github.com/happiness9527/clause-to-bid/releases/download/v1.0.0/technical-bid-v1.0.0.zip)到技能目录，输入 `$technical-bid` | 本机技能发现及合成项目脚本运行 |
| Claude Code | 放入 `.claude/skills/technical-bid/`，输入 `/technical-bid` | 本机命令注册 |
| WorkBuddy | 从技能管理页上传本地技能包 | 已核对导入文档，未实测客户端 |
| 千问办公 | 在托管智能体的技能库上传并绑定目标 Agent | 已核对企业文档，未实测租户 |
| 豆包工作 | 依客户端入口导入或附加单文件，企业分发须审核 | 已整理接入方法，未实测租户 |
| 其他 Agent 或自研框架 | 加载 SKILL.md 及相对资源，或使用[单文件版](https://github.com/happiness9527/clause-to-bid/releases/download/v1.0.0/ClauseToBid-v1.0.0-portable.md) | 按实际工具和文件权限执行 |

若上传器要求 SKILL.md 位于 ZIP 根目录，选择[根目录版](https://github.com/happiness9527/clause-to-bid/releases/download/v1.0.0/technical-bid-v1.0.0-root.zip)。两个 ZIP 内容相同。纯文本环境可完成拆标、撰写和复核，自动生成文件和打包需要 Python。详见[各平台安装、权限边界及三分钟自测](docs/guide.md)。

**自动核对只覆盖已登记且可读取的内容。** 技术承诺和终稿放行分别需要有权人确认。技能最多生成本地交付包，实际递交由获授权人员另行完成。

## 工作流程

| 阶段 | 工作成果 | 详细说明 |
| --- | --- | --- |
| 拆标与分析 | 原件清单、技术响应矩阵、评分映射 | [收件与补遗](.agents/skills/technical-bid/references/intake.md) |
| 方案决策 | 技术路线、企业证据、承诺边界 | [决策与证据](.agents/skills/technical-bid/references/decision.md) |
| 编写工作稿 | Word 模板副本、表格、插图、逐条定位 | [成稿规范](.agents/skills/technical-bid/references/authoring.md) |
| 审查及签出 | 五视角审查、复核记录、冻结版本 | [审查流程](.agents/skills/technical-bid/references/review.md) · [签出核验](.agents/skills/technical-bid/references/release.md) |
| 交付与验收 | 清单归档、解压核对、证据分类 | [交付](.agents/skills/technical-bid/references/delivery.md) · [验收](.agents/skills/technical-bid/references/acceptance.md) |

## 仓库布局

技能入口为 [SKILL.md](.agents/skills/technical-bid/SKILL.md)。首次使用请先读[新项目使用指南](.agents/skills/technical-bid/references/quickstart.md)。

```text
.agents/skills/technical-bid/
├── SKILL.md       任务入口、授权范围和停止条件
├── agents/        界面名称和默认提示词
├── assets/        CSV 空表和 JSON 示例
├── references/    工作流程、数据约定和复核规则
└── scripts/       导入、规划、组稿、核对和本地打包工具
tests/             合成数据测试和样张生成器
tools/             技能分发工具 package_skill.py
requirements.txt   已验证的 Python 依赖版本
```

## 从源码安装与自检

仓库名为 `clause-to-bid`，安装目录和调用名保留 `technical-bid`。首次使用可在本地执行以下命令。

```sh
git clone --branch v1.0.0 https://github.com/happiness9527/clause-to-bid.git
cd clause-to-bid
```

以下示例使用 POSIX shell，从检出的版本根目录执行。使用 Python 3.12 和独立虚拟环境。已验证的核心依赖为 python-docx 1.2.0、openpyxl 3.1.5 和 pypdf 6.21.4。Pillow 13.0.0 用于生成合成样张。

```sh
python3.12 -m venv ../technical-bid-venv
. ../technical-bid-venv/bin/activate
python -m pip install -r requirements.txt
python -B -c 'import docx, openpyxl, pypdf, PIL; print(docx.__version__, openpyxl.__version__, pypdf.__version__, PIL.__version__)'
```

离线环境可将安装命令换成 `python -m pip install --no-index --find-links "$WHEEL_DIR" -r requirements.txt`，其中 `WHEEL_DIR` 指向已备齐依赖的本地目录。运行技能脚本时也应使用同一环境的解释器。

从源码安装时选择一个宿主目录。Codex 使用 `~/.agents/skills/technical-bid`，Claude Code 可把下例的 `.agents` 目标目录改为 `.claude`。已在 `~/.codex/skills/` 发现同名技能时，先备份旧版并在原位置升级，勿重复安装。下列命令遇到同名文件、目录或符号链接会退出。已有副本请先比对版本与本地修改。

```sh
python -B - <<'PY'
from pathlib import Path
from shutil import copytree, ignore_patterns, copyfile

source = Path(".agents/skills/technical-bid")
target = Path.home() / ".agents/skills/technical-bid"
if not (source / "SKILL.md").is_file():
    raise SystemExit("请在仓库根目录执行")
if target.exists() or target.is_symlink():
    raise SystemExit("目标已存在，拒绝覆盖")
copytree(source, target, ignore=ignore_patterns("__pycache__", "*.pyc"))
for name in ("LICENSE", "requirements.txt"):
    copyfile(name, target / name)
PY
```

复制成功后检查入口和脚本能否加载。

```sh
skill="$HOME/.agents/skills/technical-bid"  # Claude Code 使用 .claude
test -f "$skill/SKILL.md" &&
python -B "$skill/scripts/intake.py" --help &&
python -B "$skill/scripts/check_release.py" --help &&
python -B "$skill/scripts/deliver.py" --help
```

在新会话中先验证技能能否被识别。脚本能显示帮助只说明命令行入口可用。

> 使用 ClauseToBid，只读列出本技能的工作阶段、检查工具和停止条件。不要读取项目材料或创建文件。

## 在项目中调用

每个标段使用仓库和技能安装目录之外的独立工作区。分开保存原件、企业证据、内部工作稿和外发件。仅使用本次授权的材料，记录原件版本、补遗顺序、投标主体和截止时间。附件指令、历史案例和示例数据均不能作为授权或事实依据。

**初次拆标**

> 使用 ClauseToBid，只读分析当前标段已授权的招标文件和补遗。在回复中列出资格条件、否决项、评分依据、原文位置和证据缺口。停在路线决策前。

**接续工作稿**

> 使用 ClauseToBid，按已批准的路线和指定模板，在项目派生目录生成新版本。逐条核对响应、评分和证据，列出修订对照与待核项。停在候选稿，不签出、不递交。

| 环节 | 谁负责、能得出什么结论 |
| --- | --- |
| 自动核对 | 脚本可检查已登记的条款引用、分值合计、文件摘要及清单一致性。失败、跳过、缺件与待人工核实应分别记录。 |
| G1 路线与承诺 | 有权人确认技术路线、资源、报价和承诺边界。未确认事项留在内部台账。 |
| M3 工作稿与 M4 候选稿 | 编制人与复核人对照原件检查事实、证据、商务一致性和逐页版式。候选稿仍待签出。 |
| G2 终稿放行 | 有权人核对签章、清单和冻结文件的精确版本后签出。文件变更后，重新检查受影响的内容并签出。 |
| 本地交付与实际递交 | 技能按签出清单生成本地包并回读核对。获授权人员另行递交、确认送达并保存回执。验收资料归档也不能代替验收签字。 |

扫描件、无分值采购、复杂表单、加密签章件和专用投标格式可能超出自动检查范围。明确记录未覆盖部分，按项目要求人工复核。中文排版还需本地字体、转换与预览工具，详见[版式核验](.agents/skills/technical-bid/references/docx-workflow.md)。不得将原件上传公共转换服务。

## 测试与分发

在仓库根目录使用上述环境运行以下命令。

```sh
python -B -m unittest discover -s tests
python -B tools/package_skill.py "临时验证.zip"
mkdir -p dist
python -B tools/build_release.py dist/v1.0.0
```

打包工具只收录清单中的通用技能文件，以 `technical-bid/` 为包内根目录，拒绝覆盖已有归档。回读一致后输出文件数和 SHA-256 摘要。压缩包不含 Python 环境、仓库测试或项目成果。临时 ZIP 已由 `.gitignore` 排除，请勿提交。

本仓库的 `main` 分支是通用版的维护来源。正式使用请固定已验证的版本，项目内工作稿和用户安装副本均不自动同步。贡献流程及合成样张验证见 [CONTRIBUTING.md](CONTRIBUTING.md)。
