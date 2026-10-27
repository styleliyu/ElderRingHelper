# P4 MCP 双入口、词条详情与暖色 UI 变更设计执行台账

- 执行状态：已完成
- 设计文档：`DESIGN.md`
- 设计契约指纹：sha256:7b620cdbee2c2aedf892a8f7eb7d838471fd652cae8866919a8b039fb78e75f7
- 治理级别：严格
- 最后更新：2026-09-17

## 1. 执行快照

- 当前阶段：P6（已完成）
- 当前任务单：P6-T6（已完成）
- 下一任务单：无；P4–P6 设计执行与最终审计已完成
- 阻塞项：无
- 最近完成：P6-T6 — 代表旅程、静态发布扫描、默认入口切换、旧 hash/旧 Demo 兼容、可访问性修正与完整回滚演练
- 最近验证：前端 `npm --prefix web run verify` 通过（12 files/64 tests，生产包 167,737 bytes gzip，静态扫描 5 文件零违规/零 source map）；全量 `uv run pytest -q` 为 375 passed；真实 Edge 153 完成桌面与 360px 旅程、键盘关系选择、reduced motion、旧 hash 重定向及零横向溢出；release/npm/设计指纹/工作树审计通过

## 2. 阶段门禁

| 阶段 | 稳定成果 | 进入条件 | 退出门禁 | 状态 |
|---|---|---|---|---|
| P4 | 双入口扩展：REST、MCP 与 CLI 经统一应用门面提供语义一致的只读搜索、回答、详情和状态；MCP stdio/HTTP 可独立启停。 | 当前只读服务与 schema v1 基线可运行；MCP SDK 依赖探针通过。 | 两种 MCP 传输契约、跨入口等价、旧 REST 快照、输出上限和 public-demo 隔离全部通过；关闭 MCP 后旧服务不受影响。 | 已完成 |
| P5 | 详情数据迁移：类型化详情、机械数据、配方双向遍历和有界关系子图由 schema v2 稳定提供，来源与缺失状态可追溯。 | P4 门禁通过；本地详情包哈希可复核；schema v2 在独立 build 中构建。 | 代表类型金样本、187 配方/458 边、39 弹药迁移、关系事实边界、重建一致性、版本拒绝和发布审计通过；旧端点仍兼容。 | 已完成 |
| P6 | UI 迁移：暖色简约检索、类型化详情、关系/制作视图和接入页成为可选新入口，桌面与移动端代表旅程完整。 | P4/P5 API 契约冻结；前端依赖探针和许可证审计通过；旧 Demo 仍可用。 | 检索、代表详情、关系图与列表、制作双向跳转、接入复制、状态矩阵、键盘、360px、生产构建、发布扫描和旧链接兼容通过；可回到旧 Demo。 | 已完成 |

## 3. 任务单

### P4-T1 — 统一只读应用门面可被三个入口复用

- 状态：已完成
- 用户结果：现有搜索、回答、实体详情和状态拥有一套协议无关业务调用，REST、MCP 和 CLI 不再各自决定分页、错误和 profile 语义。
- 范围：增加 `KnowledgeFacade`、业务请求/结果/错误类型并让现有 REST/CLI 以兼容方式接入；不新增 MCP 传输，不改变现有响应字段，不重构检索和回答算法。
- 依赖：无
- 设计引用：REQ-001、REQ-008、REQ-011、DEC-001、DEC-003、INV-001、INV-007、INV-008、IF-001、IF-007
- 最小上下文包：
  - 基线：提交 `2df33a3dfcab237be01353289fac54f84e2b1469`；实施前记录工作树并保留用户改动。
  - 必读代码与证据：`src/elden_rag/application/search_service.py::SearchService`、`src/elden_rag/application/answer_runtime.py::AnswerRuntime`、`src/elden_rag/interfaces/api.py::create_app`、`src/elden_rag/interfaces/cli.py` 中 search/answer/entity 入口、`tests/rag/interfaces/test_search_interfaces.py`、`test_answer_interfaces.py`、`test_cli.py`。
  - 按需读取条件：只有现有错误或游标无法映射时读取 `src/elden_rag/retrieval/pagination.py` 和 `src/elden_rag/storage/repository.py` 对应异常；只有出现循环导入才读取 `application/__init__.py`。
  - 禁止扩大：不读取或修改向量、reranker、评测集、Provider 实现和 `data/` 内容；不顺手重构 `SearchService` 内部检索流程。
- 影响组件：`src/elden_rag/application/`、`src/elden_rag/interfaces/api.py`、`src/elden_rag/interfaces/cli.py`、对应接口单测。
- 实施约束：门面使用严格类型并注入既有服务；旧 HTTP handler 和 `p1-search-v1` 保持；一次响应固定一个 build；业务层不得导入 FastAPI/MCP；内部异常栈不可进入业务结果。
- 验收标准：
  - 冻结搜索、回答、已知/未知实体、健康输入经旧 REST/CLI 与门面返回相同业务状态、ID、build 和游标。
  - 现有 OpenAPI 快照无意外差异，全部旧接口测试通过。
  - 门面错误覆盖无效请求、未知实体、游标冲突和索引未就绪，且没有传输类型依赖。
- 最小验证：`uv run pytest tests/rag/interfaces/test_search_interfaces.py tests/rag/interfaces/test_answer_interfaces.py tests/rag/test_cli.py -q`
- 阶段收尾验证：`uv run pytest tests/rag/interfaces tests/rag/test_cli.py -q`，并对比 `tests/rag/interfaces/openapi-contract.snapshot.json`。
- 完成证据：新增 `src/elden_rag/application/facade.py`，以严格请求 DTO、统一业务错误和 `FacadeResult` 固化协议无关边界；REST 注入 `KnowledgeFacade` 并保持旧响应/OpenAPI，CLI 搜索/回答/诊断及实体查询复用门面，public-demo provider 替换同步门面；新增 `tests/rag/interfaces/test_facade.py`。最小接口套件 27 passed，全量 pytest 299 passed，完整 compileall 通过。
- 阻塞原因：无

### P4-T2 — MCP SDK 经验证并提供首批只读工具

- 状态：已完成
- 用户结果：兼容当前 Python/FastAPI/Pydantic 的官方 MCP SDK 被锁定，开发者可通过内存客户端调用搜索、回答、详情和状态工具并取得结构化结果。
- 范围：执行 MCP SDK 依赖探针、更新 Python 依赖锁、实现首批四个工具及统一错误/输出限制；不挂载 HTTP、不启动 stdio 子进程、不增加图和制作工具。
- 依赖：P4-T1
- 设计引用：REQ-001、REQ-002、REQ-008、REQ-011、DEC-002、DEC-003、INV-003、INV-007、IF-005、IF-007、VERIFY-002
- 最小上下文包：
  - 基线：P4-T1 已完成并有门面契约测试。
  - 必读代码与证据：`pyproject.toml`、`uv.lock`、`src/elden_rag/application/facade.py`、官方 MCP Python SDK 的工具/结构化输出文档及 ASGI 生命周期说明、P4-T1 契约测试。
  - 按需读取条件：依赖解析冲突时只检查 `pyproject.toml` 中 FastAPI/Pydantic/Uvicorn 约束与 SDK 直接依赖；生命周期冲突时读取 `interfaces/api.py::create_app`。
  - 禁止扩大：不评估非官方 MCP SDK，不升级无关生产依赖，不实现写工具、Prompt、远程鉴权或浏览器 MCP 客户端。
- 影响组件：`pyproject.toml`、`uv.lock`、`src/elden_rag/interfaces/mcp.py`、MCP 单元/契约测试。
- 实施约束：精确兼容版本由 `uv lock` 和探针决定；工具只调用门面；输入上限与 REST 相同；结果提供结构化内容及短摘要；工具表中不得出现写入、文件、命令或动态路径参数。
- 验收标准：
  - `uv sync` 在 Python 3.11 成功且现有测试依赖未被越界升级。
  - `search_knowledge`、`answer_question`、`get_entry_detail`、`get_service_status` 的输入、成功、空结果、业务错误和超限契约通过。
  - 工具清单快照只含批准的只读工具，响应和日志不含路径、原始异常栈或专有长文本。
