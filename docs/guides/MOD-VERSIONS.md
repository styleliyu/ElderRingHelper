# 核对原版与 Mod 的上游版本

工具在维护者的机器上比较本地注册表与作者发布记录。它不写索引、不启动游戏、不安装补丁，也不会把本地版本、文件名或摘要传给上游。查询结果只说明是否值得复核。更新资料库还需要确定原版基线、内容范围、语言包和允许用途。

## 核对记录

2026-12-25 核查的公开资料如下。第二列来自本地三库候选包的注册信息，第三列记录当日能确认的上游信息。线上列表可在 [资料库接口](https://rag.still-fantasy.com/v1/datasets) 中单独查看。

| 内容 | 三库候选包 | 公开证据 | 如何理解 |
|---|---|---|---|
| 艾尔登法环 | 1.17.1 | [发行商补丁说明](https://en.bandainamcoent.eu/elden-ring/news/elden-ring-patch-notes-version-1172)列出 App 1.17.2、Regulation 1.17.3 | 应用与规则分别核对。原始规则编号不能直接当应用版本 |
| 法魂 | 3.0.2.0 | [作者正式通道提交](https://github.com/The-Convergence-Team/ConvergenceER-Public/commit/9b5040736a9f2dc5c808c6260b85715bc7eec7ef)为 3.0.4.2。[独立简中包](https://github.com/soarqin/ConvergenceER_CN/releases/tag/v3.0.4.1_zhoCN-20261030)标注 3.0.4.1 | 区分 Mod 内容、下载器、早期访问和汉化。3.0.4.2 的变更说明涉及日文修正，仍要另验汉化适配 |
| 重回巅峰 | 标准模式 1.17.1，2026-09-28 | [作者教程](https://thehollowthrone.top/)列出 1.17.2，2026-10-21 | 教程日期只能用于发现候选。另验归档、标准模式、游戏版本和规则文件 |
| 法环重铸 | 未注册 | [作者文件页](https://www.nexusmods.com/eldenring/mods/541?tab=files)主文件 2.3.11.4，兼容 App 1.17.2 与 Calibrations 1.17.3 | 升级补丁、其他工具的数据、汉化与主包不同。未取得匹配的本地正式输入，不对外展示 |

## 手动执行

从仓库根目录运行。示例要求先把 `ELDEN_RAG_DATASETS_CONFIG` 设为待查包的 v2 注册表。只核对版本时不需要挂载数据库。工具会验证登记的身份和基线是否一致，包文件和真实装载仍按 [数据集契约](../plans/DATASET-CONTRACT.md) 与 [发布检查](../../scripts/README.md) 验证。

```powershell
uv run python scripts/check_mod_versions.py --registry "$env:ELDEN_RAG_DATASETS_CONFIG"
uv run python scripts/check_mod_versions.py --registry "$env:ELDEN_RAG_DATASETS_CONFIG" --online convergence --online the-hollow-throne
```

- 默认只读本地注册表和 [已核对版本表](../../config/rag/mod-versions.toml)。每个 `--online` 只对指定来源发起公开元数据请求，不需要密钥。可以单独指定一个来源。
- 法魂先固定作者公开仓库的正式分支提交，按同一提交核对版本文件、安装清单和 Git 文件摘要，再检查分支是否变化。简中包另读首个正式发布接口。只输出版本、必要的文件校验信息和来源链接。名称相同而文件替换时会单独报告。
- 重回巅峰要求教程标题与日期表格中的版本一致。作者页面结构变化、网络错误或内容缺失会显示 `live_check_failed`。参考栏此时保留上次人工核对值，不能当作刚查询到的结果。
- 官方游戏补丁和法环重铸保留人工核对链接。确认主文件、对应游戏与规则版本后再更新版本表和本页的日期。任何一次检查都不会自动更新版本表。

| 输出 | 含义 |
|---|---|
| `registry` | 注册表中能明确识别的版本字段。版本写法未知时返回空值，不显示原始私有字符串 |
| `source_status` | `reviewed` 为指定日期的人工核对值，`live` 为当次成功查询，`live_check_failed` 为当次查询失败 |
| `comparison` | `upstream_newer` 或 `registry_newer` 表示版本或同版日期的先后。其余状态包括版本标签一致、版本无法识别、缺少日期、未注册 |
| `changes_since_review` | 成功联网时与上次人工核对的**上游记录**比较。空数组表示本次观察未变，仍可能与本机旧版有差距 |
| `translation_label_matches`、`base_app_label_matches` | 只比较标签。需另验实际汉化内容、原版规则、游戏模式及相同基线 |
| `needs_review` | 提醒维护者检查差异。未注册的候选库不强制安装，未跟踪的已登记库需要确认 |

正常读完退出码为 0。加 `--fail-on-change` 后需要复核时返回 1。输入无效或要求的联网核对失败时返回 2。某个通道失败不会抹掉另一个通道的结果。工具既不授予素材复用权限，也不代替发布验收。

## 收到新版输入后

1. 保留现在能回退的整套包。新版安装和解包都使用新目录，复核原版、Mod、语言包、参数及图标来源和用途，避免把不同版本或非标准模式的文件混入同一个库。
2. 先重新构建准确的原版基线，再按来源类型独立构建快照或叠加层。相同 ID 只算映射候选。对照时分别核对原始值、质变、等级、环境和取得路线。法环重铸还需完成正式移交审核，见[接入规范](../plans/DATASETS.md)。
3. 在新发布目录核验三库或新增库的目录、词条、图片和来源，重建受影响的检索、视觉索引与对照映射。复查新增、改名、移除、同名异物和旧收藏。独立验证可撤回、可恢复、容量和错库隔离。
4. 新候选通过后再准备服务切换。只在实际挂载成功后更新用户可见版本。公开说明不得包含输入路径、原始素材、访问凭据或私有报告。
