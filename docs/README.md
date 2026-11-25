# 项目文档

首次协作先读[项目总览](project/OVERVIEW.md)，了解玩家使用路径、资料边界和各模块职责。

| 要看什么 | 入口 |
|---|---|
| 已交付能力、最新可确认的发布和已知限制 | [当前状态](project/CURRENT-STATE.md) |
| 最近交付 | [v0.2.2 · 范围查名、方向地点与证据状态](archive/releases/v0.2.2/PLAN.md) |
| 本地发布候选 | [v0.2.3 计划](releases/v0.2.3/PLAN.md)、[候选交付记录](releases/v0.2.3/EXECUTION.md) |
| 跨版本缺口及暂缓事项 | [项目待办](project/BACKLOG.md) |
| 历次产品需求、设计、执行和发布 | [历史档案](archive/README.md) |

## 开发与运行

| 用途 | 文档 |
|---|---|
| 系统结构与数据流 | [架构](architecture/OVERVIEW.md) |
| 本地运行与页面入口 | [Web 运行](guides/WEB.md)、[前端说明](../web/README.md) |
| 项目目录与本地资料 | [工作区说明](guides/WORKSPACE.md) |
| 当前数据层与构建入口 | [数据层](guides/DATA-MODEL.md)、[详情构建](guides/DETAIL-BUILD.md)；早期 P0 规则从数据手册的归档入口追溯 |
| 本地解包工具 | [WitchyBND 与 SoulsFormats](guides/UNPACKING.md) |
| MCP 接入 | [MCP](guides/MCP.md) |
| Linux 部署与恢复 | [部署手册](deployment-linux.md) |
| 开发集与历史实验复现 | [评测说明](../evals/README.md) |

## 待定方案与历史

- [数据集与原版／Mod 对照方案](plans/DATASETS.md)：切换能力已经交付；跨集对应与差异对照仍是待定方案。
- [第三方来源许可](licenses/questlines/README.md)：保留来源约束与许可证。

`project/` 维护总览、当前状态和待办，`releases/` 维护开发版本，`plans/` 保留跨版本方案，`guides/` 维护可用方法。版本结束后归入 `archive/releases/`，历史阶段和固定路径文档通过档案索引查找。
