# 工作区目录与保留规则

本文说明仓库目录职责与清理边界。候选与线上版本见[当前状态](../project/CURRENT-STATE.md)，切换步骤见[项目交接](../HANDOFF.md)。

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
| `docs/releases/` | 按版本保存交付记录，包含 [v0.3.2 三库治理](../releases/v0.3.2/EXECUTION.md) |
| `docs/guides/`、`docs/architecture/` | 图鉴与指南维护、检索和页面验收、工作区说明与系统架构 |
| `docs/archive/` | 已结束版本与专项调查档案。因程序引用保留原位的历史文件见[档案说明](../archive/README.md#因程序引用保留原位的历史文件) |
| `docs/licenses/` | 第三方来源许可与约束 |

## 本地私有资料与生成物

| 路径 | 注意事项 |
|---|---|
| `data/` | 本地原始来源与整理输入，不入 Git、不当作缓存删除 |
| `artifacts/feedback/` | 私有用户反馈库，不并入事实库、不按临时文件清理 |
| `artifacts/rag/` | 私有构建、版本化目录、图包、离线评测和发布验收结果。均留在 Git 之外，按清单区分运行材料和构建记录 |

清理前先按实际引用核对文件，不能只看目录名里的旧版本号。

1. 核对生产注册表、可用恢复点、图片映射及模型摘要。保留反馈和原始来源，区分供复核的指南审批包与运行副本。
2. 重回巅峰按相对路径引用独立的原版基线。`player-v5` 中该基线与展示原版使用相同构建，发布树中仍须保留基线目录。
3. 在独立副本中按[部署手册](../deployment-linux.md)运行 `scripts/check_serving_tree.py`。检查七库时显式指定 `player-v5` 和四份指南核验文件，确认所有 16 份读取投影都能装载并通过搬迁验证。
