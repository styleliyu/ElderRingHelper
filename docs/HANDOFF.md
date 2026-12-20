# ElderRingHelper 交接 · 2026-12-20

**本地 main 已完成 v0.2.10，未发布。下一版 v0.2.11 单独汇总发布证据。** 先读[回归验收与复现](archive/releases/v0.2.10/EXECUTION.md)、[性能对照](archive/releases/v0.2.9/EXECUTION.md)及[基线](archive/releases/v0.2.8/EXECUTION.md)。原始交接可查 git show 92f61f0:docs/HANDOFF.md。

1. 核对 git status -sb、git log -12 --oneline、git merge-base --is-ancestor ebce7e6 HEAD。保留 Gemini 双语、加载与 HTTP 改动及后续提交。按可验证工作提交本地 Git。标签、推送、部署、激活与清理另行授权。
2. 阅读[项目指导](PROJECT.md)、[路线](ROADMAP.md)、[验收](PRD.md)、[设计](DESIGN.md)、[题集说明](../evals/README.md)、[当前状态](project/CURRENT-STATE.md)和[遗留问题](project/BACKLOG.md)。
3. 使用[输入锁](../evals/v0.2.8/inputs.json)与 onnx 依赖组。默认指针不同，勿覆盖。artifacts/rag/v029/pair 为隔离副本，预建评测设置 ELDEN_RAG_BENCHMARK_ROOT，缺件对照取消变量。历史 v028/review.html 与 v029/review.html 只作对应版本参考。
4. 新证据在本机 artifacts/rag/v0210a（质量、审计、控制计时）、v0210wide（扩展、HTTP 和 Edge）、v0210（完整响应对照、holdout、after028、tests.xml 和 web.log）。勿采用首次中止的 v0210/quality 和 v0210/base。新独立题已曝光。按用途与分母分列，保留中文虚构名称误召、描述漏召、缺译、内存与历史输入限制。
5. v0.2.11 从机器可读结果生成摘要，注明受测提交、时间、依赖与未测范围。若检索变化先复测。未确认生产部署包或线上提升。
