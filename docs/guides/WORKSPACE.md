# 工作区目录与保留规则

更新：2026-11-25。应用现状看[当前状态](../project/CURRENT-STATE.md)，本文只说明目录用途与清理边界。

## 代码与文档

| 目录 | 用途 |
|---|---|
| `src/elden_rag/` | 领域、导入、投影、检索、应用、问答、协议和评测代码 |
| `web/` | 前端源码与配置；`web/dist/` 是可重建的忽略产物 |
| `tests/`、`tests/fixtures/` | 自动测试与显式合成素材，不是可启动的游戏数据集 |
| [`config/`](../../config/README.md)、`schemas/` | 运行、数据构建、评测配置与数据契约；本机覆盖配置仍忽略 |
| `scripts/` | 数据构建、来源处理与部署恢复工具，不按创建日期批量删除 |
| `evals/` | 开发集、冻结验收及实验计划，不为适配成绩修改冻结输入 |
| `deploy/`、`.github/` | 容器、Nginx 与 CI；文档清洗不改运行配置 |
| `docs/` 直属文档 | 项目总指导、下一版 PRD 与设计、服务器与部署 |
| `docs/project/` | 当前交付和跨版本待办。旧阶段设计与台账供冻结评测引用 |
| `docs/plans/` | 仍需讨论或实施的跨版本方案 |
| `docs/guides/`、`docs/architecture/` | 运行方法、数据处理说明与系统结构 |
| `docs/archive/` | 有独立追溯价值的历史；程序固定引用的例外见[档案说明](../archive/README.md#因程序引用保留原位的历史文件) |
| `docs/licenses/` | 来源许可与约束；`docs/deployment-linux.md` 保留部署手册原路径供现有检查使用 |

项目早期输入见[初始设计说明](../../DESIGN-BRIEF.md)，旧演示的去向见[演示退役记录](../archive/DEMO-RETIREMENT.md)。

文档入口和维护方式见[项目总览](../PROJECT.md#开发怎么对齐)。

## 本地资料与生成物

| 路径 | 注意事项 |
|---|---|
| `data/` | 本地来源与整理输入，不发布、不当作缓存删除 |
| `artifacts/rag/`、`artifacts/detail-v2/` | 构建、manifest、模型、向量与发布／恢复记录；可重建不等于可直接删除 |
| `artifacts/feedback/` | 私有反馈，不并入事实库、不按临时文件清理 |
| `artifacts/rag/content-completion-20261012/candidate-final/` | 历史原版配对输入，仍被旧预览／评测引用，不是最近发布配对 |
| `artifacts/rag/convergence-canonical-20261026-v17/` | 法魂历史导入候选及来源追溯，不等同于最近 serving 配对 |
| `artifacts/rag/home-search-20261023/helpers/` | 历史预览及检查脚本，不是生产工具 |
| `artifacts/rag/home-search-20261023/` | 首页阶段的日志、浏览器记录与截图，原先散落在 `artifacts/rag/` 根部的同名前缀文件已移入 |
| `artifacts/rag/convergence-application-20261025/build-logs/` | 法魂早期构建、向量及相关检查日志，已从 `artifacts/rag/` 根部归拢 |
| `artifacts/rag/description-search-release-20261028/original/rag/` 与 `artifacts/rag/v0.2.0-location-candidate/` | 历史原版检索与详情配对。当前线上配对见[状态页](../project/CURRENT-STATE.md) |
| `artifacts/rag/ui-execution-20261027/convergence-complete/` | 法魂历史构建及资料输入，仍供现行法魂构建使用 |
| `artifacts/rag/entry-dedup-20261121/` | v0.2.1 法魂检索、详情及图集，检查脚本和对照源码放在 `verification/` |
| `artifacts/rag/v0.2.2-recall-repair-20261125/` | v0.2.2 同一批 100 道原版开发题的 Recall@5、Recall@20 逐题对照及后端测试日志 |
| `artifacts/rag/_archive/releases/v0.2.0/` | v0.2.0 私有传输归档；现有不可变构建仍留在原路径 |
| `artifacts/rag/description-search-20261027/development/` | 本轮开发脚本、截图和测量记录；旧测试配对留在上级，临时浏览器资料和缓存已清理 |
| `artifacts/rag/_archive/` | 已停用浏览器资料与散落历史文件；本次只是归位，没有释放相应磁盘空间 |
| `logs/` | 运行记录；按用途判断是否仍需要，不批量删除来源不明的文件 |
| `.venv/`、`web/node_modules/` | 当前依赖环境，不当普通缓存移走 |
| `tools/`、`.codegraph/` | 本地解包工具与代码索引，本轮不清理 |

默认检索与详情 current 可能来自不同阶段；运行或构建按实际配对读取，不能为启动方便覆盖指针。服务器使用自己的显式挂载组合，本地文档移动不会改变它。

2026-10-28 补充整理将 28 个散落日志／截图／报告归入专题或历史区，其中两个无专题归属的旧文件放在 `_archive/loose-history/`；5 个未运行的 UI 浏览器目录归入 `_archive/browser-profiles-20261028/ui-execution-20261027/`。数据库、模型、图片集、依赖环境、反馈和 current 指针未移动。根部 P3 阶段报告保留，部分仍由评测复现说明引用；日期较旧不等于可以删除。

普通缓存按实际需要处理，不默认另建备份或清单。上次自动审批未允许删除的少量缓存继续保留；它们不影响目录归位。2026-10-23 项目外缓存归档位置见[旧整理记录](../archive/changes/project-maintenance/TASKS.md)，本次没有重排那些文件。

2026-11-21 整理时，历史文档中 76 条已缺失的本地产物链接改为保留仓库相对路径，方便持有旧归档的协作者按原路径追溯。仍可打开的历史资料继续使用链接。

2026-11-25 将项目根目录的 pytest 缓存移入 `artifacts/rag/_archive/local-caches/2026-11-25/`。v0.2.2 的验证产物留在各自的版本目录。
