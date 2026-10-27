# 工作区目录与保留规则

更新：2026-10-28。应用现状看[当前状态](../project/CURRENT-STATE.md)，本文只说明目录用途与清理边界。

## 代码与文档

| 目录 | 用途 |
|---|---|
| `src/elden_rag/` | 领域、导入、投影、检索、应用、问答、协议和评测代码 |
| `web/` | 前端源码与配置；`web/dist/` 是可重建的忽略产物 |
| `tests/`、`tests/fixtures/` | 自动测试与显式合成素材，不是可启动的游戏数据集 |
| `config/`、`schemas/` | 映射、查询、运行配置与数据契约；本机覆盖配置仍忽略 |
| `scripts/` | 数据构建、来源处理与部署恢复工具，不按创建日期批量删除 |
| `evals/` | 开发集、冻结验收及实验计划，不为适配成绩修改冻结输入 |
| `deploy/`、`.github/` | 容器、Nginx 与 CI；文档清洗不改运行配置 |
| `docs/project/` | 当前状态与供用户判断方向的总待办 |
| `docs/plans/` | 当前执行计划，以及仍需讨论的方案；决定与理由写在同一文档 |
| `docs/guides/`、`docs/architecture/` | 运行方法、数据处理说明与系统结构 |
| `docs/archive/` | 有独立追溯价值的历史；程序固定引用的例外见[档案说明](../archive/README.md#因程序引用保留原位的历史文件) |
| `docs/licenses/` | 来源许可与约束；`docs/deployment-linux.md` 保留部署手册原路径供现有检查使用 |
| `legacy/bwiki/` | 停用采集源码，仅作溯源 |

`DESIGN-BRIEF.md`、`demo/README.md` 只说明历史输入或已撤模式，不是新计划或第二套产品入口。

文档维护：状态覆盖更新，不叠加“本轮最新”；总待办只管方向、缺口与暂缓事项；分类树、步骤、理由和验证集中到对应执行文档。已被完整替代的重复文字删除，历史仍有用的内容归档，不为整理再建一套计划和记录。

## 本地资料与生成物

| 路径 | 注意事项 |
|---|---|
| `data/` | 本地来源与整理输入，不发布、不当作缓存删除 |
| `artifacts/rag/`、`artifacts/detail-v2/` | 构建、manifest、模型、向量与发布／恢复记录；可重建不等于可直接删除 |
| `artifacts/feedback/` | 私有反馈，不并入事实库、不按临时文件清理 |
| `artifacts/rag/content-completion-20261012/candidate-final/` | 原版本地预览使用的配套候选，不等同于默认 current 或服务器挂载 |
| `artifacts/rag/convergence-canonical-20261026-v17/` | 本轮只读调查所用法魂候选，后续使用时仍按实际注册与配对读取 |
| `artifacts/rag/home-search-20261023/helpers/` | 历史预览及检查脚本，不是生产工具 |
| `artifacts/rag/description-search-release-20261028/` | 本轮发布原版配对候选、打包／发布工具与最终检查，私有内容保持忽略 |
| `artifacts/rag/description-search-20261027/development/` | 本轮开发脚本、截图和测量记录；旧测试配对留在上级，临时浏览器资料和缓存已清理 |
| `logs/` | 运行记录；按用途判断是否仍需要，不批量删除来源不明的文件 |
| `.venv/`、`web/node_modules/` | 当前依赖环境，不当普通缓存移走 |
| `tools/`、`.codegraph/` | 本地解包工具与代码索引，本轮不清理 |

默认检索与详情 current 可能来自不同阶段；运行或构建按实际配对读取，不能为启动方便覆盖指针。服务器使用自己的显式挂载组合，本地文档移动不会改变它。

普通可再生成缓存按实际需要清理，不默认另建备份或清单。已有来源、用户反馈、不可变构建及恢复依赖应分别判断。2026-10-23 项目外缓存归档与恢复位置见[旧整理记录](../archive/changes/project-maintenance/TASKS.md)，本轮没有重新移动那些文件。
