# 项目文档

日常从下面入口开始，不需要先读历次计划和验收记录。

| 要看什么 | 入口 |
|---|---|
| 现在做到了哪里 | [当前状态](project/CURRENT-STATE.md) |
| 接下来有哪些方向 | [项目待办](project/BACKLOG.md) |
| 本轮实现与剩余问题 | [自然条件与用途排序](changes/natural-search-20261028/EXECUTION.md)；已推送并发布，含口语组合、分组切换、有据否定、说明与实际道具区分；按用户要求不跑回归 |
| 此前排序与运行接续 | [运行记录](changes/search-serving-followup-20261028/EXECUTION.md)；保留自动发布、公开浏览器、启动与内存观察和恢复过程 |
| 此前描述检索交付 | [描述检索执行记录](archive/changes/description-search-20261028/EXECUTION.md)；保留条件组合、有限结果追加、文本补入和启动投影的决定与证据 |
| 上一轮页面交付 | [页面、分类与词条展示交付记录](archive/changes/ui-execution-20261027/EXECUTION.md)；已验收、推送并发布，最终线上配对与恢复方式见 7.7 |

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
- [历史档案](archive/README.md)：已结束阶段的设计、实施、发布与资料调查，按需追溯。
- [第三方来源许可](licenses/questlines/README.md)：保留来源约束与许可证。

`project/` 维护当前状态和待办，`plans/` 维护仍需实施或讨论的方案，`guides/` 维护可用方法，`archive/` 保存有独立价值的历史。少数被旧评测程序按固定路径读取的文件保留原位，清单见历史档案。

当前状态只更新现状，不追加阶段流水账；已确认的决定及理由写进对应执行文档，不再另建重复讨论清单。历史文件不作为当前能力、下一步指令或实施授权。