- 最小验证：`uv run pytest tests/rag/interfaces/test_mcp_tools.py -q`
- 阶段收尾验证：`uv sync --locked` 后运行 MCP 契约测试与 `uv run pytest tests/rag/interfaces -q`。
- 完成证据：已完成官方 SDK 隔离探针（Python 3.11.5 + MCP 2.2.0 + FastAPI 0.141.1 + Pydantic 2.13.5），并通过 `uv sync --locked`、`uv lock --check`；实现 `src/elden_rag/interfaces/mcp.py` 的四个只读工具、统一结构化结果/摘要、业务错误映射、敏感字段投影和 64 KiB 输出上限；新增 `tests/rag/interfaces/test_mcp_tools.py`。MCP 契约 8 passed、接口套件 31 passed、全量 pytest 306 passed，OpenAPI 快照/public release audit 2 passed，compileall 与 facade 导入边界检查通过。
- 阻塞原因：无；P4-T3 已解除依赖，传输启动与资源模板仍留在 P4-T3。

### P4-T3 — MCP stdio、Streamable HTTP 与资源模板可独立运行

- 状态：已完成
- 用户结果：本地 MCP 客户端可通过 stdio 连接，同一只读 MCP 应用也可在现有 ASGI 服务的 `/mcp` 使用，并读取实体/详情模式资源。
- 范围：实现 stdio 启动入口、ASGI 挂载、生命周期、实体与 schema 资源模板、配置开关和运行说明；不改变浏览器数据入口，不增加新业务能力。
- 依赖：P4-T2
- 设计引用：REQ-002、REQ-008、REQ-009、REQ-011、DEC-002、DEC-012、DEC-013、INV-002、INV-003、INV-007、IF-006、IF-007
- 最小上下文包：
  - 基线：P4-T2 锁定 SDK，首批工具内存契约通过。
  - 必读代码与证据：`src/elden_rag/interfaces/mcp.py`、`src/elden_rag/interfaces/api.py::create_app`、`src/elden_rag/config.py`、`demo/server.py`、官方 SDK stdio/Streamable HTTP/ASGI 文档。
  - 按需读取条件：仅在配置新增字段时读取 `config/rag/local-full.toml`、`public-demo.toml` 与 `tests/rag/test_config.py`；仅在 CLI 子命令冲突时读取 CLI parser 创建段。
  - 禁止扩大：不改反向代理或云部署，不新增公网监听默认值、认证系统、SSE 兼容层或前端 MCP 代码。
- 影响组件：MCP 接口模块、FastAPI app factory、CLI 启动项、配置模型、运行文档及传输测试。
- 实施约束：HTTP 默认遵循现有绑定地址并可关闭；stdio stdout 只能有协议帧、日志写 stderr；两种传输共享门面但每次启动只关闭自己拥有的资源；资源读取遵守 profile 和输出上限。
- 验收标准：
  - stdio 子进程可初始化、列工具、调用、读资源并正常关闭，stdout 无日志污染。
  - ASGI 客户端可在 `/mcp` 完成同样流程；禁用开关后 `/mcp` 不可用而 `/v1/health`、搜索和旧实体接口可用。
  - `eldenring://entries/{entity_id}` 与 `eldenring://schema/entry-detail` 有明确 MIME/版本并遵守 public-demo 限制。
- 最小验证：`uv run pytest tests/rag/interfaces/test_mcp_stdio.py tests/rag/interfaces/test_mcp_http.py -q`
- 阶段收尾验证：同时启动 REST+MCP HTTP 的生命周期集成测试，并单独运行 stdio 契约测试。
- 完成证据：完成官方 MCP SDK 的 stdio 启动入口、Streamable HTTP mount-ready app、父级 ASGI 生命周期管理和 `/mcp` 精确路径转发；新增 `eldenring://entries/{entity_id}` 实体详情资源模板与 `eldenring://schema/entry-detail` JSON Schema 资源，分别声明 `application/json`、`application/schema+json` 和 `entry-detail-v1`；资源复用门面、安全投影与 64 KiB 输出上限。新增 `mcp-stdio` CLI、`[mcp] enabled/http_enabled/stdio_enabled` 配置开关、Demo host 传递和运行文档；关闭 HTTP MCP 后 `/v1/health`、搜索和旧实体接口保持可用。
- 验证证据：`uv run pytest tests/rag/interfaces/test_mcp_stdio.py tests/rag/interfaces/test_mcp_http.py -q`：4 passed；`uv run pytest tests/rag/test_config.py tests/rag/interfaces -q`：43 passed；`uv run pytest -q`：311 passed；`uv sync --locked`、`uv lock --check`、`uv run python -m compileall -q src tests`、OpenAPI/public release audit 定向测试（2 passed）和 `git diff --check` 均通过。测试仅报告既有 Starlette/AnyIO `BlockingPortal` 弃用警告。
- 阻塞原因：无；P4-T3 已完成，P4-T4 的跨入口一致性与最终阶段门禁已解除依赖

### P4-T4 — 双入口一致性与安全回归形成阶段门禁

- 状态：已完成
- 用户结果：REST、MCP、CLI 对冻结场景的业务结果可证明一致，旧 REST 无回归，public-demo、输出大小、超时和日志边界均有自动化保护。
- 范围：建立跨入口等价矩阵、错误映射、输出/超时/生命周期、安全与配置负例；修复本阶段发现的问题；不实现 schema v2 详情数据或新 UI。
- 依赖：P4-T3
- 设计引用：REQ-001、REQ-002、REQ-008、REQ-009、REQ-011、DEC-001、DEC-002、DEC-003、INV-001、INV-002、INV-003、INV-007、INV-008、IF-001、IF-005、IF-006、IF-007
- 最小上下文包：
  - 基线：P4-T1 至 P4-T3 完成证据及新增接口测试；现有 OpenAPI 快照。
  - 必读代码与证据：P4 新增门面/MCP 文件、`tests/rag/interfaces/`、`tests/rag/release/test_release_audit.py`、`src/elden_rag/config.py` 的 profile 边界。
  - 按需读取条件：只在 public-demo 失败时读取 `demo/build_public_data.py` 和 release audit；只在错误映射差异时读取对应业务异常定义。
  - 禁止扩大：不运行或调参检索 benchmark，不改答案质量门禁，不载入本地详情 XML/JSONL。
- 影响组件：接口契约测试、release audit、安全日志投影、P4 运行说明。
- 实施约束：等价比较忽略 transport 元数据但不忽略业务状态、ID、build、游标和详情字段；错误不得为了“看起来一致”全部转成成功；测试需覆盖关闭 MCP 的回滚路径。
- 验收标准：
  - 冻结搜索、回答、详情、健康、无效输入、未知实体、游标冲突和索引不可用跨入口等价。
  - 旧 OpenAPI/REST/CLI 测试通过，工具清单无写能力，public-demo 诱饵测试不泄露。
  - 超限、超时、客户端断开、重复启动/关闭与日志脱敏测试通过，阶段门禁证据写回。
- 最小验证：`uv run pytest tests/rag/interfaces tests/rag/release/test_release_audit.py tests/rag/test_cli.py -q`
- 阶段收尾验证：`uv run pytest -q` 与 `uv run python -m compileall -q src tests`，记录 P4 契约矩阵和回滚演练。
- 完成证据：新增 `tests/rag/interfaces/test_p4_stage_gate.py`，冻结搜索、回答、已知详情和健康的 REST/MCP/CLI 业务矩阵，并覆盖非法/陈旧游标、未知实体、索引不可用、回答超时、连续客户端断开、两次新进程式启动/关闭和 public-demo 本地数据根诱饵。既有 MCP 契约继续覆盖 64 KiB 输出上限、严格输入、只读工具清单和异常脱敏；日志断言新增敏感路径扫描。门禁发现并修复 MCP 敏感键子串匹配误删 `profile` 的缺陷，现改为精确字段名与下划线分词匹配；`docs/project/MCP.md` 记录契约矩阵、兼容 wire 例外和回滚演练。
- 验证证据：`uv run pytest tests/rag/interfaces/test_p4_stage_gate.py tests/rag/interfaces/test_mcp_tools.py -q`：13 passed；规定最小门禁 `uv run pytest tests/rag/interfaces tests/rag/release/test_release_audit.py tests/rag/test_cli.py -q`：48 passed；全量 `uv run pytest -q`：316 passed；`uv lock --check`、`uv run python -m compileall -q src tests` 与 `git diff --check` 通过。测试仅报告既有 Starlette/AnyIO `BlockingPortal` 弃用警告。
- 阻塞原因：无；P4 阶段门禁已通过，P5-T1 已解除依赖

### P5-T1 — 类型化详情外壳与区块协议稳定

