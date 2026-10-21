# 当前项目状态与开发入口

更新日期：2026-10-22。本页区分当前代码、最后一次发布记录和后续方案。本轮核对了本机检索/详情绑定，但未修改 current 指针，也未重新验收服务器或完整内容覆盖；历史数字不作为今日实测。

## 本轮授权与后续方向

2026-10-22 用户已授权按 [TASKS.md](../changes/dataset-and-character-graph/TASKS.md) 开始实施，包括人物图分离所需的本地提交和保留分支；未授权推送、部署、切换数据库或真实模型调用。T1、T2 本地实现完成，T3 范围内召回及质量对照完成，完整回归已覆盖，环境跳过与证据见 TASKS。影响需求范围、体验或取舍的歧义直接询问用户。决策来源见 [讨论归档](../changes/dataset-and-character-graph/DISCUSSION.md)，未来 Mod 方案见 [数据集对照](../changes/dataset-and-character-graph/DATASETS.md)，其它未完成事项见 [待办汇总](BACKLOG.md)。

| 已确认方向 | 当前实现状态 |
|---|---|
| 不再保留 public-demo 产品模式 | 已撤除运行配置、启动器及生产分支；合成资产显式用于测试；本地验证完成，未部署 |
| 独立“人物与关系星图”页面先撤下，拆到人物图分支，资料完整后再开发合并；词条详情关系区块保留 | main 已撤专用页面/API；`codex/character-graph` 保留正向恢复提交，未上线、未重新验收；共享人物功能保留 |
| 支持游戏本体 / Mod 数据集，并识别沿用、修改、新增及原版对照跳转 | 尚未实现数据集选择、差异识别或跨集链接；具体方案仍在讨论 |
| 先选本体或法魂 Mod，再按武器、道具等类别限定范围，随后在范围内检索 | 已改进现有单库的类型/本体范围在候选预算前生效；多游戏入口、Mod 数据和物理分区未实现 |
| 首页提供随机与反馈入口；反馈兼顾网站问题、功能建议与词条纠错 | 当前只有详情页随机与词条纠错，首页入口及全站反馈未实现 |

用户已确认法魂 Mod 与“褪色者包／褪色包 DLC”为独立内容，后者归入游戏本体范围；其此前暂缓状态保持，不因分类确认启动导入。

黑夜君临与法魂各为独立数据集；魂一、魂三等仅为未来可能扩展。三项 task 正在实施。检索目标是可泛化的质量提升，旧 60 条仅为回归样本，不能以针对样例的硬修复代替升级。

## 当前代码与配置

本轮核查起点为 main `eb27039`。这是本地仓库事实，本轮未联网刷新远端。

| 部分 | 实现入口与边界 |
|---|---|
| 后端 | Python 3.11、FastAPI、Pydantic；源码 `src/elden_rag/`，REST / CLI / MCP 共用应用服务 |
| 数据 | 原始资料和整理输入在本地 `data/`；SQLite、FTS、详情与向量索引是可重建投影 |
| 检索 | `SearchService` 组织精确、结构化、BM25 与可选向量通道；`local-full.toml` 当前设置 `hybrid_enabled=true`，实际加载受资源与启动参数约束 |
| 目录 | `CatalogService` 独立处理完整清单、组合筛选与分页，不用检索 Top-K 充当全目录 |
| 详情 | 检索 schema v1 与详情 schema v2 独立构建并绑定；更新时必须检查兼容性 |
| 问答 | Evidence Bundle → Provider → 引用审计/降级；启动配置默认 disabled，已有临时会话设置入口 |
| Web | Vite + TypeScript；生产构建 `web/dist/`，main 保留搜索、问答导航及词条详情；共享关系区块保留 |
| 进度与反馈 | 玩家进度存浏览器；反馈写独立私有 SQLite，不进入事实库；local-full 当前配置开启 |
| 访问模式 | 仅 local-full；需要明确本地数据根和索引路径；生产镜像不带真实或合成库，也不回退到夹具 |

