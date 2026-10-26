# Web 运行与回滚说明

更新：2026-10-23。当前仅支持 local-full；最近应用发布及验收见 [首页修正任务](../changes/home-search/TASKS.md)，功能与未完成项见 [当前状态](CURRENT-STATE.md)。本页维护运行方法，阶段门禁留在原执行记录。

## 构建与验证

```powershell
npm --prefix web ci
npm --prefix web run build
# 前端代码变更时使用完整检查：
npm --prefix web run verify
```

生成物位于 `web/dist/`，不提交。当前前端是 Vite + TypeScript；开发代理、设置、偏好与接口用法统一见 [Web README](../../web/README.md)。

## 可选静态挂载

`config/rag/local-full.toml` 的 `[ui]` 当前设置 `enabled = true`、`default_entry = true`。在仓库根目录、同一个 PowerShell 窗口中提供实际数据根后启动：

```powershell
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

完整运行还需要已构建且配套的检索、详情和可选向量资源。上例沿用配置中的索引路径；本机默认 current 不一定配套，不为启动方便覆盖现有指针。实际资源绑定见 [目录说明](WORKSPACE.md) 和对应发布/评测记录。

Web 入口为 `/ui/`；构建存在且默认入口开启时，`/` 以 307 跳转到 `/ui/`。关闭默认入口或缺少静态构建时不会恢复旧 Demo。`/v1` 与 `/mcp` 各自受对应配置控制。

有效页面为 `#/search`、`#/entry/{encoded_entity_id}`、`#/integrations`。`#/settings` 是兼容链接，会进入问答页并打开设置；独立 `#/characters` 已撤出 main。

## 检索 URL 与分页

首页只有一份搜索表单：先按类别、本体/DLC、武器类型、固有效果、阵营或获取范围确定候选范围，再在其中检索。

- 关键词留空：调用 `/v1/catalog` 浏览完整范围，使用 `offset` 分页。
- 关键词非空：调用 `/v1/search`，范围在各召回通道的候选预算前生效，使用服务端 `next_cursor` 分页。
- URL 保存 `q`、重复 `type`、`scope`、详细筛选以及相应分页状态；添加/清空关键词保留范围并回到第一页。旧 `view` / `types` 链接仍可读，新链接不再生成模式切换参数。
- 主题、关系、数值等原搜索高级匹配仍需关键词；留空时明确提示，不忽略条件。它们不等于目录已有的详细筛选。

首页“随机词条”在标题说明下方、搜索框上方，详情页也保留。随机功能可由 `ui.random_entry_enabled` 关闭；首页保留不可用说明。词条纠错目前在详情底部，首页反馈与全站反馈仍在待办。

`VITE_API_MODE=fixture` 仍可用于前端开发和单测，入口由 `createApiClient()` 读取；它是客户端测试方式，不是后端产品模式或缺数据回退。实际服务验收与发布构建使用默认 live 模式。

## 词条详情 URL 与展示边界

详情按稳定 ID 读取，使用当前服务数据；旧版本参数不再驱动页面版本选择。普通阅读页已撤资料条件面板，不将内部 schema、build、路径或审核状态展示为玩家内容。缺失值保持未知，不显示成 0。

详情区块由服务端类型决定；已知区块使用各自渲染器，未知区块显示安全占位。装备、支线、地图和来源的详细数据契约分别查对应专题，不在本页复制历史覆盖率。

## 人物关系与制作链

独立人物图页面暂撤，保留在 `codex/character-graph`；普通词条里的关系列表、关系图与邻域仍在 main。关系和制作链使用各自接口的服务端游标，不借用搜索游标；共享来源、事实/推断区别和数据权限继续生效。

## 证据问答聊天页

`#/integrations` 当前是问答页，通过 `/v1/diagnostics` 读取状态，逐条调用同源 `/v1/answer`。未配置时从全站设置面板进入 API 配置；支持的固定预设及操作见 [Web README](../../web/README.md)。对话历史只保存在当前页面内存。

临时密钥进入服务端进程内存中的独立会话，不写浏览器持久存储或项目文件；重启会清空会话。设置写请求执行同源检查；不再要求所有用户来自本机回环地址。问答页不再提供旧版 MCP 配置复制界面，协议接入见 [MCP 手册](MCP.md)。

## 组合回滚顺序

1. 仅取消根路径跳转：设置 `[ui].default_entry = false`；不会恢复已撤除的 Demo。
2. 完全关闭静态页面：同时关闭 `enabled` 和 `default_entry`，后端接口是否可用由各自配置决定。
3. 需要关闭 MCP 或详情时，分别调整对应开关；不删除不可变 build 或修改 current 来模拟回滚。
4. 线上整版恢复使用 [部署手册](../deployment-linux.md) 中的镜像、配置、数据指针组合快照；不要按历史 Demo 命令恢复服务。

## 2026-10-12 阅读界面调整

这轮已被当前阅读页继承；原实施背景和验收留在 [历史记录](HISTORY-THROUGH-2026-10-12.md)。后续首页入口变化见 [2026-10-23 首页修正](../changes/home-search/TASKS.md)。