- 状态：已完成
- 用户结果：所有词条共享稳定详情外壳，并按类型返回严格区块、版本上下文、来源和明确的缺失/受限状态。
- 范围：定义 `EntryDetail`、section 判别联合、availability/context/source、分类路由和旧实体到新外壳的组合服务；暂不导入新 Param 数据，不增加 schema v2 表。
- 依赖：P4 阶段门禁
- 设计引用：REQ-003、REQ-004、REQ-008、REQ-009、DEC-004、DEC-006、INV-003、INV-005、INV-009、IF-002、IF-009
- 最小上下文包：
  - 基线：P4 门面稳定；现有 schema v1 实体详情可通过门面读取。
  - 必读代码与证据：`src/elden_rag/domain/p0.py`、`src/elden_rag/application/search_service.py::EntityResponse`、`SearchService.get_entity`、`src/elden_rag/storage/repository.py` 的实体详情读取方法、P4 门面 DTO。
  - 按需读取条件：仅在实体分类不足时读取 `scripts/build_p0_knowledge.py` 中 entity type/subcategory 规则和 `data/p0/quality_report.json` 汇总，不扫描全量 JSONL。
  - 禁止扩大：不读取原始参数 XML，不实现公式、图查询、配方导入或 UI；不改变 P0 现有实体 ID。
- 影响组件：`src/elden_rag/domain/entry_detail.py`、详情应用服务、门面、新详情模型测试。
- 实施约束：严格模型禁止 extra 字段；每个 section 区分 `available`、`no_data`、`not_applicable`、`restricted_by_profile`、`unsupported_version`；未知类型降级为通用区块；旧 `EntityResponse` 不改义。
- 验收标准：
  - 武器、防具、法术、人物、材料、地点、普通物品和未知子类金样本被路由到正确区块集合。
  - `0`/`false` 与缺失可区分，来源和上下文在可用区块中必填。
  - public-demo 受限样例不含本地字段，旧实体响应快照不变。
- 最小验证：`uv run pytest tests/rag/application/test_entry_detail.py tests/rag/domain/test_entry_detail.py -q`
- 阶段收尾验证：运行详情模型/服务测试和现有接口详情回归。
- 完成证据：新增严格的 `entry-detail-v1` 领域模型、判别 section 联合、五态 availability、版本/上下文/来源模型，以及基于既有 P0 `EntityResponse` 的 `EntryDetailService`；新增 facade typed detail 入口和 typed try-result 别名。武器/盾/弹药、防具、法术、护符/战技/灵灰、材料、地点、人物关系、证据和未知子类均按稳定顺序路由；机械 section 在 local-full 无记录或版本不匹配时明确返回 `no_data`/`unsupported_version`，public-demo 返回 `restricted_by_profile`，未知子类使用 generic section。既有 `get_entity`/`get_entry` 和 P4 MCP wire 仍保留 `EntityResponse` 语义，未导入 Param、未增加 schema v2 表、未改变 P0 ID。
- 验证证据：`uv run pytest tests/rag/domain/test_entry_detail.py tests/rag/application/test_entry_detail.py -q`：20 passed；`uv run pytest tests/rag/interfaces/test_mcp_tools.py tests/rag/interfaces/test_mcp_http.py tests/rag/interfaces/test_mcp_stdio.py tests/rag/interfaces/test_p4_stage_gate.py -q`：17 passed；`uv run python -m compileall -q src tests`、`git diff --check` 通过；全量 `uv run pytest -q`：336 passed, 1 warning（既有 Starlette/AnyIO `BlockingPortal` 弃用警告）。
- 阻塞原因：无；P5-T2 已解除依赖

### P5-T2 — 装备与法术机械数据成为可重建详情投影

- 状态：已完成
- 用户结果：武器、盾、防具、护符和法术详情可按 1.17.1、上下文、强化与质变展示经过验证的机械字段，无法证明的最终值明确不可用。
- 范围：实现本地 Param 导入白名单、规范化机械记录、schema v2 详情表写入/读取、金样本和来源；不制作任意属性模拟器，不整表暴露 `SpEffectParam`。
- 依赖：P5-T1
- 设计引用：REQ-003、REQ-004、REQ-009、REQ-010、REQ-011、DEC-005、DEC-006、DEC-009、INV-003、INV-004、INV-008、INV-009、MIG-001、MIG-002、VERIFY-001、VERIFY-004
- 最小上下文包：
  - 基线：P5-T1 详情模型已冻结；本地 manifest 的 18 张表和哈希可复核。
  - 必读代码与证据：`data/sources/detail-structured/source_manifest.json`，本任务涉及的 `EquipParamWeapon`、`EquipParamProtector`、`EquipParamAccessory`、`Magic`、`ReinforceParamWeapon`、`CalcCorrectGraph`、`AttackElementCorrectParam`、`EquipParamCustomWeapon`、受选 `SpEffectParam` 行；`src/elden_rag/storage/schema.sql`、`sqlite_builder.py`、`repository.py`；`scripts/build_p0_knowledge.py` 现有数值提取规则。
  - 按需读取条件：只有公式对照失败时读取本地 `elden-ring-weapon-calculator` 对应公式文件；只有字段命名不明时读取 WitchyBND Paramdex 定义；不得加载无关全表到上下文。
  - 禁止扩大：不读取叙事语料，不联网抓取 Wiki，不采用 ERDB 旧数值覆盖本地参数，不更改 RAG documents/chunks。
- 影响组件：详情导入器、P0/详情 JSONL schema、SQLite schema/builder/repository、机械数据测试与质量报告。
- 实施约束：按版本和 context 写入；基础值、倍率、补正、computed 分层；computed 必须包含输入与公式版本；`SpEffectParam` 仅白名单；本地来源标记不可发布；构建输出确定性排序。
- 验收标准：
  - 普通/特殊武器、盾、法杖/圣印记、弓弩、防具、护符、法术及 DLC 代表金样本与参数/离线参考一致。
  - 未提供玩家属性时不出现伪精确最终 AR；未知效果不被翻译成事实。
  - 相同输入连续构建记录与 manifest 哈希一致，schema v1 仓储明确拒绝 v2 或反之。
- 最小验证：`uv run pytest tests/rag/ingest/test_detail_mechanics.py tests/rag/storage/test_detail_sqlite.py -q`
- 阶段收尾验证：重建两次并比较 manifest；运行机械金样本、schema 版本和 RAG 输入不变测试。
- 完成证据：新增 `src/elden_rag/ingest/detail_mechanics.py`，仅从 9 张显式白名单 Param 表读取字段并校验本地 1.17.1 manifest、表哈希和行数；输出严格的 `MechanicalRecord`，分离基础值、强化倍率、质变/曲线补正、条件化 computed 和受控 `SpEffectParam` 效果，未知效果保留 `unresolved`/`uninterpreted` 状态，不生成玩家属性缺失时的最终 AR。新增 `src/elden_rag/storage/schema_v2.sql`、`detail_builder.py` 与 `detail_repository.py`，v2 build 位于独立目录，保留 v1 构建兼容窗口并提供 query-only 详情读取、来源审计和 public-only 可见性过滤；未修改 RAG documents/chunks 输入。
- 验证证据：`uv run pytest tests/rag/ingest/test_detail_mechanics.py tests/rag/storage/test_detail_sqlite.py -q`：5 passed；覆盖普通/特殊武器、盾、弓/弩、防具、护符、法术及 DLC 样本、上下文、原始字段拒绝、两次真实 v2 重建 manifest/数据库/记录哈希一致、SQLite 外键/完整性、v1/v2 版本互拒和 public-only 隔离。`uv run pytest -q`：341 passed, 1 warning（既有 Starlette/AnyIO `BlockingPortal` 弃用警告）；`uv lock --check`、`uv run python -m compileall -q src tests`、`git diff --check` 与 CodeGraph 同步/状态检查通过。
- 阻塞原因：无；P5-T1 已完成

### P5-T3 — 配方双向链与 39 个弹药产物完整入库

- 状态：已完成
- 用户结果：已提取的 187 个配方可按产物查材料、按材料查产物，39 个箭矢/弩箭产物拥有稳定实体和详情子类，解锁信息不被误译。
- 范围：定义配方/材料模型，导入 `recipes.jsonl` 与 `recipe_edges.jsonl`，补建弹药实体，增加 SQLite 表/索引和双向仓储查询；不扩展 RAG，不自动推断制作笔记名称。
- 依赖：P5-T1
- 设计引用：REQ-003、REQ-005、REQ-008、REQ-009、REQ-010、REQ-011、DEC-005、DEC-007、DEC-009、INV-004、INV-005、INV-008、INV-009、MIG-001、MIG-002、MIG-003、MIG-004、VERIFY-003
- 最小上下文包：
  - 基线：P5-T1 详情外壳可表达 crafting/ammo；本地详情包哈希已记录。
  - 必读代码与证据：`data/sources/detail-structured/recipes.jsonl`、`recipe_edges.jsonl`、`unlinked_recipe_outputs.jsonl`、`source_manifest.json::linkage_audit`，`src/elden_rag/domain/p0.py::Entity`、schema/builder/repository 的相关写入读取点。
  - 按需读取条件：配方数量或外键不符时只抽查对应 `ShopLineupParam_Recipe` 与 `EquipMtrlSetParam` 行；解锁映射有稳定候选时读取相应文本/事件 ID 映射证据。
  - 禁止扩大：不扫描全部游戏脚本，不以英文 hint 自动生成中文事实，不新增顶级 `ammo` entity_type，不导入任何 RAG 语料。
