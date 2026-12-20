# ElderRingHelper 交接 · 2026-12-20

**本地 main 已完成 v0.2.11 报告交付，未发布。** 先看[最新指标](METRICS.md)、[本版记录和复现](archive/releases/v0.2.11/EXECUTION.md)以及[上版回归](archive/releases/v0.2.10/EXECUTION.md)。线上最近一次有记录的版本为 2026-11-28 的 v0.2.6，本次未核验现网。

1. 核对 git status -sb、git log -12 --oneline 及 git merge-base --is-ancestor 5c5603f HEAD。保留后续提交及 Gemini 双语、加载与 HTTP 改动。按可验证工作提交本地 Git。标签、推送、部署、激活和清理另行授权。
2. 了解[项目指导](PROJECT.md)、[路线](ROADMAP.md)、[本轮 PRD](PRD.md)、[评测设计](DESIGN.md)、[评测资产](../evals/README.md)、[当前状态](project/CURRENT-STATE.md)和[遗留问题](project/BACKLOG.md)。v0.2.7 至 v0.2.11 本地工作已归档。下一规划为 v0.3.0 多数据集架构，尚未实施，另立范围与验收。
3. v0.2.11 只重放常规 570 与扩展 309 个场景。独立题已曝光，禁止再作新盲测。历史耗时为本机数据。保留中文虚构名称误召、描述漏召、英文缺译、内存和浏览器尾延迟限制。后端全量仍受 61 项历史缺件影响。
4. 本机私有 artifacts/rag/v0211 保存本次结果。v0210a、v0210wide、v0210 保存上版正式记录，避开中止的 v0210/quality 和 v0210/base。使用[锁定输入](../evals/v0.2.8/inputs.json)与 onnx 依赖组。默认指针与评测候选不同，不要覆盖。v029/pair 仅作带匹配预建索引的评测副本。后续测量使用新目录，保留历史固定摘要。
