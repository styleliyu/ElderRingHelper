# 当前项目状态与开发入口

> 最新发布（2026-10-25）：应用 `5767546` 与图片 `ei-a84fe1a9f66b1962` 已上线，覆盖 2742 个目录词条，含列表缩略图和 1024px 高清详情图；CI、源站及公网桌面/手机检查通过，数据库保持。详见 [图片发布记录](../changes/entry-images/RELEASE.md)；下方旧发布数字按其日期读取。

更新日期：2026-10-23。本页区分当前代码、发布记录和后续方案。当前应用 `c8b1771` 已部署并通过公网浏览器复核：[首页搜索修正](../changes/home-search/TASKS.md) 合并“词条清单/搜索”入口，保留筛选，空关键词浏览、非空关键词在所选范围内检索，并在首页展示随机词条。上一轮整理与质量提升见 [发布记录](../changes/retrieval-quality/RELEASE.md)。不切换数据库；历史数字不作为今日实测。

## 本轮授权与后续方向

2026-10-22 的整理、GitHub 推送及服务器同步已完成，当时应用为 `5484667`；2026-10-23 首页入口修正已发布为 `c8b1771`。独立人物图分支保留、未合并。另两库 CI 修复已在上一轮验证通过。本轮没有切换数据库或扩大到全站反馈开发。

[检索质量 TASKS](../changes/retrieval-quality/TASKS.md) 的名称/描述路由、局部候选准入和证据读取优化已实现，质量/性能对照及全量本地回归完成（后端 882 通过、2 环境跳过；Web 176 通过）。随后发布 CI 为后端 247 通过、1 私有资料条件跳过，Web 176 通过，Docker 回滚验证通过。用户确认局部名称匹配单列“可能相关”，耗时尽量优化、不设严格门槛。

上一轮 [TASKS.md](../changes/dataset-and-character-graph/TASKS.md) 的模式清理、人物图分离与范围内召回已随本次应用发布。决策来源见 [讨论归档](../changes/dataset-and-character-graph/DISCUSSION.md)，未来 Mod 方案见 [数据集对照](../changes/dataset-and-character-graph/DATASETS.md)，其它未完成事项见 [待办汇总](BACKLOG.md)。

| 已确认方向 | 当前实现状态 |
|---|---|
| 不再保留 public-demo 产品模式 | 已撤除运行配置、启动器及生产分支并部署；合成资产显式用于测试，线上镜像为 local-full |
| 独立“人物与关系星图”页面先撤下，拆到人物图分支，资料完整后再开发合并；词条详情关系区块保留 | main 已撤专用页面/API；`codex/character-graph` 保留正向恢复提交，未上线、未重新验收；共享人物功能保留 |
| 支持游戏本体 / Mod 数据集，并识别沿用、修改、新增及原版对照跳转 | 尚未实现数据集选择、差异识别或跨集链接；具体方案仍在讨论 |
| 先选本体或法魂 Mod，再按武器、道具等类别限定范围，随后在范围内检索 | 已改进现有单库的类型/本体范围在候选预算前生效；多游戏入口、Mod 数据和物理分区未实现 |
| 首页提供随机与反馈入口；反馈兼顾网站问题、功能建议与词条纠错 | 首页随机已实现、发布并通过公网点击检查；首页反馈及全站反馈仍未实现，已有详情词条纠错保留 |

用户已确认法魂 Mod 与“褪色者包／褪色包 DLC”为独立内容，后者归入游戏本体范围；其此前暂缓状态保持，不因分类确认启动导入。

黑夜君临与法魂各为独立数据集；魂一、魂三等仅为未来可能扩展。上一轮三项 task 的本地实施与验证已完成，后续检索改进已在本地实现。检索目标是可泛化的质量提升，旧 60 条用于已知问题修复与回归，不能以针对样例的硬修复代替升级。

## 当前代码与配置

模式/人物图整理起点为 main `eb27039`，质量提升起点为 `6b35237`；实现提交 `5484667` 已推送并部署，当次最终文档提交复用该实现的 CI。此次首页修正由 `c8b1771` 独立通过 CI 并部署，最终事实文档同步不再重启应用。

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