- 影响组件：配方领域模型/导入器、实体补建、SQLite `recipes`/`recipe_ingredients`、仓储、质量报告与测试。
- 实施约束：弹药 ID 保持 `er:weapon:<game_id>`、主类型 `weapon`、详情子类 ammo；材料/产物数量必须为正；配方与材料边唯一且有来源；未映射解锁保持事件旗标和显式状态；后续接口投影必须等待机械与配方两条数据支线都完成。
- 验收标准：
  - 构建得到 187 唯一配方、458 材料边、108 唯一材料且全部有实体，148 既有产物与 39 新弹药产物合计覆盖全部产物。
  - 任意配方的正向/反向查询互为镜像，数量、产出量、版本与来源一致。
  - 181 个解锁旗标不会被英文提示冒充中文制作笔记；未映射状态可序列化和展示。
- 最小验证：`uv run pytest tests/rag/ingest/test_recipes.py tests/rag/storage/test_crafting_repository.py -q`
- 阶段收尾验证：运行全量配方数量/外键/双向一致性、ID 稳定性、public-demo 排除和 RAG 不变测试。
- 完成证据：新增 `src/elden_rag/domain/recipes.py` 与 `src/elden_rag/ingest/recipes.py`，以严格模型、源 manifest 哈希/行数校验、关系镜像校验和显式 `unmapped` 解锁状态导入 187 个配方、458 条材料边、108 个材料及 39 个弹药候选；39 个候选补建为 `er:weapon:<game_id>`、`entity_type=weapon` 的箭/弩箭实体，并由详情导入路由为 `ammo` 子类。新增 schema v2 的 `recipes`/`recipe_ingredients` 表、索引、来源与唯一性/正数约束；`CraftingSQLiteBuilder` 为显式 opt-in，默认 P5-T2 builder 与 RAG documents/chunks 输入保持不变；`DetailReadOnlyRepository` 提供按产物/材料的双向查询、边查询和 public-only 隔离。两次真实构建的 manifest、数据库与记录哈希一致，产物覆盖为 148 个既有实体 + 39 个补建实体，181 个解锁旗标均未转译为制作笔记。
- 验证证据：`uv run pytest tests/rag/ingest/test_recipes.py tests/rag/storage/test_crafting_repository.py tests/rag/storage/test_detail_sqlite.py tests/rag/ingest/test_detail_mechanics.py -q`：8 passed；`uv run pytest tests/rag/interfaces/test_search_interfaces.py -q`：11 passed；全量 `uv run pytest -q`：344 passed, 1 warning（既有 Starlette/AnyIO `BlockingPortal` 弃用警告）；`uv lock --check`、`uv run python -m compileall -q src tests`、`git diff --check` 与 CodeGraph 同步/状态检查通过。
- 阻塞原因：无；P5-T4 可执行

### P5-T4 — 人物一至二跳关系子图保持证据边界

- 状态：已完成
- 用户结果：人物词条可查询默认一跳、最多二跳的分页关系子图，每条边的方向、事实/推断、确定性和证据完整，稀疏覆盖不会被伪装成完整图谱。
- 范围：增加图 DTO、仓储邻接查询、去重、稳定排序/游标、覆盖摘要和应用服务；不新增自动关系，不扩充 22 条关系语料，不实现前端图。
- 依赖：P5-T1
- 设计引用：REQ-003、REQ-006、REQ-009、REQ-011、DEC-008、INV-006、INV-008、INV-009、IF-003
- 最小上下文包：
  - 基线：P5-T1 详情外壳可链接 relationship summary；现有 22 条关系通过 P0 校验。
  - 必读代码与证据：`src/elden_rag/domain/p0.py::CharacterRelationship`、`scripts/build_p0_knowledge.py::build_character_relationships`、`src/elden_rag/storage/repository.py` 关系查询、`data/p0/quality_report.json` 关系限制说明、现有关系测试。
  - 按需读取条件：仅在游标或稳定排序需要时读取现有 pagination 工具；只有端点实体缺失时抽查对应关系 JSONL，不扫描叙事文档。
  - 禁止扩大：不从 Chunk 共现、embedding 相似或 Wiki 自动造边，不修改关系类型词表，不构建全局无限深图。
- 影响组件：图领域 DTO、仓储查询、详情服务、关系契约/性能测试。
- 实施约束：默认 depth=1、最大 2，limit 默认 50/最大 200；二跳边保留路径层级；直接事实/剧情推断不合并；无关系为成功空集合并携带 coverage note。
- 验收标准：
  - 有向和对称关系的节点/边方向正确，重复节点去重但证据不丢失。
  - 深度、limit、cursor、build mismatch 与无边/未知实体语义通过。
  - 所有返回边都能追溯到审核关系 ID；共现候选不会进入结果。
- 最小验证：`uv run pytest tests/rag/application/test_relation_graph.py tests/rag/storage/test_relation_graph.py -q`
- 阶段收尾验证：在 0 边、1 跳、2 跳、分页、直接事实和剧情推断金样本上运行契约及查询计划/延迟上限检查。
- 完成证据：新增严格关系图 DTO、证据安全投影和覆盖摘要；新增仓储批量邻接查询、关系总数与 endpoint 索引查询；新增 `RelationGraphService`，实现默认一跳/最多二跳、保留有向/对称语义、二跳路径层级、审核关系 ID 去重边、稳定排序和绑定 build/filter 的游标分页。详情服务与 `KnowledgeFacade` 提供 `get_entry_graph`/关系图别名及统一错误映射；public 投影去除 quote、source_table、本地路径和原始 record ID。未新增自动关系、未扩充 22 条关系语料、未实现前端图。
- 验证证据：`uv run pytest tests/rag/application/test_relation_graph.py tests/rag/storage/test_relation_graph.py -q`：8 passed；关系图、详情与 Facade 回归：45 passed；全量 `uv run pytest -q`：352 passed, 1 warning（既有 Starlette/AnyIO `BlockingPortal` 弃用警告）；`uv run python -m compileall -q src tests/rag`、`git diff --check`、CodeGraph 同步/状态检查通过；当前 P1 SQLite 构建实测默认二跳返回 15 条边并正确生成下一页游标。
- 阻塞原因：无；P5-T5 依赖已解除

### P5-T5 — 详情、关系与制作 REST/MCP 投影一致

- 状态：已完成
- 用户结果：开发者可通过新增 REST 端点与 MCP 工具读取同一类型化详情、关系子图和制作链，旧实体端点继续工作。
- 范围：实现三个 REST 端点、两个新增 MCP 工具、详情资源更新、错误/分页/来源安全投影与跨入口测试；不修改旧端点字段，不实现 UI。
- 依赖：P5-T2、P5-T3、P5-T4
- 设计引用：REQ-001、REQ-003、REQ-004、REQ-005、REQ-006、REQ-008、REQ-009、REQ-011、DEC-001、DEC-003、DEC-004、DEC-013、INV-001、INV-002、INV-003、INV-008、INV-009、IF-002、IF-003、IF-004、IF-005、IF-006、IF-007、IF-009
- 最小上下文包：
  - 基线：机械、配方和关系应用服务均有仓储级测试；P4 transport 契约稳定。
  - 必读代码与证据：`src/elden_rag/application/facade.py`、详情服务/DTO、`src/elden_rag/interfaces/api.py`、`interfaces/mcp.py`、P4 跨入口测试和旧 OpenAPI snapshot。
  - 按需读取条件：只有 OpenAPI 兼容差异时读取旧接口快照更新规则；只有资源模板失败时读取 MCP SDK 资源 API 文档。
  - 禁止扩大：不新增 GraphQL、不让 MCP 调 REST、不让浏览器调用 MCP、不修改检索/答案排序。
- 影响组件：REST/MCP adapter、OpenAPI、MCP schema/resource、跨入口契约测试。
- 实施约束：所有业务选择在门面完成；REST 仅映射查询参数/状态码，MCP 仅映射工具/资源；未知 section 的兼容策略先于发布；单响应固定 build；public-demo 受限不是 0 值。
- 验收标准：
  - IF-002/003/004 的成功、空、受限、无效、未知和 cursor mismatch 契约通过。
  - `get_entry_detail`、`get_entry_graph`、`get_crafting_links` 与 REST 对同输入业务 JSON 等价。
  - 旧 OpenAPI snapshot 只出现批准的加法式差异，旧实体详情测试不变。
