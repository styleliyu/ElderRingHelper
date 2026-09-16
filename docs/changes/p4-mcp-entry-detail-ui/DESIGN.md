# P4 MCP 双入口、词条详情与暖色 UI 变更设计

- 文档状态：草稿
- 设计标识：p4-mcp-entry-detail-ui-v1
- 设计类型：变更
- 设计对象：Elden RAG 的应用入口、结构化词条详情、SQLite 派生投影与浏览器 UI
- 输入包状态：已确认
- 执行文档：`EXECUTION.md`
- 最后更新：2026-09-15

## 1. 审核摘要

- 用户可见变化：现有知识库将同时提供 REST 与 MCP 两种只读入口，并新增按词条类型组织的详细页、人物关系网、制作链和暖色简约检索界面。
- 当前到目标：保留现有 RAG 检索、答案层和 `/v1` 兼容接口，在其上提取统一应用门面；结构化机械数据经独立领域模型和 SQLite 表投影，由 REST、MCP、CLI 与 UI 复用。
- 影响范围：`application` 服务边界、FastAPI 与新增 MCP 适配器、P0/详情领域模型、SQLite 构建与仓储、配置/发布审计、前端工程、契约测试和数据质量门禁。
- 主要取舍：浏览器只消费 REST，MCP 不反向调用 REST；机械数据不进入 RAG Chunk；本地 1.17.1 参数是本地完整模式真源，外部开源项目只作离线交叉验证；旧静态 Demo 保留到新 UI 通过门禁。
- 审核重点：请重点确认新增接口的兼容策略、结构化数据与 RAG 的隔离、配方/弹药建模、人物关系事实边界，以及 public-demo 不读取或泄露本地参数的安全门禁。

## 2. 目标、范围与成功标准

### 2.1 需求与成功标准

| ID | 目标行为或质量要求 | 可观察成功标准 |
|---|---|---|
| REQ-001 | REST、MCP 与 CLI 复用同一只读应用语义，不出现协议分叉。 | 对冻结输入运行跨入口契约测试，业务状态、实体 ID、分页游标和详情区块一致；仅传输包装不同。 |
| REQ-002 | 提供本地客户端可用的 MCP `stdio` 入口和可挂载到现有 ASGI 应用的 `/mcp` Streamable HTTP 入口。 | 两种传输均完成初始化、工具调用、资源读取、错误和关闭生命周期测试，且不暴露写工具。 |
| REQ-003 | 为不同词条提供类型化详情，同时保留通用身份、别名、来源、获取方式和文本证据。 | 武器、防具、法术、人物、材料/消耗品、地点和普通词条的代表样例只出现适用区块；缺失区块带可区分的缺失原因。 |
| REQ-004 | 展示可追溯的装备与法术机械数据，并正确区分版本、上下文、强化等级和质变。 | 代表装备的基础值、强化行、需求、补正、减伤/防御、异常累积或消耗与本地参数抽样一致；不能计算的最终面板值不被伪造。 |
| REQ-005 | 支持“由什么制作”和“可做成什么”的双向制作查询。 | 187 个已提取配方和 458 条材料到产物边通过构建校验；产物详情可查材料，材料详情可查产物，数量和来源可追溯。 |
| REQ-006 | 人物详情提供有界、可解释的关系子图。 | 一至二跳查询可分页，图和列表使用同一响应；每条边保留直接事实/剧情推断、确定性及证据，稀疏时明确显示覆盖不足。 |
| REQ-007 | 初步升级为暖色简约 UI，覆盖检索、详情和 REST/MCP 接入页面。 | 桌面与 360px 窄屏代表旅程通过；URL 可分享；键盘可操作；关系图有列表降级；空、错、加载和数据受限状态完整。 |
| REQ-008 | 对现有 `/v1/search`、`/v1/answer`、`/v1/entities/{id}` 和旧链接保持兼容，并可独立回滚新能力。 | 旧 OpenAPI 快照和行为测试无回归；新端点为加法式；关闭 MCP/详情/UI 任一开关后旧服务仍可启动和查询。 |
| REQ-009 | 保持 `local-full` 与 `public-demo` 的数据所有权和发布边界。 | public-demo 构建只接受仓库内已审核公开源；故意放入本地参数路径、记录 ID 或专有文本时发布审计失败；运行时无本地回退。 |
| REQ-010 | 当前新增结构化数据不扩展 RAG 语料，需扩充的叙事资源只保留为后续消息。 | RAG 文档和 Chunk 数量在本变更数据构建前后不因详情数据变化；延期资源有明确清单且不进入索引。 |
| REQ-011 | 新能力具备可重建、可诊断和有界输出的运行质量。 | 同输入构建哈希稳定；API/MCP 报告同一 `build_id` 与数据版本；限流、分页、超时、日志脱敏和数据库版本拒绝路径有自动化验证。 |

### 2.2 范围与非目标

