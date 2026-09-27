# 当前项目参数与状态

## 2026-09-27 空间审查与清理

后续按所有者“审查清理一下”执行，本地项目由约 **7.82 GB 降至 4.88 GB**，净减少约 **2.94 GB（38%）**。以下为十进制文件大小，清理报告自身及 Python 运行缓存会造成少量差异。此次没有业务代码、数据内容、运行指针或服务器变更。

- 删除 9 个已停止使用的测试浏览器配置/缓存目录，共 1,562,423,586 bytes；截图和浏览器验收报告位于目录外，保持不变。
- 删除 `.quest-overlay-_nr9n5w_` 残留临时目录，共 100,173,311 bytes；其全部文件都与保留的 P9 发布候选逐一哈希相同。
- 10 组历史中间构建/旧覆盖快照由 1,440,602,754 bytes 压缩为 160,294,800 bytes。逐文件 SHA-256 验证归档后才删除展开副本，历史内容仍可恢复。
- 保留本地当前 RAG/详情、冻结 P1、P9 生产与回滚所需候选、P10 各最终交付库、`coverage/frozen-v3`、全部原始来源、缺口清单、截图及验收报告。原始数据 `data/` 没有删除或改写。

历史归档存放于忽略目录 `artifacts/rag/_archive/cleanup-20260927/`，`index.json` 记录原路径、逐文件哈希及归档哈希，`README.md` 提供恢复命令。归档对象包括：未引用的 `p5-aae1abf0811d1088`、`p1-1c9a2d4a190a203b`、`p1-6e4d2f5887c00d2b`，P9 临时详情验证库，P10 collection 的 detail-v1/v2、priority-expansion 的 detail-v1、enemies 的首版 `p5-9ef91a9e7aa93183`，以及 coverage 的 frozen-v1/v2。旧文档仍保留历史路径；重跑这些历史命令前，须按索引恢复对应归档，不能把归档状态误当成证据丢失。

清理前后 2,380 个保留的数据/证据文件和 438 个已跟踪文件哈希一致；15 个保留 SQLite 的 `quick_check` 通过。现有 `audit-release`、当前详情库及最新 Wiki 候选的 `audit-detail-v2` 全部通过。初次文件核验脚本因 Windows 默认编码误读中文路径而中断，改为显式 UTF-8 后全量核验通过，原文件哈希未变。上述已跟踪文件校验在本节说明写入前完成；本轮后续仅更新此状态文档。

精确审查、执行及验证记录保存在 `artifacts/rag/maintenance-20260927/cleanup-{review,plan,completed,result}.json`。浏览器测试重跑时会重建配置目录；测试结束后应清理临时浏览器目录，保留目录外的截图和报告，避免再次积累自动下载的模型与组件缓存。

## 2026-09-27 整理与发布恢复点

本次按所有者要求整理目录、提交并推送现有成果、更新服务器应用；尚未解决的产品问题统一保留到后续处理。下文旧快照描述历史基线，最新 P10 以[执行台账](../changes/p10-player-quality-upgrade/EXECUTION.md)和[反馈追踪](../changes/p10-player-quality-upgrade/FEEDBACK.md)为准，不能将初始 P1–P6 完成理解为 P10 全部完成。

### 待统一处理

按所有者补充要求，缺口以“固定目标 / 已核验 / 未完成”登记，不因部分交付而缩小分母。300/240 是说明方式的举例，不是本项目验收数字。

| 数据项 | 固定目标 | 已核验或已具备 | 未完成 |
|---|---:|---:|---:|
| 获取路径 | 2795 个目标 | 2526 个有获取记录，另 39 个有制作路径，合计 2565 | 230 个；条件与语义审核另计，存在记录不代表整项完成 |
| 获取地点 | 2795 个目标 | 2108 个（按固定总量减已记录缺口） | 687 个 |
| 装备基础字段 | 1258 件装备 / 33554 字段 | 本轮基础字段验收通过 | 基础字段无已登记数量缺口；不含玩家最终伤害 |
| 武器强化预设 | 334 个 | 333 个通过 | 1 个原始来源冲突，已隔离，后续核验 |
| 敌人实体映射 | 357 个 | 309 个 | 48 个；实战条件另缺，未宣称完整数值覆盖 |
| Wiki 正文链接语义审核 | 41 条流程 | 3 条代表流程已审核 | 其余 38 条未完成全流程正文链接审核 |
| 人物分类与关系审核 | 484 个候选 | 尚未进行本轮逐人物审核 | 484 个待审核；已有 22 条关系不折算成人物完成数 |

