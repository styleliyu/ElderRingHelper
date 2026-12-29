# v0.9.0 · Wiki 阅读版

2026-12-27 · [功能提交](https://github.com/styleliyu/ElderRingHelper/commit/7b3e749a60b5650ca8bb4ff1b80e6e3b9c72fc5d) · [部署工作流](https://github.com/styleliyu/ElderRingHelper/actions/workflows/deploy.yml) · [当前状态](../../project/CURRENT-STATE.md)

本次更新程序和网页，沿用 v0.8.0 的十库、模型、索引、图像挂载和反馈目录。代码基线为 `8288d2e`。九个规划版本按功能分组，已完成内容合入本版。[逐项核对](../../project/wiki/CHECKLIST.md)中的 74 项包含 28 项可用、43 项部分完成、2 项待做和 1 项范围调整。该统计包含本机能力。

## 玩家可以从哪里开始

| 范围 | 入口与核对方法 |
|---|---|
| 公开阅读 | 从[首页](https://rag.still-fantasy.com/ui/?dataset=eldenring)进入[传说武器](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=legendary-armaments)。打开玛雷家行刑剑，沿专题链接返回。四个收集系列与八篇主题导读合计 43 组、145 次引用，覆盖 144 个不同主条。 |
| 查找与漫游 | 在[名刀月隐](https://rag.still-fantasy.com/ui/?dataset=eldenring#/entry/er%3Aweapon%3A9060000)分别查看刀、出血、首领奖励或盖利德。每个入口各自筛选，不把来自不同记录的途径与地点配成一条路线。切库缺少对应时保留原文，可另开侧栏阅读。 |
| 十库 | 三个游戏库 14,034 条、七份独立图鉴 3,574 条，合计 17,608 条。公开图鉴提供文字，三个游戏库共 10,178 条配图。另有 922 条图鉴配图只计入本机核验。 |
| 本机授权资料 | [复验入口](../../project/wiki/PROGRESS.md)包括 406 把武器与 81 面盾牌的数值矩阵、Boss 阶段对照、支线分支、地点和奖励反查，以及地图的搜索、筛选和缩放。标为参照的位置不等于逐层实测的掉落点。 |

部分原版条目只有目录信息。交付时十库本机模拟公开读取，原版 3,961 条中旧投影返回了 22 条中文概述。七份图鉴有 198 个主条的来源引文待复核。参见[取材说明](../../project/wiki/SOURCES.md)与[图鉴审核](../../project/wiki/REVIEW.md)。

> 交付后勘误：[来源复查](../../project/wiki/SOURCES.md#交付后的本机投影复查)确认这 22 条概述依赖限本机资料，已在后续本机投影中收起。此处保留交付时观测值，不能作为现行许可依据。

## 发布前验证

| 检查 | 结果 |
|---|---|
| `npm --prefix web run verify` | 类型检查、168 个文件的 1,988 项测试、生产构建与发布审计通过。HTML、JS 和 CSS 总计 498,399 字节 gzip。 |
| `uv lock --check --offline` 与 `uv run elden-rag audit-public-fixtures --project-root .` | 依赖锁与离线公开样本检查通过。 |
| 仅从暂存区导出的源码复跑工作流两组 Python 用例 | 本机共 4,299 项通过、6 项跳过、3 项未选。Linux 和容器结果单独查看本次工作流。 |
| 浏览器阅读 | Chromium 以 320、390、959、960 和 1440 像素宽度复验。首轮 154/155，320 像素切库返回超时。第二轮将单步等待上限从 30 秒调至 60 秒，完整通过 155/155。另核对公开中英文专题和目录筛选。 |
| `uv run --offline --no-sync --with pillow==13.0.0 python -B -m pytest -q -p no:cacheprovider --tb=short` | 8,926 项通过、58 项跳过、43 项失败、18 项准备报错。后两组与收尾前相同，均涉及缺失的历史 P1/P9 输入。全仓测试没有全绿。 |
| 十库切换 | Chromium 在 390 和 1440 像素宽度各检查 90 个有方向的库对和 13 个对照场景，206 项通过。 |
| 发布包核对 | 按 Dockerfile 所列源码及六份配置从 Git 索引独立装配。启用公开地址与只读 MCP，隐藏问答入口。与生产升级前的十库逐库核对运行能力、七份图鉴样本及 30 项首次请求，全部通过。 |

五档浏览器复验使用 [smoke_wiki_browser.py](../../../scripts/smoke_wiki_browser.py)，跨库检查使用 [smoke_wiki_switches.py](../../../scripts/smoke_wiki_switches.py)。仅对本机回环地址运行。完整命令与逐项范围见[本机复核记录](../../project/wiki/PROGRESS.md#如何复核)。

## 发布与恢复

1. 将功能和文档提交一起快进至 `main`，由 [Verify and deploy](../../../.github/workflows/deploy.yml) 执行隔离测试、容器恢复演练和源码部署。成功切换时，运行提交为推送的最后一个提交。核对部署任务与服务器 `result.json` 中的 `revision`。
2. 检查[健康状态](https://rag.still-fantasy.com/v1/health)、[十库清单](https://rag.still-fantasy.com/v1/datasets?include_unavailable=true)、[公开专题](https://rag.still-fantasy.com/v1/reading/collections)和中英文页面。七份图鉴的公开图片数应为零。公开入口不得返回私有矩阵、地图和获取记录。
3. 部署检查不通过时恢复切换前的运行组合。保留原十库、模型、图像和反馈目录，按[恢复步骤](../../deployment-linux.md#恢复上一版本)复查。程序仓库不收录私有资料、审批结果或服务器配置。