- 最小验证：`uv run pytest tests/rag/interfaces/test_entry_detail_interfaces.py tests/rag/interfaces/test_mcp_detail_tools.py -q`
- 阶段收尾验证：运行全部 REST/MCP 接口、OpenAPI 差分、stdio/HTTP 传输和 public-demo 受限响应测试。
- 完成证据：新增严格 `CraftingRequest`、`CraftingLink`、`CraftingLinks` 运行时 DTO 与 `CraftingService`，统一处理产品→材料/材料→产物方向、数量、产出量、解锁状态、安全来源、稳定排序和 build-bound 游标；`KnowledgeFacade` 新增 crafting 入口及统一错误映射。REST 新增 `/v1/entries/{entity_id}/detail`、`/relations`、`/crafting` 三个只读端点；MCP 在既有命名空间追加 `get_entry_graph`、`get_crafting_links`，详情工具和 `eldenring://entries/{entity_id}` 资源改用 typed detail，schema 资源内嵌 `EntryDetail` 合同。关系图 MCP 脱敏仅放行实体 ID 路径数组，继续裁剪本地文件路径；public-demo 制作投影无权发布时返回 `restricted_by_profile`，不是空值。旧 `/v1/entities/{id}`、P4 工具顺序和旧 REST 字段保持兼容。
- 验证证据：P5 接口/跨入口套件 `uv run pytest tests/rag/interfaces/test_entry_detail_interfaces.py tests/rag/interfaces/test_mcp_detail_tools.py tests/rag/interfaces/test_mcp_tools.py tests/rag/interfaces/test_mcp_http.py tests/rag/interfaces/test_mcp_stdio.py tests/rag/interfaces/test_p4_stage_gate.py tests/rag/interfaces/test_search_interfaces.py -q`：34 passed；全量 `uv run pytest -q`：358 passed, 1 warning（既有 Starlette/AnyIO `BlockingPortal` 弃用警告）；`uv run python -m compileall -q src tests/rag`、`uv lock --check`、`git diff --check`、CodeGraph 同步/探索通过。schema-v2 临时构建实测详情/关系/制作 REST 与 MCP 业务 JSON 等价，覆盖分页、cursor mismatch、未知、无效和 public-demo 受限状态。
- 阻塞原因：无；P5-T6 依赖已解除

### P5-T6 — schema v2 构建、数据质量与回滚通过迁移门禁

- 状态：已完成
- 用户结果：详情数据库可从声明输入确定性重建、原子发布和安全回滚，数值/配方/关系数据有质量报告，公开模式无本地泄露，RAG 库保持不变。
- 范围：完成 schema v2 build manifest、双构建一致性、版本拒绝、原子切换、public release audit、数据质量报告、运行说明和回滚演练；不切换新 UI。
- 依赖：P5-T5
- 设计引用：REQ-004、REQ-005、REQ-006、REQ-008、REQ-009、REQ-010、REQ-011、DEC-005、DEC-006、DEC-007、DEC-008、DEC-009、DEC-012、INV-002、INV-003、INV-004、INV-005、INV-006、INV-008、MIG-001、MIG-002、MIG-003、MIG-004、MIG-006、MIG-007
- 最小上下文包：
  - 基线：P5-T2 至 P5-T5 的构建/接口测试通过；旧 schema v1 manifest 仍可用。
  - 必读代码与证据：`src/elden_rag/storage/sqlite_builder.py`、`repository.py`、`schema.sql`、`src/elden_rag/evaluation/final_audit.py` 或 release audit 入口、`data/sources/detail-structured/source_manifest.json`、旧 build manifest/quality report 结构。
  - 按需读取条件：哈希不稳定时只检查新增导入排序与时间字段；发布扫描失败时只检查命中的详情字段/静态资产；版本拒绝异常时读取 app startup 映射。
  - 禁止扩大：不删除旧 build、不提交本地数据或生成数据库、不重新运行检索调参/答案验收、不导入延期 RAG 资源。
- 影响组件：schema/build manifest、仓储版本、release audit、质量报告、运行/回滚文档和阶段集成测试。
- 实施约束：新 build 写临时目录并在全门禁后原子切换；构建时间不能进入内容哈希；public-demo 只用公开清单；旧 build 保留；失败不得静默切到错误 profile。
- 验收标准：
  - 同输入连续构建两次的内容 manifest、表计数与记录哈希一致，所有外键/唯一性/来源校验通过。
  - 187 配方、458 边、39 弹药、机械金样本和 22 审核关系的报告与预期一致；RAG documents/chunks manifest 不变。
  - schema 版本错配拒绝、原子切换、运行中固定 build、public-demo 诱饵和切回 v1 演练通过。
- 最小验证：`uv run pytest tests/rag/storage/test_sqlite_builder.py tests/rag/storage/test_detail_sqlite.py tests/rag/release/test_release_audit.py -q`
- 阶段收尾验证：从干净输入完成两次 schema v2 构建、全量数据审计、接口测试、`uv run pytest -q` 和书面回滚演练记录。
- 完成证据：`DetailSQLiteBuilder`/`CraftingSQLiteBuilder` 现生成带表级记录哈希、RAG 基线绑定和确定性 `reports/data-quality.json` 的 schema-v2 manifest；完整候选 build 在同一输出根的临时目录完成校验后整目录原子发布，确定性 build 目录不可变，`activate_detail_build` 重新校验数据库/manifest/质量报告后才原子切换 current manifest。质量门禁固定核对 187 配方、458 边、39 弹药、181 个未映射解锁、22 条审核关系及月隐/DLC 盾牌/DLC 魔法金样本，并证明 RAG manifest、documents 与 chunks 哈希和计数不变。新增 `audit_detail_migration`、`build-detail-v2`/`audit-detail-v2`/`activate-detail-v2` 运维入口、`[detail].enabled` REST 回滚开关，以及 public release 数据库中本地路径、记录 ID、`local_only` 详情行诱饵扫描；`docs/project/P5-MIGRATION.md` 记录构建、激活和切回 schema v1 的演练步骤。旧 v1 build、旧 REST、旧 Demo 和 RAG 输入均未删除或改写。
- 验证证据：任务单指定命令 `uv run pytest tests/rag/storage/test_sqlite_builder.py tests/rag/storage/test_detail_sqlite.py tests/rag/release/test_release_audit.py -q`：13 passed；P5 领域/导入/仓储/应用/REST/MCP/配置/发布聚焦套件：82 passed；全量 `uv run pytest -q`：365 passed, 1 warning（既有 Starlette/AnyIO `BlockingPortal` 弃用警告）。两次独立 schema-v2 构建的 manifest、SQLite 字节、质量报告、表计数和记录哈希一致；current 切换时已打开仓储保持原 build，重新激活旧 v2 build 成功，v1/v2 版本互拒，注入质量门禁失败不改变 current。`uv run python -m compileall -q src tests/rag`、`uv lock --check`、`git diff --check` 与 CodeGraph 同步/状态检查通过。
- 阻塞原因：无；P5 阶段门禁通过，P6-T1 依赖已解除

### P6-T1 — 暖色设计系统与可回滚前端壳就绪

- 状态：已完成
- 用户结果：新 UI 具备暖色简约视觉令牌、响应式导航、路由、API client 和完整基础状态，同时旧 Demo 仍可使用。
- 范围：建立 `web/` Vite + TypeScript 工程、设计令牌、排版/布局/基础组件、hash 路由、REST client、测试/构建和依赖许可证；不实现具体检索/详情/关系业务页。
- 依赖：P5 阶段门禁
- 设计引用：REQ-007、REQ-008、REQ-009、REQ-011、DEC-010、DEC-011、DEC-013、INV-002、INV-003、INV-009、IF-008、MIG-005、MIG-006、VERIFY-005
- 最小上下文包：
  - 基线：P5 API 契约冻结；当前 `demo/index.html`、`styles.css`、`app.js` 与 `demo/README.md` 可运行。
  - 必读代码与证据：`demo/index.html`、`demo/styles.css` 中现有视觉/响应式约束、`demo/app.js` 的 request/route 状态、IF-002/003/004 OpenAPI schema；Vite/TypeScript/Cytoscape 官方安装与许可元数据。
  - 按需读取条件：只有静态托管路径失败时读取 `demo/server.py`；只有包冲突/体积失败时检查前端 lock 与直接依赖树。
  - 禁止扩大：不引入 React/Vue/全套组件库，不删除或改写旧 Demo，不实现 MCP 浏览器客户端，不下载游戏图片资源。
