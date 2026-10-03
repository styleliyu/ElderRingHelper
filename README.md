# 艾尔登法环本地知识库数据

这是一个证据优先、可解释、可回退的《艾尔登法环》本地检索与 RAG 工程作品集。项目从可独立运行的 P1 词法检索开始，用冻结黄金集决定 P2 Hybrid 是否值得采用，在 P3 增加只消费 Evidence Bundle 的引用式回答，并于 P4–P6 补齐统一应用门面、只读 MCP 双入口、类型化详情投影和暖色 Web UI。P1–P6 设计执行与最终审计现已完成；P2.5 的公开 dev、性能门禁和所有者认可的自编补充挑战均已通过，原计划中的独立 sealed acceptance 经项目所有者豁免且未执行，正式检索仍保持 P1。系统不依赖厂商 SDK 即可完整复现；本机测试可选择启用 OpenAI-compatible 第三方接口，回答仍经过本地证据与引用校验。

## 作品集速览

下表是原P1–P6的历史阶段结果，不代表后续P10全部完成。最新[P10执行台账](docs/changes/p10-player-quality-upgrade/EXECUTION.md)与[总验收清单](docs/changes/p10-player-quality-upgrade/P6-AUDIT.md)区分工程交付、数据覆盖和真实模型质量：搜索/Wiki/人物目录与随机、反馈、玩家辅助已交付本地能力；获取/敌人数据覆盖、真实模型运行与人工审核仍有明确缺口。正式检索保持P1，未因本轮整理启用Hybrid或部署。

| 能力 | 可核验结果 |
|---|---|
| P1 检索 | 名称 Recall@5 `1.0000`，综合 Recall@20 `0.9831`，结果引用覆盖率 `1.0000` |
| P2 实验 | P2.5 整体测试通过：公开 dev `16/16`、性能门禁和自编补充挑战 `16/16` 均通过；独立 sealed 被所有者豁免，Hybrid 尚未切换为正式路径 |
| P3 回答 | 确定性离线 Provider 的64条冻结验收通过；claim引用结构覆盖率 `1.0000`，不是本轮真实模型语义质量 |
| P4 接入 | REST、CLI、MCP stdio/HTTP 共用只读门面；6 个工具、2 个资源，可独立关闭 |
| P5 详情 | schema v2 独立投影提供类型化机械数据、双向制作链和有界关系图；保留 schema v1 回滚 |
| P6 Web | 检索、详情、关系、制作与接入代表旅程通过；桌面/360px、键盘、发布扫描和旧 Demo 回滚已验证 |
| 公开演示 | 合成安全数据、只读 SQLite、同源 `/v1` API、启动前发布审计；新旧 UI 可并存 |

[文档导航](docs/README.md) · [系统架构](docs/architecture/OVERVIEW.md) · [P4–P6 执行台账](docs/changes/p4-mcp-entry-detail-ui/EXECUTION.md) · [新 UI 运行与回滚](docs/project/P6-UI.md) · [当前冻结状态](docs/project/CURRENT-STATE.md)

P10 的`benchmark-answer-live`默认只检查本地计划，显式`--execute`仍须可用凭据、供应商/价格/预算与逐Bundle外发许可。`review-answer-run`导入绑定完整答案和证据哈希的人工审阅；[操作与恢复说明](docs/changes/p10-player-quality-upgrade/P5-MODEL.md)。两入口不会代替普通问答或默认联网。

## 第一阶段数据源

- `elden-ring-data/msg`：游戏内简体中文文本，仅检出 `zhocn`。仓库未声明许可证，仅用于个人学习，不重新分发整理后的文本。
- `deliton/eldenring-api`：英文结构化实体 JSON，仅检出 `api/public/data`、README 和 MIT 许可证。
- 本地游戏文件：从 `item_dlc02.msgbnd.dcx` 与 `menu_dlc02.msgbnd.dcx` 提取《黄金树幽影》的简体中文 `dlc01` 文本层。`dlc02` 仅含占位文本，不纳入数据集。

两个 GitHub 来源的快照来自 2022 年；DLC 内容来自本地游戏安装。原 BWIKI 采集流程已经停用，现有旧清单仍保留在 `data/manifest.json` 和 `data/state.json`，但不会继续请求该站点。

## 数据范围

- 世界：地点、地图交互、世界交互、过场字幕
- 生物：BOSS、生物、NPC、NPC 对话
- 物品：武器、防具、盾牌、护符、战灰、骨灰、魔法、祷告、弹药、普通物品
- 数据：战技等机制性条目
- 攻略：游戏内教程与加载提示
- 职业：正式版的 10 个初始职业