- 范围内：统一只读应用门面；MCP 工具、资源与两种传输；类型化 `EntryDetail`；装备/法术机械详情；制作配方及双向边；一至二跳关系子图；加法式 REST 端点；Vite + TypeScript 前端；Cytoscape.js 关系图；数据构建、来源、测试、发布审计、迁移和回滚文档。
- 范围外：数据编辑后台、远程写操作、账户/多人权限、云部署、完整剧情知识图谱、无来源的文本共现关系、任意玩家属性组合的完整伤害模拟器、自动抓取社区语料。
- 非目标：不重写现有 RAG 检索、答案生成、引用审计或索引架构；不把装备数值、参数行、配方和图边切成 RAG Chunk；不发布 `regulation.bin`、提取后的完整参数、内部绝对路径或其他专有内容。

### 2.3 治理与约束

- 治理级别：严格。
- 约束：项目继续使用 Python 3.11、Pydantic 2、FastAPI 和可删除重建的只读 SQLite；新增生产依赖必须锁定并通过兼容测试；`ELDEN_RAG_DATA_ROOT` 只服务 `local-full`；public-demo 只能使用发布清单声明的仓库内数据；新 UI 验收前不替换旧 Demo；实施必须按“扩展—迁移—收缩”推进。
- 输入包状态“已确认”只授权编写本设计，不代表本设计获批或实施授权。

## 3. 证据与问题定义

### 3.1 当前行为与证据

- FACT-001：FastAPI 当前提供搜索、回答、实体、健康、诊断和版本接口，OpenAPI 位于 `/v1/openapi.json`；证据：`src/elden_rag/interfaces/api.py::create_app` 与 `tests/rag/interfaces/openapi-contract.snapshot.json`，核验日期 2026-09-15。
- FACT-002：现有 `EntityResponse` 已聚合实体、别名、事实、数值、获取、证据、关系和关联实体，但字段仍是通用字典集合；证据：`src/elden_rag/application/search_service.py::EntityResponse`、`SearchService.get_entity`。
- FACT-003：当前静态页面已能打开 `#entity/{id}` 详情，但详情是通用卡片，关系是线性列表；证据：`demo/app.js::renderEntity`、`renderRelations` 与 `demo/README.md`。
- FACT-004：当前 SQLite 有 `entities`、`aliases`、`facts`、`stats`、`acquisitions`、`relations` 和 `chunks`，没有配方、材料边、类型化机制区块或详情版本表；证据：`src/elden_rag/storage/schema.sql`。
- FACT-005：P0 现有 4,246 个双语实体、1,587 条数值、4,786 条获取和 22 条人工校对人物关系；人物关系只是高频核心人物小样本；证据：`data/p0/quality_report.json`、`docs/project/CURRENT-STATE.md`，核验日期 2026-09-15。
- FACT-006：现有关系模型强制区分 `direct_fact` 与 `plot_inference`，推断必须附说明和证据；证据：`src/elden_rag/domain/p0.py::CharacterRelationship.preserve_fact_inference_boundary`。
- FACT-007：`public-demo` 配置禁止专有文本和本地数据根回退；当前实体详情仅在已审核 public-only manifest 下暴露结构化行，并裁剪本地记录标识；证据：`src/elden_rag/config.py::load_config`、`resolve_content_source` 与 `src/elden_rag/application/search_service.py::SearchService.get_entity`。
- FACT-008：本地 `regulation.bin` 快照版本码为 `11711000`，已使用 WitchyBND 3.0.1.0 提取 18 个与详情相关的 Param 表；证据：`data/sources/detail-structured/source_manifest.json`，核验日期 2026-09-15。
- FACT-009：配方抽取已经得到 187 个唯一产物、458 条材料到产物边、108 个唯一材料且全部连接到现有实体；148 个产物已连接，另有 39 个箭矢/弩箭产物待补实体目录；证据：`data/sources/detail-structured/recipes.jsonl`、`recipe_edges.jsonl`、`unlinked_recipe_outputs.jsonl` 与 `source_manifest.json`。
- FACT-010：本地已保存 ERDB、Elden Ring Weapon Calculator 与 EldenRing API 三个 MIT 参考仓库；其数据版本或 ID 体系不满足直接作为当前数值真源的条件；证据：`data/sources/detail-structured/source_manifest.json::reference_repositories`。
- FACT-011：当前生产依赖已有 FastAPI、Pydantic 与 Uvicorn，尚无 MCP SDK、前端构建链或 Cytoscape.js；证据：`pyproject.toml` 与仓库根目录，核验日期 2026-09-15。
- FACT-012：SQLite 构建清单和仓储当前硬性接受 schema version 1，详情表变更必须配套版本升级；证据：`src/elden_rag/storage/sqlite_builder.py::BuildManifest`、`ReadOnlyRepository._load_manifest`。

### 3.2 目标行为与代表场景

