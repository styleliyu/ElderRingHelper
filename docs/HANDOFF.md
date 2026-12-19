# ElderRingHelper 交接 · 2026-12-19

**v0.2.9 检索性能优化已在本地验证，未发布。下一版 v0.2.10 单独回归。** 从最新本地 main 继续，先看[性能对照和复现步骤](archive/releases/v0.2.9/EXECUTION.md)及[优化前基线](archive/releases/v0.2.8/EXECUTION.md)。保留 Gemini 的双语、索引加载和 HTTP 改动。原始交接可查 `git show 92f61f0:docs/HANDOFF.md`。

1. 核对 `git status -sb`、`git log -12 --oneline` 和 `git merge-base --is-ancestor ef5ca26 HEAD`。保留后续提交，禁止用远端覆盖。按可验证改动提交本地 Git。标签、推送、部署、数据激活与清理另行授权。
2. 阅读[项目指导](PROJECT.md)、[路线](ROADMAP.md)、[验收标准](PRD.md)、[设计](DESIGN.md)、[题集说明](../evals/README.md)与[遗留问题](project/BACKLOG.md)。本机 `artifacts/rag/v028/review.html` 可筛选 62 个库与查询组合、508 道题。完整逐题数据在 v028/quality，最终核对在 v028/audit-final，扩展采样在 v028wide。均为私有本地文件。
3. 固定 [v0.2.8 输入](../evals/v0.2.8/inputs.json)。默认指针与候选不同，勿覆盖。本机 artifacts/rag/v029/pair 仅为带预建纠错索引的隔离副本，评测用 ELDEN_RAG_BENCHMARK_ROOT 指向它，缺件对照取消此变量。私有包需匹配构建和配置，实际部署包未知。
4. 本机 artifacts/rag/v029/review.html 可筛选双库逐题耗时，最终计时在 v029final/cold 和 v029wide。保留三轮控制组和扩展组，另选不同词条覆盖职业、地点、同名、英中错字、自然描述、组合条件和无结果。对比排序、正式结果、弱建议、配置和证据，复测启动、复访、闲置、切库、小并发和内存。重点关注最终工作集增加、历史输入缺失和已知质量问题。
5. v0.2.10 执行独立回归，v0.2.11 汇总发布证据。已曝光题按用途管理，旧报告和提交前抽查仅作历史记录。未验证线上提升。