- 影响组件：新 `web/` 工程、根忽略/文档、可选静态挂载配置、前端测试工具链。
- 实施约束：颜色/间距/字体/阴影以 CSS variables 管理；正文对比度目标 WCAG 2.2 AA；支持 360px、键盘焦点和 reduced motion；API base 可配置但默认同源；生成物不提交除非仓库发布规则明确要求。
- 验收标准：
  - `#/search`、`#/entry/{id}`、`#/integrations` 和未知路由壳可直接打开/刷新，旧 `#entity/{id}` 重定向。
  - 加载、空、错误、受限组件可在 story/fixture 中区分，键盘焦点可见，360px 无水平溢出。
  - 类型检查、单测、生产构建和直接依赖许可证/体积报告通过；未启用新入口时旧 Demo 不变。
- 最小验证：`npm --prefix web run typecheck && npm --prefix web test -- --run && npm --prefix web run build`
- 阶段收尾验证：前端静态壳在同源 FastAPI 与离线 fixture 两种模式打开，旧 Demo 回退可用。
- 完成证据：新增无框架 `web/` Vite + TypeScript 工程，以 CSS variables 冻结暖色颜色、间距、字体、阴影和焦点令牌；语义化响应式导航、skip link、reduced-motion、360px 断点及 loading/empty/error/restricted 状态矩阵就绪。hash router 支持 `#/search`、`#/entry/{encoded_entity_id}`、`#/integrations`、未知路由和旧 `#entity/{id}` 保 ID 重定向；REST client 默认同源，支持可配置 base、取消/超时、结构化错误、详情/关系/制作路径及离线 public-demo fixture。Vite 生产构建生成许可证清单，release audit 校验直接依赖精确锁定、许可证、Cytoscape 导入与 gzip 预算。新增默认关闭的 `[ui].enabled` 和 `/ui` 静态挂载；build 缺失时不挂载且 REST/MCP/旧 Demo 不受影响。运行/回滚说明见 `docs/project/P6-UI.md`，旧 `demo/` 未修改。
- 验证证据：`npm --prefix web run verify` 通过：TypeScript 无错误，4 files/16 tests 通过，Vite 生产构建成功，壳资源合计 6,691 bytes gzip；Cytoscape 3.34.3、Vite 8.3.0、TypeScript 7.0.2、Vitest 5.0.1、jsdom 29.0.1 及 `@types/node` 的精确版本与许可证审计通过。Edge CDP 以真实 `360x900`、`prefers-reduced-motion=reduce` 打开状态 fixture，`innerWidth=documentScrollWidth=bodyScrollWidth=360`；桌面渲染抽样通过。同源 FastAPI 生产 build 冒烟中 `/ui/`、静态 JS 和 `/v1/health` 均为 200；配置/UI 聚焦回归 23 passed，`compileall` 通过；全量 `uv run pytest -q` 为 368 passed, 1 个既有 Starlette/AnyIO 弃用警告。
- 阻塞原因：无；P6-T2、P6-T3 与 P6-T5 的 P6-T1 依赖已解除

### P6-T2 — 检索页支持筛选、分页和可分享状态

- 状态：已完成
- 用户结果：用户可在暖色检索页搜索、筛选类型/范围/数值、分页并分享当前 URL，证据摘要和服务降级状态清晰。
- 范围：实现检索表单、筛选器、结果分组/卡片、游标分页、URL 状态、取消/竞态、空错降级和详情跳转；不实现问答页重做，不改搜索 API。
- 依赖：P6-T1
- 设计引用：REQ-001、REQ-007、REQ-008、REQ-009、REQ-011、DEC-010、DEC-013、INV-001、INV-002、INV-009、IF-001、IF-008
- 最小上下文包：
  - 基线：P6-T1 路由、client 和组件状态可用；旧搜索 REST 契约冻结。
  - 必读代码与证据：新 web shell/API client、`src/elden_rag/interfaces/api.py::SearchBody`、`SearchResponse` schema、`demo/app.js::renderSearch` 现有行为、搜索接口测试 fixtures。
  - 按需读取条件：只有筛选语义不清时读取 `src/elden_rag/retrieval/base.py::StructuredFilters`；只有游标错误时读取 pagination 契约。
  - 禁止扩大：不改检索排序/召回、不增加无限滚动、不把回答生成混入检索请求、不读取本地数据文件。
- 影响组件：`web/` 搜索路由、表单/筛选/结果组件、API client、路由状态和 UI 测试。
- 实施约束：URL 序列化只保留业务状态，不含证据正文；新请求取消旧请求；分页使用服务游标而非客户端 offset；弱结果、no_results、ambiguous 和 degraded 状态不能合并。
- 验收标准：
  - 查询、实体类型、base/DLC、context、结构化筛选和 cursor 能从 URL 恢复并复制。
  - 快速连续输入不会让旧响应覆盖新响应；无结果、歧义、弱结果、超时和服务不可用均有独立展示。
  - 结果卡显示名称、类型、命中原因、证据摘要、来源安全标签并可进入正确详情 URL。
- 最小验证：`npm --prefix web test -- --run search`
- 阶段收尾验证：用 local-full/public-demo fixture 运行检索、筛选、分页、回退/前进、复制 URL 和错误状态浏览器测试。
- 完成证据：新增 `web/src/search/state.ts` 与 `page.ts`，将查询、实体类型、内容范围、数值语境、全部词命中、九类结构化筛选和服务 cursor 固化为可往返 URL 状态；检索组件实现旧请求取消与序列保护、分组卡片、安全证据摘要/来源标签、详情跳转、服务 cursor 下一页及链接复制，并分别呈现 no_results、ambiguous、弱结果、降级、超时和网络失败。public-demo/local-full fixture 与定向测试覆盖主要旅程。`npm --prefix web test -- --run search` 为 12 passed；完整 `npm --prefix web run verify` 为 28 passed、生产包 13,563 bytes gzip；真实 Edge 360×900 设备度量 `scrollWidth=360`，可见键盘焦点为 3px，reduced-motion 生效，cursor 前进/后退恢复正确；旧搜索 REST 契约 12 passed。
- 阻塞原因：无；P6-T2 已完成，P6-T6 的本项依赖已解除

### P6-T3 — 类型化词条详情页覆盖主要实体类别

- 状态：已完成
- 用户结果：不同词条按自身语义展示概览、获取、机械数据、来源和证据；武器、人物、生物、地点、法术及一般物品不再共用无差别卡片堆叠。
- 范围：实现详情路由、section registry、概览/来源/证据、装备/法术/人物/生物/地点/一般物品布局、版本/强化/质变控件与缺失状态；关系图和制作交互留给下一任务。
- 依赖：P6-T1；P6-T2 可并行但本任务不能修改其搜索组件
- 设计引用：REQ-003、REQ-004、REQ-007、REQ-008、REQ-009、DEC-004、DEC-006、DEC-010、DEC-013、INV-003、INV-005、INV-009、IF-002、IF-008、IF-009
- 最小上下文包：
  - 基线：P6-T1 壳和 REST client 可用；IF-002 schema 与 P5 金样本已冻结。
  - 必读代码与证据：`EntryDetailResponse` 生成的 TypeScript 类型/fixture、新 UI section 组件约定、`demo/app.js::renderEntity`、代表实体 API fixtures。
  - 按需读取条件：只有机械字段适用性不明时读取对应 `domain/entry_detail.py` section 类型；只有旧链接不兼容时读取现有 hash 路由。
  - 禁止扩大：不在前端重算伤害公式、不显示未知 raw Param 字段、不把受限/缺失渲染成 0、不实现图片抓取。
- 影响组件：`web/` 详情路由、section registry、各类型渲染器、详情状态/控件和测试。
- 实施约束：只按 section kind 渲染；未知 kind 显示安全摘要并保留页面；版本/强化/质变变更重新请求服务；来源不展示被后端裁剪的本地路径；长证据默认折叠且可键盘展开。
- 验收标准：
  - 武器、防具、法术、人物、生物、地点、材料/消耗品和一般物品 fixture 的适用区块、单位、0 值与缺失原因正确。
  - 强化/质变/context 控件产生可分享 URL 并与 API 请求一致；不可计算值没有伪精确显示。
  - 未知实体、schema 不支持、profile 受限、超时和未知 section 不导致白屏。
