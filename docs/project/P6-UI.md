# P6 前端壳运行与回滚

P6 新前端位于 `web/`，使用无框架 Vite + TypeScript。当前已完成设计系统、hash 路由、同源 REST client、基础状态、业务检索页、类型化词条详情页、人物关系双视图、双向制作链和 REST/MCP 接入页；旧 `demo/` 未被替换或删除。

## 构建与验证

```powershell
npm --prefix web ci
npm --prefix web run verify
```

生成物位于 `web/dist/`，不提交。验证包含类型检查、单测、生产构建、直接依赖许可证、Cytoscape 导入探针及 gzip 体积门禁。

## 可选静态挂载

`[ui].enabled` 是独立回滚开关。P6 最终门禁通过后，两个跟踪 profile 使用以下安全默认值：

```toml
[ui]
enabled = true
default_entry = true
```

随后重启 `elden-rag serve`，新壳位于 `/ui/`。hash 路由不需要服务端 fallback：`/ui/#/search`、`/ui/#/entry/{encoded_entity_id}` 与 `/ui/#/integrations` 均由同一静态入口加载。浏览器 API 默认同源访问 `/v1`。

根路径只会以 307 跳转到 `/ui/`；`/v1`、`/mcp` 和 `/ui` 的路由不变。`default_entry` 只有在 `enabled = true` 时才合法，并且生产 build 缺失时不会生效，因此挂载旧 Demo 的进程仍会回落到旧入口。灰度时可先保留 `enabled = true`、设置 `default_entry = false`，只通过 `/ui/` 验证新壳。

## 检索 URL 与分页

`#/search` 使用 URL 查询参数保存业务状态：`q`、可重复的 `type`、`scope`、`context`、`all`、结构化筛选字段和服务端 `cursor`。页面载入、前进/后退及分享链接都从这组参数恢复；证据正文、来源路径、响应诊断和本地文件信息不会写入 URL。

分页只使用 `/v1/search` 返回的 `next_cursor`，不会在浏览器内计算 offset。改变查询或筛选会回到第一页并中止尚未完成的旧请求；游标失效、超时和服务不可用均保留当前 URL，便于修正或重试。

离线 UI 验证可使用 `VITE_API_MODE=fixture`。fixture 覆盖 public-demo 安全来源标签、local-full 受保护来源标签、无结果、歧义、弱结果、降级和下一页；它只用于前端开发与测试，不改变 REST 契约。

## 词条详情 URL 与展示边界

`#/entry/{encoded_entity_id}` 使用 `version`、`context`、`upgrade` 和 `affinity` 保存玩家选择的资料条件，并分别映射为详情 REST 请求的 `game_version`、`context`、`upgrade_level` 和 `affinity`。清除条件、分享链接及浏览器前进/后退均以 URL 为准；内部 schema、build、profile、来源 ID 和诊断信息不写入页面业务内容或分享参数。

详情页只按服务端 section kind 展示：武器、防具、法术、材料、消耗品和一般物品的首个区块是“物品说明”，只显示后端 `description` 说明文本，不混入事实摘要；人物/生物保留概览与关联摘要，地点和其他类别使用各自语义区块。未知 section 只显示安全占位，不回显原始 payload；`no_data`、`not_applicable`、`restricted_by_profile` 和 `unsupported_version` 保持独立状态，缺失值不会显示为 0。证据摘录默认折叠且可由键盘展开，来源只显示面向用户的类别与许可摘要。

离线详情 fixture 覆盖武器、防具、法术、人物、生物、地点、材料、消耗品和一般物品，并提供经过审核边界约束的关系与制作代表数据。

## 人物关系与制作链

人物详情默认展示完整语义关系列表；`relation_view=graph` 切换到按需加载的 Cytoscape 图，图库不可用或加载失败时自动回到列表。`relation_depth=2` 才请求二跳，默认保持一跳；`relation_cursor` 只使用 `/relations` 返回的服务端游标。图和列表复用同一页响应中的节点、边与证据 ID，直接事实和剧情推断同时使用文字、实线/虚线区分，关系方向始终以箭头和文字表达。图中人物与关系另有原生按钮，可用键盘选择并与图形选择同步；reduced motion 下布局不启用动画。

物品类详情使用 `crafting_direction=inputs|outputs` 区分“由什么制作”和“可做成什么”，默认同时查询；`crafting_cursor` 只使用 `/crafting` 返回的服务端游标。卡片明确显示材料用量、每次产出量、游戏版本和制作笔记状态，并把材料与产物名称链接到对应详情页。`empty` 与 `restricted_by_profile` 分开呈现，未映射制作笔记不会被猜测成已解锁或无需笔记。

## REST 与 MCP 接入页

`#/integrations` 从 `/v1/diagnostics` 的安全投影读取当前 profile、build、索引状态，以及 REST、详情、UI、MCP HTTP 和 MCP stdio 能力。`local-full` 与 `public-demo` 使用不同的资料范围提示；MCP HTTP 或 stdio 关闭时，对应配置仍可核对但复制按钮会禁用。索引未就绪不会被误报成网络失败。

页面提供当前同源 REST base、OpenAPI、交互文档、固定 `/mcp` 地址和 `uv run elden-rag mcp-stdio` 相对命令示例，并列出六个只读工具与两个资源。浏览器不会执行 MCP，不请求或保存 token，也不显示本机绝对路径、数据根、内部记录标识或专有正文。复制成功有 `aria-live` 反馈；Clipboard API 缺失或权限被拒绝时，会自动选中配置供用户按 `Ctrl+C` 手动复制。

如果 `web/dist/index.html` 缺失，即使开关为 `true` 也不会挂载 `/ui`，REST、MCP 与旧 Demo 继续工作；服务状态分别记录 `ui_enabled=true` 与 `ui_available=false`，不会回传本地绝对路径。

## 回滚

按以下顺序回滚并重启服务：

1. 先设置 `[ui].default_entry = false`，恢复旧根入口；如需完全移除新壳，再设置 `[ui].enabled = false`。
2. 设置 `[mcp].enabled = false`，同时关闭 HTTP 与 stdio；设置 `[detail].enabled = false`，移除三个加法式详情端点。
3. 显式使用 `--output-root artifacts/rag` 启动 schema v1 服务，验证 `/v1/health`、`/v1/search`、`/v1/entities/{id}` 和旧 OpenAPI。
4. 使用 `uv run python -m demo.server --profile public-demo` 验证旧 Demo；不要删除 `demo/`、schema v1/v2 build 或 current manifest。

关闭这些开关不会修改数据库或 RAG manifest。若 `web/dist/index.html` 缺失，根路径不会跳转到新 UI，旧 Demo 与旧 REST 仍可工作。
