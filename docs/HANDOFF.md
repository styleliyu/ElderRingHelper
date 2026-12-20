# ElderRingHelper 交接 · 2026-12-20

**本地 main 已完成 v0.3.1 重回巅峰（The Hollow Throne / THT）标准模式六阶段独立接入、验收与本地提交，未推送、未打标签、未部署、未切换默认指针。**

先读本版 [v0.3.1 执行与验收报告](releases/v0.3.1/EXECUTION.md)、[v0.3.1 输入审计](releases/v0.3.1/AUDIT.md)、[v0.3.1 实施方案](releases/v0.3.1/PLAN.md)，以及前序 [v0.3.0 标准库、支线和大样例验收](archive/releases/v0.3.0/STANDARD.md)、[标准库 ER 图与查询](plans/STANDARD-STORE.md)、[新机资源](project/SERVER-CAPACITY.md)及[实体关系、身份、继承、证据、图标和回退](plans/DATASET-CONTRACT.md)。

1. 核对 `git status -sb`、`git log -15 --oneline` 及 `git merge-base --is-ancestor 920ccd9 HEAD`。保留既有双语、加载、HTTP、v0.2.7～11 与 v0.3.0 全部成果。推送、打标签、部署、激活默认指针与清理历史产物均需另行授权。
2. v0.3.1 已按 [GEMINI-v0.3.1.md](plans/GEMINI-v0.3.1.md) 完成全部 6 阶段落地：`dataset_id="the-hollow-throne"`，精确绑定原版 `1.17.1` 基线；严禁混入随机模式（`mod/bin/randomizer/regulation.bin` 202 行 `SpEffectParam` 差异已隔离并做拦截负例验证）；运行库 4,490 主实体（8,187 总实体、0 墓碑）、14 张 Mod 原生高清 WebP 图包（94 实体，不借用原版图集）、赐福万能商人已从普通获取途径过滤（保留在 `standard.sqlite3` 留待后续“Mod 机制”筛选）；前端已统一全 Mod 五档差异筛选且切入 Mod 默认聚焦“新增及修改”。
3. 回归与验收：旧双库 570 + 309 = 879 项回放零业务差异；独立 30 题验收 26/26 正题通过（23/26 首位）+ 4/4 拒识负例通过；五步换版/恢复/撤出回退演练全通且旧双库指纹零漂移；后端全量 pytest 1,125 通过（+14 新增全绿、0 回归、61 项既有 P1/P9 缺件未变）；前端 `npm --prefix web run verify` 31 文件 213 项全绿。
4. 性能与容量：四轮交替独立进程实测 2 库峰值 `792.7 MiB` vs 真实 3 库峰值 `882.8 MiB`（净增 `+90.1 MiB`，共享已校验 ONNX 编码器），重回巅峰串行 P50/P95 `29.8 / 40.8 ms`。仍须以 1200 MiB Linux 容器硬限制实测上线容量，不可直接用 Windows 工作集承诺容器上限。
5. 私有产物与复现：v0.3.1 全部私有解包、标准库、双份候选发布（`release-v1b`、`release-v2b`）与阶段 4–6 验收报告均位于被忽略的 `artifacts/rag/v031-tht/`；前序 `artifacts/rag/v029/pair`（只读锁定双库）、`v030`、`v030-standard` 均原样保留。后续请由 Codex 独立复审提交链、边界门禁与线上许可/容量前置条件。
