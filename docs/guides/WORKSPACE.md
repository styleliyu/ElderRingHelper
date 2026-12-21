# 工作区目录与保留规则

更新：2026-12-21。应用现状看[当前状态](../project/CURRENT-STATE.md)，本文只说明目录用途与清理边界。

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
| `artifacts/rag/v029/pair/` | 当前三库的原版、法魂，以及重回巅峰引用的原版索引。目录名沿用旧版本以保持绑定 |
| `artifacts/rag/v031-overlay/shared-baseline/` | 共享清单与离线标准库。运行与离线检查的依赖见[发布清单](../releases/v0.3.1/EXECUTION.md) |
| `artifacts/rag/v031-overlay-r2/release-ov1/` | 当前唯一重回巅峰候选，内含检索、详情、图标和标准库 |
| `artifacts/rag/v031-tht/audit/` | 标准模式输入和随机模式负例，供专项与集成核验 |
| `artifacts/rag/v031-release/` | 本机注册表、三库验收和清理清单。输出使用新目录 |
| `artifacts/rag/v031-performance-review/` | 历史性能和完整性证据。历史对照原始候选已清理 |
| `artifacts/rag/_history/` | 旧版实验报告与本地交接材料，发布不依赖此目录 |
| `artifacts/rag/entry-images/`、`artifacts/rag/_compressed-data-2026-11-12/` | 图片和原始来源归档，独立于运行增量库 |

不要依据版本号直接删除目录。先核对清单、SQLite 绑定、图片来源和运行时路径，再检查保留文件能独立通过三库验收。旧对照脚本及其当时的命令见 Git 历史 `201af25`。
