# 按清单交付

在技能目录执行，ROOT 是已授权项目目录。清单和输出路径相对于 ROOT。先在副本上比对甲方原始清单。参见 [验收清单示例](../assets/delivery.example.json)。示例文件和摘要只适用于合成测试，不能复制到实际项目。

```sh
python -B scripts/deliver.py pack ROOT --mode acceptance --archive 交付资料.zip
python -B scripts/deliver.py verify ROOT --mode acceptance --archive 交付资料.zip --extract 复核目录
```

- ROOT/delivery.json 的 mode 取 acceptance 或 bid；items 按甲方顺序逐条写原始 number、name、kind（material 或 handover）、materials 数组。编号用字符串，保留前导零。每个 material 写唯一 source_id、项目相对路径 source、目标相对路径 target、实际 SHA-256 小写 sha256、evidence；可选 depends_on 为依赖文件 ID 数组，依赖相对位置不能变。交权类只给说明或回执，未盖章、待核或缺失的结论不包装为已签收。
- evidence 仅取 document 文档、plan 计划、synthetic 合成、measured 实测、instructions 交权说明、receipt 交权回执。先核内容和对象再分类。打包只取登记文件，不扫描目录补齐。先检查私密、宏、修订、内审文字、嵌入、路径和贴图；启发式筛查不是脱敏证明。
- acceptance 在包内附 index.html 导航和 SHA256SUMS；只用于履约资料，不可改名冒充投标文件。清单不完整时先记录缺口，不造占位件。文件名中的路径分隔符、禁止字符按甲方约定替换；原清单名称在 name 保留。路径或内容被拦截时查明原因，不规避检查。
- bid 使用同样命令，将模式换为 bid。必须先在 ROOT/delivery.json 登记最终清单，再执行 release.md 的基线、复核和签出。所有原件及摘要必须完整匹配签出白名单；包内仅列签出文件，不添加索引等额外文件。正式投标如要求专有格式或平台加密，由授权人在指定客户端操作，本工具不替代。
- 对方没有要求普通 ZIP 时，不用打包代替规定介质。无法验证的格式要记录阻断；核验通过仅证明当前命令重建的字节一致。签出后更新任何文件、命名或清单均须重新核查。归档和解压目标必须是不存在的新路径。不得在共享目录存放密钥、口令、无关身份证明或内审资料。

## 核验和重交

```sh
python -B scripts/deliver.py pack ROOT --mode bid --archive 正式投标.zip
python -B scripts/deliver.py verify ROOT --mode bid --archive 正式投标.zip --extract 本次解压核对
```

投标包只读取固定的 delivery.json，同一份清单字节必须与签出时一致。修改目标名、顺序、版本或附件后重新建立基线并复核签出。验收包可以指定其他清单文件，实际收件清单与录入条目仍需逐项对照。复验按原材料和清单重新构造并逐字节比较，保留原包，不用另一个压缩软件重新打包。

单个压缩类材料（含 Office 文档）当前仅展开一层，展开量上限为 128 MiB，不接收嵌套压缩件。OOXML 正文提取另有 100 MiB 展开限制。可在授权范围内将源代码以逐文件方式登记并保持目录依赖。超限或专有格式另走核准渠道。普通 ZIP 不提供加密保护，图片、特殊编码和二进制内容须另行核对。
