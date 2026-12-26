# Mod 玩法指南

打开[首页](https://rag.still-fantasy.com/ui/)，在顶栏勾选一份或多份资料库，点“应用”，输入名称、别名或特征。详情页列出说明与引用。[线上登记](https://rag.still-fantasy.com/v1/datasets)决定可选范围。

## v0.8.0 收录范围

[七份独立图鉴](../project/CURRENT-STATE.md)收录 3,574 条，922 条配有图标。其中重铸和鬼武者的 843 条配图来自社区 Wiki 独立文件，Clever 与黑夜时代的 79 条配图来自菜单图集。无对应图标时保留文字，不使用实机画面或视频封面。

图鉴条目以整理、翻译和结构化为主，来源包括作者说明、社区 Wiki 和本地资料。引用来源表示可追溯。核对时请检查原文和对应版本。以下七库规模和关联统计仅供旧版复验。

## v0.7.0 七库收录范围

v0.7.0包含以下四份独立整理的双语资料。每条只计一次，别名按条目累加，来源按逐条标注计。同一网页可能支持多条摘录。每份指南的版次与上游发布记录见[版本核对](MOD-VERSIONS.md#独立玩法指南)。

| 资料库 | 覆盖内容 | 词条 | 别名 | 引文 | 示例 |
|---|---|---:|---:|---:|---|
| 法环重铸 `reforged-guide` | 格挡、命运系统、首领武器等。社区资料保留自身修订日期 | 71 | 352 | 108 | 完美格挡 / Perfect Deflect |
| GRACEBORNE `graceborne-guide` | Alpha 阶段的武器、枪反和玩法。跨版信息按条目核对 | 51 | 176 | 149 | 捕人斧 / Man Catcher |
| Clever’s Moveset Modpack `clever-guide` | 26.2 招式包中的武器、战技、战灰与相关角色 | 62 | 218 | 132 | 银牙 / Silverfang |
| 艾尔登法环 × 鬼武者 `onimusha-guide` | 第 10 版的出身、武器、防具、护符、战技、敌人和设置 | 54 | 214 | 87 | 雷斩刀 / Raizan |

四份指南合计 **238 条、960 个别名和 476 条来源标注**。加上 `player-v5` 原有三库的 14,034 个目录主条，七库共 14,272 个主条，按库检索。指南使用独立中文译名，部分名称与第三方汉化可能不同。摘录覆盖范围取决于其引用的资料，作者公告和社区观察应分别核对。

鬼武者的装备与玩法依据[作者发布记录](https://www.nexusmods.com/eldenring/mods/4757?tab=description)和 [Elden Ring × Onimusha Wiki 贡献者](https://eronimusha.wiki.gg/wiki/Changelog)整理。按已发布的第 10 版收录。社区资料标注 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)，每条指南保留引用页面与查询日期。中英文摘要独立撰写。

- 指南身份包含 `-guide` 后缀、独立版次和 `scope=excerpt`。它不继承原版物品、图标、掉落、数值或对照关系。完整 Mod 接入仍遵循[独立的数据集契约](../plans/DATASET-CONTRACT.md)。
- 搜索使用中英文标题、别名、全文和向量索引。问“银牙战技是什么”仍可找到武器正文。手动类别会限制结果。指南正文中的价格、数值和路线没有自动转换成精确筛选条件。
- 查不到时先核对所选资料库、别名和出处日期。没有记载某项属性只表示收录不足。不同 Mod 即使有同名物品，也不能互相提供数值证据。

## 从一条指南查到另一条

四份指南共 **107 条已审核关联**，涉及 133 个词条。每条关联按记录方向计一次，在两端都能查看原句，有适用范围时一并显示。104 条仅供延伸阅读，只有 3 条能回答“哪些装备自带这项战技”。检索会把固定战技也计入自带范围，详情保留两者的区别。

| 指南 | 延伸阅读 | 自带战技（能否更换未确认） | 固定战技 | 可装配战灰 |
|---|---:|---:|---:|---:|
| 法环重铸 | 13 | 0 | 0 | 0 |
| GRACEBORNE | 18 | 0 | 0 | 0 |
| Clever’s Moveset Modpack | 41 | 1 | 0 | 0 |
| 艾尔登法环 × 鬼武者 | 32 | 0 | 2 | 0 |

- **延伸阅读**仅帮助跳转。两条指南提到同一个名字、描述相同效果或指向同一网页，都不足以证明装备与战技的绑定。
- **自带战技**只确认默认配置。**固定战技**还须有明确的不可更换说明。结论限于引文所述版次和条件，游戏参数及实测行为需另验。
- 四份指南目前都缺少逐件装备可装配指定战灰的证据。查不到组合时可回到正文查原句，不能据此断言不兼容，也不能据此列出全部可用装备。

## 公开页面与来源

从 `/datasets/{id}/entries/` 进入指南目录，选择英文版可在相同路径使用 `?lang=en`。238 个词条对应 476 个中英文详情地址。每个正文页都有本语言规范地址和另一语言的链接。无需运行 JavaScript 即可阅读摘要和已核准的关联。

1. 从“指南关联”打开同库条目，或点“原句出处”回到提供引文的摘要（`#guide-excerpt`）。这条引文来自本站双语指南。站内关联不新增站点地图地址。
2. 复核上游资料时，看提供原句的条目下方的公开 HTTPS 链接。页面与 JSON-LD 的 `Article.citation` 按该词条概览中的有效 URL 去重，可公开的修订信息写入 `CreativeWork.version`。同库关联不充当外部来源。
3. 引用时记录资料库、指南版次、来源修订信息和适用范围。规范地址、语言互链及来源检查见[公开页面与引用指南](PUBLIC-PAGES.md)。

## 整理新资料

每份指南使用单独的私有源目录。只写自行整理且用途明确的内容，记录可公开引用的地址、具体段落和修订信息。构建不联网。游戏资源、授权凭据、原始资料与生成包留在本地。

1. 在仓库根目录运行 `uv run python scripts/prepare_mod_guide.py schema` 查看 `manifest.json`、`entries.jsonl` 和可选的 `links.jsonl` 对应的 `manifest`、`entry`、`link` 结构。
2. 每行一个 UTF-8 对象，包含唯一 `slug`、`kind`、`zh`、`en`、`aliases`、`summary_zh`、`summary_en`、`sources`。每个来源写公开 HTTPS 地址 `url`、章节或定位 `locator`、修订或查阅日期 `revision`。显式列出允许的主机名，避开含私有参数的地址。
3. 清单写 `format=mod-guide-v1`、`dataset`、`edition`、`captured_at`、`label`、`label_en`、`source_hosts`、`license` 和 `entries_sha256`。摘要按 JSONL 原始字节计算。逐项核对译名、版本、用途及来源后才能标记 `reviewed` 与 `uses` 中的 `local` 和 `display`。评测用 `purpose=evaluation`。单独核准的候选才用 `release`。
4. 为每次构建选择新的、已忽略的 `artifacts/rag/` 子目录。保留上一版目录，注册表、反馈、检查结果和独立核验文件分开放置。请勿向正在服务的目录写入数据。

### 可选的双语关联文件

没有已审关联时，省略 `links.jsonl` 和清单中的 `links_sha256`。有数据时，在同一审核目录放置非空的 UTF-8 `links.jsonl`，每行一个 JSON 对象。清单中的 `links_sha256` 按该文件原始字节计算，换行或编码变化后也需重核。输入文件不得使用符号链接。

下例使用虚构条目说明一行的写法。两种语言的原句都取自 `bellbay-wand`。

```json
{"from_slug":"bellbay-wand","to_slug":"tidecall","kind":"default_skill","reviewed":true,"evidence_slug":"bellbay-wand","evidence_zh":"铃湾短杖自带潮鸣。","evidence_en":"The Bellbay Wand comes with Tidecall.","qualifier_zh":"仅限试用版。","qualifier_en":"Trial edition only."}
```

| 字段 | 审核与导入约束 |
|---|---|
| `from_slug`、`to_slug` | 指向同一份 `entries.jsonl` 中两个不同的条目。`slug` 由小写英文字母和数字组成，可用单个短横线分隔各段，最长 80 个字符。不能按名字或别名自动连线。每个 `(from_slug, to_slug, kind)` 只写一次 |
| `kind` | `related` 允许任意有效条目类型。`default_skill`、`fixed_skill` 要求 `weapon` 或 `shield` 指向 `skill`。`compatible_ash` 要求 `weapon` 或 `shield` 指向 `ash_of_war` |
| `reviewed` | 必须是布尔值 `true`。审核人需核对双语含义、关系方向、出处和版次，程序只能验证格式、类型和原句匹配等条件 |
| `evidence_slug`、`evidence_zh`、`evidence_en` | 提供原句的条目必须是两端之一。中英引文分别逐字连续出现在该条的 `summary_zh` 和 `summary_en` 中，禁止拼接或跨条取证 |
| `qualifier_zh`、`qualifier_en` | 适用范围须双语齐备。没有限制说明时两项都省略或都填 `null`。原句和范围每项为 1 至 1,500 个字符，不含首尾空白、控制字符或待审占位值 |

同库同构建的详情 API 用 `guide_links` 返回另一端的标识、类型、双语名称、`kind`、`direction`（`outgoing` 或 `incoming`）、引文与适用范围。`source_type=mod_guide` 表示来源为指南，`evidence_id` 指向提供原句的指南词条。没有有效关系时省略 `guide_links`。

## 构建与撤回演练

以下示例使用 PowerShell，变量为本机私有路径。先将原有三库及依赖复制到隔离目录 `$Tree`，将 v2 注册表的读取路径指向副本。每份指南的包路径为 `$Tree/<dataset>`。审核输入 `$Source`、核验文件 `$Pin` 和新注册表 `$Next` 均需在包外。基线、运行时清单、反馈和候选服务目录按[部署说明](../deployment-linux.md)隔离。脚本只生成新文件，不会切换运行中的服务。

```powershell
$tool = "scripts/prepare_mod_guide.py"
uv run python $tool inspect --source $Source
uv run python $tool build --source $Source --package $Package --vector-config $VectorConfig --runtime $Runtime
uv run python $tool check --source $Source --package $Package
```

`$VectorConfig` 是已验证的本地向量 JSON 配置，含 `candidate`、`protocol` 与 `chunk_schema_sha256`，`$Runtime` 指向匹配的 ONNX 运行时清单。省去两个向量参数可以离线检查词条和全文索引。登记候选时必须有完整的向量与结构化索引。

有关系文件时，核对 `inspect` 和构建报告中的 `links`、`link_kinds`、`links_sha256`。`check` 会用审核输入复核检索库与详情库。逐项核对构建报告、来源和展示范围，再将获准的 `report_sha256` 作为 `$Approval`。不要从即将验证的文件自动推导核准值。

```powershell
uv run python $tool pin --source $Source --package $Package --approval $Approval --output $Pin
uv run python $tool stage --source $Source --package $Package --approval $Approval --registry $Current --runtime $Runtime --feedback $Feedback --output $Next
uv run python $tool withdraw --registry $Next --dataset $Dataset --output $Restored
```

- `pin` 将核准的两个数据库摘要、版次、目录总数和实际查找样例写到独立的核验文件。随包另存其摘要。导入多个库时，每次将上一步的候选注册表作为下一次输入，完整保留各版核验文件。
- `withdraw` 从指定注册表派生一份不含该指南的文件，原包目录保持不变。预检会拒绝未登记的读取目录。部分挂载时另用独立副本，仅放入目标组合及依赖，完整撤回可使用已验证的三库副本。若要升级同名指南，先撤回旧登记，再登记新目录。逐个撤回后，对比保留的发布身份、路径和反馈隔离，重启隔离实例检查旧链接与目录。
- 对本版整包运行 `check_serving_tree.py`、`smoke_catalog_release.py`、`audit_player_catalog_repair.py` 时，显式传 `--catalog-version player-v5`，再为每份在选指南各传一次 `--guide-pin`。未提供指南时按原有三库核验。四份均启用时校验 16 份读取投影，含重回巅峰依赖的 2 份原版基线投影。
- 在隔离实例上按[公开页面检查](PUBLIC-PAGES.md#发布前检查)运行 `check_public_pages.py`，使用相同的目录版本和核验文件，追加 `--all-guides` 检查全部双语指南正文和来源。另查关联两端的语言、方向、原句跳转和适用范围。
- 版本跟踪、指南登记、运行服务各自独立。正式更新时按[上线与恢复](../deployment-linux.md)另行验证内存、模型绑定和回退。

定向回归可在仓库根目录用 PowerShell 运行。

```powershell
uv run python -m pytest -q tests/rag/ingest/test_mod_guide.py tests/rag/ingest/test_mod_guide_detail.py `
  tests/rag/ingest/test_mod_guide_links.py `
  tests/rag/storage/test_guide_link_reads.py tests/rag/application/test_skill_search.py `
  tests/rag/release/test_guide_tree.py tests/rag/interfaces/test_seo_publication.py `
  tests/rag/interfaces/test_seo_guide_links.py tests/test_check_mod_versions.py
```
