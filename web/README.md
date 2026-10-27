# Elden RAG Web

> 2026-10-27：当前仅支持 local-full，已有统一浏览／搜索、原版／法魂切换、随机词条及全站反馈。独立人物图撤出 main，保留在 `codex/character-graph`；普通词条关系保留。现状与验证边界见[当前状态](../docs/project/CURRENT-STATE.md)，下一轮布局与筛选见[执行计划](../docs/archive/changes/ui-execution-20261027/EXECUTION.md)，尚未开始功能实施。

前端使用无框架 Vite + TypeScript。2026-09-27 按用户要求改为深炭色、暗金强调和参考站原图背景，替代此前暖色纸面主题；背景图来源见 [assets/README.md](src/assets/README.md)。搜索结果不再显示预览简介或空简介占位，保留名称、类型和折叠依据。浏览器仅访问 REST `/v1`，不实现 MCP 客户端；旧演示启动器已撤除，合成资料仅供测试。

主导航保留“搜索、问答”，全站右下角的设置悬浮球打开设置面板。常规设置支持深色/浅色/跟随系统、标准/大字、减少动画与平滑滚动、Enter 或 Ctrl/⌘+Enter 发送问答，修改立即生效；Shift+Enter 换行，输入法选字不发送。偏好仅保存到当前浏览器的 `elden-rag:preferences:v1`，存储受限时提示临时生效；恢复常规默认只删除该键。随机词条位于首页标题说明下方、搜索框上方，详情页入口也保留。搜索页面只有一份表单，留空关键词浏览完整范围；输入关键词后在同一范围内检索，武器类型、效果、阵营等筛选保留。旧 `#/characters` 进入未找到页面，可从导航返回搜索。

“API 与模型”继续使用现有本机 DeepSeek 配置、连接测试和清除接口；配置缺失或服务未就绪时不接收密钥。密钥不进入偏好存储。问答内打开/关闭设置或启用/清除 API 配置会保留当前对话；旧 `#/settings` 与 `#/integrations?settings=1` 链接仍可打开 API 设置。面板支持遮罩/Esc 关闭、焦点循环与返回，窄屏面板可滚动。

## 本地运行

先启动 FastAPI（默认 `127.0.0.1:8000`），再运行：

```powershell
npm --prefix web install
npm --prefix web run dev
```

Vite 开发服务器把 `/v1` 代理到 `VITE_DEV_API_ORIGIN`，未设置时使用 `http://127.0.0.1:8000`。生产构建默认使用同源 API；如确需不同基址，可在构建时设置 `VITE_API_BASE`。

离线合成接口夹具：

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

前端已有检索、类型化详情、关系区块、双向制作链、问答与设置页面；浏览器不直接接入 MCP。默认入口、缺少构建时的行为、页面路径及恢复方法见[Web 运行手册](../docs/guides/WEB.md)，不再支持旧 Demo 共存或缺数据时回退到演示资料。

词条修正提交由后端独立`[feedback].enabled`控制，默认关闭，能力缺失时隐藏。启用后详情底部可填写自由意见和参考链接，保存成功给出回执，失败保留页内内容并支持幂等重试；切页后不保存草稿。意见仅进入私有反馈库，离线审核不会自动修改知识事实。配置、限额、管理命令与回滚见[P4-FEEDBACK.md](../docs/archive/changes/p10-player-quality-upgrade/P4-FEEDBACK.md)。

全站反馈已通过页头入口交付，与词条修正共用私有收件和额度，不要求绑定当前词条。接口及已有验证见[初版交付记录](../docs/archive/changes/convergence-import/SEARCH-FEEDBACK-20261026.md)；右下角四个辅助入口的改版仍按本轮计划实施。


### 本地手动进度与提示等级

`ui.quest_player_enabled`默认false，且受detail与`search.quest_enabled`总开关约束；既有diagnostics能力字段可选，旧服务缺字段仍使用原Wiki。启用后按浏览器记录槽/profile/支线/详情版本保存手动进度，初始未知；仅保存ID/选择，不上传、不读取游戏存档。low隐藏原文；stage需主动选择当前阶段并逐阶段揭示；full明确揭示全部。提示只保护本页支线流程及其依据，不覆盖搜索/随机/关系或词条其他区块。刷新可恢复，撤销限本页30次，重置两次确认且只删当前记录。语义冲突/坏数据不覆盖，存储失败会明示临时模式。关闭恢复原Wiki且不读写进度，原记录保留。详细契约、启用前数据核验、验证和回滚见[P4-PLAYER.md](../docs/archive/changes/p10-player-quality-upgrade/P4-PLAYER.md)。
