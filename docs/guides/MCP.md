# MCP 运行说明

更新：2026-10-23。当前仅支持 local-full；阶段验收记录与今日运行方法分开维护。索引及数据根要求见 [Web 启动说明](WEB.md#可选静态挂载)。

MCP 入口是只读的，与 REST/CLI 共用 `KnowledgeFacade`。HTTP 使用现有服务的绑定地址，固定挂载在 `/mcp`；stdio 是独立进程入口。两种传输均提供同一组六个工具以及实体详情和详情 schema 资源。

## HTTP

在仓库根目录启动现有 ASGI 服务：

```powershell
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

MCP Streamable HTTP 地址为 `http://127.0.0.1:8000/mcp`，旧的 `/v1` API 保持不变。`--host` 和 `--port` 同时决定 REST 与 MCP 的监听地址。

## stdio

本地 MCP 客户端应在仓库根目录启动，并向子进程传入实际 `ELDEN_RAG_DATA_ROOT` 和已配套的索引配置：

```powershell
uv run elden-rag mcp-stdio --config config/rag/local-full.toml
```

stdio 的 stdout 只写 MCP 协议帧；诊断和错误写 stderr。进程退出时会关闭它自己打开的只读索引，不会启动 HTTP 监听器。

## 配置与回滚

配置文件的 `[mcp]` 表控制入口：

```toml
[mcp]
enabled = true       # false 同时关闭 HTTP 和 stdio
http_enabled = true  # 只关闭 HTTP 时设为 false
stdio_enabled = true # 只关闭 stdio 时设为 false
```

将 `enabled = false` 后重启服务即可关闭 MCP；`/v1/health`、搜索、回答和旧实体接口仍按各自运行条件提供。仅关闭 HTTP 不影响 stdio，反之亦然。缺少输入或索引时不回退到合成夹具。

## 只读资源

- `eldenring://entries/{entity_id}`：实体详情 JSON，MIME 为 `application/json`，资源 envelope 版本为 `entry-detail-v1`。
- `eldenring://schema/entry-detail`：上述 envelope 的 JSON Schema，MIME 为 `application/schema+json`。

当前只读工具为 `search_knowledge`、`answer_question`、`get_entry_detail`、`get_service_status`、`get_entry_graph` 和 `get_crafting_links`。资源和工具都会执行统一输出上限；路径、记录标识、异常栈和密钥不会投影到 MCP 响应。

## 与 Web 问答页的关系

`/ui/#/integrations` 当前是证据问答页面，从 `/v1/diagnostics` 读取安全状态并调用 REST `/v1/answer`，不在浏览器里创建 MCP 会话。旧的接入配置复制界面已不适用于当前页面；MCP 客户端按本页 HTTP / stdio 说明接入。

`/v1/diagnostics` 的 `capabilities` 提供布尔能力状态，`mcp_http` 与 `mcp_stdio` 分别反映当前有效开关；诊断响应不包含凭据、内部路径或原文。

## P4 阶段门禁（历史）

冻结场景以业务字段比较，忽略 MCP envelope、HTTP 状态码和 CLI 退出码等传输元数据：

| 场景 | REST | MCP | CLI | 门禁字段 |
|---|---|---|---|---|
| 搜索/分页 | `/v1/search` | `search_knowledge` | `search` | `status`、`build_id`、实体顺序、`next_cursor` |
| 回答 | `/v1/answer` | `answer_question` | `answer` | `status`、`build_id`、证据 ID |
| 已知详情 | `/v1/entities/{id}` | `get_entry_detail` | `entity` | `status`、实体 ID、详情字段、`build_id` |
| 健康/状态 | `/v1/health` | `get_service_status` | `diagnostics` | 就绪状态、profile、`build_id` |

兼容例外不会被伪装成同一 wire 结果：旧 REST 的非法游标继续返回 `invalid_cursor`，统一业务码为 `invalid_request`；旧 REST/CLI 的未知实体继续返回 HTTP 200/`unknown_entity`，严格 MCP 详情返回 `not_found`。陈旧游标和索引不可用分别统一为 `cursor_mismatch`、`index_not_ready`。

当时门禁覆盖输出上限、超时、断开与重启、异常脱敏、只读工具及旧演示权限诱饵等场景；详见 [P4–P6 执行记录](../archive/changes/p4-mcp-entry-detail-ui/EXECUTION.md)。这些是历史验证，不表示今日仍存在 public-demo 产品模式。当前回归入口为 `tests/rag/interfaces/`；配置回滚不迁移或修改索引。
