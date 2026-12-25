# Mod 玩法指南

在本地候选的首页切到“玩法指南”，选择资料库，输入名称、别名或特征。详情页写明已收录的内容和引用，公开目录提供中英文正文。线上可用范围以[服务登记](https://rag.still-fantasy.com/v1/datasets)为准。

## 首批收录

2026-12-25 的候选包含以下四份独立整理的双语资料。一个词条的两种语言只计一次，来源数按逐条引文计，同一网页可能支持多项内容。

| 资料库 | 覆盖内容 | 词条 | 别名 | 引文 | 示例 |
|---|---|---:|---:|---:|---|
| 法环重铸 `reforged-guide` | 格挡、命运系统、首领武器等。社区资料保留自身修订日期 | 71 | 352 | 108 | 完美格挡 / Perfect Deflect |
| GRACEBORNE `graceborne-guide` | Alpha 阶段的武器、枪反和玩法。跨版信息按条目核对 | 51 | 176 | 149 | 捕人斧 / Man Catcher |
| Clever’s Moveset Modpack `clever-guide` | 26.2 招式包中的武器、战技、战灰与相关角色 | 62 | 201 | 132 | 银牙 / Silverfang |
| 艾尔登法环 × 鬼武者 `onimusha-guide` | 第 10 版的出身、武器、防具、护符、战技、敌人和设置 | 54 | 214 | 87 | 雷斩刀 / Raizan |

四份指南合计 238 条、943 个别名和 476 条来源标注，和 `player-v4` 的 14,034 个目录主条分库检索。指南使用独立中文译名，部分名称与第三方汉化可能不同。摘录覆盖范围取决于其引用的资料，作者公告和社区观察应分别核对。新发布、简中翻译与本站收录日期分别见[版本记录](MOD-VERSIONS.md)。正文引用见[公开页面](PUBLIC-PAGES.md)。

鬼武者的装备与玩法依据[作者发布记录](https://www.nexusmods.com/eldenring/mods/4757?tab=description)和 [Elden Ring × Onimusha Wiki 贡献者](https://eronimusha.wiki.gg/wiki/Changelog)整理。按已发布的第 10 版收录。社区资料标注 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)，每条指南保留引用页面与查询日期。中英文摘要独立撰写。

- 指南身份包含 `-guide` 后缀、独立版次和 `scope=excerpt`。它不继承原版物品、图标、掉落、数值或对照关系。完整 Mod 接入仍遵循[独立的数据集契约](../plans/DATASET-CONTRACT.md)。
- 搜索使用中英文标题、别名、全文和向量索引。问“银牙战技是什么”仍可找到武器正文。手动类别会限制结果。指南正文中的价格、数值和路线没有自动转换成精确筛选条件。
- 查不到时先核对所选资料库、别名和出处日期。没有记载某项属性只表示收录不足。不同 Mod 即使有同名物品，也不能互相提供数值证据。

## 整理新资料

每份指南使用单独的私有源目录。只写自行整理且用途明确的内容，记录可公开引用的地址、具体段落和修订信息。构建不联网。游戏资源、授权凭据、原始资料与生成包留在本地。

1. 在仓库根目录运行 `uv run python scripts/prepare_mod_guide.py schema` 查看 `manifest.json` 和 `entries.jsonl` 的字段类型与限制。
2. 每行一个 UTF-8 对象，包含唯一 `slug`、`kind`、`zh`、`en`、`aliases`、`summary_zh`、`summary_en`、`sources`。每个来源写公开 HTTPS 地址 `url`、章节或定位 `locator`、修订或查阅日期 `revision`。显式列出允许的主机名，避开含私有参数的地址。
3. 清单写 `format=mod-guide-v1`、`dataset`、`edition`、`captured_at`、`label`、`label_en`、`source_hosts`、`license` 和 `entries_sha256`。摘要按 JSONL 原始字节计算。逐项核对译名、版本、用途及来源后才能标记 `reviewed` 与 `uses` 中的 `local` 和 `display`。评测用 `purpose=evaluation`。单独核准的候选才用 `release`。
4. 为每次构建选择新的、已忽略的 `artifacts/rag/` 子目录。保留上一版目录，注册表、反馈、检查结果和独立核验文件分开放置。请勿向正在服务的目录写入数据。

## 构建与撤回演练

以下示例使用 PowerShell，变量为本机私有路径。先将原有三库及依赖复制到隔离目录 `$Tree`，将 v2 注册表的读取路径指向副本。每份指南的包路径为 `$Tree/<dataset>`。审核输入 `$Source`、核验文件 `$Pin` 和新注册表 `$Next` 均需在包外。基线、运行时清单、反馈和候选服务目录按[部署说明](../deployment-linux.md)隔离。脚本只生成新文件，不会切换运行中的服务。

```powershell
$tool = "scripts/prepare_mod_guide.py"
uv run python $tool inspect --source $Source
uv run python $tool build --source $Source --package $Package --vector-config $VectorConfig --runtime $Runtime
uv run python $tool check --source $Source --package $Package
```

`$VectorConfig` 是已验证的本地向量 JSON 配置，含 `candidate`、`protocol` 与 `chunk_schema_sha256`，`$Runtime` 指向匹配的 ONNX 运行时清单。省去两个向量参数可以离线检查词条和全文索引。登记候选时必须有完整的向量与结构化索引。逐项核对构建报告、来源和展示范围，再将获准的 `report_sha256` 作为 `$Approval`。不要从即将验证的文件自动推导核准值。

```powershell
uv run python $tool pin --source $Source --package $Package --approval $Approval --output $Pin
uv run python $tool stage --source $Source --package $Package --approval $Approval --registry $Current --runtime $Runtime --feedback $Feedback --output $Next
uv run python $tool withdraw --registry $Next --dataset $Dataset --output $Restored
```

- `pin` 将核准的两个数据库摘要、版次、目录总数和实际查找样例写到独立的核验文件。随包另存其摘要。导入多个库时，每次将上一步的候选注册表作为下一次输入，完整保留各版核验文件。
- `withdraw` 从指定注册表派生一份不含该指南的文件，原包目录保持不变。预检会拒绝未登记的读取目录。部分挂载时另用独立副本，仅放入目标组合及依赖，完整撤回可使用已验证的三库副本。若要升级同名指南，先撤回旧登记，再登记新目录。逐个撤回后，对比保留的发布身份、路径和反馈隔离，重启隔离实例检查旧链接与目录。
- `check_serving_tree.py`、`smoke_catalog_release.py`、`audit_player_catalog_repair.py` 需要为每份在选的指南各传一次 `--guide-pin`。未提供时仍按原有三库核验。四份均启用时校验 16 份读取投影，含重回巅峰依赖的 2 份原版基线投影。
- 版本跟踪、指南登记、运行服务各自独立。正式更新时按[上线与恢复](../deployment-linux.md)另行验证内存、模型绑定和回退。

定向回归可运行 `uv run python -m pytest -q tests/rag/ingest/test_mod_guide.py tests/rag/release/test_guide_tree.py tests/rag/interfaces/test_seo_publication.py tests/test_check_mod_versions.py`。