- 正常：用户在检索页搜索“名刀月隐”，进入装备详情，查看身份、获取方式、基础/强化/质变维度数据和证据；同一实体 ID 由 REST、MCP 与 CLI 得到语义一致的详情。
- 正常：用户查看一个可制作物品，页面列出每份产出所需材料与数量；进入某个材料后反向看到它可制成的产物；配方行标明游戏版本和来源。
- 正常：用户打开人物详情，在关系网中查看一跳关系，主动展开到二跳；选择边后看到关系类型、方向、事实/推断标记和证据，同时可切换等价列表视图。
- 正常：开发者打开“接入方式”页，复制 REST 基址、OpenAPI 地址、MCP stdio 配置或 `/mcp` 地址，并能看到当前 profile、build 与可用工具。
- 边界：39 个配方弹药产物沿用 `er:weapon:<game_id>` 稳定 ID 与 `weapon` 主类型，通过 `detail_kind=ammo` 和弹药子类呈现，不为详情展示重新编号。
- 边界：只有基础参数而缺少玩家属性时，详情展示基础/倍率/补正等级及计算条件，不输出声称精确的最终面板攻击力。
- 边界：关系只有 0 或少量边时，页面显示“当前审核关系覆盖有限”和列表空态，不由文本共现生成边。
- 边界：public-demo 无权访问本地机械数据时，响应返回 `availability=restricted_by_profile`，而不是读取本地文件或假装数值为零。
- 失败：未知实体使用统一 `not_found` 业务错误；无效游标、深度或分页参数使用 `invalid_request`/`cursor_mismatch`；数据库版本不匹配使用 `index_not_ready`；REST 映射到状态码，MCP 映射到结构化错误内容。
- 失败：MCP HTTP 被关闭时 REST 与 stdio 可独立运行；新 UI 构建产物不存在时服务不影响 `/v1`，仍可使用旧 Demo 或纯 API。

### 3.3 推断、待验证项与基线

- 基线：提交 `2df33a3dfcab237be01353289fac54f84e2b1469`；写文档前工作树干净；本地详情数据包属于被忽略数据，不在提交范围；证据日期 2026-09-15。
- INFER-001：现有 `SearchService` 同时承担编排与 HTTP 所需投影，直接让 MCP 调用其全部方法会继续扩大职责；依据：`SearchService` 已包含搜索、实体、健康及多种投影方法。目标是以薄 `KnowledgeFacade` 固化协议无关请求/响应，同时逐步复用而非重写现有服务。
- INFER-002：配方、装备参数和关系图是确定性结构化查询，进入 RAG 会降低精度、增加索引体积并模糊版本；依据：这些记录具有稳定 ID、明确字段和双向连接，且当前需求是详情展示而非语义召回。
- INFER-003：Vite + TypeScript 足以模块化当前无框架页面，暂不引入 React 可减少迁移面；依据：当前 UI 交互规模有限，主要复杂组件只有关系图。
- VERIFY-001：武器基础行、强化倍率、补正曲线、质变组合和异常累积的组合规则覆盖率；验证边界：用本体普通武器、特殊武器、盾、法杖/圣印记、弓弩和 DLC 各至少一个金样本，与 1.17.1 本地参数及离线计算器交叉验证，未通过的字段不发布。
- VERIFY-002：可与 Python 3.11、当前 FastAPI/Pydantic 约束共同解析的 MCP Python SDK 精确版本；验证边界：仅测试官方 Python SDK、`stdio`、Streamable HTTP、结构化输出和 ASGI 生命周期，形成 `uv.lock` 后方可进入 P4 集成，不扩大为 SDK 选型重做。参考：[官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk)、[ASGI 挂载说明](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/run/asgi.md)。
- VERIFY-003：181 个解锁事件旗标到中文制作笔记实体的稳定映射；验证边界：只接受本地参数/文本中可重复的 ID 连接或人工审核映射，英文提示仅作校验；无法确认时保留事件旗标并显示“解锁来源待映射”。
- VERIFY-004：`SpEffectParam` 中可安全解释的效果字段白名单；验证边界：只为已选代表词条验证字段语义，未知效果保留原始受控标识或省略，禁止整表透传。
- VERIFY-005：Cytoscape.js、Vite 与 TypeScript 的锁定版本、包体积和许可证清单；验证边界：安装锁定后执行生产构建、许可证审计和 360px/桌面性能抽样，失败时关系视图退回原生列表，页面架构不变。

## 4. 设计契约

### 4.1 架构、组件与影响边界

目标依赖方向如下，箭头只指向内部业务能力，传输层之间没有调用关系：

```text
REST adapter      MCP stdio / HTTP adapter      CLI adapter      Browser UI
      \                     |                       /                 |
       \                    |                      /                  | REST only
                    KnowledgeFacade
          search · answer · entry detail · graph · crafting · status
                              |
                 read-only repositories/services
                              |
             versioned SQLite derived projection
                              ^
     reviewed JSONL + local Param detail import adapters
```