最新本地检索对照：旧 60 为 48/60 → 60/60；原 107 范围组合保持 105/107。新 48 内部检查中，40 个正例 Hit@20 为 38 → 39，8 个负例普通误返回 5 → 0，原通过项未丢失，范围错误为 0；weak 单列，不称全部无结果。重复证据读取优化保持 257 个请求的结果及 Top5 证据不变，新检查整体 p95 从质量修复后的约 273ms 降至约 215ms。仍有意图/来源缺口、上下文实体排序和完整 Precision 标注待办，不称外部人工盲验或整体准确率。配套输入、原始成绩、性能取舍及验证进度见 [TASKS](../changes/retrieval-quality/TASKS.md)。

架构与调用关系见 [系统架构](../architecture/OVERVIEW.md)。本地资料、模型、反馈、密钥及生成报告不提交；讨论停用演示模式不改变这些边界。

## 当前服务器发布（2026-10-23）

- 应用版本：`c8b1771d2b59157ce358f3e037ab9978c1e97c65`，镜像 `elden-rag:local-full`，healthy，端口仅 `127.0.0.1:18081`。
- 检索库：`p1-0d775fe66c5c919f`；详情库：`p5-ec97c0f387025d57`。
- 本轮实测目录 3939 项、406 武器，混合检索无降级；精确名称、未知名称弱候选、详情/词条关系、撤除人物目录 API、JS/CSS 和源站有效 TLS 通过。完整游戏内容覆盖和人工语义正确性没有重新验收。
- `5484667` 已保存为本轮恢复点，当前快照、回滚路径及验收见 [首页修正任务](../changes/home-search/TASKS.md)。2026-10-23 Node 公网 HTTPS 及 Edge 公网桌面/手机页面检查通过；前一天 Schannel 失败保留在历史记录，不作为当前访问状态。

## 尚未完成与暂缓事项

统一维护在 [待办与未完成事项](BACKLOG.md)，本页不再重复逐项数量。该页区分新增方向、已有资料/质量缺口、明确暂缓、已被后续结果覆盖的旧待办及待核实内容。

除本次发布记录中的目录计数与接口检查外，既有内容覆盖数字仍来自历史记录；未知、未审核和未完成保持各自状态。待办清单不构成实施授权，各阶段验收在各自 TASKS.md 维护。

## 按任务查资料

| 要处理的问题 | 最小资料入口 |
|---|---|
| 本轮检索质量实现与对照 | [检索质量 TASKS](../changes/retrieval-quality/TASKS.md)，实现、质量/性能、最终验证及残余项 |
| 上一轮去除/分离与范围内召回验收 | [TASKS.md](../changes/dataset-and-character-graph/TASKS.md)，保留当轮实现、验证与残余问题记录 |
| 未来数据集 / Mod 对照及已确认口径 | [数据集方案](../changes/dataset-and-character-graph/DATASETS.md)、[讨论归档](../changes/dataset-and-character-graph/DISCUSSION.md) |
| 接下来有哪些待办、哪些尚未完成 | [待办汇总](BACKLOG.md)，不按旧阶段“下一步”自动执行 |
| 全目录、筛选、身份去重 | [目录实现](../changes/p10-player-quality-upgrade/CATALOG-IMPLEMENTATION.md)、[内容补全记录](../changes/p10-player-quality-upgrade/NEXT-CONTENT-EXECUTION.md) |
| 地点 / 敌人 / 获取 | [最新补全](../changes/p10-player-quality-upgrade/LOCATION-ENEMY-COMPLETION.md)，再按需看 P3 专题证据 |
| 装备、强化、质变 | [装备记录](../changes/p10-player-quality-upgrade/P3-EQUIPMENT.md) |
| 反馈、玩家进度、模型评测 | [反馈](../changes/p10-player-quality-upgrade/P4-FEEDBACK.md)、[玩家辅助](../changes/p10-player-quality-upgrade/P4-PLAYER.md)、[模型评测](../changes/p10-player-quality-upgrade/P5-MODEL.md) |
| 启动、MCP、迁移、部署 | [Web](P6-UI.md)、[MCP](MCP.md)、[详情迁移](P5-MIGRATION.md)、[Linux 部署](../deployment-linux.md) |
| 旧指标、阶段决定与恢复点 | [合并历史](HISTORY-THROUGH-2026-10-12.md)，再定位对应阶段原文 |

完整目录见 [文档导航](../README.md)。除非排查历史问题，不需要先加载全部阶段 DESIGN/EXECUTION。
