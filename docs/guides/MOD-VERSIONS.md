# 核对原版与 Mod 的上游版本

工具在维护者的机器上比较本地注册表与作者发布记录。它不写索引、不启动游戏、不安装补丁，也不会把本地版本、文件名或摘要传给上游。查询结果只说明是否值得复核。更新资料库还需要确定原版基线、内容范围、语言包和允许用途。

## 核对记录

2026-12-25 核查的公开资料如下。第二列仅描述本地候选注册表中的游戏及 Mod 主包资料，第三列记录当日能确认的上游信息。独立玩法指南另列。线上列表可在 [资料库接口](https://rag.still-fantasy.com/v1/datasets) 中单独查看。

| 内容 | 本地主包登记 | 公开证据 | 如何理解 |
|---|---|---|---|
| 艾尔登法环 | 1.17.1 | [发行商补丁说明](https://en.bandainamcoent.eu/elden-ring/news/elden-ring-patch-notes-version-1172)列出 App 1.17.2、Regulation 1.17.3 | 应用与规则分别核对。原始规则编号不能直接当应用版本 |
| 法魂 | 3.0.2.0 | [作者正式通道提交](https://github.com/The-Convergence-Team/ConvergenceER-Public/commit/9b5040736a9f2dc5c808c6260b85715bc7eec7ef)为 3.0.4.2。[独立简中包](https://github.com/soarqin/ConvergenceER_CN/releases/tag/v3.0.4.1_zhoCN-20261030)标注 3.0.4.1 | 区分 Mod 内容、下载器、早期访问和汉化。3.0.4.2 的变更说明涉及日文修正，仍要另验汉化适配 |
| 重回巅峰 | 标准模式 1.17.1，2026-09-28 | [作者教程](https://thehollowthrone.top/)列出 1.17.2，2026-10-21 | 教程日期只能用于发现候选。另验归档、标准模式、游戏版本和规则文件 |
| 法环重铸 | 未注册 | [作者文件页](https://www.nexusmods.com/eldenring/mods/541?tab=files)主文件 2.3.11.4，兼容 App 1.17.2 与 Calibrations 1.17.3 | 主包、升级补丁和汉化分开复核。指南登记不会改变主包状态 |
| GRACEBORNE | 未注册 | [作者文件页](https://www.nexusmods.com/eldenring/mods/5207?tab=files)于 2026-12-09 列出 `Graceborne Alpha Build - 0.2.7.5`，页面与文件的版本标签均为 `a0.2.7` | 保留 Alpha 主文件标题中的四段编号及标签原貌，不能按标签省略末位 |
| Clever’s Moveset Modpack | 未注册 | [作者文件页](https://www.nexusmods.com/eldenring/mods/1928?tab=files)于 2026-08-29 列出 `moveset_modpack 26.2`，页面标签与更新说明均为 `26.2`，主文件独立版本栏未显示值 | 主文件说明列出游戏 1.17 和 1.17.1。不要推断对后续游戏版本的兼容性 |
| 艾尔登法环 × 鬼武者 | 未注册 | [作者发布页](https://www.nexusmods.com/eldenring/mods/4757?tab=description)标注 Version 10，[官方 Wiki 更新记录](https://eronimusha.wiki.gg/wiki/Changelog)列出发布日期 2025-12-21 | Version 11 的日期仍为 TBD。仅人工核对发布记录，尚未核验主文件本体 |

## 独立玩法指南

2026-12-25 的本地七库候选由 `player-v5` 三库和[四份双语指南](MOD-GUIDES.md)组成。指南按资料版次收录可溯源的玩法摘录，覆盖范围以具体条目的说明和证据日期为准。登记指南不能证明已安装对应 Mod、已导入完整参数或已核实所有现行机制。

| 指南 ID | 候选资料版次 | 摘录范围 | 词条 | 已审关联 |
|---|---|---|---:|---:|
| `reforged-guide` | `guide-2026-12-25.3` | 法环重铸玩法指南 | 71 | 13 |
| `graceborne-guide` | `alpha-guide-2026-12-25.2` | GRACEBORNE Alpha 玩法指南 | 51 | 18 |
| `clever-guide` | `26.2-guide-2026-12-25.2` | Clever’s 招式指南 | 62 | 42 |
| `onimusha-guide` | `10-guide-2026-12-25.2` | 艾尔登法环 × 鬼武者玩法指南 | 54 | 34 |

238 个词条中的 107 条关联按有向记录计数。104 条仅供延伸阅读，Clever’s 有 1 条自带战技记录，鬼武者有 2 条固定战技记录。四库尚无明确的战灰装配记录。引用时分别记录上游主包版本、指南版次和具体来源的修订或查阅日期，不能把旧版摘录自动套到新主包。

程序只将注册表中实际登记且符合上表格式的指南列入 `guides`，要求身份一致、范围为 `excerpt`、无原版基线、语言为简中与英语，并核对各自的日期版次格式。即使版次带有 `26.2` 或 `10` 等前缀，程序也不会据此生成主包版本。指南清单、实物摘要、内容范围和装载结果仍需单独验收。

## 手动执行

从仓库根目录运行。示例要求先把 `ELDEN_RAG_DATASETS_CONFIG` 设为待查包的 v2 注册表。只核对版本时不需要挂载数据库。工具会验证登记的身份和基线是否一致，包文件和真实装载仍按 [数据集契约](../plans/DATASET-CONTRACT.md) 与 [发布检查](../../scripts/README.md) 验证。

```powershell
uv run python scripts/check_mod_versions.py --registry "$env:ELDEN_RAG_DATASETS_CONFIG"
uv run python scripts/check_mod_versions.py --registry "$env:ELDEN_RAG_DATASETS_CONFIG" --online convergence --online the-hollow-throne
```

- 默认只读本地注册表和 [已核对版本表](../../config/rag/mod-versions.toml)。每个 `--online` 只对指定来源发起公开元数据请求，不需要密钥。可以单独指定一个来源。
- 法魂先固定作者公开仓库的正式分支提交，按同一提交核对版本文件、安装清单和 Git 文件摘要，再检查分支是否变化。简中包另读首个正式发布接口。只输出版本、必要的文件校验信息和来源链接。名称相同而文件替换时会单独报告。
- 重回巅峰要求教程标题与日期表格中的版本一致。作者页面结构变化、网络错误或内容缺失会显示 `live_check_failed`。参考栏此时保留上次人工核对值，不能当作刚查询到的结果。
- 官方游戏补丁、法环重铸、GRACEBORNE 和 Clever’s 保留人工核对链接。后两者的 `main_file` 是作者文件页展示名，`version` 取该名称中的编号。`page_version` 单独记录页面标签，只有明确显示文件版本标签时才记 `file_version`。`uploaded_on` 记录主文件上传日期。任何一次检查都不会自动更新版本表。
- 鬼武者使用人工核对的 `author_release_page` 通道。`released_on` 记录已发布版本的日期，`changelog` 用于区分已发布和待定的改动。工具不会因此报告主文件名、上传时间或文件摘要。

| 输出 | 含义 |
|---|---|
| `datasets` | 游戏和 Mod 主包的核对记录。仅登记指南时，对应主包仍为 `unregistered` |
| `guides` | 已识别的独立指南，仅输出资料版次 `edition` 和范围 `scope` |
| `registry` | 注册表中能明确识别的版本字段。版本写法未知时返回空值，不显示原始私有字符串 |
| `source_status` | `reviewed` 为指定日期的人工核对值，`live` 为当次成功查询，`live_check_failed` 为当次查询失败 |
| `comparison` | `upstream_newer` 或 `registry_newer` 表示版本或同版日期的先后。其余状态包括版本标签一致、版本无法识别、缺少日期、未注册 |
| `changes_since_review` | 成功联网时与上次人工核对的**上游记录**比较。空数组表示本次观察未变，仍可能与本机旧版有差距 |
| `translation_label_matches`、`base_app_label_matches` | 只比较标签。需另验实际汉化内容、原版规则、游戏模式及相同基线 |
| `untracked_registrations` | 缺少核对规则的已登记库数量。未知指南、版次或范围不符的条目仍计入。GRACEBORNE、Clever’s 和鬼武者尚无已核准的本地主包命名规则，出现此类主包登记时也要复核 |
| `needs_review` | 提醒维护者检查差异。未注册的主包和单独登记的合规指南不会触发安装或更新提醒 |

正常读完退出码为 0。加 `--fail-on-change` 后需要复核时返回 1。输入无效或要求的联网核对失败时返回 2。某个通道失败不会抹掉另一个通道的结果。工具既不授予素材复用权限，也不代替发布验收。

## 收到新版输入后

单独修订指南时，复核中英文摘要、别名、引文和适用版本。即使上游主包未变，新增或改动关联也要重新核对两端条目、双语原句及 `links_sha256`，使用新资料版次重新构建、核准和登记。按[指南构建与撤回演练](MOD-GUIDES.md#构建与撤回演练)复核检索、详情和公开页面，保留可撤回的上一版包。

更新游戏或 Mod 主包时按以下流程处理。

1. 保留现在能回退的整套包。新版安装和解包都使用新目录，复核原版、Mod、语言包、参数及图标来源和用途，避免把不同版本或非标准模式的文件混入同一个库。
2. 先重新构建准确的原版基线，再按来源类型独立构建快照或叠加层。相同 ID 只算映射候选。对照时分别核对原始值、质变、等级、环境和取得路线。法环重铸还需完成正式移交审核，见[接入规范](../plans/DATASETS.md)。
3. 在新发布目录核验三库或新增库的目录、词条、图片和来源，重建受影响的检索、视觉索引与对照映射。复查新增、改名、移除、同名异物和旧收藏。独立验证可撤回、可恢复、容量和错库隔离。
4. 新候选通过后再准备服务切换。只在实际挂载成功后更新用户可见版本。公开说明不得包含输入路径、原始素材、访问凭据或私有报告。