- `src/elden_rag/application/facade.py` 负责协议无关的命令/查询、业务状态、分页与错误；现有 `SearchService`、`AnswerRuntime` 先作为其依赖保留。
- `src/elden_rag/domain/entry_detail.py` 定义严格、可判别的详情区块与来源/可用性类型，不包含 FastAPI 或 MCP 类型。
- `src/elden_rag/application/entry_detail_service.py` 负责详情组合、类型选择、版本上下文、关系子图和制作遍历。
- `src/elden_rag/interfaces/api.py` 保留旧端点并只做 HTTP 校验/映射；`src/elden_rag/interfaces/mcp.py` 只做 MCP 工具、资源和生命周期映射；CLI 复用门面。
- `src/elden_rag/storage/schema.sql`、`sqlite_builder.py` 和 `repository.py` 增加详情投影，SQLite 仍为派生、只读、单 build 数据库。
- `scripts/` 或新的 `src/elden_rag/ingest/detail/` 适配器读取本地结构化源，输出审核友好的 JSONL；运行服务不得直接查询 XML、`regulation.bin` 或参考 Git 仓库。
- 新前端源码位于 `web/`，通过 Vite 构建；浏览器只访问 `/v1`，不实现 MCP 客户端。当前 `demo/` 在迁移窗口内保留为可回滚入口。
- 保持不变：现有检索融合、RAG Chunk、答案 Provider、引用审计、P1–P3 冻结评测及 public-demo 的仓库内唯一来源原则。

详情响应采用“稳定外壳 + 可判别区块”：

```text
EntryDetailResponse
├─ schema_version, build_id, data_version, profile, status
├─ entry: identity + names + classification + availability
├─ sections[]
│  ├─ kind: overview | acquisition | weapon | armor | spell | crafting |
│  │        relationship_summary | location | evidence | ...
│  ├─ availability: available | no_data | not_applicable |
│  │                 restricted_by_profile | unsupported_version
│  ├─ context: game_version + pve/pvp/shared + upgrade + affinity
│  ├─ data: kind 对应的严格类型
│  └─ source_refs[]
└─ links: self + relations + crafting + legacy_entity
```

机械详情不会把所有参数原样暴露。武器/盾区块只投影攻击类型、能力需求、能力补正、守备/减伤、异常累积、重量、战技/质变兼容、强化路径与材料；护甲投影减伤、抗性、韧性、重量和已解释的效果；法术投影能力需求、FP/精力、槽位、类型和已解释的效果。最终面板值只有在公式、属性输入与版本都通过验证后才允许作为显式 `computed` 子对象出现。

### 4.2 设计决定