排除图片、视频、历史版本、联机专用文本、玩家留言、服务条款和系统菜单噪声。结构化 JSON 中的 `image` 字段不会写入分类结果。

## 目录

```text
config/             数据、检索、排序和运行 profile 配置
demo/               本地完整模式与合成公开演示
docs/               当前状态、架构、评测和历史设计记录
evals/              分阶段 dev/acceptance 数据与冻结清单
legacy/bwiki/       已停用的 BWIKI 采集程序与配置，仅作归档
schemas/            数据、评测和回答 JSON Schema
scripts/            数据构建、验证与审计入口
src/elden_rag/      RAG 应用源码
tests/              自动测试
tools/              本地解包工具缓存，不进入 Git
web/                P6 Vite + TypeScript 新 UI，构建产物不进入 Git
artifacts/rag/      可重建的索引、模型投影和评测报告，不进入 Git
data/
├── sources/        GitHub 快照与本地游戏 DLC 提取源，不进入 Git
├── classified/     世界、生物、物品、数据、攻略、职业分类 JSONL
├── normalized/     合并后的统一 documents.jsonl
├── manifests/      来源版本、许可证、文件大小和 SHA-256
└── reports/        数据目录和质量报告
```

分类结果、来源快照和工具均可由本地流程重新生成，因此默认不提交到 Git。DLC 解包方法见 [`docs/WitchyBND使用指南.md`](docs/WitchyBND使用指南.md)。

## 重建第一阶段数据

```powershell
python .\scripts\build_phase1_dataset.py
```

该命令只读取已经保存在 `data/sources` 的来源快照，不访问网络，也不修改游戏目录。输出为 UTF-8 JSON/JSONL。

## 验证

```powershell
python -m unittest discover -s tests -v
python .\scripts\validate_phase1_dataset.py
```

第二阶段已在第一阶段检查基础上完成文本切分、Embedding 对比、可关闭的本地向量索引、Hybrid 准入评测和阶段冻结；早期 P2/P2.1/P2.2 候选均未通过联合门禁，P2.4 的原始候选通过公开开发集与性能门禁但未进入 sealed acceptance，P2.5 已修复地点召回、关系证据和 P1 锚点保护并通过新的公开 dev/性能门禁，正式检索基线仍为 P1。P3 已完成供应商无关答案契约、预算化 Bundle、结构化生成、引用审计、错误分层、安全降级、问答 CLI/API、运行诊断、合成公开数据、轻量演示以及最终冻结评测。真实厂商 SDK 不属于 P1–P3 退出门禁，当前公开验收保持无密钥、无网络可复现。

当前正式/实验路径、构建版本、检索权重、切分、评测和性能参数集中记录在 [`docs/project/CURRENT-STATE.md`](docs/project/CURRENT-STATE.md)。

## P0 数据增强

P0 在保持 `data/normalized/documents.jsonl` 兼容的前提下，新增按稳定游戏 ID 对齐的中英文实体、带版本的 PvE 数值、获取信息、攻略评价、火焰主题标签，以及带逐字原文证据的小型人物关系层。当前使用本地 `regulation.bin` 的只读副本及中英文游戏文本，并接入 `er-archipelago` 从原版游戏数据派生、以完整物品 ID 对齐的位置记录；不导入许可证不明的位置清单或社区攻略。

```powershell
python .\scripts\build_p0_knowledge.py
python .\scripts\validate_p0_knowledge.py
```

GitHub 补充源固定到审核过的提交和文件白名单，可使用
`python .\scripts\fetch_p0_github_sources.py` 重建。下载清单包含位置事实，以及 Smithbox、ERDB、fromsoftware-rs 的许可证和解析依据；不会整仓下载或执行第三方代码。

详细字段、分类依据、事实/观点边界及已知缺口见 [`docs/P0数据模型.md`](docs/P0数据模型.md)。

人物关系输出位于 `data/p0/character_relationships.jsonl`，可视化草图位于 `data/p0/character_relationships.mmd`。每条边明确保存起点、关系类型、终点、方向、确定程度、直接事实或剧情推断、原文摘录和来源。首版是核心人物小样本，不代表完整剧情关系网。

## 本地关键词检索

无需向量数据库即可直接检索 P0 实体。结果按人物、职业、物品、生物和地点分组，综合中英文名称、别名、游戏原文描述、NPC 对话、世界文本、PvE 数值、获取位置与主题标签排序；第一阶段中已验证的10个初始职业作为只读补充结果，默认数值只读取 `shared` 和 `pve`，不会混入 PvP 专用记录。每条结果会返回原文摘录与 `source_refs`；同类型同名记录在展示层折叠，但 `variant_entity_ids` 仍保留全部稳定 ID。

