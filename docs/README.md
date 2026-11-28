# ElderRingHelper 文档与交接

新接手时先读[项目总指导](PROJECT.md)，再按任务查下表。当前已记录的生产版本是 **v0.2.4**（`9600cb3`，已完成法魂质变去重、跨数据集差异对照、独立职业分类与双纸条导引、褪色者包核清及图片静态直出），下一版（**v0.2.5**）待按[项目待办](project/BACKLOG.md)确认范围。[当前状态](project/CURRENT-STATE.md)

| 要做什么 | 入口 |
|---|---|
| 了解玩家使用路径、系统分工和协作约定 | [项目总指导](PROJECT.md) |
| 接手下一版工作 | [PRD](PRD.md) · [设计](DESIGN.md) |
| 查生产站、GitHub Actions、服务器目录、数据激活与恢复 | [服务器与部署](deployment-linux.md) |
| 查已交付能力、资料构建和跨版本缺口 | [当前状态](project/CURRENT-STATE.md) · [项目待办](project/BACKLOG.md) |
| 查已结束版本及旧设计 | [历史档案](archive/README.md) |

## 按任务查技术资料

| 用途 | 文档 |
|---|---|
| 代码目录与本地启动 | [仓库 README](../README.md) · [工作区说明](guides/WORKSPACE.md) · [Web 手册](guides/WEB.md) |
| 服务端模块与数据流 | [系统架构](architecture/OVERVIEW.md) |
| 运行、数据构建与旧实验配置 | [配置说明](../config/README.md) |
| 数据来源、投影和详情构建 | [数据层](guides/DATA-MODEL.md) · [详情构建](guides/DETAIL-BUILD.md) · [本地解包](guides/UNPACKING.md) |
| MCP 接入 | [MCP 手册](guides/MCP.md) |
| 开发集、历史实验及验收口径 | [评测说明](../evals/README.md) |
| 跨集对应与差异对照的待定方案 | [数据集方案](plans/DATASETS.md) |
| 第三方来源许可 | [支线来源与许可](licenses/questlines/README.md) |
