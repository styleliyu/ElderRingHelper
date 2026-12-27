# ElderRingHelper Web 开发

界面使用 Vite 和 TypeScript。用户操作、链接规则、资料准备与回退集中在 [Web 使用手册](../docs/guides/WEB.md)。前端按实际可用库和能力决定入口，独立开发时使用合成夹具。

## 本地运行

先启动 FastAPI（默认 `127.0.0.1:8000`），再运行：

```powershell
npm --prefix web ci
npm --prefix web run dev
```

Vite 开发服务器把 `/v1` 和 `/datasets` 代理到 `VITE_DEV_API_ORIGIN`，未设置时使用 `http://127.0.0.1:8000`。生产构建默认使用同源 API；如确需不同基址，可在构建时设置 `VITE_API_BASE`。

离线合成接口夹具：

```powershell
$env:VITE_API_MODE = "fixture"
npm --prefix web run dev
```

打开 `#/search?fixture=states` 可检查加载、空、错误与受限状态矩阵。稳定路由为 `#/search`、`#/entry/{encoded_entity_id}`、`#/integrations` 和 `#/feedback`；旧 `#/entity/{id}` 会原位重定向到新详情路由。

## 接口与调试

目录读取 `/v1/catalog`，搜索读取 `/v1/search?view=player`。多库请求分别按所属资料库发起，保留独立的游标、失败状态和版本。需要排查检索依据时使用完整的 `POST /v1/search`。REST 请求由 `src/api/` 管理。浏览器不直接连接 MCP。

新功能需要测试中文和英文、浅色和深色、键盘操作、390 像素手机和宽屏。可见文本、悬停提示和读屏名称都不应回显内部代号、构建串或文件路径。API、URL 与备份仍需保留机器标识。

## 验证与发布边界

```powershell
npm --prefix web run verify
```

该命令运行 TypeScript、单测、生产构建、直接依赖许可证检查、运行时依赖导入检查和 gzip 体积门禁。人物星图使用原生 SVG，发布检查会阻止再次引入 Cytoscape。单个 JS 压缩后上限为 250 kB，整站 HTML、JS 与 CSS 合计上限为 500 kB。`dist/` 与 `node_modules/` 是生成物，不提交。Vite 构建额外生成 `dist/third-party-licenses.json`。
