# 系统架构与数据流

更新于 2026-12-25。本文说明本地开发分支的架构。已部署版本与待办见[当前状态](../project/CURRENT-STATE.md)与[项目待办](../project/BACKLOG.md)。原版、法魂与重回巅峰共用 Web 与服务框架，各自绑定检索、详情、目录、图片与反馈资源。重回巅峰通过只读原版基线与差异表实现增量叠加。

## 离线构建

构建入口选择数据版本，校验来源、声明和适用范围。`ingest/` 负责标准化、占位过滤、跨库差异比对、实体关联与校验。构建器接收 `ProjectionInputs`，从中读取 `P0Snapshot` 和 `DetailProjection`，先校验再发布 SQLite 与清单。任一步失败都要保留原有有效版本。

| 产物 | 使用范围 |
|---|---|
| [标准库](../plans/STANDARD-STORE.md) | 维护实体、配置、机制、路线、来源和跨库对应关系。审核候选须与可展示的映射分开。 |
| 检索 SQLite，schema v1 | 实体、别名、结构化事实、获取与 FTS5 文本索引。叠加视图由 `storage/overlay.py` 维护。 |
| 详情 SQLite，schema v2 | 数值、获取、地图、人物、支线、配方、游戏机制与单库差异。 |
| 读取投影 | `catalog.sqlite3` 负责目录，`structured-search.json` 与 `fuzzy-index.bin/json` 加速结构化检索与纠错，`serving-reads.sqlite3` 支持证据预读和装备筛选。叠加索引按所在构建目录解析相对路径。 |
| 可选模型与图标包 | 文本向量可用 `numpy_mmap`。M1 和 M2 绑定相同版本的词条与图标，分别使用外观向量、图标向量和选区图库。详见[多模态启用条件](../plans/MULTIMODAL-DRAFT.md)。 |

[目录发布清单](../../config/rag/catalog-release.json)固定三个游戏库的目录总数、构建号与图片绑定。四份指南各自提供独立核验文件。七库验收时显式指定 `--catalog-version player-v5`，为每份指南各传入一次 `--guide-pin`。先在一次性副本上用 `scripts/check_serving_tree.py --verify-relocation` 核对各库和共享基线，再对隔离服务运行 `scripts/smoke_catalog_release.py`。搬迁测试在同级临时目录复制一份独立文件树，核对相对路径后重新加载，源目录始终保持原位。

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
    C -->|允许的实体集合| S
    A --> D[EntryDetailService 词条详情 / 机制 / 跨库 Diff / 关系]
    I --> V[按外观查找 / 选区识别 / 相似图标]
    V --> C
    I --> X[独立多库对照 / 已审核且可展示的对应关系]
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

| 模块 | 职责与依赖约定 |
|---|---|
| `domain` | 领域模型、构建快照、分词、证据归属、配置匹配和向量契约。禁止 I/O 与任何跨层依赖。 |
| `config` | 从显式路径加载运行配置与词法设置。保留 `from elden_rag.config import load_config`。配置形状错误在解析时报告。 |
| `ingest` | 读取来源、清理占位、构建差异、写入标准库，向 SQLite 构建器提供审核后的输入。 |
| `storage` | 持有 SQLite 连接、文件绑定、叠加视图与可释放的索引。武器类型按当前详情库延迟分组，仓库关闭时释放。 |
| `retrieval` | 查询规划、精确匹配、纠错、结构化检索、BM25、向量、融合和证据排序。只通过 `readers.py` 的只读契约与向量接口访问数据。 |
| `application` | 组装检索器与存储实现，编排搜索、目录、详情、随机词条、图标检索和多库对照。 |
| `answering` | 组装生成服务，核对证据范围、预算、引用和条件支持。对外生成默认关闭。 |
| `interfaces` | 多数据集挂载、REST、CLI 与只读 MCP。负责解析输入、状态码和展示字段裁剪。 |
| `evaluation` | 构建协调、离线评测、合成契约与发布清单校验。CLI 按需加载基准入口。 |

[依赖清单](../../config/rag/architecture-boundaries.json)与 `tests/rag/test_architecture_boundaries.py` 共同核对包覆盖、允许依赖图的环、绝对与相对导入、根包导入、可静态解析的动态导入及常见领域层 I/O。未登记、失效和重复的例外都会使测试失败。当前两个兼容入口在移除前均需迁移原调用方。

- `application/answer_runtime.py` 维持旧 Python 导入路径。新代码使用 `answering.runtime`。
- `storage/sqlite_builder.py` 仅在旧构造器未收到输入工厂时调用 `ProjectionInputs.defaults()`。显式注入后无需构造器导入来源解析器。

## 请求归属与资源释放

1. `interfaces/search_routes.py` 先解析当前库和可用范围，再调用同一套搜索逻辑。默认 `POST /v1/search` 返回完整合同。首页使用 `?view=player`，保留顺序、分页、分类、匹配配置与同名提示。问答和原有客户端继续使用完整证据。参见[条件搜索](../guides/SEARCH-CONDITIONS.md)。
2. 装备条件必须属于同一配置，价格与前置必须属于同一路线。跨库比对还要核对双方版本、可见性、对应关系和目标可达性。缺少依据时保留缺失状态。
3. 每次挂载单独验证共享文本塔，首个外观请求才创建会话。浏览器仅提交用户确认的选区像素。关闭弹窗、卸载页面或切库时停止请求、释放位图与画布。缺包降级与资源测量见[隔离验收](../guides/VISUAL-REHEARSAL.md)。

前端 `web/src/` 按搜索/目录、词条详情、对比、收藏、反馈与设置划分；独立人物关系图保留在分支 `codex/character-graph`。

## 数据与写入边界

- 产品仅支持 `local-full`，输入、索引与图片路径均显式提供；`tests/fixtures/` 合成资产仅作测试，永不作为运行回退。
- 反馈写入隔离的私有 SQLite；玩家收藏与进度仅存浏览器本地，不回写事实库。
- 展示原版与重回巅峰叠加共享基线可能指向不同构建号，清理旧构建前须同时核对当前、回滚与叠加基线引用。