- 最小验证：`npm --prefix web test -- --run entry-detail`
- 阶段收尾验证：对代表实体运行截图/DOM 契约、键盘、360px 和 local-full/public-demo 状态矩阵测试。
- 完成证据：新增 `entry-detail` URL 状态、section registry、玩家导向详情页、9 类代表 fixture 和安全来源/缺失渲染；装备、法术和物品的“物品说明”只展示后端 `description`，不混入事实摘要；版本/玩法/强化/质变与 REST 查询一一映射，0 值保留；未知 schema、实体、section、profile 受限和超时均有非白屏测试。`npm --prefix web test -- --run entry-detail` 为 19 passed，前端全量 49 passed，生产构建与 release audit 通过（20,527 bytes gzip）；详情接口 4 passed。真实 Edge 153 在 360px 下 `scrollWidth=360`，键盘焦点 3px、reduced motion、生效后的 `context=pvp&upgrade=0` URL 和证据展开均通过；桌面/移动截图已检查。
- 阻塞原因：无；P6-T3 已完成，P6-T4 与 P6-T6 的本项依赖已解除

### P6-T4 — 人物关系网与制作链提供图形和列表双视图

- 状态：已完成
- 用户结果：人物详情可探索一至二跳关系网且随时切换证据列表；产物和材料详情可双向浏览制作链与数量。
- 范围：集成 Cytoscape.js、关系图布局/交互、边详情、列表降级、深度/分页；实现配方输入/输出卡片和互跳；不扩充关系或配方数据。
- 依赖：P6-T3
- 设计引用：REQ-005、REQ-006、REQ-007、REQ-009、REQ-011、DEC-007、DEC-008、DEC-010、DEC-011、DEC-013、INV-005、INV-006、INV-009、IF-003、IF-004、IF-008
- 最小上下文包：
  - 基线：详情页 section registry 完成；关系/制作 REST schema 与 fixtures 冻结；Cytoscape 依赖已锁。
  - 必读代码与证据：新详情 relation/crafting section 接口、IF-003/004 TypeScript 类型、22 条关系和配方代表 fixtures、Cytoscape 核心布局/事件/无障碍相关 API。
  - 按需读取条件：只有布局性能超限时检查代表最大二跳 fixture；只有触屏交互问题时读取对应浏览器输入事件资料。
  - 禁止扩大：不自动生成边、不实现全局图、物理模拟或自定义插件，不在前端拼接未分页全量数据。
- 影响组件：关系图适配器、关系列表/边详情、制作输入输出组件、详情路由状态和 UI 测试。
- 实施约束：列表是完整语义基线，图是渐进增强；颜色/线型不能作为事实/推断唯一区别；焦点与选择同步；默认一跳，二跳由用户触发；配方方向用明确文案而非仅箭头。
- 验收标准：
  - 图与列表节点/边/证据 ID 完全一致，事实/推断、方向和覆盖提示可读；无图库时列表仍可操作。
  - 键盘可选择节点/边、展开证据和跳转详情；reduced motion 下无强制动画；360px 可切换列表。
  - 产物显示材料/数量/产出量，材料显示可制作产物；未映射制作笔记和无配方状态正确。
- 最小验证：`npm --prefix web test -- --run relation crafting`
- 阶段收尾验证：浏览器执行 0/1/2 跳、分页、事实/推断、禁用 Cytoscape、双向配方、键盘和窄屏旅程。
- 完成证据：新增冻结 IF-003/IF-004 的 TypeScript DTO、关系/制作 public fixture、`relation-view`、按需 `relation-graph` Cytoscape 适配器与 `crafting-view`。人物关系默认使用完整语义列表，图形仅按需加载并在缺失/失败时回到列表；一跳/二跳、服务端游标、覆盖提示、方向、直接事实/剧情推断、推断说明与折叠证据完整保留，节点/边/证据 ID 在图和列表同源。图中元素有原生键盘按钮，选择与焦点同步，布局固定无动画。制作卡片按 inputs/outputs 明确展示材料用量、产出量、版本、未映射/已映射/无需笔记状态，并支持材料与产物详情互跳；受限与空结果分离。关系/制作状态保存在可分享 hash 参数中，原详情条件不会被覆盖。
- 验证证据：`npm --prefix web test -- --run relation crafting` 为 8 passed；`npm --prefix web run verify` 为 10 files/58 tests，TypeScript、Vite 生产构建和 release audit 通过，总包 165,055 bytes gzip，Cytoscape 为按需独立 chunk。详情/API/搜索等聚焦回归 55 passed；详情 REST 契约 4 passed（1 个既有 Starlette/AnyIO 弃用警告）；真实 Edge 153 在 360×900、`prefers-reduced-motion=reduce` 下，二跳 URL、服务端下一页、Cytoscape 图、中文关系标签、键盘 Enter 选择与焦点同步、材料→产物→材料双向跳转均通过，`innerWidth=document/body scrollWidth=360`，页面正文不含内部 ID。
- 阻塞原因：无；P6-T4 已完成，P6-T5 与 P6-T6 的本项依赖已解除

### P6-T5 — REST/MCP 接入页提供可复制且不泄密的配置

- 状态：已完成
- 用户结果：开发者能在一个页面理解并复制 REST 地址、OpenAPI、MCP stdio 与 HTTP 配置，查看当前 profile/build/能力状态，无需浏览器直接执行 MCP。
- 范围：实现接入页、状态读取、工具/资源说明、复制反馈、配置模板和安全提示；更新运行文档；不存储客户端密钥，不实现在线 MCP console。
- 依赖：P6-T1、P5-T5
- 设计引用：REQ-002、REQ-007、REQ-008、REQ-009、REQ-011、DEC-002、DEC-013、INV-003、INV-007、IF-005、IF-006、IF-007、IF-008
- 最小上下文包：
  - 基线：MCP stdio/HTTP 和 status 契约稳定；P6 UI 基础组件可用。
  - 必读代码与证据：MCP 启动命令/配置模型、`/v1/health`、`/v1/version`、安全 diagnostics 响应、工具/资源 schema 快照、新 UI 路由/复制组件。
  - 按需读取条件：只有不同启动方式存在差异时读取 CLI `--help` 输出和运行手册；只有剪贴板受限时读取浏览器 Clipboard API 降级规则。
  - 禁止扩大：不在页面执行 MCP、不请求或保存 token、不展示绝对可执行路径/本地数据根、不新增远程部署教程。
- 影响组件：`web/` integrations 路由、状态/复制组件、MCP/REST 运行文档和 UI 测试。
- 实施约束：配置模板使用占位符或安全相对命令；根据实际开关显示 HTTP/stdio 可用性；复制失败有手动选择降级；状态来自 REST 安全投影。
- 验收标准：
  - REST base、OpenAPI、MCP HTTP、stdio 启动示例、工具和资源列表与运行契约一致。
  - local-full/public-demo、MCP HTTP 关闭、索引未就绪和复制权限拒绝状态均正确。
  - DOM、剪贴板内容和截图不含本地绝对路径、数据根、原始参数 ID 或专有文本。
- 最小验证：`npm --prefix web test -- --run integrations`
- 阶段收尾验证：对两种 profile 和 MCP 开关组合运行接入页浏览器测试，并与 CLI help/OpenAPI/MCP schema 做快照比对。
- 完成证据：新增 `/v1/diagnostics` 的严格布尔能力投影，安全报告 profile、build、索引状态、REST、详情、UI、MCP 总开关及 HTTP/stdio 独立状态，不回传路径、数据根、凭据或正文；新增 TypeScript diagnostics 契约、fixture 和 `integrations/page`。接入页按当前同源地址生成 REST base、OpenAPI、交互文档与固定 `/mcp` 配置，以 `uv` 加仓库相对配置路径生成 stdio 示例；MCP HTTP/stdio 关闭时分别禁用复制，索引未就绪仍保留接入说明。页面列出与运行契约一致的 6 个只读工具和 2 个资源，只复制配置而不在浏览器执行 MCP；Clipboard API 缺失或拒绝时聚焦并选中配置供手动复制。`docs/project/MCP.md` 与 `P6-UI.md` 已同步。
- 验证证据：`npm --prefix web test -- --run integrations` 为 4 passed；`npm --prefix web run verify` 为 11 files/63 tests，TypeScript、Vite 生产构建和 release audit 通过，总包 167,699 bytes gzip；UI shell、安全 diagnostics、旧 OpenAPI、REST、MCP HTTP/stdio、工具/资源及详情接口回归 41 passed（1 个既有 Starlette/AnyIO 弃用警告）；CLI `mcp-stdio --help` 与 `serve --help` 的命令/参数和页面模板一致。真实 Edge 153 在 360×900、`prefers-reduced-motion=reduce` 与剪贴板拒绝下显示 public-demo、6 工具和 2 资源，自动选中 REST/OpenAPI 配置供手动复制，`innerWidth=document/body scrollWidth=360`，敏感模式扫描为 false，浏览器未创建 MCP 会话。
- 阻塞原因：无；P6-T5 已完成，P6-T6 的全部依赖已解除

