<div align="center">

# ElderRingHelper · 交界地手记

**查《艾尔登法环》装备数值、获取地点和任务线，按资料库版本核对原版与 Mod 的差异。**

[打开网站](https://rag.still-fantasy.com/ui/) · [浏览词条](https://rag.still-fantasy.com/entries/) · [接入 MCP](docs/guides/MCP.md) · [English](README.en.md)

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-6E40C9)](docs/guides/MCP.md)

<img src="docs/assets/showcase-dual-theme.png" alt="左侧为原版检索和详情，右侧为法魂与原版的参数对照" width="100%" />

</div>

## 先选资料库

同名武器在不同 Mod 里可能有不同的属性、战技和掉落地点。先选正在玩的资料库，再核对强化等级、质变和 PvE / PvP 环境。下面的数字是目录主条数，多个质变可以归入同一主条。

| 游戏数据库 | 搜索与目录 | `player-v5` 主条数 |
|---|---|---:|
| 原版与黄金树幽影 DLC | [搜索](https://rag.still-fantasy.com/ui/) · [目录](https://rag.still-fantasy.com/entries/) | 3,961 |
| 法魂 The Convergence | [搜索](https://rag.still-fantasy.com/ui/?dataset=convergence) · [目录](https://rag.still-fantasy.com/datasets/convergence/entries/) | 5,772 |
| 重回巅峰 The Hollow Throne 标准模式 | [搜索](https://rag.still-fantasy.com/ui/?dataset=the-hollow-throne) · [目录](https://rag.still-fantasy.com/datasets/the-hollow-throne/entries/) | 4,301 |

**v0.7.0 收录七个资料库，共 14,272 个目录主条。** 上表三个游戏数据库占 14,034 条，四份双语指南另有 238 条。可在[资料库清单](https://rag.still-fantasy.com/v1/datasets)核对实际启用的版本。作者发布的新版与本站收录版本分开记录，见 [Mod 版本核对](docs/guides/MOD-VERSIONS.md)。

### 四份可检索的 Mod 指南

在资料库下拉框的“玩法指南”组选库，搜索中英文名称、别名或描述。打开词条可查看出处和资料版次。

| 指南 | 中英双语词条 | 试搜 |
|---|---:|---|
| [法环重铸 · ELDEN RING Reforged](https://rag.still-fantasy.com/ui/?dataset=reforged-guide) | 71 | 完美格挡、主命运与副命运 |
| [GRACEBORNE](https://rag.still-fantasy.com/ui/?dataset=graceborne-guide) | 51 | 捕人斧、枪反 |
| [Clever’s Moveset Modpack](https://rag.still-fantasy.com/ui/?dataset=clever-guide) | 62 | 银牙、Silverfang |
| [艾尔登法环 × 鬼武者](https://rag.still-fantasy.com/ui/?dataset=onimusha-guide) | 54 | 雷斩刀、Wolf Necklace |

四份[独立指南](docs/guides/MOD-GUIDES.md)收录了 960 个别名、476 条来源标注和 107 条词条关联。104 条关联用于延伸阅读，3 条有明确的自带或固定战技记录。完整 Mod 的逐件装备参数、战灰兼容表、图标和原版差异仍待核验。

## 从一个问题开始

| 想解决的问题 | 查找方法 |
|---|---|
| 记得装备名，想知道在哪里拿 | 搜索中英文名，打开详情核对地区、来源和前置条件。标为待确认的线索不能保证触发 |
| 想比较同一把武器 | 分别在两个资料库打开详情，选相同强化等级和质变。只有经过审核的映射才能直接显示跨库对照 |
| 想补全制作材料或任务路线 | 从词条进入关联图谱、配方或 NPC 支线。可以在本机收藏词条，或复制链接分享 |

### v0.7.0 新增的查找方式

- **按外观找图**。在搜索框切换模式，输入颜色、形状、材质。记得“石像鬼”这类系列名时也可一起写。一个图标可能对应多个词条，可继续按类别筛选。
- **以图搜图**。在启用该能力的库中，裁剪菜单图标查找相似候选，也可从词条打开“找相似图标”。实机场景、角色建模和整屏截图尚未完成验证。
- **名称与战技**。完整名称和别名优先匹配当前库。试搜“哪些武器自带狮子斩”和“哪些武器能装狮子斩”，两种问法核对的记录不同。查不到记录时，不能据此判定装备不兼容。
- **组合条件**。试试“重量小于 6 的直剑”或 `cold affinity +12 weapons with bleed >= 40`，检查结果里的“匹配配置”。数值须在同一个配置上成立。输入“非 DLC”可限定本体，只有原版库提供可靠的本体与 DLC 范围标记。[条件搜索示例](docs/guides/SEARCH-CONDITIONS.md)涵盖排除条件、歧义和取得路线。
- **引用与复核**。词条的中英文网页可以直接阅读。引用时保留资料库、收录版本和词条链接，涉及数值时一并标明配置。详见[公开页面与引用指南](docs/guides/PUBLIC-PAGES.md)。

图标和语义检索都会产生近似候选。独立的纯外观评测中，38 道正例有 22 道在前五位找到目标，12 道负例中有 1 道误返。搜不到某个词条时，可换用别名、移除限制或浏览目录。

## 用 MCP 查资料

本地服务支持 `stdio` 和 Streamable HTTP。HTTP 端点为 `http://127.0.0.1:8000/mcp`。使用本地进程的客户端可以复制以下配置，并替换项目与数据目录。

```json
{
  "mcpServers": {
    "elden-rag-knowledge": {
      "command": "uv",
      "args": ["run", "--group", "onnx", "--directory", "/path/to/ElderRingHelper", "elden-rag", "mcp-stdio", "--config", "config/rag/local-full.toml"],
      "env": { "ELDEN_RAG_DATA_ROOT": "/path/to/ElderRingHelper/data" }
    }
  }
}
```

六个只读工具包括 `search_knowledge`、`get_entry_detail`、`get_entry_graph`、`get_crafting_links`、`answer_question` 和 `get_service_status`。生成式问答需要单独配置，默认关闭。回答中的数值和地点仍应回到所引词条核对。[MCP 手册](docs/guides/MCP.md)说明了传输方式和调用限制。

## 在本机运行

需要 Python 3.11、uv 和 Node.js 22.12 以上版本。先准备有使用权限的数据根目录及匹配的检索、详情和向量索引。单独克隆源码不会得到游戏资料。服务只支持 `local-full`，没有内置演示库回退。

```powershell
uv sync --group onnx
npm --prefix web ci
npm --prefix web run build
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run --group onnx elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

访问 `http://127.0.0.1:8000/ui/`。多库挂载还需要设置 `ELDEN_RAG_DATASETS_CONFIG`。详见 [Web 启动](docs/guides/WEB.md)、[数据集契约](docs/plans/DATASET-CONTRACT.md)和[视觉检索验收](docs/guides/VISUAL-REHEARSAL.md)。

## 开发与维护

- [版本路线](docs/ROADMAP.md) · [当前状态](docs/project/CURRENT-STATE.md) · [架构与依赖边界](docs/architecture/OVERVIEW.md)
- [维护七库目录](docs/guides/CATALOG.md) · [脚本索引](scripts/README.md) · [服务器准备](docs/deployment-linux.md)
- [检索实测](docs/METRICS.md) · [问答与引用评测](docs/guides/ANSWER-QUALITY.md)

这是由玩家维护的非官方工具。维护者负责资料范围与验收，Codex、Gemini 等工具参与开发和测试。游戏及 Mod 内容归相应权利人所有。本仓库提供程序、界面、处理管线和合成测试，不分发游戏原文、原始参数、Mod 归档、私有索引、模型权重或访问密钥。
