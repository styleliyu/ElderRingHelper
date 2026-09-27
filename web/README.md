# Elden RAG Web

前端使用无框架 Vite + TypeScript。2026-09-27 按用户要求改为深炭色、暗金强调和参考站原图背景，替代此前暖色纸面主题；背景图来源见 [assets/README.md](src/assets/README.md)。搜索结果不再显示预览简介或空简介占位，保留名称、类型和折叠依据。浏览器仅访问 REST `/v1`，不实现 MCP 客户端；旧 `demo/` 在迁移窗口内保持不变。

## 本地运行

先启动 FastAPI（默认 `127.0.0.1:8000`），再运行：

```powershell
npm --prefix web install
npm --prefix web run dev
```

Vite 开发服务器把 `/v1` 代理到 `VITE_DEV_API_ORIGIN`，未设置时使用 `http://127.0.0.1:8000`。生产构建默认使用同源 API；如确需不同基址，可在构建时设置 `VITE_API_BASE`。

离线检查壳与 public-demo fixture：

```powershell
$env:VITE_API_MODE = "fixture"
npm --prefix web run dev
```

打开 `#/search?fixture=states` 可检查加载、空、错误与受限状态矩阵。稳定路由为 `#/search`、`#/entry/{encoded_entity_id}` 和 `#/integrations`；旧 `#entity/{id}` 会原位重定向到新详情路由。

## 验证与发布边界

交互动效采用 CSS：页面/详情淡入、结果卡片短距离错峰出现、桌面悬停和按压反馈、折叠内容展开淡入、设置抽屉滑入。入场约 180–240ms，结果错峰最多 75ms；不推迟数据渲染或导航，不改变布局高度。系统开启“减少动态效果”时关闭动画、过渡和平滑滚动；触屏不启用悬停位移。

```powershell
npm --prefix web run verify
```

该命令运行 TypeScript、单测、生产构建、直接依赖许可证检查、Cytoscape 导入探针和 gzip 体积门禁。`dist/` 与 `node_modules/` 是生成物，不提交。Vite 构建额外生成 `dist/third-party-licenses.json`。

P6 已完成检索、类型化详情、关系图/列表、双向制作链和 REST/MCP 接入页。默认入口、缺 build 回退、旧 Demo 共存及完整回滚步骤见 [`docs/project/P6-UI.md`](../docs/project/P6-UI.md)。