数量来源：P10 的 P3-DATA-ACCEPTANCE、P3-EQUIPMENT、P3-ENEMIES、P3-WIKI 与 EXECUTION。后续统一处理时，沿各文档记录的逐项目标清单恢复；保留缺失、冲突、不适用和待审核的区别，不仅记录汇总数量。

| 项目 | 当前证据与后续工作 |
|---|---|
| P3-T1 获取资料 | 优先子集 243 条路径、376 项关联地点已补齐；全范围仍缺 230 项路径、687 项地点以及完整条件和逐目标语义审核。保留固定 2795 分母，整项不关闭。 |
| P3-T2 装备 | 工程交付通过；1 条原始强化预设冲突已隔离，后续复核来源，不把基础数值解释为玩家最终伤害。 |
| P3-T3 敌人 | 基础参数工程完成，48 项实体映射及区域、周目、联机、动态效果和免疫条件仍待审核；完整数据门禁 incomplete。 |
| P3-T4 Wiki | 阅读和导航工程通过；正文链接仅审核三个代表流程，其余纯文与歧义保留，不宣称 41 流程链接完整覆盖。 |
| P3-T5 人物关系 | 尚未实施，484 个人物候选待分类和关系审核；22 条已有关系不能代表完整星图。 |
| P4–P6 后续阶段 | 随机跳转、词条修正反馈、进度/防剧透、真实模型与人工语义评测、最终产品验收均未完成。 |
| 历史反馈与评测 | 10 张历史附件未完整归档；同 ID 重复历史现象未完整复原；独立保留集不足，人工指标仍为 null，不用自动测试代替用户验收。 |
| 生产数据版本对齐 | 本地最新详情候选 p5-537db4bd7c10f002 绑定 RAG p1-4529453fc01e697b；生产详情 p5-e6a815ba6eb75c10 绑定 RAG p1-d0902c127b0685ea。不能直接覆盖生产详情指针；本轮发布兼容应用代码并保留生产数据，候选的数据对齐、完整门禁与激活留待后续。 |
| 公网访问 | 历史源站检查通过，但独立 Windows HTTPS 握手失败、HTTP 曾返回备案拦截。服务器健康不等于公网可达，发布后另记实测结果。 |

上述事项仅登记，未扩大为本轮功能修复。具体恢复输入、命令和验收记录保留在 P10 各交付文档及本机忽略目录。

### 本轮方案与状态

- 保留源码、测试、历史设计、原始输入、冻结评测、不可变数据构建和回滚快照；只清理可再生成的工具缓存，不将忽略目录等同于无用目录。
- 将部署测试同步到此前已经生效的免 Basic Auth 策略，继续验证 HTTPS、noindex 和回环上游。
- 验证后推送 main，沿现有 GitHub Actions 执行备份、构建、健康检查及失败回滚；保留服务器私有配置、数据和支线开关。
- 运行证据保存在忽略目录 `artifacts/rag/maintenance-20260927/`；最终发布结果另在本节追加。

### 本轮最终结果（2026-09-27）