```powershell
python .\scripts\search_p0_knowledge.py 火焰流
python .\scripts\search_p0_knowledge.py "black flame" --limit 5
python .\scripts\search_p0_knowledge.py 宁姆格福 --type "地点,物品"
python .\scripts\search_p0_knowledge.py 出血构筑 --type 武器 --json
python .\scripts\search_p0_knowledge.py 流浪骑士 --type 职业
```

“流”“流派”“构筑”只作为查询表达被移除，不把主题固定为火焰。常见伤害、异常状态和属性词支持中英文扩展，其他关键词仍按原文匹配。`config/p0_entity_overrides.json` 已校对 158 条核心人物与 Boss 映射；其中没有独立 `NpcName` 行的米凯拉与葛德文使用明确标注、无伪造游戏 ID 的游戏原文身份记录。共享身份别名与形态专属别名分开，NPC 对话和世界文本只会挂到身份主记录或明确匹配的形态，仍不推断说话者身份。文本输出优先显示关联原文及关联原因；同名本体/DLC 记录合并时会标为 `mixed`，不会误标成 DLC 独占。

## 新检索应用工程基线

新的 `elden-rag` 应用使用 Python 3.11 与 uv 管理独立环境。P1-T7 已在 P1-T6 的基础上加入版本化中文 FTS5/BM25 配置：开发集比较词语、双字和组合预切分，当前选择 `cjk-bigram-v1`；名称/别名精确索引始终独立保留。P1-T8 已将精确、结构化和 BM25 保持为三个可解释、互不暗中融合的召回通道；每个候选带有命中字段、通道分数、证据 ID、构建 ID 和诊断。离线构建通过完整性和引用校验后才切换当前 manifest，运行期仓储以只读模式打开：

```powershell
uv run elden-rag build
```

数据库位于 `artifacts/rag/{build_id}/knowledge.sqlite3`，当前版本由 `artifacts/rag/current-manifest.json` 指向；P0 构建与检索脚本保持不变。

FTS 候选配置见 [`config/rag/lexical.toml`](config/rag/lexical.toml)，仅开发集可用于选择；可复现基准命令为：

```powershell
uv run elden-rag benchmark-fts
```

报告写入 `artifacts/rag/{build_id}/reports/fts-benchmark.json`，不使用验收集，也不实现最终 Retriever 排序。

P1-T8 的字段权重见 [`config/rag/ranking.toml`](config/rag/ranking.toml)，只绑定开发集报告，不读取验收集调参。可复现三路通道报告命令为：

```powershell
uv run elden-rag benchmark-retrieval
```

报告写入 `artifacts/rag/{build_id}/reports/retriever-benchmark.json`；该报告保留逐查询候选、禁止结果和证据覆盖，并明确不做意图路由或跨路最终排序。默认数值结构化通道只读取 `shared/pve`，显式 `pvp` 不会回退到默认数值。

## P2 本地向量索引（可选）

P2.1 已完成实现和 dev-only 后端对比：P1 protected admission、证据补水、NumPy mmap 与扁平 Qdrant 对照后端均已接入，但 24 个候选没有一个通过完整质量/边界/性能联合门禁，因此未读取一次性 acceptance，正式路径继续保持 P1。已通过 `freeze-p2-1` 生成不可覆盖的结案报告与 manifest。具体执行记录和复现命令见 [`docs/changes/p2-1-hybrid-admission/EXECUTION.md`](docs/changes/p2-1-hybrid-admission/EXECUTION.md) 与 [`evals/README.md`](evals/README.md)。

P2-T3 在冻结的 P1 build 上使用 T2 选定的 `BAAI/bge-small-zh-v1.5` revision 构建 Qdrant Local 派生索引。向量通道默认不参与 P1 服务；显式关闭时不加载 Qdrant 或模型，并回退到完整 P1 路径。索引按实体类型、base/DLC、stat context 和公开标记过滤，payload 不保存原文；打开索引时会核对全部 point、payload 和向量哈希。P2-T4 已在开发集比较 RRF/有限加权并完成一次冻结 acceptance 门禁；纯 P2 实体排序 Macro MRR 增益约 `+0.1202`，但离线证据契约审计确认 Hybrid 丢失了部分结构化证据，且 p95 约 `514.02 ms`，超过 `138.42 ms` 预算。因此完整质量门禁与总门禁均未通过。P2-T5 判定 Reranker 不触发、未下载重排模型，并将正式 profile 冻结为 P1。