| ID | 决定与理由 | 映射需求 | 现有/更简单方案为何不足 | 成本与回滚 |
|---|---|---|---|---|
| DEC-001 | 增加协议无关 `KnowledgeFacade`，REST、MCP、CLI 注入同一实例并共享业务 DTO、游标和错误枚举。 | REQ-001、REQ-008、REQ-011 | 让 MCP 请求 REST 会引入回环网络、双重序列化和状态漂移；让各入口直接拼仓储会复制规则。 | 增加一层应用抽象；可让旧 REST 暂时继续直连 `SearchService` 并按端点迁移回滚。 |
| DEC-002 | MCP 首批只读，支持独立 `stdio` 与挂载 `/mcp` 的 Streamable HTTP；生命周期与 FastAPI 共享底层只读仓储但不共享传输状态。 | REQ-002、REQ-009 | 仅 HTTP 无法满足本地桌面客户端；仅 stdio 无法复用现有服务进程；写工具超出需求并扩大权限。 | 新增官方 SDK 生产依赖和两套传输测试；通过配置分别关闭 HTTP 或整个 MCP。 |
| DEC-003 | 定义统一业务错误 `invalid_request`、`not_found`、`cursor_mismatch`、`data_unavailable`、`index_not_ready`、`internal_error`；REST 负责状态码，MCP 负责 `isError` 与结构化内容。 | REQ-001、REQ-008、REQ-011 | 直接抛 Python/FastAPI 异常会泄露实现细节并使入口语义不同。 | 需要适配现有异常；回滚时保留现有 HTTP handler，门面错误只服务新端点。 |
| DEC-004 | 使用“稳定外壳 + `kind` 可判别 sections”的 `EntryDetail`，区块显式携带可用性、上下文与来源。 | REQ-003、REQ-004、REQ-009 | 扩大通用字典会使字段适用性、缺失原因和版本不可验证；为每种实体创建完全不同端点会重复公共信息。 | 增加类型数量和前端渲染器；未知类型可降级为 overview/evidence，而不破坏外壳。 |
| DEC-005 | 配方、机械数值和关系边存入规范化 SQLite 详情表，并以实体 ID 连接；不进入 `documents.jsonl` 或 `chunks`。 | REQ-004、REQ-005、REQ-006、REQ-010 | RAG 不适合确定性数量、版本矩阵和双向遍历；运行时直接读 XML 不可审计且慢。 | SQLite schema 升级并增加导入器；详情功能可关闭，旧 schema 数据库仍由旧版本程序读取。 |
| DEC-006 | 本地 1.17.1 参数快照是 `local-full` 机械真源；计算按基础行、强化、质变、曲线、上下文分层投影，外部仓库只作离线校验。 | REQ-004、REQ-009、REQ-011 | 旧 ERDB 数据停在较早版本；第三方 ID 和字段不足以替代本地版本真源；预计算所有玩家属性组合会膨胀且超范围。 | 需要建立金样本与白名单；无法验证的组合不发布并显示不可用。 |
| DEC-007 | 配方使用 `recipes` 与 `recipe_ingredients` 建模，双向索引；39 个弹药产物保留 `er:weapon:<game_id>` 与 `weapon` 主类型，新增 `detail_kind=ammo` 和子类，不重键。 | REQ-003、REQ-005、REQ-008 | 只在产物 JSON 内嵌材料不利于反向查询；新增顶级 `ammo` 枚举会让固定枚举客户端产生兼容风险；丢弃 39 条会破坏配方覆盖。 | 需要补建 39 个实体和子类规则；若分类错误可改详情子类，不改稳定 ID。 |
| DEC-008 | 人物关系 API 返回有向节点/边子图，默认一跳、最多二跳，使用稳定游标；边必须来自审核关系集并保留断言类型与证据；UI 图和列表同源。 | REQ-006、REQ-007、REQ-011 | 一次返回全图会无界；文本共现不能成为人物事实；只有图形视图不具备无障碍与诊断能力。 | 增加图查询和 Cytoscape 渲染；图库失败或关闭时保留列表。 |
| DEC-009 | 数据行与详情区块按来源可见性分类，仓储实例仍以 profile 隔离；public-demo 只从 public-only 构建读取，禁止字段级运行时“猜测裁剪”。 | REQ-009、REQ-011 | 仅在响应末端删除路径无法阻止未审核数据进入构建或缓存；本地回退违反现有边界。 | 构建器和发布审计更严格；公开详情不足时返回受限状态而不是回退。 |
| DEC-010 | UI 使用 Vite + TypeScript 的无框架模块化结构，路由保持静态托管友好的 hash 形式：`#/search`、`#/entry/{id}`、`#/integrations`；旧 `#entity/{id}` 做客户端重定向。 | REQ-007、REQ-008 | 继续单文件 JavaScript 难以承载类型化区块与图组件；React 对当前规模增加迁移和运行成本；History 路由需要额外服务器 fallback。 | 增加 Node 构建链；失败可继续提供 `demo/`，且 hash 链接无需 ASGI 路由改造。 |
| DEC-011 | 人物图使用 Cytoscape.js，但将其封装为可选视图并保留语义化 HTML 列表；依赖版本和许可证写入 lock/清单。 | REQ-006、REQ-007 | 自研 canvas/SVG 布局会扩大交互、可访问性和性能风险；仅列表不能满足关系网目标。 | 增加前端依赖与包体积；禁用图模块即降级为列表。 |
| DEC-012 | 以 schema v2 全量重建新 SQLite，通过新构建目录、校验、原子切换 manifest 发布；MCP、详情端点和新 UI 均有独立开关，迁移期保留旧端点与 Demo。 | REQ-008、REQ-009、REQ-011 | 原位 ALTER 派生数据库收益低且失败恢复复杂；一次替换入口会扩大回归面。 | 同期保留两个构建会占磁盘；失败时切回旧 manifest/配置并关闭新增入口。 |
| DEC-013 | 浏览器始终通过 REST 获取数据，“接入方式”页只展示和复制 MCP 配置，不在浏览器内实现 MCP 客户端。 | REQ-001、REQ-002、REQ-007 | 浏览器 MCP 客户端会复制协议、鉴权和流式生命周期，并不增加用户详情能力。 | 接入页不能直接执行 MCP 工具；可用 REST health/integration 元数据显示服务状态。 |

### 4.3 不变量

| ID | 不可破坏的行为或规则 | 验证方式 |
|---|---|---|
| INV-001 | 现有 `/v1/search`、`/v1/answer`、`/v1/entities/{id}` 的成功、空结果、错误和字段语义不做破坏性改变。 | 旧 OpenAPI 快照、现有接口测试和冻结样例逐字/语义对比。 |
| INV-002 | `public-demo` 只读取仓库内发布清单声明的数据，绝不回退到 `ELDEN_RAG_DATA_ROOT`、本地 SQLite、参数 XML 或参考仓库。 | 配置负例、诱饵文件、发布审计和进程文件访问范围测试。 |
| INV-003 | API、MCP、UI、日志和构建清单不暴露绝对路径、完整原始参数行、专有长文本、密钥或本地记录标识。 | 响应/日志快照敏感模式扫描与 public release audit。 |
| INV-004 | 详情机械数据、配方和关系边不写入 RAG `documents.jsonl`、Chunk 或向量索引。 | 构建前后 RAG manifest/记录数对比及输入目录隔离测试。 |
| INV-005 | 现有实体 ID 不因详情分类、名称、版本或 UI 路由改变；弹药补建也沿用游戏参数族 ID。 | ID 稳定性清单与新旧构建差分。 |
| INV-006 | 人物关系只使用审核边；直接事实与剧情推断在存储、接口和 UI 中始终可区分，推断必须带说明和证据。 | Pydantic 模型负例、仓储约束、API/MCP 契约和 UI 断言。 |
| INV-007 | MCP、REST 详情和 UI 均为只读；不提供修改数据、执行任意文件/命令、动态加载路径或远程写入能力。 | 工具清单快照、安全测试和代码审查。 |
| INV-008 | 一次响应中的搜索、详情、图或配方数据来自同一 `build_id` 与兼容的数据版本；游标不能跨 build 使用。 | 并发切换构建和 cursor mismatch 集成测试。 |
| INV-009 | `0`、`false`、空集合、`no_data`、`not_applicable`、`restricted_by_profile` 不互相替代；展示层不得用推测填补缺失。 | 序列化与 UI 状态矩阵测试。 |