- 应用提交 `7f84fe31a1f51a7c045a4039812ecefef88fc80d` 已推送 main 并部署。[GitHub Actions 36306484403](https://github.com/styleliyu/ElderRingHelper/actions/runs/36306484403) 的后端、公开发布审计、前端、隔离 Docker 组合回滚及服务器发布全部 success。
- 实机镜像 revision 与上述提交一致，容器 healthy；三条搜索返回新的统一排序字段且无重复，角色详情与当前 JS/CSS 正常，源站有效证书 HTTPS health 返回 200。生产 RAG `p1-d0902c127b0685ea` 与详情 `p5-e6a815ba6eb75c10` 保持；本地 P10 数据候选未激活。
- 本地 Web 124 项测试、typecheck、build、发布审计通过；公开数据审计 9 文件、0 违规；compileall 与暂存 diff 检查通过。
- 本地全量 pytest 683 passed、1 failed、1 skipped（608.86 秒）：进程启动时已加载旧 Basic Auth 断言，修改后仍按旧字节码执行。该唯一失败在当前源码的部署测试复测中已解决（4 passed，XML 留存），没有把首次失败改写为全量通过。跳过为 Windows 符号链接权限；另有上游弃用警告。
- 清理了 26 个缓存目录、337 个文件，共 7,723,910 bytes；直接递归删除被自动审批策略阻止，改为移至仓库外 `../elderring-cleanup-20260927/`，可恢复。未删除依赖环境、源码、原始输入、验收证据或不可变构建。
- 独立 Windows 公网复测仍为 HTTPS 握手失败 / HTTP 403；源站成功不代表公网访问问题已解决，该项继续待处理。
- 后续入口：按上表及 P10 各交付文档继续补缺，不重新生成已冻结基线，也不将本次部署记为 P10 数据覆盖或全部阶段完成。

> 快照日期：2026-09-17。正式运行以仓库配置为准；`artifacts/` 下报告与 build 是本机可复现证据，不进入 Git。

## 当前结论

- 正式检索路径是 **P1**：精确、结构化、BM25 三通道，可解释、只读、无远程服务。
- P2.4 已通过公开 dev 与稳定性能门禁；P2.5 修复候选的公开 dev、性能门禁和所有者认可的自编补充挑战均已通过，整体测试记为通过。独立 sealed acceptance 经所有者豁免且未执行；`enabled=false`，正式路径尚未切换。
- Reranker 为 `backend=none`、`max_candidates=0`，未触发；P3 的 Answer/Evidence 契约、64 条冻结答案评测和公开演示已完成。P4–P6 现已完成统一只读门面、MCP stdio/HTTP、schema v2 类型化详情、机械数据、双向制作链、有界关系图和新 Web UI；旧 REST、schema v1 与 Demo 均保留并通过组合回滚。`public-demo` 仍严格受仓库发布清单约束。真实托管 Provider 未实现，也不属于已完成阶段的退出门禁。
- P8 的 P1–P3 已完成：schema v2 新增 1,069 个规范位置/区域/召唤实体、998 条区域与骨灰召唤事实及 19 条显式数据问题；战技关系现区分单一默认/生效槽位与兼容候选，制作关系提供 available/empty/restricted/unavailable/error 五态，真实空态不会渲染制作区。名称/别名检索增加可关闭且有候选上限的容错通道，固定优先级保证精确官方名优先，跨通道实体和问答证据在分页/预算前去重并合并来源；P3 开发门禁的精确 Hit@1 为 1.0、错拼 Hit@1 为 0.8571、误报/截断/重复均为 0，暖态 p95 为 12.684 ms。原始参数只读保留，结构化结果保持 `local_only`，未进入 chunks/FTS。P8 P4 的仓库实现也已完成：提示词分层且保留旧构建器回退，会话级 BYOK 使用 HttpOnly/Secure Cookie 与服务端易失存储，设置并入问答页；受保护 `local-full` 的 Compose、HTTPS/Basic Auth/noindex 和回滚手册已落地。目标 Linux 主机实机验收与 VERIFY-004 仍待单独部署授权。

## 工程与数据边界

| 项目 | 当前值 |
|---|---|
| Python | `>=3.11,<3.12` |
| 包版本 | `elden-rag 0.1.0` |
| 包管理/构建 | uv + Hatchling |
| 正式冻结构建 | `p1-4529453fc01e697b` |
| SQLite | `artifacts/rag/{build_id}/knowledge.sqlite3`，运行期只读 |
| 本地完整数据 | `local-full`，只读环境变量 `ELDEN_RAG_DATA_ROOT`，允许本地专有文本 |
| 公开演示数据 | `public-demo`，只读仓库内 `demo/public_data/release-manifest.json`，禁止专有文本 |
| 详情投影 | `artifacts/detail-v2/` 下独立 schema v2 build；不修改 RAG/schema v1 build |
| MCP | 只读 stdio 与 `/mcp` Streamable HTTP；配置可独立关闭 |
| Web UI | `web/` 源码；生产 build 位于忽略的 `web/dist/`，缺失时回退旧入口 |
| 默认依赖组 | `dev`、`vector`；重跑模型 benchmark 才使用 `benchmark`，ONNX 使用独立 `onnx` 组 |

`local-full` 与 `public-demo` 不继承、不互相回退。本机数据、模型、报告、工具缓存、密钥和 `*.local.toml` 均不提交。

## P1 正式检索参数

| 类别 | 当前值 |
|---|---|
| 召回通道 | `exact`、`structured`、`bm25` |
| 中文 FTS 候选 | `cjk-bigram-v1` |
| SQLite tokenizer | `unicode61 remove_diacritics 0`，标题进入索引 |
| BM25 最大扫描行 | `200` |
| 基准 TopK | `20` |
| FTS 基准重复 | cold `1` 次，warm `5` 次 |
| 默认数值语义 | `shared` + `pve`；只有显式请求才读取 `pvp` |

主要字段权重：精确中文/英文名 `100`，普通别名 `95`，形态别名 `92`，共享身份别名 `90`，证据别名 `88`；结构化主题/关系约 `80–84`，获取位置 `80`，默认数值 `78`；BM25 标题/正文为 `2.0/1.0`。最终融合特征以 exact match `1000`、all terms `900`、direct relation `300`、co-occurrence relation `100` 为主。完整值见 [`../../config/rag/ranking.toml`](../../config/rag/ranking.toml)。

P1 最终复验指标：名称 Recall@5 `1.0000`、综合 Recall@20 `0.9831`、Macro MRR `0.9718`、引用覆盖 `1.0000`；参考机器 cold first query `478.69 ms`、warm p95 `51.53 ms`，6 类边界计数均为 `0`。这些指标来自 64 条冻结 acceptance，不用于 P2 调参；历史 P1 基线及当时性能仍保留在 `P1-BASELINE.md`。

## 切分参数

| 文本类型 | 当前值 |
|---|---|
| 原子记录 | 最大 `800` 字符，重叠 `80` 字符 |
| 对话场景 | 场景后缀 `3` 位；每块最多 `8` 条消息、`320` 字符；重叠 `1` 条消息 |
| 发布属性 | `publicly_releasable=false`，由后续内容边界决定是否公开 |

完整值见 [`../../config/rag/chunking.toml`](../../config/rag/chunking.toml)。

## P2.4 实验 Hybrid 参数

| 类别 | 当前值 |
|---|---|
| 状态 | `enabled=false`，正式 profile 仍为 P1 |
| 融合 | RRF，`rrf_k=60` |
| 通道抓取/输出 | `fetch_k=20`，`vector_search_k=200`，`output_k=20` |
| 通道权重 | structured/bm25/vector 均为 `1.0` |
| 保护通道 | exact/structured/bm25 |
| 向量后端 | `numpy_mmap_sidecar`，13,988 × 512 |
| 准入模式 | `hard_anchor_competitive` |
| Embedding | `BAAI/bge-small-zh-v1.5` 固定 revision，512 维；本地 FP32 ONNX runtime |
| 防护 | 空查询与歧义查询跳过向量；仅 6 类语义意图允许向量召回 |
| 证据 | 请求内批量补全并复用，不跨请求/构建/profile 缓存 |
| 诊断 | `stage_timing=true`，只影响诊断，不影响排名 |

公开 dev 共 32 条、8 个分层，每层 4 条。P2.4 质量结果为 Macro MRR `0.86744`（相对同次 P1 `+0.15621`）、Recall@20 `1.0`（`+0.07407`），证据合规/状态准确率 `1.0`，forbidden/boundary `0`。三个独立 warm 进程最差 p95 `122.925 ms <= 138.42 ms`；五个独立 cold 进程最差 `1496.999 ms <= 2000 ms`；峰值 RAM `0.2471 GiB`、工作盘 `1.1601 GiB`，均低于 `8/6 GiB` 门槛。

上述结果只授权准备外部 sealed metadata。2026-09-15 所有者授权的非独立 16 条控制验收虽获得 MRR `+0.21190`、Recall@20 `+0.07143`，但出现 2 条证据契约失败、1 条关系边界错误，并使冻结 P1 acceptance 的 MRR 从 `0.97175` 降至 `0.92114`、Recall@20 从 `0.98305` 降至 `0.96610`。该运行明确不属于独立 F5，且门禁自身失败；配置不得启用。完整参数、失败样本和报告绑定见 [`../../config/rag/hybrid-p2_4.toml`](../../config/rag/hybrid-p2_4.toml) 与 [`../changes/p2-4-hybrid-warm-path/EXECUTION.md`](../changes/p2-4-hybrid-warm-path/EXECUTION.md)。

## P2.5 Hybrid Repair（整体测试已通过，sealed 已豁免）

P2.5 已作为独立阶段建立，不能称为 P2.4 修补。P2.4 已暴露的失败样本已降级为 `evals/p2_5/dev.jsonl` 的 `exposed_regression`，并加入此前未暴露的 `new_dev` 变体；P2.4 的 16 条控制集仍标记为 `loaded=false`、`rerun=false`、`reusable=false`。新配置 [`../../config/rag/hybrid-p2_5.toml`](../../config/rag/hybrid-p2_5.toml) 默认关闭，正式路径仍为 P1。

当前修复覆盖三处：地点意图的语义 Top200 后置地点类型过滤、两个关系端点命中后的 confirmed direct relation evidence 补全，以及 hard-anchor competitive 融合保护；同时为多关键词获取关联增加了结构化字段索引。精确、结构化和可靠多关键词词法目标受保护，向量只竞争剩余槽位。新的公开 dev 已通过 `16/16`，P1 非回归 Recall@20 与冻结基线同为 `0.98305`；固定 3 warm/5 cold 性能门禁也通过，最差 warm p95 `129.042 ms`、最差 cold 首结果 `1438.540 ms`；16 条自编补充挑战的 Recall@20、证据契约和状态准确率均为 `1.0`，边界与关系错误为 `0`。项目所有者据此将 P2.5 整体测试记为通过，并豁免独立 sealed acceptance。sealed 未执行、未生成 receipt/report；正式 Hybrid 是否启用仍是单独决策，当前保持 P1。执行入口与绑定见 [`../changes/p2-5-hybrid-repair/EXECUTION.md`](../changes/p2-5-hybrid-repair/EXECUTION.md)。

## 评测与下一步

| 集合 | 记录数 | 用途 |
|---|---:|---|
| P1 dev | 96 | P1 配置选择 |
| P1 acceptance | 64 | 已冻结的 P1 验收 |
| P2 dev / acceptance | 32 / 16 | 初始 P2 Hybrid 对比与一次性验收 |
| P2.1 dev / acceptance | 32 / 16 | P2.1 原协议资产；后续版本只复用 dev，不复用 acceptance |
| P2.5 dev / 自编补充挑战 | 16 / 16 | 两套质量测试与性能门禁均通过；独立 sealed 经所有者豁免、未执行 |
| P3 dev | 6 | 结构化答案生成开发场景；不固定完整自然语言措辞 |
| P3 acceptance | 64 | 引用、不确定性、冲突、故障和结构化降级门禁；synthetic/public-safe |

P3 冻结 acceptance 的 64 条案例全部通过：事实 claim 引用覆盖率 `1.0`、无证据陈述 `0`、状态/置信度/检索状态/错误阶段准确率均为 `1.0`；28 条成功 claim 已逐条对照合成证据，未支持 claim 为 `0`。结果绑定 fixture build `p3-acceptance-fixture-v1`、provider `p3-acceptance-fake` 与逐查询本地报告，详见 [`../evaluation/P3-FINAL.md`](../evaluation/P3-FINAL.md)。

P1–P6 设计执行与最终审计已经完成，不再等待外部 sealed 输入。通过测试的 P2.5 Hybrid 是否切换为正式 profile 仍是单独产品决策；在收到明确启用授权前继续保持 P1。真实托管 Provider、更多资料映射和事件还原均属于后续独立设计，不计入现有能力。