P2.2 已完成 Hybrid 修复实现：长句 entity/identity/form 锚点、显式 form 的 sibling 抑制、hard-anchor/competitive/weak 分层融合、批量证据补全、Structured/NumPy 过滤索引、local-only 模型启动与真实 cold 测量协议均已接入。匹配计划的 NumPy manifest 已从同模型、同 revision、同 chunk universe 的已校验投影生成并重新绑定 P2.2 filter index。真实 dev 将 9 个注册组合折叠为 3 个不同候选；质量增益、状态和边界通过，但 2 条证据契约失败，warm p95 为约 `159.98–188.01 ms`，cold 最差约 `7.44 s`，所以 `eligible_count=0`，外部 acceptance 未读取，正式 profile 继续保持 P1。完整执行记录见 [`docs/changes/p2-2-hybrid-recovery/EXECUTION.md`](docs/changes/p2-2-hybrid-recovery/EXECUTION.md)。

```powershell
uv run elden-rag build-vector-p2-2
uv run elden-rag benchmark-hybrid-p2-2 --split dev `
  --vector-manifest artifacts\rag\p1-4529453fc01e697b\p2_2\numpy_mmap_sidecar\vector-manifest.json `
  --model-cache-dir D:\Tools\elden-rag\models
uv run elden-rag freeze-p2-2
```

P2.2 acceptance 不是调参输入，只能在唯一 dev 候选锁定后从工作区外显式注入；缺少 sealed SHA/count/schema、已有 receipt/输出或候选未锁定时会 fail-closed。协议和复现说明见 [`evals/README.md`](evals/README.md) 与 [`docs/changes/p2-2-hybrid-recovery/DESIGN.md`](docs/changes/p2-2-hybrid-recovery/DESIGN.md)。

P2.3 将 Embedding 运行时替换为本地 FP32 ONNX：四条可行性探针和冷启动门禁通过，完整 32 条 dev 的质量、证据和边界也通过，但 warm p95 `146.68 ms` 超过 `138.42 ms` 门槛，因此未锁定候选。P2.4 通过请求内证据复用降低重复仓储读取，在不改变排名参数和 32 条 dev 结果的前提下，将三个独立 warm 进程的最差 p95 降到 `122.925 ms`；五个独立 cold 进程最差 `1496.999 ms`，也低于 `2000 ms` 门槛。2026-09-15 所有者授权的非独立 16 条控制验收虽有质量增益，但因证据契约、关系边界和 P1 非回归失败而未通过；它也不满足独立 sealed F5 条件。P2.4 继续保持 `enabled = false`。详见 [`docs/changes/p2-3-hybrid-feasibility/EXECUTION.md`](docs/changes/p2-3-hybrid-feasibility/EXECUTION.md) 与 [`docs/changes/p2-4-hybrid-warm-path/EXECUTION.md`](docs/changes/p2-4-hybrid-warm-path/EXECUTION.md)。

P2.5 是独立的 Hybrid Repair 阶段，不是 P2.4 修补：已暴露样本降级为回归/dev，并加入新的公开语义变体。修复包括地点语义 Top200 后置类型过滤、两个关系端点命中后的 confirmed relation evidence 补全、exact/structured/可靠多关键词 hard-anchor 保护，以及获取关联的结构化字段索引；向量只竞争剩余 Top20 槽位。P2.5 新配置仍为 `enabled = false`，正式路径保持 P1。公开 dev 与固定 3 warm/5 cold 性能门禁复现时，必须显式提供已冻结的本地 FP32 ONNX runtime manifest：

```powershell
uv run elden-rag benchmark-hybrid-p2-5 `
  --runtime-manifest <external-p2-3-onnx-runtime-manifest>
uv run elden-rag benchmark-hybrid-p2-5-performance `
  --dev-report <selected-p2-5-dev-report> `
  --runtime-manifest <external-p2-3-onnx-runtime-manifest>
