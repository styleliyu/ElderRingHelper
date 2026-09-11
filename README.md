# 艾尔登法环本地知识库数据

本项目用于个人 RAG 学习。当前流程使用 GitHub 数据快照，并补充从用户本地游戏安装只读提取的简体中文 DLC 文本；保留来源版本后进行本地分类和规范化，尚未生成向量或搭建 RAG。

## 第一阶段数据源

- `elden-ring-data/msg`：游戏内简体中文文本，仅检出 `zhocn`。仓库未声明许可证，仅用于个人学习，不重新分发整理后的文本。
- `deliton/eldenring-api`：英文结构化实体 JSON，仅检出 `api/public/data`、README 和 MIT 许可证。
- 本地游戏文件：从 `item_dlc02.msgbnd.dcx` 与 `menu_dlc02.msgbnd.dcx` 提取《黄金树幽影》的简体中文 `dlc01` 文本层。`dlc02` 仅含占位文本，不纳入数据集。

两个 GitHub 来源的快照来自 2022 年；DLC 内容来自本地游戏安装。原 BWIKI 采集流程已经停用，现有旧清单仍保留在 `data/manifest.json` 和 `data/state.json`，但不会继续请求该站点。

## 数据范围

- 世界：地点、地图交互、世界交互、过场字幕
- 生物：BOSS、生物、NPC、NPC 对话
- 物品：武器、防具、盾牌、护符、战灰、骨灰、魔法、祷告、弹药、普通物品
- 数据：战技等机制性条目
- 攻略：游戏内教程与加载提示
- 职业：正式版的 10 个初始职业

排除图片、视频、历史版本、联机专用文本、玩家留言、服务条款和系统菜单噪声。结构化 JSON 中的 `image` 字段不会写入分类结果。

## 目录

```text
docs/               使用说明
legacy/bwiki/       已停用的 BWIKI 采集程序与配置，仅作归档
scripts/            第一阶段构建与验证程序
tests/              自动测试
tools/              本地解包工具缓存，不进入 Git
data/
├── sources/        GitHub 快照与本地游戏 DLC 提取源，不进入 Git
├── classified/     世界、生物、物品、数据、攻略、职业分类 JSONL
├── normalized/     合并后的统一 documents.jsonl
├── manifests/      来源版本、许可证、文件大小和 SHA-256
└── reports/        数据目录和质量报告
```

分类结果、来源快照和工具均可由本地流程重新生成，因此默认不提交到 Git。DLC 解包方法见 [`docs/WitchyBND使用指南.md`](docs/WitchyBND使用指南.md)。

## 重建第一阶段数据

```powershell
python .\scripts\build_phase1_dataset.py
```

该命令只读取已经保存在 `data/sources` 的来源快照，不访问网络，也不修改游戏目录。输出为 UTF-8 JSON/JSONL。

## 验证

```powershell
python -m unittest discover -s tests -v
python .\scripts\validate_phase1_dataset.py
```

第二阶段将在检查第一阶段的分类、重复、空值、来源和许可证报告后，再进行文本切分、嵌入和检索索引构建。
