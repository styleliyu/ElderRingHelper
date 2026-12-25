# 系统架构与数据流

更新于 2026-12-24。当前交付态与待办见[当前状态](../project/CURRENT-STATE.md)与[项目待办](../project/BACKLOG.md)。原版、法魂与重回巅峰标准模式共用 Web 与服务框架，各自绑定独立的检索、详情、目录、图片与反馈资源；重回巅峰通过共享只读原版基线与差异表实现增量叠加。

## 离线构建

原始游戏文本、参数、机制声明与审核过的补充来源，经 `scripts/` 与 `ingest/` 标准化、占位过滤（`ingest/tht_placeholders.py`）、跨库差异比对、实体关联与校验后，构建以下运行期只读产物：

- **离线标准库（[STANDARD-STORE](../plans/STANDARD-STORE.md)）**：规范化实体、配置、机制、路线与跨库对应关系，留存本地供审计与导出。
- **检索 SQLite（schema v1）**：实体、别名、结构化事实、获取与 FTS5 文本索引；重回巅峰以叠加视图（`storage/overlay.py`）共享原版基线。
- **详情 SQLite（schema v2）**：类型化机械数值、获取、地图、人物、支线、配方、游戏机制与跨库参数差异投影。
- **预计算派生索引**：
  - `catalog.sqlite3`（完整目录分页与筛选）与 `structured-search.json`（结构化加速）；
  - `fuzzy-index.bin/json`（名称纠错）；
  - `serving-reads.sqlite3`（证据批量预读与装备数值条件过滤投影，采用 POSIX 便携相对基线路径）；
  - 可选 `numpy_mmap` 向量 sidecar（共享 ONNX 编码器，按库隔离向量与查询缓存）。
- **版本门禁**：三库目录总数、构建号与图片绑定由 [config/rag/catalog-release.json](../../config/rag/catalog-release.json) 驱动，并通过 `scripts/check_serving_tree.py --verify-relocation` 与 `scripts/smoke_catalog_release.py` 验收。

## 在线请求

```mermaid
flowchart TD
    U[Web / REST / CLI / MCP] --> I[interfaces 协议适配与多库路由]
    I --> A[application 应用服务]
    A --> S[SearchService 查询规划与检索编排]
    S --> F[数据驱动 content_scope 与自动条件解析]
    F --> R[精确 / 结构化 / BM25 / 可选向量]
    R --> P[融合 / 拒识准入 / 去重折叠 / 证据投影]
    A --> C[CatalogService 范围解析 / 完整目录分页]
    C -->|带详细筛选的 HTTP 检索：允许实体集合| S
    A --> D[EntryDetailService 词条详情 / 机制 / 跨库 Diff / 关系]
    DB[(只读投影与 relation_reads 高速批查)] --> R
    DB --> C
    DB --> D
    P --> E[Evidence Bundle 与预算]
    E --> G[Provider 生成（公网默认关闭）]
```

- **搜索与拒识**：`QueryPlanner` 区分字面名称、无锚点专名所有格、字面地名、口语效果描述、结构化数值条件与混合查询；不存在的名称与地名仅在存在可信拼写纠错时返回 `weak_results`，不将弱噪声放入正式结果。支持离线可选 `trace_sink` 阶段诊断（`retrieval/trace.py`），线上零额外开销且不留存用户输入。
- **范围能力声明**：`domain/scope.py` 根据目录覆盖率生成 `content_scope` 能力并挂载至 `/v1/datasets` 与 `/v1/diagnostics`；各查询接口统一返回 `requested_scope`、`effective_scope`、`scope_adjusted` 及调整原因，并支持 `strict_scope=true` 返回 HTTP 422。
- **详情高速读取**：`storage/relation_reads.py` 对武器战技、怪物掉落、文本块、追忆反查与同名装备采用索引引导两步批查与只读内存反查缓存，避免 SQLite 叠加视图全表物化，同时保留原 SQL 作为显式后备校验路径。

## 模块边界与门禁

- `domain`：无 I/O 纯领域模型与契约（**零跨层依赖，由 CI 强制门禁守护**）。
- `ingest`：来源解析、占位清理、差异构建与标准库写入。
- `storage`：SQLite / 叠加库 / 预计算读取投影 / 向量存储与高速只读关系查询。
- `retrieval`：查询规划、分词、精确/纠错/结构化/BM25/向量召回、融合折叠与离线诊断。
- `application`：搜索、目录、详情、随机词条、机制与差异展示编排及 `KnowledgeFacade`。
- `answering`：证据包与生成问答审计（公网默认关闭）。
- `interfaces`：FastAPI REST、多数据集挂载（`datasets.py`）、CLI 与只读 MCP。
- `evaluation`：离线评测、合成契约与发布清单校验。

跨层依赖边界登记在 [config/rag/architecture-boundaries.json](../../config/rag/architecture-boundaries.json)，由 `tests/rag/test_architecture_boundaries.py` 在本地与 CI 核对绝对导入、相对导入及根包导入，拒绝新增、失效和重复的例外。另检查领域层的常见 I/O。FTS、检索和纠错基准只由 CLI 按需加载 evaluation 下的入口。

前端 `web/src/` 按搜索/目录、词条详情、对比、收藏、反馈与设置划分；独立人物关系图保留在分支 `codex/character-graph`。

## 数据与写入边界

- 产品仅支持 `local-full`，输入、索引与图片路径均显式提供；`tests/fixtures/` 合成资产仅作测试，永不作为运行回退。
- 反馈写入隔离的私有 SQLite；玩家收藏与进度仅存浏览器本地，不回写事实库。
- 展示原版与重回巅峰叠加共享基线可能指向不同构建号，清理旧构建前须同时核对当前、回滚与叠加基线引用。
