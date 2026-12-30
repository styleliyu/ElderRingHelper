# 工作区目录与保留规则

本文说明仓库目录职责与清理边界。候选与线上版本见[当前状态](../project/CURRENT-STATE.md)，切换步骤见[项目交接](../HANDOFF.md)。

## 工作树与本地合并

主工作树的 `main` 汇总代码和维护文档。Git 共享提交历史，各工作树独立保存未提交文件、私有输入和运行状态。先用 `git worktree list` 确认实际登记，再分别执行 `git status -sb`。

- 位于主目录内的开发树要同时检查本机 `.git/info/exclude` 和仓库 `.dockerignore`。前者让主树跳过嵌套目录，后者防止将其中的输入和生成物发送到构建上下文。
- 2026-12-30 已移除三个开发工作树。本机从 `artifacts/rag/INDEX.md` 进入。合并时的三份资料清单、截图和 Git 备份由 `integration-1230/verify.py --deep` 复核，后续清理与发布记录单列在 `maintenance-20261230/`。这些文件均保留在本机。
- 去重分支前检查其独有提交、工作树登记、暂存记录和恢复副本。保留未完成的独立人物图谱分支，见[架构说明](../architecture/OVERVIEW.md)。旧归档草稿与本轮功能分开保管。
- 需要回收空间时，优先清理已停用的临时预览索引与可重建缓存。核对端口、进程引用与文件内容，保留运行目录、登记文件、反馈和独立复核依据。已忽略的目录中也可能存有唯一副本。

## 代码、配置与文档

| 目录或文件 | 用途 |
|---|---|
| `src/elden_rag/` | 领域、导入、存储、检索、应用、问答、协议与评测代码。跨层依赖由 `config/rag/architecture-boundaries.json` 约束 |
| `web/` | 前端源码与配置。`web/dist/` 是可重建的忽略产物 |
| `tests/`、`tests/fixtures/` | 自动化测试、合成契约夹具与冻结依赖清单 `tests/frozen-inputs.json` |
| [`config/`](../../config/README.md)、`schemas/` | 运行、查询规则、发布清单（`catalog-release.json`）、架构边界（`architecture-boundaries.json`）与数据契约 |
| [`scripts/`](../../scripts/README.md) | 游戏库与指南的构建、索引、验收、评测和部署工具。历史一次性脚本放在 `scripts/legacy/`，`*_extractor/` 为本地 C# 解包源码 |
| `evals/` | 开发集、冻结验收与实验计划，不为适配成绩修改冻结输入 |
| `deploy/`、`.github/` | 容器、Nginx 与 CI 自动化验证/部署配置 |
| `docs/` 直属文档 | [总入口](../README.md)、[交接](../HANDOFF.md)、[总指导](../PROJECT.md)、[路线图](../ROADMAP.md)、[部署手册](../deployment-linux.md)、[历史指标](../METRICS.md) |
| `docs/project/` | [当前状态](../project/CURRENT-STATE.md)、[项目待办](../project/BACKLOG.md)、[容量基准](../project/SERVER-CAPACITY.md)（另原址保留供旧评测引用的 `DESIGN.md`、`EXECUTION.md`） |
| `docs/plans/` | 资料库与图标契约、标准库构建和多模态设计记录 |
| `docs/project/wiki/` | [设计与维护](../project/wiki/README.md)、[本机进度](../project/wiki/PROGRESS.md)、[逐项核对](../project/wiki/CHECKLIST.md)与[任务依赖](../project/wiki/DELIVERY.md) |
| `docs/releases/` | [v0.15.0 应用版](../releases/v0.15.0/EXECUTION.md)及各版本实际交付记录 |
| `docs/guides/`、`docs/architecture/` | 图鉴与指南维护、检索和页面验收、工作区说明与系统架构 |
| `docs/archive/` | 已结束版本与专项调查档案。因程序引用保留原位的历史文件见[档案说明](../archive/README.md#因程序引用保留原位的历史文件) |
| `docs/licenses/` | 第三方来源许可与约束 |

## 本地私有资料与生成物

| 路径 | 注意事项 |
|---|---|
| `data/` | 本地原始来源与整理输入，不入 Git、不当作缓存删除 |
| `artifacts/feedback/` | 私有用户反馈库，不并入事实库、不按临时文件清理 |
| `artifacts/rag/` | 私有构建、版本化目录、图包、离线评测和发布验收结果。均留在 Git 之外。本机从 `artifacts/rag/INDEX.md` 查阅运行材料、迁移记录和复核入口 |

清理前先按实际引用核对文件，不能只看目录名里的旧版本号。

1. 核对生产注册表、可用恢复点、图片映射及模型摘要。保留反馈和原始来源，区分供复核的指南审批包与运行副本。
2. 重回巅峰按相对路径引用独立的原版基线。`player-v5` 中该基线与展示原版使用相同构建，发布树中仍须保留基线目录。
3. 在独立副本中按[部署手册](../deployment-linux.md)核对 `scripts/check_serving_tree.py` 的装配范围。当前十库按[整包验收](../HANDOFF.md#整包验收)复核。复验历史七库时显式指定 `player-v5` 和四份指南核验文件，核对当时的 16 份读取投影。
