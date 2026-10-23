# 艾尔登法环知识库与 RAG

面向《艾尔登法环》的本地知识检索与证据问答项目，包含数据构建、完整目录、关键词与混合检索、类型化词条、人物与支线资料、Web、REST、CLI 和只读 MCP 接入。

[当前状态](docs/project/CURRENT-STATE.md) · [文档导航](docs/README.md) · [系统架构](docs/architecture/OVERVIEW.md) · [数据集与人物图讨论](docs/changes/dataset-and-character-graph/DISCUSSION.md)

检索质量改善、模式清理和人物图撤页已推送并部署，原发布记录见 [发布记录](docs/changes/retrieval-quality/RELEASE.md)。当前应用版本 `c8b1771`，已合并首页浏览/搜索入口、接通详细范围筛选，并在首页展示随机词条；实现及线上验收见 [首页修正 TASKS](docs/changes/home-search/TASKS.md)。质量对照见 [检索质量 TASKS](docs/changes/retrieval-quality/TASKS.md)，模式清理、人物图分离及范围内召回见 [上一轮 TASKS](docs/changes/dataset-and-character-graph/TASKS.md)，其它事项见 [待办汇总](docs/project/BACKLOG.md)。

## 当前边界

- 本地完整配置已开启 Hybrid；实际是否加载向量以启动资源及诊断为准。P2 各实验的历史通过/失败记录不代表当前 serving 配置。
- 问答以 Evidence Bundle 为输入并执行引用审计，失败时保留结构化检索降级。启动配置默认关闭 Provider，可使用已有会话设置临时启用。
- 人物资料、获取信息、敌人数值和真实模型质量仍有明确缺口，见当前状态；工程测试通过不等于内容全覆盖。
- 2026-10-22 已移除 public-demo 产品模式；独立人物图撤出 main，未完成代码保留在 `codex/character-graph`，普通词条关系区块保留。
- 检索已有范围前置；本轮改善名称格式、描述路由及局部名称候选准入，弱匹配单列“可能相关”，并减少补水重复读取。复杂条件、内容/证据缺口和首次模糊索引成本仍有待办。多数据集与 Mod 对照尚未实现。
- 当前发布进度以发布记录为准；本次更新应用源码，保留已有数据库与模型，不合并未完成人物图分支。

## 目录

```text
src/elden_rag/   domain、ingest、storage、retrieval、application、answering、interfaces、evaluation
web/             Vite + TypeScript 前端
scripts/         数据构建、来源处理、验证与恢复工具
config/          数据映射、查询与排序规则、运行配置
schemas/         数据、评测和回答契约
tests/           自动测试
evals/           阶段 dev/acceptance 与冻结计划
docs/            当前状态、运行手册、讨论与历史证据
deploy/          部署覆盖配置与 Nginx
tests/fixtures/  合成测试资产，不能作为运行模式启动
legacy/bwiki/    停用采集程序归档
data/            本地来源与整理输入，不提交
artifacts/       可重建数据库、索引和报告，不提交
tools/           本地解包工具缓存，不提交
```

## 本地运行

Python 3.11，使用 uv；前端 Node 版本要求见 `web/package.json`。完整运行需要已有的本地输入、检索及详情构建；克隆代码和安装依赖不会自动获得游戏资料或索引。

```powershell
uv sync
npm --prefix web ci
npm --prefix web run build
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

Web 入口为 `/ui/`。没有构建时先按 [数据模型](docs/P0数据模型.md)、[详情迁移](docs/project/P5-MIGRATION.md)及 [Web 手册](docs/project/P6-UI.md)核对输入和构建步骤，不盲目覆盖现有 current 指针。MCP 接入见 [MCP 手册](docs/project/MCP.md)，生产部署见 [Linux 手册](docs/deployment-linux.md)。

## 开发与验证

```powershell
uv run elden-rag --help
uv run pytest -q
npm --prefix web run verify
```

检索实验和评测入口见 [evals](evals/README.md)。先按改动风险选择验证；冻结验收不能用作调参输入，也不能覆盖一次性验收结果。历史指标保留于对应阶段文档，不作为当前版本或本轮测试成绩。

## 数据来源与隐私

早期来源包括 `elden-ring-data/msg` 简体中文游戏文本、MIT 许可的 `deliton/eldenring-api` 结构化数据、本地 DLC 文本及参数；后续补充来源及证据见数据模型和对应专题。早期 GitHub 来源为 2022 年快照，不能当成当前完整版本。BWIKI 旧采集管线已停用；后续专题中的单独研究不等于恢复旧爬虫。

不重新分发完整专有游戏文本、参数转储、私有反馈、模型和凭据。`ELDEN_RAG_DATA_ROOT` 显式指定本地数据位置；本机覆盖配置与生成物保持忽略。停用演示模式的讨论不改变这些限制。

旧项目输入包与各轮状态已合并至 [历史档案](docs/project/HISTORY-THROUGH-2026-10-12.md)，继续开发从当前状态入口开始。
