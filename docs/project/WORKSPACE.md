# 工作区目录与保留规则

更新：2026-10-23。此页说明文件放在哪里、哪些能清理；应用状态见 [CURRENT-STATE.md](CURRENT-STATE.md)，本次整理结果见 [任务记录](../changes/project-maintenance/TASKS.md)。

## 受版本管理的内容

| 目录/入口 | 用途 |
|---|---|
| `src/elden_rag/` | 领域、导入、投影、检索、应用编排、问答、协议和评测代码 |
| `web/` | 前端源码、依赖锁文件、开发与发布配置；`web/dist/` 是忽略的生成物 |
| `tests/`、`tests/fixtures/` | 自动测试与显式合成资产；合成资产不是可启动的游戏数据集 |
| `config/`、`schemas/` | 映射、检索/排序/运行配置和数据契约；本机覆盖配置仍忽略 |
| `scripts/` | 当前数据构建、核验、资源处理和部署恢复工具，不按创建日期批量删除 |
| `evals/` | 开发集、冻结验收与计划；不能移动或修改冻结输入来适配当前成绩 |
| `deploy/`、`.github/` | 容器覆盖、Nginx 示例与 CI；日常文档整理不改运行配置 |
| `docs/` | 当前状态、待办、运行手册和按主题保存的历史证据 |
| `legacy/bwiki/` | 已停用采集源码，仅作溯源，不重新接入运行流程 |
| `DESIGN-BRIEF.md`、`demo/README.md` | 兼容旧引用的归档/撤除说明，不是第二套产品入口 |

不为美化目录搬动源码、测试、配置、冻结设计或已有报告，否则会影响导入、指纹、脚本和历史引用。

## 本地输入、生成物与证据

| 路径 | 保留方式 |
|---|---|
| `data/` | 本地来源与整理输入；不发布、不作为缓存清理 |
| `artifacts/rag/`、`artifacts/detail-v2/` | 不可变构建、current manifest、向量/模型、评测及恢复证据；“可重建”不等于可以直接删除 |
| `artifacts/feedback/` | 私有反馈数据库；不要移入事实库，也不按临时文件清理 |
| `artifacts/rag/content-completion-20261012/candidate-final/` | 最近检索/首页检查显式使用的配套本地候选；不能与本机默认 current 混称 |
| `artifacts/rag/home-search-*.png`、`home-search-*.json`、相关日志 | 已在交付记录中引用的首页验收证据，保留原路径 |
| `artifacts/rag/home-search-20261023/helpers/` | 该轮预览、浏览器检查与服务器复核脚本，作为本地复现材料，不是生产工具 |
| `logs/` | 运行日志；旧采集日志可按日期归档，须保留原路径映射，不批量删除来源不明的日志 |
| `.venv/`、`web/node_modules/` | 本地依赖环境；普通缓存清理不删除依赖安装 |
| `tools/` | 本地解包工具及缓存；确认来源和是否仍被构建引用后另行处理 |
| `.codegraph/` | 可查询的代码索引，保持现有工作方式，不与 Python 缓存一起搬走 |

默认 `artifacts/rag/current-manifest.json` 与 `artifacts/detail-v2/current-manifest.json` 可能来自不同构建阶段；运行或评测必须核对绑定。线上使用独立只读挂载和它自己的已验证组合。本轮不修改任一 current。

## 缓存与可恢复归档

`__pycache__/`、`.pytest_cache/`、Vite 测试缓存以及专用测试浏览器目录可再生成。整理前确认路径位于本项目、没有正在使用的专用进程，归档时保留清单，避免同时移动源码与依赖。

本次归档位置、文件数量及字节数见 [整理任务](../changes/project-maintenance/TASKS.md)。归档移到项目外只减少项目目录中的杂项，不代表释放了磁盘空间；需要恢复时按外部 `manifest.json` 的源/目标对应关系操作。后续运行测试会重新生成部分缓存，属于正常现象。

`docs/project/` 的当前状态/待办与运行手册是日常入口；`docs/changes/` 保存各轮设计、验收和恢复信息；冻结 `DESIGN.md`、阶段 `EXECUTION.md` 和 `HISTORY-THROUGH-2026-10-12.md` 继续留在原位置。历史“不推送/未部署”按当时日期解读，不覆盖最近发布事实。
