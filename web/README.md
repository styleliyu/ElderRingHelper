# ElderRingHelper Web 开发

界面使用 Vite 和 TypeScript。用户操作、链接规则、资料准备与回退集中在 [Web 使用手册](../docs/guides/WEB.md)。前端按实际可用库和能力决定入口，独立开发时使用合成夹具。

首页、检索、图鉴、专题、支线、配装对比和问答等页面的排版与交互约定见[界面规范](DESIGN.md)。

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

开发、测试或显式启用 `VITE_API_MODE=fixture` 时，打开 `#/search?fixture=states` 可检查加载、空、错误与受限状态。常规生产构建不打包这些调试示例，访问该地址会显示正常搜索页。

稳定路由为 `#/search`、`#/entry/{encoded_entity_id}`、`#/integrations` 和 `#/feedback`。旧 `#/entity/{id}` 会原位重定向到新详情路由。

## 接口与调试

目录读取 `/v1/catalog`，搜索读取 `/v1/search?view=player`。多库请求分别按所属资料库发起，保留独立的游标、失败状态和版本。需要排查检索依据时使用完整的 `POST /v1/search`。REST 请求由 `src/api/` 管理。浏览器不直接连接 MCP。

新功能需要测试中文和英文、浅色和深色、键盘操作、390 像素手机和宽屏。可见文本、悬停提示和读屏名称都不应回显内部代号、构建串或文件路径。API、URL 与备份仍需保留机器标识。

## 验证与发布边界

```powershell
npm --prefix web run verify
```

该命令运行 TypeScript、单测、生产构建、直接依赖许可证检查、运行时依赖导入检查和静态发布审计。人物星图使用原生 SVG，发布检查会阻止再次引入 Cytoscape。`dist/` 与 `node_modules/` 是生成物，不提交。Vite 构建同时生成 `dist/third-party-licenses.json` 和 `dist/.vite/manifest.json`，审计时需保留两者。

### 前端体积预算

自 v0.15.0 起，审计对每个产物单独使用 Node `gzipSync` 压缩，再按文件名去重求和。下列三项须同时通过。

| 范围 | 上限（字节） | 包含内容 |
| --- | ---: | --- |
| 单个 JavaScript 文件 | 250,000 | 每个入口和按需脚本分别检查 |
| 首页自动加载 | 500,000 | 入口 HTML、脚本、预加载项、样式、静态依赖，以及各资料库组合可能自动加载的并读、专题、收集进度和 Mod 机制模块及依赖 |
| 整站 | 800,000 | 全部 HTML、JavaScript 和 CSS，包括其他路由和交互后才使用的资源 |

审计报告的 `initialGzipBytes` 统计入口和静态依赖，`homeGzipBytes` 还计入可选首页面板的并集。新动态导入默认计入首页，只有经核对的其他页面和交互入口可在 `scripts/audit-release.mjs` 中列为按需加载。静态引用和 HTML 预加载优先计入。清单缺少依赖、存在静态循环或出现未归类的脚本和样式时，审计失败。

`onDemandGzipBytes` 为整站减去首页并集。旧版本的 500,000 字节约束针对整站，跨版本比较时请使用 `totalGzipBytes`。这些统计不含图片、接口响应和地图瓦片，也不能用作网络实测速率。

验证独立输出时，请在 `web/` 中为构建和审计指定同一空目录。

```powershell
npm run build -- --outDir ../artifacts/rag/web-preview
npm run audit:release -- --outDir ../artifacts/rag/web-preview
```