### 4.4 接口与兼容契约（按需）

| ID | 接口、输入/输出、失败语义与兼容要求 |
|---|---|
| IF-001 | 旧 REST 端点与 `p1-search-v1` 响应保持原样；内部可经 `KnowledgeFacade` 迁移，但 URL、方法、既有字段和错误码不因本变更删除或改义。 |
| IF-002 | 新增 `GET /v1/entries/{entity_id}/detail?game_version=&context=&upgrade_level=&affinity=&include=`，返回 `entry-detail-v1` 外壳及类型化 sections。`include` 只允许已声明区块；未知实体为 404/`not_found`，profile 限制仍返回 200 且区块 `restricted_by_profile`。 |
| IF-003 | 新增 `GET /v1/entries/{entity_id}/relations?depth=1|2&limit=&cursor=`，默认深度 1、最大 2，`limit` 默认 50、最大 200；返回中心实体、去重节点、有向边、覆盖说明和 `next_cursor`。无边是成功空集合，未知实体是 `not_found`。 |
| IF-004 | 新增 `GET /v1/entries/{entity_id}/crafting?direction=inputs|outputs|both&limit=&cursor=`；`inputs` 表示该实体作为产物的配方，`outputs` 表示该实体作为材料可制成的产物。返回数量、产出量、解锁状态、版本、来源及分页。 |
| IF-005 | MCP P4 工具为 `search_knowledge`、`answer_question`、`get_entry_detail`、`get_service_status`；P5 在同一只读命名空间增加 `get_entry_graph`、`get_crafting_links`。输入复用业务 DTO，工具结果同时提供结构化内容和简短文本摘要，不回传内部异常栈。 |
| IF-006 | MCP 提供 `eldenring://entries/{entity_id}` 详情资源模板和 `eldenring://schema/entry-detail` 模式资源；stdio 写 stdout 只发送协议帧，应用日志写 stderr；HTTP 挂载点固定 `/mcp`，可由配置关闭。 |
| IF-007 | 所有新响应含 `schema_version`、`build_id`、`profile`、`status`；业务错误码跨入口稳定。请求上限、超时和游标由门面统一执行，REST/MCP 不能各自放宽。 |
| IF-008 | 前端路由为 `#/search`、`#/entry/{encoded_entity_id}`、`#/integrations`；旧 `#entity/{id}` 首次加载时重定向到新详情路由并保留实体 ID。检索筛选、分页游标与 query 参数可复制。 |
| IF-009 | 详情 section 的 `kind` 与 `data` 是封闭判别联合；新增 kind 只在 schema 小版本和前端未知区块降级已就绪后发布。来源引用使用现有安全投影，不向 public-demo 发送本地 `path` 或 record ID。 |

### 4.5 数据、迁移与回滚契约（按需）

| ID | 所有权、状态转换、迁移顺序、兼容窗口与回滚条件 |
|---|---|
| MIG-001 | SQLite schema 从 1 升为 2，新增 `detail_records`、`recipes`、`recipe_ingredients` 及必要索引；不是原位迁移。构建顺序为解析/校验 JSONL → 写临时 build → 外键/数量/来源/发布审计 → 原子更新 current manifest。旧程序继续指向旧 build。 |
| MIG-002 | `local-full` 详情数据所有者是用户本地数据根；输入记录携带源哈希、游戏版本、提取器版本和可见性。ERDB、Weapon Calculator、EldenRing API 仅用于测试/人工对照，不被服务运行时读取，不覆盖本地真源。 |
| MIG-003 | 39 个弹药候选在导入时补建实体，ID 沿用 `er:weapon:<game_id>`，主类型保持 `weapon`，以 `detail_kind=ammo` 及 arrow/bolt 子类区分；若名称或分类校验失败，只阻塞该记录，不影响已连接 148 个产物。 |
| MIG-004 | 制作笔记映射分两步：先发布 `unlock_event_flag` 与 `unlock_status=unmapped`，仅在稳定中文实体连接通过后补 `unlock_entity_id`；任何英文 hint 不可直接成为展示事实。 |
| MIG-005 | UI 扩展期新增 `web/` 而不删除 `demo/`；新 UI 门禁通过后默认入口切换，旧 hash 链接重定向并保留至少一个发布窗口；收缩删除必须另行确认，不属于本设计初次实施的必要条件。 |
| MIG-006 | 回滚时依次关闭新 UI 默认入口、MCP HTTP/stdio 和详情端点，切回 schema v1 current manifest；不得用降级代码让 schema v1 冒充 v2。旧数据和旧 Demo 在验收完成前不删除。 |
| MIG-007 | 延期 RAG 清单仅记录人物剧情/任务/对话关系证据、社区攻略与评价、视频字幕、版本讨论、Wiki 长文/制作叙述和主题研究语料；待 P4–P6 完成后另做许可、来源与 RAG 设计，不进入本次输入或构建。 |

