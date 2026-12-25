# Elden RAG Web

更新：2026-10-28。本页维护前端开发、设置与组件边界。实际发布和限制见[当前状态](../docs/project/CURRENT-STATE.md)，页面行为见[Web 运行手册](../docs/guides/WEB.md)，历史实现见[交付档案](../docs/archive/README.md)。

前端使用无框架 Vite + TypeScript，深色与浅色主题分别以石墨和暖纸为底，词条图片按数据集读取。浏览与搜索复用标准词条行，匹配配置作为折叠补充。浏览器访问 REST，合成资料仅供测试。

顶栏提供搜索、收藏、问答和资料集选择。“更多”包含随机词条、反馈和设置。桌面筛选与结果并排，手机由搜索框旁的筛选入口打开面板。浏览使用页码，搜索结果原地追加，详情返回时可恢复列表状态。旧 `#/characters` 进入未找到页面。

`#/saved` 按当前数据集列出收藏的词条和保存的筛选。收藏只记录稳定链接与名称，筛选保留既有 URL 里的条件，打开后重新查询首批。两者只写当前浏览器。`#/compare?id=…&id=…` 读取当前数据集的两条武器详情；同版本、强化体系、强化等级、质变和适用场景对得上时显示差值。未收录的字段保留为空缺，已知的 0 继续按 0 展示。

资料库启用 `capabilities.dataset_comparison` 后，词条页的「跨库对照」进入 `#/dataset-comparisons/{encoded_entity_id}`。页面按需加载，调用当前库的 `GET /v1/dataset-comparisons?entity_id=…`。按原版、Mod 顺序列出已核验的对应关系、来源版本和字段，反向查看时列顺序保持一致。只有明确的移除记录才显示「已移除」。缺失对应关系、缺失字段和已知的 0 分开显示。

通过表头的词条名跳转到指定资料库。选择器手动切库会取消当前对照请求并返回新库检索页，避免把同 ID 当作对应词条。复制链接时保留资料库和语言，强化与质变参数只用于返回来源词条。打开链接时以服务端当前资料版本为准。

常规设置支持深色／浅色／跟随系统、标准／大字、减少动画与平滑滚动、Enter 或 Ctrl/⌘+Enter 发送问答，修改立即生效；Shift+Enter 换行，输入法选字不发送。偏好仅保存到当前浏览器的 `elden-rag:preferences:v1`，存储受限时提示临时生效；恢复常规默认只删除该键。

“API 与模型”使用现有临时 DeepSeek 会话、连接测试和清除接口；配置缺失或服务未就绪时不接收密钥。密钥不进入偏好或文件存储。问答内打开／关闭设置或启用／清除 API 配置会保留当前对话；旧 `#/settings` 与 `#/integrations?settings=1` 链接仍可打开 API 设置。面板支持遮罩／Esc 关闭、焦点循环与返回，窄屏面板可滚动。生成问答开发和真实质量验收继续暂缓，不因界面存在就视为已验收。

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

## 验证与发布边界

交互动效采用 CSS：页面/详情淡入、结果卡片短距离错峰出现、桌面悬停和按压反馈、折叠内容展开淡入、设置抽屉滑入。入场约 180–240ms，结果错峰最多 75ms；不推迟数据渲染或导航，不改变布局高度。系统开启“减少动态效果”时关闭动画、过渡和平滑滚动；触屏不启用悬停位移。

```powershell
npm --prefix web run verify
```

该命令运行 TypeScript、单测、生产构建、直接依赖许可证检查、Cytoscape 导入探针和 gzip 体积门禁。`dist/` 与 `node_modules/` 是生成物，不提交。Vite 构建额外生成 `dist/third-party-licenses.json`。

前端已有检索、类型化详情、关系区块、双向制作链、问答与设置页面；浏览器不直接接入 MCP。默认入口、缺少构建时的行为、页面路径及恢复方法见[Web 运行手册](../docs/guides/WEB.md)，不再支持旧 Demo 共存或缺数据时回退到演示资料。

词条修正提交由后端 `[feedback].enabled` 控制，能力缺失时隐藏。启用后，详情的获取、地点和部分数值区块可以跳到同一纠错表单。保存成功给出回执，失败保留页内内容并支持幂等重试；切页后不保存草稿。意见仅进入私有反馈库。配置、限额、管理命令与回滚见[P4-FEEDBACK.md](../docs/archive/changes/p10-player-quality-upgrade/P4-FEEDBACK.md)。

全站反馈从顶栏“更多”进入，搜索无结果时也可以主动带入查询链接。全站反馈和词条修正共用私有收件和额度。接口及收件边界见[初版交付记录](../docs/archive/changes/convergence-import/SEARCH-FEEDBACK-20261026.md)。


### 角色支线

角色词条的「支线流程」提供阶段目录、步骤、地点、条件、奖励和后续分支。阶段可以直接分享链接。从流程进入关联词条后，可以返回原步骤。支线资料仍由服务端的 `search.quest_enabled` 控制。