实际参数以 [local-full.toml](../../config/rag/local-full.toml)、[hybrid-serving.toml](../../config/rag/hybrid-serving.toml)、[ranking.toml](../../config/rag/ranking.toml) 与 [chunking.toml](../../config/rag/chunking.toml) 为准。P2 各实验配置及其结论仅代表该实验，不等同于当前 serving 配置。

本轮检索质量证据：149 个修改前固定的内部检查请求中，107 个范围组合的 Top20 命中 77 → 105，原命中无丢失，范围错误保持 0；名称/描述/对白能力保持，旧 60 逐项状态保持 48/60。未知查询拒绝仍未改善，3 个既有补水降级和首次模糊索引成本仍保留。细分指标、配套输入及性能限制见 TASKS，不称为外部人工盲验。

架构与调用关系见 [系统架构](../architecture/OVERVIEW.md)。本地资料、模型、反馈、密钥及生成报告不提交；讨论停用演示模式不改变这些边界。

## 最近一次发布记录（2026-10-12，未在本轮重新验证）

- 记录中的应用版本：`99a5523da388aab2e93286362eb766e518af897f`。
- 检索库：`p1-0d775fe66c5c919f`；详情库：`p5-ec97c0f387025d57`。
- 当时已验证清单 3939 项、406 武器、混合检索、人物内容、洞窟链接及敌人阶段展示；这不是今日线上健康或全数据完整性的证明。
- 发布过程、恢复点与前后版本见 [历史记录首节](HISTORY-THROUGH-2026-10-12.md) 和 [地点与敌人补全](../changes/p10-player-quality-upgrade/LOCATION-ENEMY-COMPLETION.md)。实际恢复前必须重新核对服务器与配套数据库。

## 尚未完成与暂缓事项

统一维护在 [待办与未完成事项](BACKLOG.md)，本页不再重复逐项数量。该页区分新增方向、已有资料/质量缺口、明确暂缓、已被后续结果覆盖的旧待办及待核实内容。

既有覆盖数字和评测成绩取自 2026-10-12 等历史记录，本轮未重新统计，不作为今天实测；未知、未审核和未完成保持各自状态。待办清单不构成实施授权，本轮轻量任务只在 TASKS.md 维护。

## 按任务查资料

| 要处理的问题 | 最小资料入口 |
|---|---|
| 本轮去除/分离设计与检索质量升级 | [TASKS.md](../changes/dataset-and-character-graph/TASKS.md)，实现、验证与残余问题统一在此维护 |
| 未来数据集 / Mod 对照及已确认口径 | [数据集方案](../changes/dataset-and-character-graph/DATASETS.md)、[讨论归档](../changes/dataset-and-character-graph/DISCUSSION.md) |
| 接下来有哪些待办、哪些尚未完成 | [待办汇总](BACKLOG.md)，不按旧阶段“下一步”自动执行 |
| 全目录、筛选、身份去重 | [目录实现](../changes/p10-player-quality-upgrade/CATALOG-IMPLEMENTATION.md)、[内容补全记录](../changes/p10-player-quality-upgrade/NEXT-CONTENT-EXECUTION.md) |
| 地点 / 敌人 / 获取 | [最新补全](../changes/p10-player-quality-upgrade/LOCATION-ENEMY-COMPLETION.md)，再按需看 P3 专题证据 |
| 装备、强化、质变 | [装备记录](../changes/p10-player-quality-upgrade/P3-EQUIPMENT.md) |
| 反馈、玩家进度、模型评测 | [反馈](../changes/p10-player-quality-upgrade/P4-FEEDBACK.md)、[玩家辅助](../changes/p10-player-quality-upgrade/P4-PLAYER.md)、[模型评测](../changes/p10-player-quality-upgrade/P5-MODEL.md) |
| 启动、MCP、迁移、部署 | [Web](P6-UI.md)、[MCP](MCP.md)、[详情迁移](P5-MIGRATION.md)、[Linux 部署](../deployment-linux.md) |
| 旧指标、阶段决定与恢复点 | [合并历史](HISTORY-THROUGH-2026-10-12.md)，再定位对应阶段原文 |

完整目录见 [文档导航](../README.md)。除非排查历史问题，不需要先加载全部阶段 DESIGN/EXECUTION。