### 4.6 可观测性、运维与安全边界

- 结构化日志记录入口、操作名、业务状态、耗时、结果数量、`build_id`、profile 和降级原因；不记录完整问题、答案正文、证据文本、本地路径、参数原值或异常栈到用户响应。
- 指标至少区分 REST/MCP transport、工具/端点、成功/业务错误/内部错误、p50/p95 延迟、响应裁剪、数据库版本拒绝和 profile 限制次数；stdio 日志只能写 stderr。
- `/v1/health` 继续表示核心服务就绪；`/v1/diagnostics` 和 MCP status 增加详情 schema、MCP 传输启用状态、UI build 版本和受限能力，但不包含敏感路径。
- 新接口统一限制 query 长度、分页大小、图深度、section 数、证据条数和序列化大小；MCP HTTP 使用现有 ASGI 进程的主机/代理安全配置，不在本阶段新增公网认证方案。
- public-demo 发布审计新增详情表白名单、来源可见性、禁止路径/哈希/本地记录 ID 扫描和 UI 静态资源扫描。由于本变更不包含多用户或写操作，不新增角色权限模型。
- 运维运行手册需要列出 stdio 启动命令、HTTP 挂载开关、profile、schema/build 诊断、UI 构建缺失的降级方式和回滚顺序。

## 5. 失败、风险与恢复

| 风险或失败模式 | 影响/触发条件 | 缓解、降级、恢复或人工门禁 | 关联 ID |
|---|---|---|---|
| MCP SDK 与现有依赖不兼容 | `uv lock` 冲突、ASGI 生命周期或 Pydantic 序列化差异 | 先做受限依赖探针并锁版本；不通过则阻塞 MCP 集成，不改变 REST；不得改用非官方未审核 SDK。 | REQ-002、DEC-002、VERIFY-002 |
| REST/MCP 语义漂移 | 两个适配器各自验证、分页或错误映射 | 统一门面、同一 DTO 和跨入口金样本；任何差异阻塞 P4 门禁。 | REQ-001、DEC-001、DEC-003 |
| schema v2 构建损坏或切换中混用 | 构建失败、current manifest 在请求中切换 | 临时目录全量构建、校验后原子发布；仓储实例固定 build；失败切回旧 manifest。 | REQ-011、INV-008、MIG-001、MIG-006 |
| 武器数值看似精确但公式不完整 | 强化、质变、曲线或玩家属性缺失 | 分层展示原始可解释量；computed 必须通过金样本；未验证字段显示不可用，不做静默估算。 | REQ-004、DEC-006、VERIFY-001 |
| `SpEffectParam` 误译语义 | 原始字段复杂、效果由多个行组合 | 只发布白名单和抽样验证字段；未知效果省略或显示受控标识，禁止整表透传。 | REQ-004、INV-009、VERIFY-004 |
| 制作解锁信息误关联 | 事件旗标不能稳定对应中文制作笔记 | 分阶段保留未映射状态；只有稳定 ID 或人工审核才能升级为已映射。 | REQ-005、MIG-004、VERIFY-003 |
| 39 个弹药实体破坏客户端枚举或 ID | 新顶级类型或重新编号 | 保持 `weapon` 主类型与原参数族 ID，只新增详情子类；ID 差分作为门禁。 | REQ-008、DEC-007、INV-005 |
| 关系图制造剧情事实或误导覆盖 | 自动共现边、二跳视觉暗示或仅展示高置信边 | 只读审核边；样式和详情明确断言类型；显示覆盖说明；图与列表同源。 | REQ-006、DEC-008、INV-006 |
| public-demo 泄露本地结构化数据 | 构建输入、缓存或末端裁剪遗漏 | profile 级构建隔离、公开来源白名单和诱饵扫描；审计失败禁止发布，不允许运行时回退。 | REQ-009、DEC-009、INV-002、INV-003 |
| 新 UI 不可访问或图库失败 | 键盘、窄屏、减少动态效果、包加载错误 | 语义化列表为基线；关系图渐进增强；错误边界与旧 Demo 回退。 | REQ-007、DEC-010、DEC-011、MIG-005 |
| 详情响应过大或图查询耗时失控 | 高证据量、二跳高出度、一次请求多质变等级 | 门面统一分页、include、深度/数量/字节上限和超时；返回游标与裁剪诊断。 | REQ-011、IF-002、IF-003、IF-004、IF-007 |
| 延期语料被误导入 RAG | 资源已下载但许可/设计未完成 | 明确隔离清单，构建器输入白名单与 RAG manifest 对比；另立后续设计后才可导入。 | REQ-010、INV-004、MIG-007 |

## 6. 交付阶段

