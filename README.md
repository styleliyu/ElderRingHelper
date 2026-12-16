<div align="center">

# ⚔️ ElderRingHelper · 交界地手记

**面向《艾尔登法环》原版（含黄金树幽影 DLC）与《法魂 Mod》（The Convergence）的证据优先本地知识检索、跨库参数差异对照与只读 MCP 外挂引擎**

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST%20%2B%20SSR-009688?logo=fastapi&logoColor=white)](src/elden_rag/interfaces/api.py)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20%7C%20Streamable%20HTTP-6E40C9)](docs/guides/MCP.md)
[![Vite + TypeScript](https://img.shields.io/badge/Web-Vite%20%2B%20TypeScript-646CFF?logo=vite&logoColor=white)](web/)
[![Datasets](https://img.shields.io/badge/Datasets-Base%2BDLC%20(3%2C951)%20%7C%20Convergence%20(5%2C754)-C8A45D)](docs/project/CURRENT-STATE.md)

**简体中文** · [English](README.en.md)

[在线体验（游戏原版）](https://rag.still-fantasy.com/ui/) · [在线体验（法魂 Mod）](https://rag.still-fantasy.com/ui/?dataset=convergence) · [SSR 词条目录](https://rag.still-fantasy.com/entries/) · [MCP 接入指南](docs/guides/MCP.md) · [评测口径](evals/README.md)

<br />

<img src="docs/assets/showcase-dual-theme.png" alt="ElderRingHelper 双主题界面与跨库参数差异对照展示" width="100%" />

<sub>左上：游戏原版鎏金主题检索与目录 · 右上：原版词条高清图与结构化分区 · 左下：法魂 Mod 翡翠绿主题双向跳转 · 右下：原版 ↔ 法魂参数级逐项差异对照表</sub>

</div>

---

## ✨ 为什么做 ElderRingHelper？

常规 Wiki 只能按准确词名查找且鲜少覆盖中文大型 Mod；普通切片 RAG 塞给大模型又容易在**数值、同名装备、Mod 改动和虚构物品**上编造答案。**ElderRingHelper** 将解包参数、审核获取资料与混合检索引擎合为一体，既服务玩家查表，也作为大模型的**只读证据型外挂知识库**：

| 核心能力 | 实际交付亮点 |
|---|---|
| **双库隔离与跨 Mod 参数 Diff** | 覆盖**原版 + DLC（3,951 条，含 12 职业与褪色者包）**与**法魂 Mod（5,754 条，含 27 职业）**；完成 8 张核心参数表跨库对比（**3,704 条 Mod 新增／改动**）、**907/907** 单件获取指南全绑定、**581/581** 职业导引全量可跳转。 |
| **证据优先检索与防幻觉** | 范围前置 + 精确匹配 + 结构化数值／排除条件 + FTS5 BM25 + 可选 NumPy mmap ONNX 向量 RRF；严格区分「数值为 0」与「资料缺失」，虚构词条直接拒答，问答层带 `EvidenceBundle` 逐条引用审计与安全降级。 |
| **大模型只读 MCP 外挂** | 原生提供 `stdio` 与 Streamable HTTP（`/mcp`）两种传输，统一暴露 **6 个只读工具**与 **2 类 JSON/Schema 资源**，内置 **64 KiB 输出预算**、只读隔离与异常脱敏，可直接接入 Claude Desktop、Cursor、Cherry Studio 等客户端。 |
| **双主题前端 + GEO 友好 SSR** | Vite + TypeScript 交互前端（原版鎏金／法魂翡翠绿 Design Tokens、武器对比、收藏、百科支线），同时由 FastAPI 提供无 JS 可直抓的 `/entries/`、`/datasets/convergence/entries/` 干净 URL 与动态 `/sitemap.xml`、`/llms.txt`。 |

---

## 🔌 3 步给大模型挂上只读 MCP

同时支持 **本地子进程（`stdio`）** 与 **Streamable HTTP（`http://127.0.0.1:8000/mcp`）**。

### Claude Desktop / Cursor / MCP 客户端配置（`stdio`）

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

### 暴露的只读工具与资源

- **6 个工具**：`search_knowledge`（范围与条件检索）、`get_entry_detail`（结构化数值／获取／跨库差异详情）、`get_entry_graph`（词条关系图谱）、`get_crafting_links`（制作配方与材料链路）、`answer_question`（带引用审计的证据问答）、`get_service_status`（健康与构建诊断）
- **2 类资源**：`eldenring://entries/{entity_id}`（实体详情 JSON）与 `eldenring://schema/entry-detail`（JSON Schema）

完整接入参数与安全约束见 [MCP 手册](docs/guides/MCP.md)。

---

## 📊 实测指标与诚实边界

所有指标均绑定仓库内冻结评测集或版本交付记录，不混用离线门禁与真实商用模型主观评分：

| 评测批次 | 口径与样本 | 关键结果 | 来源记录 |
|---|---|---|---|
| **P1 检索冻结验收** | 64 条冻结 acceptance（8 分层） | 名称 Recall@5 **100%** · 综合 Recall@20 **98.31%** · Macro MRR **0.9718** · warm p95 **51.53 ms** | [P3-FINAL.md](docs/evaluation/P3-FINAL.md) |
| **P3 引用审计与防幻觉** | 64 条离线确定性验收（含冲突／不足／伪造引用） | 引用覆盖率 **100%** · 无证据陈述 **0** · 失败 **0/64** | [P3-FINAL.md](docs/evaluation/P3-FINAL.md) |
| **v0.2.3–v0.2.6 回归验收** | 100 题开发回归 + 20 题原版／法魂新增样本 | 100 题 Recall@5 **100%** / MRR **0.9395**（91 题首位）；v0.2.6 定向修复举盾耗精护符、回耐力肉与虚构头盔误召 | [v0.2.3](docs/archive/releases/v0.2.3/EXECUTION.md) · [CURRENT-STATE.md](docs/project/CURRENT-STATE.md) |

> **当前明确边界**：离线门禁验证的是检索召回、证据完整性和引用审计协议；真实商用大模型的在线端到端人工盲测当前刻意暂缓。人物阵营、敌人实战倍率、部分原版／法魂获取路线及跨库 `partial`（Boss/NPC/生物）仍有明确缺口，详见 [当前状态](docs/project/CURRENT-STATE.md) 与 [项目待办](docs/project/BACKLOG.md)。

---

## 🏗️ 架构与目录

```text
Web / REST / CLI / MCP (stdio & HTTP)
        │
        ▼
  KnowledgeFacade  ───► CatalogService（全量目录分页 & 范围谓词）
        │          ───► SearchService（精确 + 结构化条件 + FTS5 BM25 + 可选 ONNX 向量 RRF）
        │          ───► EntryDetailService / RelationGraph / Crafting
        │          ───► AnswerService（EvidenceBundle 预算 + 引用审计 + 安全降级）
        ▼
  只读 SQLite 投影（检索库 + 详情库 v2）+ 可选 NumPy mmap 向量 sidecar + 静态 WebP 图集
```

```text
src/elden_rag/   domain、ingest、storage、retrieval、application、answering、interfaces、evaluation
web/             Vite + TypeScript 双主题前端
scripts/         数据构建、来源处理、部署与恢复工具
config/          数据映射、查询与排序规则、运行配置
schemas/         数据、评测和回答 JSON Schema 契约
tests/           自动化测试（含契约、MCP、SSR/SEO 与回滚演练）
evals/           分层 dev / acceptance 黄金评测集与冻结计划
deploy/          Docker Compose 覆盖配置与 Nginx 反向代理
docs/            项目总览、当前状态、运维手册与版本归档
```

---

## 本地运行

需要 **Python 3.11**（`uv`）与 **Node.js**（版本要求见 `web/package.json`）。完整运行需要本地游戏数据与已构建的检索／详情索引；克隆代码和安装依赖不会自动包含受版权保护的游戏原文或索引文件。

```powershell
uv sync
npm --prefix web ci
npm --prefix web run build
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

- 交互 Web 入口：`http://127.0.0.1:8000/ui/`
- 无 JS 干净词条目录：`http://127.0.0.1:8000/entries/` · `http://127.0.0.1:8000/sitemap.xml`
- 只读 MCP 端点：`http://127.0.0.1:8000/mcp`

本地构建与验证命令：

```powershell
uv run elden-rag --help
uv run pytest -q
npm --prefix web run verify
```

---

## 🗺️ 后续路线图（多数据源生态）

- [x] 原版 + 黄金树幽影 DLC + 褪色者包双库检索与详情
- [x] 法魂 Mod（The Convergence）独立数据集、双主题与 8 表跨库参数 Diff
- [x] 只读 MCP（stdio / HTTP）、SSR 干净词条页、动态 Sitemap 与 `llms.txt`
- [ ] **更多大型同源 Mod 接入**（如 *Elden Ring Reforged* 重铸 Mod，复用现有跨库参数 Diff 管线实现多 Mod 横向对比）
- [ ] **《艾尔登法环：黑夜君临》（Nightreign）独立数据集**（独立 Schema 与遗物／角色机制适配）
- [ ] **MCP 生态集成与公开轻量演示集**

---

## 📄 文档、数据来源与合规边界

- 核心导航：[项目总指导](docs/PROJECT.md) · [文档索引](docs/README.md) · [当前状态](docs/project/CURRENT-STATE.md) · [系统架构](docs/architecture/OVERVIEW.md) · [服务器与部署](docs/deployment-linux.md) · [历史档案](docs/archive/README.md)
- 专题手册：[数据模型](docs/guides/DATA-MODEL.md) · [详情构建](docs/guides/DETAIL-BUILD.md) · [Web 手册](docs/guides/WEB.md) · [MCP 手册](docs/guides/MCP.md)
- **版权与隐私边界**：本仓库仅开源检索／详情／对比／MCP 工程代码与公开契约，**不重新分发**专有游戏文本转储、原始参数文件、私有模型权重、用户反馈与密钥。`ELDEN_RAG_DATA_ROOT` 显式指向本地受控目录，合成夹具仅用于离线自动化测试。
