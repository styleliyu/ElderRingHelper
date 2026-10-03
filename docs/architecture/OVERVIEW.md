# 系统架构

本项目把“可验证检索”作为稳定核心，把生成式回答放在可关闭、可替换的最外层。正式运行路径始终能在无向量模型、无网络 Provider 时独立返回结构化检索结果。

```mermaid
flowchart LR
    Q[CLI / HTTP / Demo UI] --> S[SearchService]
    S --> P[Query Planner]
    P --> E[Exact]
    P --> F[Structured]
    P --> B[BM25 / FTS5]
    E --> R[Rank + Fold + Evidence]
    F --> R
    B --> R
    V[Optional P2.4 Vector] -. disabled in formal profile .-> R
    R --> SR[SearchResponse]
    SR --> BB[EvidenceBundle Builder]
    BB --> G[Provider-neutral Generator]
    G --> C[Citation + Conflict Audit]
    C --> AR[AnswerResponse]
    C -->|provider or citation failure| FB[Structured Search Fallback]

    J[Versioned JSONL + Schemas] --> DB[(Read-only SQLite)]
    DB --> E
    DB --> F
    DB --> B
    M[public release manifest] --> PD[(Synthetic public SQLite)]
    PD --> S
```

## 稳定边界

- 数据层：JSONL、审核配置和 JSON Schema 是可审查事实源；SQLite、FTS 和向量 sidecar 都是可重建投影。
- 检索层：正式 profile 为 P1 的 Exact、Structured、BM25 三通道；P2.4 只保留为通过公开开发/性能门禁、等待独立 sealed F5 的候选。
- 答案层：Provider 只接收已选择的 Evidence Bundle，不能检索或写回事实库；引用失败时不展示事实答案。
- 发布层：`local-full` 与 `public-demo` 共用接口但不共用数据入口；公开演示只有合成短记录，并在启动前 fail-closed 审计。
- 恢复层：关闭 Provider 或 Hybrid 后，SearchResponse 和 P1 排序仍可独立工作。

P10的行为保持整理把独立帮助函数移到`application/search_projection.py`（证据归属、结构事实、公开来源白名单和请求内证据复用）与`application/search_timing.py`（可选计时）。`SearchService`继续负责检索编排、排序/折叠/分页和响应模型，原导入及方法入口保持。固定开发输入的436项前后响应与旧代码回滚对照一致；仅排除明确列出的计时值，详见[P6审计](../changes/p10-player-quality-upgrade/P6-AUDIT.md)。

P10离线真实评测独立于在线问答：冻结Bundle → 显式运行计划/许可/预算 → 请求前持久预留 → 原Provider与引用审计 → 本地不可覆盖结果 → 完整答案人工审阅。报告区分引用结构、语义支持、未运行及未审核；当前没有本轮真实模型质量结论，见[P5入口](../changes/p10-player-quality-upgrade/P5-MODEL.md)。

随机词条与人物目录是当前profile/build内的加法只读接口。词条修正是单独、默认关闭的写入边界：`POST /v1/entry-feedback`只写私有反馈SQLite，不进入事实库或检索；审核/导出/清理/备份恢复仅离线CLI，详见[P4反馈边界](../changes/p10-player-quality-upgrade/P4-FEEDBACK.md)。玩家手动进度仅存浏览器，提示分级只保护支线DOM，详见[P4玩家辅助](../changes/p10-player-quality-upgrade/P4-PLAYER.md)。

## 关键接口

| 边界 | 输入 | 输出 | 失败语义 |
|---|---|---|---|
| SearchService | `SearchRequest` | `SearchResponse` | 无结果、歧义、游标冲突和索引不可用彼此区分 |
| Bundle Builder | SearchResponse / Evidence | `EvidenceBundle` | 无证据与证据不足在调用 Provider 前短路 |
| Answer Provider | EvidenceBundle + versioned prompt | `ProviderOutput` | 关闭、超时、不可用、格式错误和伪造引用分类 |
| Answer Service | `AnswerRequest` | `AnswerResponse` | 生成失败保留结构化检索 fallback |
| Public Demo | 同源 `/v1` API | UI | 页面保留 status、evidence、claim 与降级信息 |

公开演示截图见 [demo-public.png](demo-public.png)。最终指标、失败案例和设计追踪见 [P3 最终报告](../evaluation/P3-FINAL.md)。