`DESIGN.md` 不出现任务单 ID。阶段只描述稳定成果，具体任务拆分由 `EXECUTION.md` 维护。本次沿用旧项目已完成的 P1–P3 后续编号，依次使用 P4、P5、P6。

| 阶段 | 稳定成果 | 依赖/进入条件 | 退出门禁 | 设计追踪 |
|---|---|---|---|---|
| P4 | 双入口扩展：REST、MCP 与 CLI 经统一应用门面提供语义一致的只读搜索、回答、详情和状态；MCP stdio/HTTP 可独立启停。 | 当前只读服务与 schema v1 基线可运行；MCP SDK 依赖探针通过。 | 两种 MCP 传输契约、跨入口等价、旧 REST 快照、输出上限和 public-demo 隔离全部通过；关闭 MCP 后旧服务不受影响。 | REQ-001、REQ-002、REQ-008、REQ-009、REQ-011、DEC-001、DEC-002、DEC-003、INV-001、INV-002、INV-007 |
| P5 | 详情数据迁移：类型化详情、机械数据、配方双向遍历和有界关系子图由 schema v2 稳定提供，来源与缺失状态可追溯。 | P4 门面稳定；本地详情包哈希可复核；schema v2 构建位于独立目录。 | 代表类型金样本、187 配方/458 边、39 弹药迁移、关系事实边界、重建一致性、版本拒绝和发布审计通过；旧端点仍兼容。 | REQ-003、REQ-004、REQ-005、REQ-006、REQ-008、REQ-009、REQ-010、REQ-011、DEC-004、DEC-005、DEC-006、DEC-007、DEC-008、DEC-009、DEC-012、INV-003、INV-004、INV-005、INV-006、INV-008、INV-009、MIG-001、MIG-002、MIG-003、MIG-004、MIG-006、MIG-007 |
| P6 | UI 迁移：暖色简约检索、类型化详情、关系/制作视图和接入页成为可选新入口，桌面与移动端代表旅程完整。 | P4/P5 API 契约冻结；前端依赖探针和许可证审计通过；旧 Demo 仍可用。 | 搜索/筛选/分页/分享、代表详情、关系图与列表、制作双向跳转、接入复制、空错受限状态、键盘、360px、生产构建、发布扫描和旧链接兼容通过；可一键回到旧 Demo。 | REQ-003、REQ-006、REQ-007、REQ-008、REQ-009、REQ-011、DEC-010、DEC-011、DEC-013、IF-008、MIG-005、MIG-006 |

## 7. 验证策略

### 7.1 任务级反馈

- Python 领域/门面变更先运行对应单测、`uv run python -m compileall -q src tests` 和严格 Pydantic 负例；接口变更刷新前先对比旧 OpenAPI 快照。
- MCP 每个工具用内存/fake 门面测试结构化输入、输出、错误、分页和字节上限，再分别做 stdio 子进程与 ASGI HTTP 生命周期测试。
- 数据导入每步校验 JSONL schema、源哈希、外键、唯一性、数量、版本和来源；武器/效果字段只有金样本通过后进入投影白名单。
- UI 每个路由运行 TypeScript、单元/组件测试和生产构建；图组件另验证列表降级、键盘选择和减少动态效果。
- 任何任务不得以联网第三方数据替代缺失本地真源，也不得为使测试通过更改现有 RAG 冻结基线。

### 7.2 阶段门禁

- P4：运行旧 REST 全部接口测试与 OpenAPI 快照、REST/MCP/CLI 等价矩阵、两种 MCP 传输、启动/关闭、超时、异常脱敏、public-demo 诱饵和禁写工具测试。
- P5：从相同输入连续构建两次并比较 manifest/记录哈希；核对 187 配方、458 边、108 已连接材料、148 既有产物与 39 弹药；抽样各装备/法术类型；验证一/二跳分页、事实/推断、schema v1/v2 拒绝和回滚。
- P6：运行浏览器端到端代表旅程，覆盖 local-full 与 public-demo、桌面与 360px、键盘、低动态偏好、空/错/受限/超时状态、旧 hash 重定向、静态资源发布扫描和 UI 缺失回退。

### 7.3 最终审查

- 运行 `uv run pytest -q`、前端 lint/typecheck/test/build、MCP 契约套件、public release audit、SQLite 重建一致性和设计执行审计；记录命令、版本和结果。
- 检查所有 REQ/DEC/INV/IF/MIG 的完成证据、旧接口差分、依赖许可证、配置默认值、运行手册、数据来源、未进入 RAG 的证明和工作树中是否意外出现数据转储/生成物。
- 以四条人工旅程复核：同一查询跨入口一致；装备详情不伪造计算；材料/产物双向可达；人物关系稀疏但可解释；最后演练关闭新 UI/MCP/详情并切回旧 build。

## 8. 批准

- 批准人：待用户确认
- 批准状态：待批准
- 批准范围：变更设计与执行计划；实施需另行授权
- 残余风险：MCP/前端依赖精确版本、武器组合公式覆盖、制作笔记事件映射和 `SpEffectParam` 白名单仍需在对应有界任务中验证；未通过的能力必须保持关闭或明确显示不可用。
