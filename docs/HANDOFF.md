# ElderRingHelper 交接 · 2026-12-20

**本地 main 已交付 v0.3.0 多数据集架构和隔离验证，未发布。** 先读[最新标准库、支线和大样例验收](archive/releases/v0.3.0/STANDARD.md)、[标准库 ER 图与查询](plans/STANDARD-STORE.md)、[初版结果与复现](archive/releases/v0.3.0/EXECUTION.md)、[新机资源](project/SERVER-CAPACITY.md)、[审计与验收](archive/releases/v0.3.0/PLAN.md)、[运行字段字典](archive/releases/v0.3.0/SCHEMA.md)及[实体关系、身份、继承、证据、图标和回退](plans/DATASET-CONTRACT.md)。

1. 核对 git status -sb、git log -12 --oneline 及 git merge-base --is-ancestor bdc8f23 HEAD。保留 Gemini 双语、加载、HTTP 和 v0.2.7～11、v0.3.0。独立验收与本地提交。标签、推送、部署、激活和清理另行授权。
2. 了解[项目指导](PROJECT.md)、[版本路线](ROADMAP.md)、[数据集范围](plans/DATASETS.md)、[当前状态](project/CURRENT-STATE.md)和[待办](project/BACKLOG.md)。下一版 [v0.3.1 重回巅峰由 Gemini 接手](plans/GEMINI-v0.3.1.md)，先核实资料允许用途、确切原版基线、标准模式生效文件和加载顺序。不得混入随机模式。真实第三库未导入。旧两库仍使用原构建流程。人物关系暂缓。不要从 ID 或旧差异摘要直接推导确认沿用。
3. [检索指标](METRICS.md)、[原评测设计](DESIGN.md)、[资产](../evals/README.md)与[交付](archive/releases/v0.2.11/EXECUTION.md)保持历史口径。本版 570 + 309 项回放零业务差异，已曝光题不得重复作为盲测。保留虚构名称误召、描述漏召、英文缺译、尾延迟问题。后端全量仍受 61 项旧 P1、P9 缺件影响。
4. 只读核验了新机容器镜像 revision a25f905 和双库绑定。以 1200 MiB 容器内存限制评估上线容量，旧机数字仅作历史记录。样例工作集不能推断新机容量。未测本版生产负载。
5. 最新私有 artifacts/rag/v030-standard/review 保存标准库和 eldenring/index.md 支线索引。大库须保留预建纠错索引，详细测量目录见最新验收。artifacts/rag/v030 保存初版结果，v0211、v0210a、v0210wide、v0210 保留历史记录，避开中止的 v0210/quality 和 v0210/base。使用[锁定输入](../evals/v0.2.8/inputs.json)与 onnx 组。默认指针与候选不同，v029/pair 只读评测。后续另开目录，禁止将样例注册成运行回退。
