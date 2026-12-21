<div align="center">

# ⚔️ ElderRingHelper · 交界地手记

**《艾尔登法环》中英双语资料检索与只读 MCP 服务，支持原版（含黄金树幽影 DLC）、法魂与重回巅峰标准模式。**

[v0.3.1 三库已上线](docs/releases/v0.3.1/EXECUTION.md)。原版 3,951 条，法魂 5,754 条，重回巅峰标准模式 4,479 条。

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-6E40C9)](docs/guides/MCP.md)
[![Datasets](https://img.shields.io/badge/Datasets-原版%2BDLC%20(3%2C951)%20%7C%20法魂%20Mod%20(5%2C754)%20%7C%20重回巅峰%20(4%2C479)-C8A45D)](https://rag.still-fantasy.com/ui/)

**简体中文** · [English](README.en.md)

[打开在线网站（游戏原版）](https://rag.still-fantasy.com/ui/) · [打开在线网站（法魂 Mod）](https://rag.still-fantasy.com/ui/?dataset=convergence) · [English Site](https://rag.still-fantasy.com/ui/?lang=en) · [重回巅峰 Mod](https://rag.still-fantasy.com/ui/?dataset=the-hollow-throne) · [MCP 接入说明](docs/guides/MCP.md)

<br />

<img src="docs/assets/showcase-dual-theme.png" alt="ElderRingHelper 双主题界面与原版/法魂差异对照" width="100%" />

<sub>原版鎏金主题检索与词条详情 · 法魂 Mod 翡翠绿主题与原版数值差异对照</sub>

</div>

---

## ✨ 核心特色

- **原版 + 法魂 Mod 双资料库与数值对照**：可浏览原版 + 黄金树幽影 DLC（3,951 条，含 12 初始职业与褪色者包）及法魂 Mod（5,754 条，含 27 职业与 907 条单件获取指南），支持一键切换鎏金／翡翠绿双主题，直接查看 **3,704 条 Mod 新增与参数改动**。
- **不用记全名，按描述与条件找候选**：支持中英文关键词、口语效果描述、分类范围与数值条件组合筛选；支持同名装备区分、武器强化数值对比、本地收藏与随机词条探索。
- **中英双语界面**：网站顶栏支持一键切换中文／English，英文模式下自动优先展示英文词条名，方便海内外玩家查阅。
- **支持作为大模型只读外挂库（MCP）**：原生提供只读 MCP 服务（`stdio` / Streamable HTTP），可直接挂给 Claude Desktop、Cursor 等 AI 客户端查数值、获取线索、配方与 Mod 差异。模型回答仍需核对词条来源。

---

## 🔌 接入大模型（MCP）

支持本地 `stdio` 与 Streamable HTTP（`http://127.0.0.1:8000/mcp`）。以 Claude Desktop / Cursor 为例：

```json
{
  "mcpServers": {
    "elden-rag-knowledge": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/ElderRingHelper", "elden-rag", "mcp-stdio", "--config", "config/rag/local-full.toml"],
      "env": { "ELDEN_RAG_DATA_ROOT": "/path/to/ElderRingHelper/data" }
    }
  }
}
```

提供 6 个只读工具：`search_knowledge`（检索）、`get_entry_detail`（词条详情与 Mod 差异）、`get_entry_graph`（关联图谱）、`get_crafting_links`（制作配方）、`answer_question`（证据问答）、`get_service_status`（服务状态）。详情见 [MCP 接入说明](docs/guides/MCP.md)。

---

## 本地运行

需要 Python 3.11（`uv`）与 Node.js。本仓库开源程序与前端代码，不包含游戏原始文本与已构建索引，需自行准备本地数据目录：

```powershell
uv sync
npm --prefix web ci
npm --prefix web run build
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

启动后访问 `http://127.0.0.1:8000/ui/`（MCP 端点为 `http://127.0.0.1:8000/mcp`）。

---

## 检索实测与项目分工

[本地指标与限制](docs/METRICS.md)记录了原版和法魂的查名、描述、无结果查询和响应耗时。v0.2.11 在本地复核了 879 次请求，业务响应与上版一致。描述检索仍可能漏掉目标，虚构名称也可能返回无关词条。英文详情部分内容仅有中文。[v0.3.0 多库验证](docs/archive/releases/v0.3.0/STANDARD.md)覆盖隔离样例与回退。[新机资源](docs/project/SERVER-CAPACITY.md)已只读核对，未部署本版或测量公网延迟。

这是个人维护的玩家工具。维护者确定使用场景、版本范围与验收要求。Gemini、Codex 等 AI 工具参与双语界面、检索实现、测试和文档编写。游戏及 Mod 内容归相应权利人所有。向量检索使用 BAAI 的 bge-small-zh-v1.5 和 ONNX Runtime，生成式问答依赖另外配置的模型，回答质量未在本轮评测。

## 🗺️ 后续计划

- [x] 原版 + 黄金树幽影 DLC + 褪色者包完整目录与详情
- [x] 法魂 Mod（The Convergence）独立资料库、双主题与原版数值差异对照
- [x] 网站中英双语切换与只读 MCP 接入
- [ ] 收录更多热门大型 Mod（如 *Elden Ring Reforged* 重铸 Mod），实现多 Mod 横向对比
- 暂缓《黑夜君临》独立资料库。后续顺序见[版本路线](docs/ROADMAP.md)。

---

## 📄 说明

本仓库仅包含检索服务、数据处理管线、Web 界面与 MCP 接入代码，不分发任何受版权保护的游戏原文、原始参数文件、模型权重或密钥。
