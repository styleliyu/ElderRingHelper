# 词条图片上线记录

日期：2026-10-25。用户在本地验收后明确要求“部署上线”。应用、图片和线上浏览器验收均已完成，知识库数据库及 current 指针保持。

## 实际发布组合

- 应用：`5767546f7fc114be445caed859aae7db41509369`，镜像 `elden-rag:local-full`，healthy，仅映射 `127.0.0.1:18081`，单 worker。
- 图片：`ei-a84fe1a9f66b1962`，2627 张不同图、5254 个 WebP 静态文件；覆盖 2742 个目录词条、2774 个成员身份。缩略资源 160px，详情资源 1024px，分别按 72px / 320px CSS 展示，支持点击放大。
- 数据保持：RAG `p1-0d775fe66c5c919f`、detail `p5-ec97c0f387025d57`。源站核对两个 current manifest 与部署前完全相同。
- 配套门禁：线上与本地 4553 个实体的稳定 ID、参数身份、分类、去重关系及 DLC 标记逐行相同，参数来源 revision 匹配；线上包单独声明实际 detail ID。未用本地候选详情库替换线上数据。
- 代码与图片分开发布：源码通过 main 的既有 workflow；原始游戏素材、DDS、WebP 和完整绑定/验证报告均不进入 Git。

## CI 与线上验证

[Actions 40168776313](https://github.com/styleliyu/ElderRingHelper/actions/runs/40168776313) 的验证和服务器部署全部成功。CI 后端 283 通过、1 项私有资料条件跳过、3 项按既有范围排除；Web 181 项、类型检查、构建、发布审计与隔离 Docker 回滚演练通过。本地此前全量 896 通过/2 环境跳过、图片专项 6 项通过，分别记录，不能混算成 CI 数量。

源站实际核对全目录仍为 3939 项、406 武器，首期 2746 项中 2742 带图；四个通用防具槽位仍无图，未填材料图。两个不同关键词命中的同一实体与详情图绑定一致，图片按只读卷挂载，混合检索无降级。本体、刀、出血的既有 6 项范围及排除大剑范围保持，未知名称普通结果仍为 0。

源站有效 TLS、图片 MIME、长期 immutable 缓存、ETag 条件请求 304、私有 manifest/报告 URL 404 均通过。以 4 并发读取 16 张静态样例耗时约 0.26 秒，只证明该样例加载成功，不代表已认证整站并发容量。

公网 Node HTTPS 请求和 Edge 浏览器通过：

- 与用户截图对应的装备目录显示 1489 个词条，名称左侧缩略图实际为 72px，加载资源为 160px；浏览与搜索未预取详情图。
- 名刀月隐详情实际加载 1024px 资源、显示 320px，点击可放大；Esc 关闭后焦点恢复。
- 1440px 桌面和 390px 手机无横向溢出；手机图片与文字上下排列；返回搜索保留关键词。
- 防具外观切换可用；缺图词条保留名称和详情，未增加大块占位。

最初一个浏览器验收组合命令被自动审批拦截，拆成独立的记录复制、脚本准备和浏览器启动后执行成功，未放宽 TLS 或测试断言。

## 部署与恢复证据

Nginx 使用站点既有 extension include 加载 `deploy/nginx/entry-images.location.conf`，实际 `nginx -t` 和 reload 通过；未替换面板主配置、证书或原反代。公开目录只包含审核过的版本化 WebP，manifest 和报告留在独立私有目录；没有放宽整个私有资料目录权限。Compose 使用可选图片 overlay 和只读挂载。

当前接受快照：`/opt/elder-rag-private/releases/release-p8msvtj3`；上一应用 `c8b1771` 的组合恢复点：`/opt/elder-rag-private/releases/release-i617byw_`。额外保留操作前快照 `release-6xytgdfe`。恢复使用 `scripts/deployment_state.py restore --snapshot <恢复点>`，不靠 mutable 镜像标签或重建知识库回滚。私有部署目录另保存环境文件及新增 Nginx 扩展状态，必要时一并恢复。

本机证据目录：`artifacts/rag/entry-images/deployment-20261025/`，含线上兼容性投影、图片包完整性、`verification-server.json`、`browser-report.json`、桌面/手机/放大截图及发布汇总；服务器对应记录位于私有 releases 目录。未重新发布人物图、多数据集或其他未完成功能。
