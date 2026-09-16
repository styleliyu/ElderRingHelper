# P4 MCP 运行说明

MCP 入口是只读的，与 REST/CLI 共用 `KnowledgeFacade`。HTTP 使用现有服务的绑定地址，固定挂载在 `/mcp`；stdio 是独立进程入口。两种传输均提供同一组六个工具以及实体详情和详情 schema 资源。

## HTTP

在仓库根目录启动现有 ASGI 服务：

```powershell
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

MCP Streamable HTTP 地址为 `http://127.0.0.1:8000/mcp`，旧的 `/v1` API 保持不变。`--host` 和 `--port` 同时决定 REST 与 MCP 的监听地址。

## stdio

本地 MCP 客户端应启动：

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

将 `enabled = false` 后重启服务即可回滚 MCP；`/v1/health`、搜索、回答和旧实体接口仍可用。HTTP 关闭时，stdio 不受影响；stdio 关闭时，HTTP 不受影响。`public-demo` 仍只使用其发布清单，不会回退到 `ELDEN_RAG_DATA_ROOT` 或本地详情文件。

## 只读资源

- `eldenring://entries/{entity_id}`：实体详情 JSON，MIME 为 `application/json`，资源 envelope 版本为 `entry-detail-v1`。
- `eldenring://schema/entry-detail`：上述 envelope 的 JSON Schema，MIME 为 `application/schema+json`。

当前只读工具为 `search_knowledge`、`answer_question`、`get_entry_detail`、`get_service_status`、`get_entry_graph` 和 `get_crafting_links`。资源和工具都会执行统一输出上限；路径、记录标识、异常栈和密钥不会投影到 MCP 响应。

## 新 UI 接入页

启用并构建 P6 UI 后，`/ui/#/integrations` 会从 `/v1/diagnostics` 读取安全的 profile、build 与能力开关，并提供 REST/OpenAPI、Streamable HTTP 和 stdio 配置的复制入口。stdio 示例只使用 `uv` 与仓库相对配置路径；页面不显示本机可执行文件、数据根或凭据。

该页面不会在浏览器内创建 MCP 会话或调用工具。`/v1/diagnostics` 只返回布尔能力状态；`mcp_http` 与 `mcp_stdio` 分别反映当前有效开关，索引未就绪时仍可查看安全状态和接入方式。剪贴板权限被拒绝时，页面会选中配置供手动复制。

## P4 阶段门禁

冻结场景以业务字段比较，忽略 MCP envelope、HTTP 状态码和 CLI 退出码等传输元数据：

| 场景 | REST | MCP | CLI | 门禁字段 |
|---|---|---|---|---|
| 搜索/分页 | `/v1/search` | `search_knowledge` | `search` | `status`、`build_id`、实体顺序、`next_cursor` |
| 回答 | `/v1/answer` | `answer_question` | `answer` | `status`、`build_id`、证据 ID |
| 已知详情 | `/v1/entities/{id}` | `get_entry_detail` | `entity` | `status`、实体 ID、详情字段、`build_id` |
| 健康/状态 | `/v1/health` | `get_service_status` | `diagnostics` | 就绪状态、profile、`build_id` |

兼容例外不会被伪装成同一 wire 结果：旧 REST 的非法游标继续返回 `invalid_cursor`，统一业务码为 `invalid_request`；旧 REST/CLI 的未知实体继续返回 HTTP 200/`unknown_entity`，严格 MCP 详情返回 `not_found`。陈旧游标和索引不可用分别统一为 `cursor_mismatch`、`index_not_ready`。

自动化门禁还覆盖 64 KiB MCP 输出上限、回答超时、连续客户端断开、两次新进程式启动/关闭、异常与日志脱敏、只读工具清单、public-demo 本地数据根诱饵，以及关闭 MCP 后旧 REST 继续可用。回滚演练为：把 `[mcp].enabled` 设为 `false` 后重新创建应用，确认 `/mcp` 为 404，同时 `/v1/health`、`/v1/search` 与旧实体接口保持正常；恢复配置即可重新启用，不迁移或修改索引。
