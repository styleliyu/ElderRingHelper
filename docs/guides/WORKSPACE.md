# 工作区目录与保留规则

更新：2026-12-24。应用现状看[当前状态](../project/CURRENT-STATE.md)，本文说明仓库目录职责与清理边界。

## 代码、配置与文档

| 目录或文件 | 用途 |
|---|---|
| `src/elden_rag/` | 领域、导入、存储、检索、应用、问答、协议与评测代码；跨层边界受 `config/rag/architecture-boundaries.json` 守护 |
| `web/` | 前端源码与配置；`web/dist/` 是可重建的忽略产物 |
| `tests/`、`tests/fixtures/` | 自动化测试、合成契约夹具与冻结依赖清单 `tests/frozen-inputs.json` |
| [`config/`](../../config/README.md)、`schemas/` | 运行、查询规则、发布清单（`catalog-release.json`）、架构边界（`architecture-boundaries.json`）与数据契约 |
| [`scripts/`](../../scripts/README.md) | 活跃的三库验收、构建、索引准备、评测与部署工具；历史阶段一次性脚本归类至 `scripts/legacy/`；`*_extractor/` 为本地 C# 解包源码 |
| `evals/` | 开发集、冻结验收与实验计划，不为适配成绩修改冻结输入 |
| `deploy/`、`.github/` | 容器、Nginx 与 CI 自动化验证/部署配置 |
| `docs/` 直属文档 | [总入口](../README.md)、[交接](../HANDOFF.md)、[总指导](../PROJECT.md)、[路线图](../ROADMAP.md)、[部署手册](../deployment-linux.md)、[历史指标](../METRICS.md) |
| `docs/project/` | [当前状态](../project/CURRENT-STATE.md)、[项目待办](../project/BACKLOG.md)、[容量基准](../project/SERVER-CAPACITY.md)（另原址保留供旧评测引用的 `DESIGN.md`、`EXECUTION.md`） |
| `docs/plans/` | 现行跨版本契约与待实施草案（`DATASET-CONTRACT.md`、`DATASETS.md`、`STANDARD-STORE.md`、`MULTIMODAL-DRAFT.md`） |
| `docs/releases/` | 最新一轮交付执行记录（当前为 `v0.3.2/EXECUTION.md`）；已结束版本按规迁入 `docs/archive/releases/` |
| `docs/guides/`、`docs/architecture/` | 运行手册、三库图鉴维护、工作区说明与系统架构 |
| `docs/archive/` | 已结束版本与专项调查档案；因程序硬编码引用保留原位的历史文件见[档案说明](../archive/README.md#因程序引用保留原位的历史文件) |
| `docs/licenses/` | 第三方来源许可与约束 |

## 本地私有资料与生成物（Git 忽略，严禁误删）

| 路径 | 注意事项 |
|---|---|
| `data/` | 本地原始来源与整理输入，不入 Git、不当作缓存删除 |
| `artifacts/feedback/` | 私有用户反馈库，不并入事实库、不按临时文件清理 |
| `artifacts/rag/v029/pair/` | 线上现行原版、法魂及重回巅峰引用原版基线的构建目录（目录名沿用旧版本以保持绑定） |
| `artifacts/rag/v031-overlay/`、`artifacts/rag/v031-overlay-r2/`、`artifacts/rag/v031-tht/`、`artifacts/rag/v031-release/` | v0.3.1 三库共享基线、叠加候选、审核输入与本机注册表；切换验证前不得按版本号直接删除 |
| `artifacts/rag/catalog-repair/player-repair-v2/` | 当前三库验证图包与图谱映射（含原版/法魂 WebP 与校验清单） |
| `artifacts/rag/audit-7632ef3/release-E/` | v0.3.2（`player-v4`）最新本地隔离三库验证树（含 8/8 重建 `serving-reads.sqlite3`、清洗后重回巅峰 `4,301` 目录与校验报告）；原 `release-B-final/`、`release-C/` 为同轮隔离对照留痕 |
| `artifacts/rag/entry-images/`、`artifacts/rag/_compressed-data-2026-11-12/` | 原始图标资产与来源归档，未来 `v0.4.0 多模态库` 离线建库直接复用 |
| `artifacts/rag/_history/` | 历史实验与交接报告，不参与线上发布 |

清理本地忽略目录前，必须先核对现行生产注册表、回滚点、叠加共享基线引用和图片来源，并确保剩余文件能独立通过 `scripts/check_serving_tree.py`。