### P6-T6 — 新 UI 代表旅程、发布审计和回滚完成

- 状态：已完成
- 用户结果：新暖色 UI 在桌面和移动端可作为安全的初始升级入口，检索—详情—关系/制作—接入旅程完整；若出问题可恢复旧 Demo 和旧 build。
- 范围：补齐 E2E、可访问性、响应式、性能/包体积、静态发布扫描、同源集成、旧 hash 兼容、默认入口开关、文档与最终回滚演练；不删除旧 Demo 或旧 build。
- 依赖：P6-T2、P6-T3、P6-T4、P6-T5
- 设计引用：REQ-003、REQ-005、REQ-006、REQ-007、REQ-008、REQ-009、REQ-010、REQ-011、DEC-010、DEC-011、DEC-012、DEC-013、INV-001、INV-002、INV-003、INV-004、INV-007、INV-008、INV-009、IF-008、MIG-005、MIG-006、MIG-007
- 最小上下文包：
  - 基线：P6 所有页面组件完成；P5 schema v2 与 P4 双入口已过阶段门禁；旧 Demo/build 仍在。
  - 必读代码与证据：`web/` 路由与测试配置、静态挂载/默认入口开关、`demo/README.md`、release audit、P4/P5/P6 阶段证据和代表 fixtures。
  - 按需读取条件：仅在 E2E 失败时读取相关页面组件；仅在发布扫描命中时读取命中文件；仅在旧链接失败时读取 legacy route adapter。
  - 禁止扩大：不删除 `demo/`、旧 SQLite 或本地源，不做公网部署，不增加新页面/产品范围，不导入延期 RAG 语料。
- 影响组件：E2E/可访问性测试、前端构建与静态挂载、release audit、运行/回滚文档和默认入口配置。
- 实施约束：默认入口切换必须有配置开关；所有截图/fixture 使用可发布内容；性能门禁以代表数据和有界二跳图测量；失败时保持旧入口；最终审计前检查工作树无数据转储/生成物。
- 验收标准：
  - local-full：搜索装备并查看机械详情、从物品查配方、从材料反查产物、浏览人物一/二跳关系和查看接入页旅程通过。
  - public-demo：只显示发布清单内容，受限区块明确，搜索/详情/接入不读取本地诱饵；静态资源扫描通过。
  - 桌面与 360px、键盘、reduced motion、空/错/超时/受限状态、旧 `#entity` 重定向、生产构建和服务缺少新 UI build 的回退通过。
  - 关闭新 UI/MCP/详情并切回 schema v1 的演练恢复旧服务，旧 OpenAPI 与 Demo 仍可用。
- 最小验证：`npm --prefix web run typecheck && npm --prefix web test -- --run && npm --prefix web run build`
- 阶段收尾验证：运行浏览器 E2E/可访问性、`uv run pytest -q`、release audit、前端构建/许可证/包体积、schema 回滚演练、RAG manifest 不变和最终工作树审计。
- 完成证据：新增 `ui.default_entry` 严格布尔开关并要求 UI 挂载同时启用；跟踪 profile 在最终门禁后启用新 UI 与根路径 307 跳转，build 缺失时不激活跳转，旧 Demo 的 `/index.html`、旧 REST/OpenAPI 与 schema v1 build 保留。新增跨页面代表旅程，覆盖装备检索与机械详情、物品到材料、材料到产物、有界二跳关系分页、接入清单和旧 `#entity` 重定向；详情页只保留实体名为唯一一级标题。前端发布审计增加完整 `dist` 文本扫描、绝对路径/数据根/本地记录 ID/凭据/私钥拦截和 source map 禁止。运行与回滚文档明确灰度、缺 build 回退及依次关闭 UI 默认入口、MCP、详情并切回 schema v1 的步骤。
- 验证证据：`npm --prefix web run verify` 为 12 files/64 tests，TypeScript、Vite 生产构建、许可证/Cytoscape 探针、单文件 250 kB 与总包 500 kB gzip 门禁通过；实际总包 167,737 bytes gzip，静态发布扫描 5 文件、0 违规、0 source map。`uv run pytest -q` 为 375 passed（仅 1 个既有 Starlette/AnyIO 弃用警告）；组合回滚测试确认 UI/MCP/详情关闭后旧 health/search/entity/OpenAPI 可用、新端点均 404 且 `artifacts/rag/current-manifest.json` 字节不变。真实 Edge 153 在 1280px 与 360×900 完成搜索、机械详情、制作双向、二跳分页、接入及旧 hash 旅程；360px 下 `innerWidth=document/body scrollWidth=360`，reduced motion 为 true，键盘 Enter 可选择图节点，未命名按钮/链接、未标注表单控件、重复 ID 均为 0，页面唯一 `h1`，浏览器未执行 MCP且无敏感模式命中。`uv run elden-rag audit-release` 通过（9 个文本文件、0 违规）；`npm audit --omit=dev --audit-level=high` 为 0 vulnerabilities；设计指纹、compileall、`git diff --check`、CodeGraph 影响检查、RAG/public manifest 哈希和未跟踪 data/artifacts/logs/web/dist 审计均通过。
- 阻塞原因：无；P6-T6 与最终审计已完成

## 4. 阶段完成证据

| 阶段 | 完成证据 |
|---|---|
| P4 | P4-T1 至 P4-T4 全部完成；统一门面、四个只读 MCP 工具、stdio/Streamable HTTP、两类资源、配置回滚与跨入口安全门禁均有自动化证据。最小门禁 48 passed，全量 316 passed。 |
| P5 | P5-T1 至 P5-T6 全部完成；schema v2 确定性重建、数据质量、原子发布、public-demo 隔离、版本拒绝、RAG 不变和回滚演练均有自动化证据。指定门禁 13 passed，P5 聚焦回归 82 passed，全量 365 passed。 |
| P6 | P6-T1 至 P6-T6 全部完成；暖色 UI 壳、业务检索、类型化详情、关系图/列表、双向制作链、REST/MCP 安全接入页、可分享状态、安全来源/证据、完整状态矩阵、旧 hash/旧 Demo 兼容、默认入口与缺 build 回退、静态发布/许可证/体积门禁、schema v1 组合回滚均有自动化及真实 Edge 桌面/360px 证据。 |

## 5. 最终审计

- 审计状态：已完成
- 审计范围：设计 ID 覆盖、测试与构建、代表行为、安全与数据、兼容与运维、设计漂移、文档和工作树
- 审计证据：设计指纹 `sha256:7b620cdbee2c2aedf892a8f7eb7d838471fd652cae8866919a8b039fb78e75f7` 未漂移；全量 Python 375 passed、前端 64 passed、生产构建与三类发布审计通过；两种 profile、代表业务/失败/受限状态、桌面/移动/键盘/reduced motion、同源挂载、默认入口、缺 build 回退、旧 hash、旧 OpenAPI/Demo、schema v1 组合回滚均有证据。RAG current manifest 哈希为 `82860f0160ab7b78be89ba02d8ca9531331bc2b1ccc326bbb3ed67fcb2b480cf`，public release manifest 哈希为 `71182d8dd008770801391715f6a07efb159ffb76ea99eaea2f565f31ca4dcffd`；未发现被跟踪的 `data/`、`artifacts/`、`logs/` 或 `web/dist/`，旧 Demo/build 未删除，未部署、未导入延期语料。

## 6. 执行规则

1. 只有用户另行授权后才能实施；批准设计不等于授权实施。
2. 任何时刻最多一个任务单执行；每个任务完成后写回证据并重新生成下一执行包。
3. 先校验设计契约指纹，再加载当前任务单、对应设计 ID 和最小上下文包；不得读取完整设计或仓库。
4. 只启动依赖与阶段门禁已满足的编号最小任务单，不提前实施后续任务。
5. 失败时记录阻塞与恢复条件，不越过依赖。
6. 任务和阶段均需验证证据；最终阶段后必须完成最终审计。
7. 任务拆分、顺序和上下文调整可原位更新台账；实质设计变化返回 my-discuss-design 重新确认，再由对应设计 Skill 成文、批准和绑定。
8. 聊天记录不能替代台账；不得假定发生过上下文压缩。

## 7. 批准

- 批准人：项目所有者
- 批准状态：已批准
- 实施授权：P4-T1 至 P6-T6 已逐任务授权并完成
- 残余风险：真实托管 Provider 未接入；武器公式、制作笔记和效果字段只展示已审核映射，未覆盖内容保持明确不可用，不阻断旧 REST 与旧 Demo。