```

本轮公开 dev 已通过 `16/16`，性能门禁最差 warm p95 `129.042 ms`、最差 cold 首结果 `1438.540 ms`，所有者认可的 16 条自编补充挑战也全部通过。项目所有者决定以这些证据将 P2.5 整体测试记为通过，并豁免原计划中的独立 sealed acceptance；sealed receipt/report 未生成，不宣称执行过独立盲验。该决定不等同于启用 Hybrid，当前正式路径仍为 P1。详见 [`config/rag/hybrid-p2_5.toml`](config/rag/hybrid-p2_5.toml) 与 [`docs/changes/p2-5-hybrid-repair/EXECUTION.md`](docs/changes/p2-5-hybrid-repair/EXECUTION.md)。

模型权重和 uv 下载缓存应放在 D 盘，例如 `D:\Tools\elden-rag\models` 与 `D:\Tools\uv-cache`。构建命令、manifest、Hybrid 对比命令和报告见 [`evals/README.md`](evals/README.md)。P2 acceptance 已按一次性规则用于 Hybrid 门禁，没有用它调参。

```powershell
uv sync
uv run pytest tests/rag -q
uv run elden-rag --help
uv run elden-rag config config/rag/public-demo.toml
```

默认同步组已包含完整测试所需的 `dev` 与 `vector` 依赖；只有重建或重跑开发集 benchmark 时才需要额外执行 `uv sync --group benchmark`。P2 acceptance 报告一旦存在便禁止覆盖，不能用该命令重复验收。

`config/rag/local-full.toml` 只从 `ELDEN_RAG_DATA_ROOT` 读取本机完整数据位置；`config/rag/public-demo.toml` 只使用仓库内发布清单。两种配置不相互继承，缺失数据时也不会交叉回退。本机路径、密钥和本地覆盖配置不得提交，可放在环境变量或被忽略的 `config/rag/*.local.toml` 中。

## P4–P6 接口、详情与 Web UI

P4 为现有 REST/CLI 增加共用只读门面，以及可独立启停的 MCP stdio 与 Streamable HTTP 入口；P5 在独立 schema v2 build 中提供类型化机械详情、双向制作链和有界关系子图，不覆盖现有 RAG/schema v1 build；P6 的 `web/` 提供检索、词条详情、关系/制作和证据问答聊天页。运行、迁移和回滚说明分别见 [`docs/project/MCP.md`](docs/project/MCP.md)、[`docs/project/P5-MIGRATION.md`](docs/project/P5-MIGRATION.md) 与 [`docs/project/P6-UI.md`](docs/project/P6-UI.md)。

```powershell
npm --prefix web ci
npm --prefix web run verify
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

聊天页调用本机 `/v1/answer`。在 `local-full` 服务中打开顶部“设置”，填写 DeepSeek 密钥即可即时启用问答，无需重启。网页首期固定使用 DeepSeek 官方 `https://api.deepseek.com`，默认模型为 `deepseek-flash`，也可选择 `deepseek-v4-pro`；密钥只保存在当前后端进程内存中，不进入 URL、浏览器存储、配置文件、日志、诊断或接口响应，服务重启后需要重新填写。

如果需要把 OpenAI-compatible Provider 固定为启动配置，仍可使用 `[answering]` 与环境变量作为高级兼容入口：

```powershell
$env:ELDEN_RAG_PROVIDER_CREDENTIAL = '你的密钥'
```

高级模板已注释在 [`config/rag/local-full.toml`](config/rag/local-full.toml) 中。密钥值不得写入 TOML 或 Git。网页设置仅允许 `local-full` 本机回环访问，`public-demo` 不开放密钥设置接口。

两个跟踪 profile 在生产 build 存在时默认把根路径跳转到 `/ui/`；关闭 `ui.default_entry` 可恢复旧根入口，关闭 `ui.enabled` 可完全撤下新壳。旧静态 Demo 位于 [`demo/README.md`](demo/README.md)，仍保留于 `/index.html` 并在新 build 缺失时承担根入口；`public-demo` 始终只读取仓库内发布清单。

Linux 服务器的 `public-demo` 容器部署、健康检查、更新与回滚步骤见 [`docs/deployment-linux.md`](docs/deployment-linux.md)。

![公开演示界面](docs/architecture/demo-public.png)

## 最终审计

本机具备完整 P0 输入和冻结 build 时，可一键重跑锁文件、编译、全量测试、P1 acceptance、公开数据重建、发布扫描、64 条 P3 acceptance 与设计漂移审计：

```powershell
.\scripts\run_final_audit.ps1
```

本机已有忽略的 P1/P2 冻结报告时，可使用 `-ReuseFrozenStageReports` 跳过 P1 重跑；缺少这些报告时脚本会明确失败。只有公开仓库数据时，应按[最终评测报告](docs/evaluation/P3-FINAL.md)中的公开流程独立验证 P3 协议、重建 public-demo 并执行发布扫描。逐查询结果写入忽略的 `artifacts/rag/p1-4529453fc01e697b/reports/final-audit.json` 和 `p3-answer-acceptance.json`。
