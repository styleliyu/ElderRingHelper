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

## 关键接口

| 边界 | 输入 | 输出 | 失败语义 |
|---|---|---|---|
| SearchService | `SearchRequest` | `SearchResponse` | 无结果、歧义、游标冲突和索引不可用彼此区分 |
| Bundle Builder | SearchResponse / Evidence | `EvidenceBundle` | 无证据与证据不足在调用 Provider 前短路 |
| Answer Provider | EvidenceBundle + versioned prompt | `ProviderOutput` | 关闭、超时、不可用、格式错误和伪造引用分类 |
| Answer Service | `AnswerRequest` | `AnswerResponse` | 生成失败保留结构化检索 fallback |
| Public Demo | 同源 `/v1` API | UI | 页面保留 status、evidence、claim 与降级信息 |

公开演示截图见 [demo-public.png](demo-public.png)。最终指标、失败案例和设计追踪见 [P3 最终报告](../evaluation/P3-FINAL.md)。
