# 艾尔登法环可解释检索与 RAG 系统执行台账

> 历史阶段文档（2026-10-21 整理）：P1–P3 阶段执行证据；正文中的“当前/下一任务”停留在当时，不是本轮任务。 先读 [当前状态](CURRENT-STATE.md) 与 [讨论边界](../archive/changes/dataset-and-character-graph/DISCUSSION.md)。

- 执行状态：待用户验收
- 设计文档：`DESIGN.md`
- 设计契约指纹：sha256:7dad2656a35bc806d0b2c4c2e652b87f0630edce55c2f035f2eab545a6d6d386
- 治理级别：标准
- 最后更新：2026-09-15

## 1. 执行快照

- 当前阶段：P2.5 整体测试已通过；独立 sealed acceptance 经项目所有者豁免且未执行；P3 自动门禁仍已完成
- 当前任务单：P2.5 测试收尾完成，等待是否启用正式 Hybrid 的单独决策
- 下一任务单：项目所有者确认 P1–P3 收尾；P4/P5 仅可在另行讨论和授权后开始
- 阻塞项：自动测试无阻塞；正式 profile 切换尚未获得明确授权
- 最近完成：P3-T7 自动门禁、作品集与设计审计，以及 P2.5 公开 dev、性能和自编补充挑战（2026-09-15）
- 最近验证：P2.5 dev `16/16`、自编补充挑战 `16/16`、P1 非回归和固定 3 warm/5 cold 性能门禁通过；正式 profile 仍为 P1

## 2. 阶段门禁

| 阶段 | 稳定成果 | 进入条件 | 退出门禁 | 状态 |
|---|---|---|---|---|
| P1 | 可独立运行的可解释关键词检索与评测闭环。 | 设计获批、绑定且用户另行授权；P0 输入和工作区改动受保护。 | 名称 Recall@5 ≥ 95%、综合 Recall@20 ≥ 90%、引用覆盖率 100%；边界回归通过；预热 p95 ≤ 500 ms、首次冷查询 ≤ 2 s；索引可重复构建。 | 完成 |
| P2 | 完成稀疏、向量和 Hybrid 对比；达标则采用可关闭 Hybrid，否则证据化保留 P1。 | P1 门禁通过，验收集、Chunk 与 P1 报告冻结。 | 达标路径满足 0.03 质量增益与性能/回归门槛；未达标路径移除正式组件，并经用户确认以 P1 结束实验。 | 完成 |
| P3 | 引用式 AI 答案和可公开展示、可复现的项目成品。 | P2 门禁通过，或明确记录以 P1 为最终检索基线。 | 答案引用覆盖率 100%、无证据陈述 0；本地版、公开版、自动验证和作品集材料通过审计。 | 待用户验收 |

## 3. 任务单

### P1-T1 — 受保护且可运行的工程基线

- 状态：完成
- 用户结果：在不改动 P0 输入和用户现有改动的前提下，可以锁定环境、运行测试、查看 CLI 帮助并区分本地完整与公开演示配置。
- 范围：建立 Python 3.11 项目、最小包与命令入口、测试配置和配置加载；不建立黄金集，不实现数据导入或检索。
- 依赖：无
- 设计引用：REQ-007、REQ-008、DEC-001、DEC-011、DEC-012、INV-010、IF-006
- 最小上下文包：
  - 基线：提交 `374801972258a321235d861b60276e7ce71fdb8a`；先读取 `git status --short` 并保留全部用户改动。
  - 必读代码与证据：根目录结构、`.gitignore`、`README.md`、`docs/project/DESIGN.md` 中上述设计 ID。
  - 按需读取条件：入口名称冲突时只搜索 `scripts/`、`tests/` 中同名符号；依赖版本冲突时读取对应官方元数据。
  - 禁止扩大：不读取全量 `data/`，不修改现有 P0 构建/搜索脚本，不加入向量、LLM 或 UI 依赖。
- 影响组件：`pyproject.toml`、`uv.lock`、`src/elden_rag/__init__.py`、`src/elden_rag/interfaces/cli.py`、`config/rag/`、`tests/rag/`。
- 实施约束：控制台命令固定为 `elden-rag`；本地路径和密钥不进入可跟踪配置；合并而非覆盖现有 `.gitignore` 与 README 改动。
- 验收标准：
  - `uv sync` 在 Python 3.11 环境完成，基线测试通过。
  - `uv run elden-rag --help` 可用，配置错误可定位。
  - `local-full` 与 `public-demo` 均无隐式交叉回退。
- 最小验证：`uv sync`；`uv run pytest tests/rag -q`；`uv run elden-rag --help`。
- 阶段收尾验证：P1 干净环境重建与全量 pytest。
- 完成证据（2026-09-12）：
  - 基线提交为 `374801972258a321235d861b60276e7ce71fdb8a`；实施前后均保留 P0 和用户既有工作区改动，未修改现有 P0 脚本与数据。
  - 新增 Python 3.11 `pyproject.toml`、`uv.lock`、`src/elden_rag` 最小包、`elden-rag` 控制台入口、严格配置加载器、两份隔离配置和 `tests/rag`。
  - `local-full` 只接受 `ELDEN_RAG_DATA_ROOT`；`public-demo` 只接受仓库内发布清单路径。跨边界字段、公开配置专有文本开关和路径逃逸均被拒绝。
  - `uv sync` 使用 CPython 3.11.5 成功；`uv lock --check` 与 `uv sync --locked` 成功。
  - `uv run pytest tests/rag -q`：10 passed；`uv run pytest -q`：60 passed；`uv run python -m compileall -q src tests/rag` 与 `git diff --check` 通过。
  - `uv run elden-rag --help` 成功；公开配置校验成功；本地数据环境变量缺失时以可定位错误退出且不回退公开数据。
- 阻塞原因：无

### P1-T2 — 分层黄金集与评测契约

- 状态：完成
- 用户结果：检索开发从第一天就有固定问题、必需/禁止结果和可复现指标，不靠主观截图判断效果。
- 范围：定义黄金集 schema、指标口径、分层与开发/验收隔离；建立至少 160 条查询的初始版本和尚未实现功能的预期失败基线。
- 依赖：P1-T1
- 设计引用：REQ-003、REQ-004、DEC-009、DEC-012、INV-002、INV-003、INV-005、INV-006
- 最小上下文包：
  - 基线：P1-T1 完成工作树与执行证据。
  - 必读代码与证据：[初始设计输入历史](../archive/project/HISTORY-THROUGH-2026-10-12.md) 的代表查询、`tests/test_search_p0_knowledge.py` 的既有行为、`data/p0/quality_report.json` 的分类统计、DESIGN 7.1。
  - 按需读取条件：标注某查询时只读取该查询对应的实体、关系和少量原文；禁止为了标注加载完整语料到上下文。
  - 禁止扩大：不固定大模型措辞，不用验收集调参，不把关系查询比例扩大为系统中心。
- 影响组件：`schemas/rag/golden-set.schema.json`、`evals/p1/dev.jsonl`、`evals/p1/acceptance.jsonl`、`evals/README.md`、`src/elden_rag/evaluation/metrics.py`、`tests/rag/evaluation/`。
- 实施约束：八类各至少 20 条，60%/40% 分层划分；Recall/Precision/MRR 按查询后 macro 平均；无正例查询单独统计空结果/歧义正确率。
- 验收标准：
  - 每条记录含 query ID、意图、数据范围、required/acceptable/forbidden entity IDs 和证据要求。
  - 开发与验收查询及其等价改写不交叉，验收文件写保护由测试保证。
  - 当前系统结果只作为基线记录，不伪造成新应用指标。
- 最小验证：`uv run pytest tests/rag/evaluation -q`；黄金集 schema 校验；分层、重复和泄漏检查。
- 阶段收尾验证：P1 冻结验收集完整评测与人工抽查。
- 完成证据（2026-09-12）：
  - 新增 Draft 2020-12 黄金集 schema、指标实现、评测说明、冻结 manifest，以及开发集 96 条和验收集 64 条；八个互斥分层均为开发 12/验收 8，共 160 条。
  - 每条查询均包含稳定 query/equivalence ID、意图、数据范围、必需/可接受/禁止实体、证据/关系要求、业务状态和备注；所有实体与关系引用均已对账 P0。
  - 验收集 SHA-256 为 `c803e3bdf03487cce30bfb8cacac197a14f572b0e398ab9a18121b0f85e5a9e1`；manifest 测试阻止未同步审核的验收修改，开发/验收等价组与规范化查询无交叉。
  - 指标按查询计算 Recall@K、Precision@K、MRR、禁止结果、空结果/歧义状态和证据覆盖率，再进行 macro 平均；无正例查询不进入检索指标。
  - 旧检索只读基线完整保留 160 条逐查询 Top20：名称 Recall@5 1.0、综合 Recall@20 0.47427293064876963、状态准确率 0.47619047619047616、禁止结果 1；报告明确为 `legacy_behavior_reference` 且 `gate_eligible=false`。
  - `uv run pytest tests/rag/evaluation -q`：14 passed；`uv run pytest -q`：74 passed；`uv lock --check`、`uv sync --locked`、源码编译与 `git diff --check` 通过。
- 阻塞原因：无

### P1-T3 — 领域契约与 P0 只读导入

- 状态：完成
- 用户结果：实体、数值、位置、主题、关系和文本能被新应用稳定读取、校验和拒错，且不会回写 P0 或按名称模糊合并。
- 范围：实现 Pydantic/JSON Schema、P0 adapter、输入哈希清单和导入报告；不做 Chunk、SQLite 或检索。
- 依赖：P1-T2
- 设计引用：REQ-003、REQ-007、DEC-002、DEC-003、DEC-012、INV-001、INV-002、INV-003、INV-004、INV-005、IF-001、IF-003
- 最小上下文包：
  - 基线：P1-T2 完成工作树、黄金集版本与执行证据。
  - 必读代码与证据：`schemas/p0.schema.json`、`docs/P0数据模型.md`、`data/p0/quality_report.json`、DESIGN 中上述 ID。
  - 按需读取条件：字段含义不清时只读取 `scripts/build_p0_knowledge.py` 的对应写出符号和一条最小 JSONL 样例。
  - 禁止扩大：不复制旧检索分数算法，不修改 P0 输出，不导入攻略观点。
- 影响组件：`src/elden_rag/domain/`、`schemas/rag/`、`src/elden_rag/ingest/p0_adapter.py`、`src/elden_rag/ingest/manifest.py`、`tests/rag/ingest/`。
- 实施约束：UTF-8 流式读取；未知 schema、悬空实体/来源、PvP 默认污染和未确认关系进入事实层时快速失败。
- 验收标准：
  - 小样与完整 P0 均生成计数、缺口、输入哈希和拒绝项报告。
  - 稳定 ID、身份/形态、DLC、PvE/PvP、事实/观点/推断边界保持不变。
  - 导入前后 P0 文件哈希与 mtime 不变。
- 最小验证：`uv run pytest tests/rag/ingest -q`；P0 小样导入；输入前后哈希比对。
- 阶段收尾验证：完整 P0 schema、ID 与引用质量检查。
- 完成证据（2026-09-12）：
  - 新增严格、冻结的 Pydantic v2 领域契约，覆盖实体、数值、获取位置、主题标签、人物关系、关系证据、来源引用和统一文本；未知字段/schema 版本会被拒绝，稳定实体 ID、identity/form、DLC 与事实/推断字段不被合并或改写。
  - 新增 UTF-8 逐行 P0 adapter、输入 manifest 与 Draft 2020-12 导入报告 schema；默认拒绝 `pvp`，只有 `include_pvp=true` 才保留该语境；`reviews.jsonl` 必须为空，不会静默进入事实层。
  - 导入校验覆盖重复 ID、悬空实体/文档、非人物关系端点、观点来源污染、关系类型/类别错配、未确认关系、引文非原文子串、质量报告计数漂移和导入期间输入变化。
  - 完整 P0 报告：实体 4,246、数值 1,587、获取位置 4,786、主题 271、关系 22、文本 19,618、观点 0，共 30,530 条；保留质量报告 7 项已确认缺口，拒绝项为 0。
  - manifest 固定 9 项实际输入的 SHA-256、字节数和 `mtime_ns`；测试在导入前后独立比对全部 P0 JSONL、质量报告、统一文本和 P0 schema，哈希及修改时间完全不变。
  - `uv run pytest tests/rag/ingest -q`：10 passed；`uv run pytest -q`：84 passed；`uv lock --check`、源码/测试编译与 `git diff --check` 通过。
- 阻塞原因：无

### P1-T4 — 类型感知的稳定证据块

- 状态：完成
- 用户结果：物品描述、对话、过场和世界文本被构造成保留语境、顺序和来源的稳定 Evidence/Chunk。
- 范围：内容类型识别、分类型 Chunk 规则、上下文补全、序列、有限重叠、去重、稳定 ID/哈希和质量分布；不做实体链接和索引。
- 依赖：P1-T3
- 设计引用：REQ-001、REQ-003、REQ-004、DEC-004、DEC-012、INV-006、INV-007、IF-003、VERIFY-001
- 最小上下文包：
  - 基线：P1-T3 完成工作树、领域契约与导入报告。
  - 必读代码与证据：文档分类统计、Evidence/Chunk schema、DESIGN 中上述 ID。
  - 按需读取条件：每类规则只抽取覆盖边界的少量原始记录；规则失败时扩大到同一文档类型样本。
  - 禁止扩大：不统一固定字数切全库，不引入 Embedding，不解析人物关系。
- 影响组件：`src/elden_rag/ingest/chunking.py`、`config/rag/chunking.toml`、`artifacts/rag/{build_id}/chunks.jsonl`、`artifacts/rag/{build_id}/reports/chunk-quality.json`、`tests/rag/ingest/test_chunking.py`。
- 实施约束：物品/法术描述优先单记录；对话按连续场景/话题保留说话者和序列；规则版本参与 Chunk ID；长文本才允许有限重叠。
- 验收标准：
  - 每种内容类型都有边界夹具，来源、上下文和顺序完整。
  - 相同输入与规则双重建得到相同 ID、哈希和逻辑内容。
  - 报告包含类型、长度、重复、重叠和异常分布，人工抽样无已知断句失真。
- 最小验证：`uv run pytest tests/rag/ingest/test_chunking.py -q`；小样双重建 diff。
- 阶段收尾验证：完整 Chunk 质量报告与分层人工抽样。
- 完成证据（2026-09-12）：
  - 新增冻结的 EvidenceChunk/DocumentSpan Pydantic 契约与 Draft 2020-12 JSON Schema，保留稳定 evidence/chunk ID、原文、文档 span、全局顺序、来源、语言、DLC、数据/规则版本、证据强度、公开标记和暂空实体链接。
  - `p1-chunk-v1` 按来源表识别物品描述、对话、世界文本、过场、教程、加载文本、地点、人物资料和其他文本；物品等最长约 546 字的记录保持原子，对话按去掉记录 ID 末三位得到的 2,127 个场景分组，最多 8 句/320 字并仅在跨窗口时重叠 1 句；不推测缺失的说话者。
  - 长原子文本只有超过 800 字才按句末/换行边界切分并最多重叠 80 字；测试验证原文 span 可逆、断句完整和重叠有界。去重只针对完全相同 Chunk 身份，不按相同文本合并不同来源、身份或 DLC 记录。
  - 完整构建 `p1-4529453fc01e697b`：19,618 条源文本生成 13,988 个 Chunk，其中物品 8,919、对话 2,246、地点 1,179、世界文本 762、人物资料 754、加载 59、教程 58、其他 10、过场 1；119 个 Chunk 使用单句重叠，异常为 0。
  - 质量报告识别 414 组/618 个不同来源的相同内容副本并保留其独立来源；完整 `chunks.jsonl` SHA-256 为 `498d4953b998fdeeeea8e5aececaa7f02c0911f4db9c17076eebf6098004f3cc`，报告值与实际文件一致。
  - 相同输入和规则在内存中双重建结果逐字相同；13,988 个产物记录全部通过 Chunk schema。人工抽查物品描述、连续对话、世界交互和过场字幕，未发现断句或来源失真。
  - `uv run pytest tests/rag/ingest/test_chunking.py -q`：9 passed；`uv run pytest tests/rag/ingest -q`：19 passed；`uv run pytest -q`：93 passed；`uv lock --check`、源码/测试编译与 `git diff --check` 通过。
- 阻塞原因：无

### P1-T5 — 实体链接与关系候选隔离

- 状态：完成
- 用户结果：证据块能关联到正确实体，同名、形态和 DLC 不串证据；文本共现和自动关系候选不会变成正式关系。
- 范围：精确 ID/别名辅助实体链接、链接诊断、共现记录、关系候选隔离和人工确认入口契约；不构建完整人物图谱。
- 依赖：P1-T4
- 设计引用：REQ-001、REQ-002、REQ-003、DEC-004、DEC-006、INV-001、INV-002、INV-005、INV-006、INV-007、IF-003
- 最小上下文包：
  - 基线：P1-T4 完成工作树、Chunk manifest 与质量报告。
  - 必读代码与证据：P0 identity/alias/relationship 契约、黄金集边界反例、DESIGN 中上述 ID。
  - 按需读取条件：链接冲突时仅读取候选实体 override 和相关原文；关系类别不明时保持候选而非推断。
  - 禁止扩大：不靠名称相似度自动合并，不自动确认亲属/效忠/敌对/因果，不追求全关系覆盖。
- 影响组件：`src/elden_rag/ingest/entity_linking.py`、`src/elden_rag/ingest/relation_candidates.py`、`artifacts/rag/{build_id}/linked-chunks.jsonl`、`artifacts/rag/{build_id}/relation-candidates.jsonl`、`tests/rag/ingest/test_entity_linking.py`。
- 实施约束：正式关系只读 P0 人工确认记录；候选记录必须带 evidence ID、方法和未确认状态；链接置信不足时保留未链接诊断。
- 验收标准：
  - 黄金集中身份/形态/同名/DLC 反例无串证据。
  - 未确认候选不能进入正式事实、默认关系结果或答案上下文。
  - 链接覆盖、冲突、未链接与候选数量进入质量报告。
- 最小验证：`uv run pytest tests/rag/ingest/test_entity_linking.py -q`；关系隔离与边界反例。
- 阶段收尾验证：完整链接质量报告和代表人物/物品人工抽查。
- 完成证据（2026-09-12）：
  - 新增 `EntityLinker`：稳定 `game_id`、P0 审核文档锚点和精确名称/证据别名三路链接；不使用模糊相似度。共享别名仅按 P0 的主身份证据别名参与，形态、同名和 DLC 通过精确候选与内容范围过滤隔离；冲突和无链接均保留逐 Chunk 诊断。
  - 新增 `RelationCandidate` 与人工审核入口 `RelationCandidateReview`。共现候选固定为 `chunk_entity_cooccurrence`、`cooccurrence`、`unconfirmed`，不生成关系类型；P0 的 22 条人工确认关系只作为只读对照，不会被候选覆盖或升级。
  - 完整构建 `artifacts/rag/p1-4529453fc01e697b`：13,988 个 Chunk 中 11,356 个有链接、2,632 个无链接，3,734 个存在冲突诊断；共 16,645 条链接（稳定 ID 4,166、审核锚点 2、精确名称 10,962、精确别名 1,515），4,661 条冲突，383 条未确认候选，P0 正式关系 22 条。
  - 派生产物包含 `linked-chunks.jsonl`、`link-diagnostics.jsonl`、`relation-candidates.jsonl` 和 `reports/entity-linking-quality.json`；三类 JSONL 记录数量与报告一致，Chunk/链接/候选 schema 全量或抽样校验通过，报告哈希与实际文件一致。
  - 黄金边界回归覆盖本体/形态/DLC 拉塔恩、菈妮/蕾娜、黑刀武器与同名实体；未发现跨实体证据。P0 全部输入哈希和 `mtime_ns` 在导入前后不变。
  - `uv run pytest tests/rag/ingest/test_entity_linking.py -q`：8 passed；`uv run pytest -q`：101 passed；`uv lock --check`、源码/测试编译、`git diff --check` 和完整派生物双重构建一致性检查通过。
- 阻塞原因：无

### P1-T6 — 可重建的 SQLite 事实库

- 状态：完成
- 用户结果：结构化事实和证据块可一键构建为一致、运行期只读、可原子切换和可恢复的 SQLite 数据库。
- 范围：逻辑表、约束、普通索引、build manifest、全量构建、完整性校验和原子发布；暂不选择中文 FTS 分词方案。
- 依赖：P1-T5
- 设计引用：REQ-007、DEC-003、DEC-012、INV-001、INV-006、INV-007、INV-008、IF-001
- 最小上下文包：
  - 基线：P1-T5 完成工作树、linked Chunk 与关系隔离报告。
  - 必读代码与证据：领域 schema、DESIGN 4.5 的 SQLite 逻辑模型、当前 build manifest。
  - 按需读取条件：只有约束或字段映射冲突时读取对应 P0/Chunk 样例；查询计划问题留给后续索引任务。
  - 禁止扩大：不加入 PostgreSQL、缓存、队列或运行期写接口，不让 SQLite 成为人工事实源。
- 影响组件：`src/elden_rag/storage/schema.sql`、`src/elden_rag/storage/sqlite_builder.py`、`src/elden_rag/storage/repository.py`、`artifacts/rag/{build_id}/knowledge.sqlite3`、`artifacts/rag/current-manifest.json`、`tests/rag/storage/`。
- 实施约束：临时目录全量构建，integrity/引用校验通过后才原子切换；每行带 build ID；旧可用 build 不被失败构建覆盖或自动删除。
- 验收标准：
  - 逻辑表、主外键、唯一约束与普通索引符合 DESIGN 4.5。
  - 删除数据库后从源资产重建得到相同行数、引用和 manifest 哈希语义。
  - 失败构建不替换当前 manifest，服务拒绝版本混用。
- 最小验证：`uv run pytest tests/rag/storage -q`；SQLite integrity check；小样失败构建故障注入。
- 阶段收尾验证：完整库双重建、行数/引用对账和恢复演练。
- 完成证据（2026-09-12）：
  - 新增 `src/elden_rag/storage/schema.sql`：`build_manifest`、`entities`、`aliases`、`facts`、`acquisitions`、`stats`、`relations`、`chunks`、`chunk_entities`、`sources` 和暂不定型分词器的外部内容 `chunks_fts`，包含主外键、唯一约束和普通索引；所有事实/证据行带 `build_id`。
  - 新增 `SQLiteBuilder` 与 `build_sqlite`：只读消费 P0 与 P1-T5 JSONL，临时目录全量建库，执行 `integrity_check`、外键、行数、Chunk/链接/诊断/候选哈希和版本一致性校验，成功后才原子切换 `current-manifest.json`；候选关系保持未确认，不写入正式 `relations`。
  - 新增 `ReadOnlyRepository`：SQLite `mode=ro` 与 `query_only`，校验当前 manifest、数据库哈希和语义 manifest，拒绝版本混用；`elden-rag build` 提供一键离线构建入口。
  - 完整工件位于 `artifacts/rag/p1-4529453fc01e697b/knowledge.sqlite3`，当前清单为 `artifacts/rag/current-manifest.json`；数据库哈希 `0938a03c965f21c9299f7a40051e9635ec872b6377c595b62d9c0c6d560edd7f`，语义 manifest 哈希 `4f80c28b27cdd7fe33e4f9be179ff4f30e04fa4f06500a9208cfdf3e0918847d`。
  - `uv run pytest tests/rag/storage -q`：3 passed；`uv run pytest -q`：104 passed；`uv run elden-rag build` 成功；SQLite `integrity_check=ok`、`foreign_key_check=[]`、FTS 行数 13,988；删除临时库后重建的 manifest 哈希语义相同，重复构建 `current-manifest.json` 字节稳定；`uv lock --check`、编译、空白和 diff 检查通过。
- 阻塞原因：无

### P1-T7 — 中文 FTS5 与 BM25 索引决策

- 状态：完成
- 用户结果：获得词语、双字和组合预切分的可复现实验，选出兼顾检索质量、大小和速度的 P1 中文全文索引。
- 范围：构建三种有限候选 FTS5 配置、执行开发集对比、选定配置并加入离线构建；不实现最终 retriever 排序。
- 依赖：P1-T6
- 设计引用：REQ-004、DEC-005、DEC-009、DEC-012、INV-008、IF-001、VERIFY-002、VERIFY-004
- 最小上下文包：
  - 基线：P1-T6 完成工作树、SQLite schema/build 与 P1 开发集。
  - 必读代码与证据：SQLite FTS5 官方文档、黄金集开发部分、Chunk/alias 字段和 DESIGN 中上述 ID。
  - 按需读取条件：短词失败时只分析对应名称/别名路径；索引异常时查看 FTS 表与查询计划。
  - 禁止扩大：不用验收集选方案，不引入外部搜索服务，不把短名称召回只交给 FTS。
- 影响组件：`src/elden_rag/retrieval/tokenization.py`、`src/elden_rag/storage/fts_builder.py`、`config/rag/lexical.toml`、`artifacts/rag/{build_id}/reports/fts-benchmark.json`、`tests/rag/storage/test_fts.py`。
- 实施约束：候选上限三种；报告固定数据/规则/机器信息；名称/别名精确索引始终保留。
- 验收标准：
  - 报告列出每种配置的 Recall/MRR、索引大小、构建时间与冷/热 p50/p95。
  - P1 配置由开发集规则选定并版本化，验收集未参与选择。
  - “菈妮”“黑刀”等短词可由精确路径稳定命中。
- 最小验证：`uv run pytest tests/rag/storage/test_fts.py -q`；三候选开发集基准。
- 阶段收尾验证：选定 FTS 配置的完整重建和 P1 验收评测。
- 完成证据（2026-09-12）：
  - 新增 `src/elden_rag/retrieval/tokenization.py`、`src/elden_rag/storage/fts_builder.py` 和 `config/rag/lexical.toml`；严格限制为 `unicode61-word-v1`、`cjk-bigram-v1`、`cjk-hybrid-v1` 三个版本化候选，名称/别名普通索引始终保留。
  - `elden-rag build` 根据选定候选构建外部内容 FTS5，原文仍由 `chunks` 表持有；manifest 的 `options.lexical_config` 记录配置版本、哈希、tokenizer 和选定候选，失败构建不会切换当前版本。
  - `elden-rag benchmark-fts` 只读取 `evals/p1/dev.jsonl`（96 条，其中 78 条非精确名称/别名的正例查询），生成 `artifacts/rag/p1-4529453fc01e697b/reports/fts-benchmark.json`；验收集未参与选择。选择规则为 Recall@20、再 MRR、再索引大小、热查询 p95 和候选 ID 的确定性排序。
  - 开发集结果：`unicode61-word-v1` Recall@20=0.82/MRR=0.79/索引 7,028,736 B，`cjk-bigram-v1`=0.97/0.82/10,772,480 B，`cjk-hybrid-v1`=0.96/0.84/12,705,792 B；据最高 Recall 规则选定 `cjk-bigram-v1`。选定候选热查询 p50/p95=0.19/0.65 ms，冷查询 p50/p95=0.71/1.32 ms（本机报告同时记录构建时间与机器信息）。
  - “黑刀”“菈妮”等短词走名称/别名精确路径；开发集该路径 Recall@5=1.0、MRR=1.0、禁止结果命中 0。SQLite `integrity_check=ok`、`foreign_key_check=[]`、FTS 行数 13,988；重复构建 `current-manifest.json` 字节稳定。
  - 验证：`uv run pytest tests/rag/storage/test_fts.py -q` 为 3 passed；`uv run pytest tests/rag/storage -q` 为 6 passed；`uv run pytest -q` 为 107 passed；`uv run elden-rag build` 与 `uv run elden-rag benchmark-fts` 成功。
- 阻塞原因：无

### P1-T8 — 精确、结构化与 BM25 召回

- 状态：完成
- 用户结果：名称、别名、物品属性、位置、PvE 数值、主题和正文分别从合适通道召回候选，并说明命中依据。
- 范围：统一 Retriever 协议、exact、structured、BM25 三路实现、候选诊断和开发集字段权重；不做意图路由与跨路最终排序。
- 依赖：P1-T7
- 设计引用：REQ-001、REQ-002、REQ-003、REQ-004、DEC-005、INV-002、INV-003、INV-006、IF-002、IF-003、VERIFY-003
- 最小上下文包：
  - 基线：P1-T7 完成工作树、选定 FTS 配置与基准。
  - 必读代码与证据：SQLite repository、黄金集开发部分、`tests/test_search_p0_knowledge.py` 的代表行为、DESIGN 中上述 ID。
  - 按需读取条件：旧行为不一致时只读取 `scripts/search_p0_knowledge.py` 对应字段，不复制其总分算法。
  - 禁止扩大：不实现向量，不用验收集调权重，不让关系共现覆盖精确实体。
- 影响组件：`src/elden_rag/retrieval/base.py`、`src/elden_rag/retrieval/exact.py`、`src/elden_rag/retrieval/structured.py`、`src/elden_rag/retrieval/bm25.py`、`config/rag/ranking.toml`、`tests/rag/retrieval/test_retrievers.py`。
- 实施约束：每个候选保留通道、命中字段、原始分数、Evidence ID 与 build ID；默认数值只读取 `shared/pve`。
- 验收标准：
  - 各通道在对应开发查询召回 required IDs 且不返回 forbidden IDs。
  - 精确同名、获取位置、主题、PvE 条件和短中文名均有通道级解释。
  - 字段权重写入版本化配置，验收集不可见。
- 最小验证：`uv run pytest tests/rag/retrieval/test_retrievers.py -q`；通道级开发集报告。
- 阶段收尾验证：P1 冻结验收集完整检索评测。
- 完成证据（2026-09-12）：
  - 新增 `src/elden_rag/retrieval/base.py` 的 `SearchRequest`、`Candidate`、`Retriever` 协议与独立通道收集器；每个候选保留通道、命中字段、通道原始分数、Evidence ID、build ID、命中原因和版本化诊断。
  - 新增 `exact.py`：名称/别名精确索引、实体类型与本体/DLC 过滤；短中文名优先，精确别名锚点也作为 BM25 的边界保护，不做模糊身份合并。
  - 新增 `structured.py`：主题标签、获取位置和数值事实通道；显式 `pvp` 只读 PvP 行，默认 `any/default_pve` 只允许 `shared/pve`，不会回退或混入相反语境；结构化来源行 ID 保留在证据列表。
  - 新增 `bm25.py`：使用选定 `cjk-bigram-v1` FTS5 外部内容索引，保留 Chunk Evidence、实体链接、BM25 原始值、命中词/字段和 exact-anchor 过滤诊断；未链接文本不会伪装成实体结果。
  - 新增版本化 [`config/rag/ranking.toml`](../../config/rag/ranking.toml) 与 `ranking.py`；字段权重只用于开发集通道评测和通道内分数，验收集未参与调权重。
  - `elden-rag benchmark-retrieval` 生成 `artifacts/rag/p1-4529453fc01e697b/reports/retriever-benchmark.json`，保留 96 条开发查询逐查询结果、禁止结果和证据覆盖；三路不做意图路由或跨路最终排序。BM25 综合 Recall@20=0.9889、MRR=0.9101、禁止结果 0；精确名称/别名分层 Recall=1.0；结构化获取/主题数值分层 Recall=1.0；结果行证据覆盖率 100%。
  - 新增 3 项独立通道契约测试；`uv run pytest tests/rag/retrieval/test_retrievers.py -q`：3 passed；`uv run pytest -q`：110 passed；源码编译、`uv lock --check`、`git diff --check` 与 CLI 帮助/报告命令通过。
- 阻塞原因：无

### P1-T9 — 确定性的查询意图与多关键词规划

- 状态：完成
- 用户结果：“黑刀”“黑刀在哪里”“菈妮的追随者”等查询能进入正确检索路径，多关键词优先求共同相关且歧义可见。
- 范围：查询正规化、意图规则、结构化过滤解析、多关键词覆盖计划、歧义与回退；不做候选融合、折叠和分页。
- 依赖：P1-T8
- 设计引用：REQ-001、REQ-002、REQ-003、DEC-006、INV-003、INV-005、IF-002、IF-004
- 最小上下文包：
  - 基线：P1-T8 完成工作树、Retriever 协议与开发报告。
  - 必读代码与证据：黄金集意图标签、SearchRequest schema、代表查询及 DESIGN 中上述 ID。
  - 按需读取条件：规则冲突时只检查冲突查询的解析 trace；新增同义规则必须有开发样例。
  - 禁止扩大：不使用 LLM 判意图，不建立通用语义解析器，不默认启用人物关系。
- 影响组件：`src/elden_rag/retrieval/query.py`、`src/elden_rag/retrieval/intent.py`、`src/elden_rag/retrieval/planner.py`、`src/elden_rag/retrieval/structured.py`、`config/rag/query-rules.toml`、`tests/rag/retrieval/test_query_planner.py`。
- 实施约束：精确实体、获取、数值、主题、关系、剧情、多关键词和歧义规则确定且有优先级；未知意图回退通用搜索并显式标记。
- 验收标准：
  - 黄金开发查询的意图与过滤解析符合标注。
  - 多关键词计划先产生全词覆盖候选，再补部分覆盖；没有隐式 AND 导致的空结果伪装。
  - 关系层仅在关系意图或显式关系过滤时启用。
- 最小验证：`uv run pytest tests/rag/retrieval/test_query_planner.py -q`；意图混淆矩阵与解析 trace 抽查。
- 阶段收尾验证：P1 全意图验收与无结果/歧义回归。
- 完成证据（2026-09-13）：
  - 新增版本化 `config/rag/query-rules.toml`（`p1-query-rules-v1`）、`retrieval/query.py`、`retrieval/intent.py` 和 `retrieval/planner.py`；规则哈希、命中规则、回退原因和覆盖阶段均写入 `QueryPlan` 诊断。
  - 查询正规化使用 NFKC/casefold/分隔符处理；结构化过滤解析覆盖主题、主题关系、子类型、实体类型、获取/数值提示、DLC/本体范围和 PvE/PvP 语境；不调用 LLM，不访问数据库。
  - 意图优先级覆盖精确实体、获取、主题、结构化过滤、地点、关系、多关键词、歧义、空结果和 generic fallback；关系层只由关系意图或显式关系过滤启用。
  - 为解析出的 `requirements` 非数值结构化字段增加只读安全处理，避免查询计划把属性要求误送入数值比较时抛出不透明错误；未引入新的召回通道。
  - 多关键词先生成 `require_all_terms=True` 的全词阶段，再生成按交集规模递减的部分覆盖阶段；基础 `SearchRequest` 不隐式开启 AND，未实现候选融合、折叠或分页。
  - 开发集 96 条与验收集 64 条的 `intent` 标签逐条对齐；代表边界包括拉塔恩/地点歧义、无证据标记、DLC/本体和默认 PvE/PvP。
  - `uv run pytest tests/rag/retrieval/test_query_planner.py -q`：6 passed；`uv run pytest tests/rag/retrieval -q`：9 passed；`uv run pytest -q`：116 passed；源码编译、空白检查和 `git diff --check` 通过。
  - 指纹复核发现台账记录的 `dcb120…` 与当前 `docs/project/DESIGN.md` 实际 SHA-256 `7a493d71…` 不一致；本任务未修改设计文档，差异保留为阶段审计风险。
- 阻塞原因：无

### P1-T10 — 可解释排序、折叠、分组与分页

- 状态：完成
- 用户结果：共同相关、精确和机械关系优先，弱关联单列；结果按类别显示总数、前 10 条并稳定翻页。
- 范围：多路候选融合、排序特征、直接/共现/弱关联分层、去重、身份/变体展示折叠、分组、游标；不新增召回通道。
- 依赖：P1-T9
- 设计引用：REQ-001、REQ-002、REQ-003、DEC-006、INV-002、INV-004、INV-005、INV-006、IF-002、IF-004
- 最小上下文包：
  - 基线：P1-T9 完成工作树、QueryPlan 和 Retriever 输出。
  - 必读代码与证据：候选诊断、黄金集排序要求、同名/DLC 回归样例、DESIGN 中上述 ID。
  - 按需读取条件：失败时只读取该查询候选特征和 Evidence；游标异常时检查稳定排序键与 build ID。
  - 禁止扩大：不新增知识图谱、向量或 LLM，不让展示折叠改写底层实体。
- 影响组件：`src/elden_rag/retrieval/base.py`、`src/elden_rag/retrieval/exact.py`、`src/elden_rag/retrieval/structured.py`、`src/elden_rag/retrieval/bm25.py`、`src/elden_rag/retrieval/fusion.py`、`src/elden_rag/retrieval/ranking.py`、`src/elden_rag/retrieval/folding.py`、`src/elden_rag/retrieval/pagination.py`、`config/rag/ranking.toml`、`tests/rag/retrieval/test_ranking.py`。
- 实施约束：排序以确定性元组结束；精确同名和全词覆盖是硬优先级；游标绑定 build/schema/过滤哈希。
- 验收标准：
  - 每类默认 10 条，返回总数和下一游标；翻页无重复、遗漏和跨 build 复用。
  - 弱语义/弱共现不进入主要结果，折叠后仍可展开原始实体与证据。
  - 物品、位置、数值查询不受关系权重污染。
- 最小验证：`uv run pytest tests/rag/retrieval/test_ranking.py -q`；排序稳定性、折叠反例和游标往返。
- 阶段收尾验证：完整黄金集排序、分组和分页验收。
- 完成证据（2026-09-13）：
  - 新增 `src/elden_rag/retrieval/fusion.py`：按实体 ID 合并 exact/structured/BM25 候选，保留通道分数、命中字段、原因、Evidence ID 和 build ID；跨 build 候选拒绝混合。
  - 新增确定性排序特征与版本化 `[fusion_weights]`：精确命中、全词覆盖、直接关系、显式关系下的共现、通道多样性、词覆盖率和证据数；排序键以实体 ID 结束，输入顺序不影响结果。普通查询的直接/共现关系降为弱关联，关系层不会污染物品、地点和数值主结果。
  - 新增 `src/elden_rag/retrieval/folding.py`：优先按稳定 `identity_id`/显式折叠键合并本体与变体，保留全部底层实体、证据和可展开变体；同名但身份不同的记录不合并，DLC/本体混合状态显式标记。
  - 新增 `src/elden_rag/retrieval/pagination.py`：按类别返回总数与默认每类 10 条，游标携带 `p1-pagination-v1`、build ID、过滤哈希、组和稳定位置/排序键；build、过滤、组或排序不匹配时拒绝继续翻页。`SearchRequest` 增加 `limit_per_group` 与 `cursor` 兼容字段。
  - 三路 Retriever 的诊断补充实体类型与身份/变体元数据，便于排序分组和展示折叠；未增加召回通道、图谱、向量或 LLM。
  - 新增 `tests/rag/retrieval/test_ranking.py` 五项契约测试，覆盖硬优先级、关系隔离、同名/DLC 折叠反例、游标往返/失效和分组总数。
  - `uv run pytest tests/rag/retrieval/test_ranking.py -q`：5 passed；`uv run pytest tests/rag/retrieval -q`：14 passed；`uv run pytest -q`：121 passed；源码编译、候选输入置换稳定性、过滤哈希忽略游标和 `git diff --check` 通过。
- 阻塞原因：无

### P1-T11 — 一致的 CLI 与 FastAPI 搜索入口

- 状态：完成
- 用户结果：用户和程序可通过命令或 HTTP 使用相同检索能力，并区分空结果、歧义、游标失效和索引错误。
- 范围：Search Service、CLI build/search/evaluate/serve、FastAPI 搜索/详情/健康/版本接口、OpenAPI 与错误模型；不做前端和 AI 答案。
- 依赖：P1-T10
- 设计引用：REQ-001、REQ-003、REQ-008、DEC-010、DEC-012、INV-006、INV-008、IF-001、IF-002、IF-003、IF-004、IF-006
- 最小上下文包：
  - 基线：P1-T10 完成工作树、QueryPlan 与 SearchResponse projector。
  - 必读代码与证据：公共领域模型、运行配置、DESIGN IF-001 至 IF-004。
  - 按需读取条件：兼容旧用法时只读 README 当前命令示例；错误歧义时读取对应领域异常。
  - 禁止扩大：不在路由复制业务排序，不加账户、写接口、部署平台或 UI。
- 影响组件：`src/elden_rag/application/search_service.py`、`src/elden_rag/interfaces/cli.py`、`src/elden_rag/interfaces/api.py`、`tests/rag/interfaces/`、OpenAPI 快照。
- 实施约束：实现 DESIGN 指定 `/v1` 路径和 200/409/422/503 语义；响应始终带 schema/build 版本；公开配置受字段级可公开标记限制。
- 验收标准：
  - 同请求经 CLI/API 返回相同实体顺序、证据和分页语义。
  - 无效参数、歧义、无结果、过期游标、缺失索引和版本不匹配均符合接口契约。
  - `public-demo` 无法读取本地完整数据或受限原文。
- 最小验证：`uv run pytest tests/rag/interfaces -q`；CLI 冒烟；FastAPI TestClient；OpenAPI 快照。
- 阶段收尾验证：本地完整 P1 与公开小样端到端。
- 完成证据（2026-09-13）：
  - 新增统一 `SearchService`，串联 QueryPlan、精确/结构化/BM25 召回、确定性融合、身份折叠、分组游标和证据投影；CLI 与 FastAPI 不复制排序或业务状态规则。
  - `elden-rag` 已具备 `build/search/evaluate/serve` 入口并保留既有 benchmark/config 命令；`search` 输出与 HTTP 相同的 `p1-search-v1` JSON，显式携带 build ID、请求解释、分组总数、弱关联和下一游标。
  - 新增 `/v1/search`、`/v1/entities/{entity_id}`、`/v1/health`、`/v1/version` 和 `/v1/openapi.json`；无结果、歧义与未知实体为 200 业务状态，游标/build 不匹配为 409，无效参数为 422，索引未就绪为 503。
  - 公开配置只能从仓库内 release manifest 打开独立数据库；public-only 仓储在 SQL 层排除不可公开 Chunk，并清除实体描述、受限引文和本地来源字段。没有公开证据的候选不会进入公开结果，也不会回退本地完整索引。
  - 新增 FastAPI/Uvicorn 生产依赖与 HTTPX2 测试依赖并更新锁文件；OpenAPI 关键路径、响应状态和模型以快照固定。
  - `uv run pytest tests/rag/interfaces -q`：7 passed；存储/检索/CLI/配置回归：30 passed；`uv run pytest -q`：128 passed。`uv lock --check`、`uv sync --locked`、源码/测试编译、CLI 冒烟、任务文件尾随空白和 `git diff --check` 均通过。
- 阻塞原因：无

### P1-T12 — P1 黄金验收与冻结基线

- 状态：完成
- 用户结果：获得可复现的 P1 质量与性能报告，明确系统能力和限制，并为 P2 提供不可移动的对照基线。
- 范围：冻结黄金集、运行指标/边界/性能/重建检查、修复 P1 内缺陷、生成报告与 manifest；不启动向量实验。
- 依赖：P1-T11
- 设计引用：REQ-001、REQ-002、REQ-003、REQ-004、REQ-007、REQ-008、DEC-009、INV-001、INV-002、INV-003、INV-005、INV-006、INV-008、IF-004、VERIFY-004
- 最小上下文包：
  - 基线：P1-T11 完成工作树、完整 P1 应用与黄金集。
  - 必读代码与证据：评测入口、验收集、build manifest、DESIGN P1 门禁和 7.1 指标契约。
  - 按需读取条件：指标失败时只读失败查询 trace；性能异常时按阶段耗时定位单一组件。
  - 禁止扩大：不用验收集调参，不加入 Embedding/Reranker/LLM，不扩大到 P4/P5。
- 影响组件：`evals/p1/acceptance.jsonl`、`artifacts/rag/{build_id}/reports/p1-evaluation.json`、性能报告、P1 局限说明和必要缺陷修复。
- 实施约束：报告绑定代码、数据、规则、索引哈希和机器信息；调参需要回到开发集并重新冻结候选版本；保留逐查询原始结果。
- 验收标准：
  - 名称 Recall@5 ≥ 95%、综合 Recall@20 ≥ 90%、结果行引用覆盖率 100%。
  - 错误关系、PvP 混入、身份/形态/DLC 串证据为 0。
  - 预热 p95 ≤ 500 ms、首次冷查询 ≤ 2 s，完整重建逻辑一致。
- 最小验证：`uv run pytest -q`；`uv run elden-rag evaluate --suite evals/p1/acceptance.jsonl --build {build_id}`；双重建对比。
- 阶段收尾验证：P1 门禁审查并写入阶段完成证据。
- 完成证据（2026-09-13）：
  - 新增 `evaluation/acceptance.py`，`evaluate` 现在只接受 manifest 声明且 SHA-256 匹配的 64 条冻结验收集，并绑定显式 build、应用代码、规则配置、数据库、机器和逐查询原始结果；生成 `p1-evaluation.json`、`p1-performance.json` 与 `p1-baseline.json`。
  - 修复空意图断言、获取查询误删类型词、关键词子集指数回退、显式 PvP 数值正文回退、正式关系端点缺失和结构化行重复解码；展示折叠实体在同一代表排名展开后评测。
  - BM25 扫描上限仅在 96 条开发集比较 200/500/1000 三个候选；三者 Recall@20 均为 0.9889，选择 MRR 与 p95 最优的 200 行候选并冻结为 `p1-ranking-v2`。最终开发集 Recall@20 为 0.9889、MRR 为 0.9326、禁止结果 0、状态准确率 1.0。
  - 冻结验收结果：名称 Recall@5=1.0、综合 Recall@20=0.983050847457627、Macro MRR=0.963276836158192、结果行引用覆盖率=1.0、状态准确率=1.0；禁止结果、无效/缺失关系、PvP 混入、内容范围和身份形态串证据均为 0。
  - 参考机器首次冷查询 420.60 ms、预热 p50/p95 22.58/69.21 ms；两次完整重建的 build ID、语义 manifest、表计数和数据库 SHA-256 `b7917ab5b1ef467dbdc6b567ac57f4b487ec31d25315d4eeb8dcb743c3440672` 全部一致。
  - 最终基线绑定代码 SHA-256 `aaf7bb8c6f89df8ea5297c0dd106db89f13dbccec262c6265a6fb8f59f9d96fb` 与验收集 SHA-256 `c803e3bdf03487cce30bfb8cacac197a14f572b0e398ab9a18121b0f85e5a9e1`；限制与复现命令记录于 `docs/project/P1-BASELINE.md`。
  - `uv run pytest -q`：132 passed；`uv lock --check`、`uv sync --locked`、源码/测试编译和 `git diff --check` 通过。唯一警告来自 Starlette TestClient 对 AnyIO 兼容别名的上游弃用提示。
- 阻塞原因：无

### P2-T1 — 预登记的 Hybrid 实验协议

- 状态：完成
- 用户结果：在采用向量组件前，明确候选上限、许可证、质量/资源门槛和停止规则，避免技术堆砌。
- 范围：冻结 P1 基线；建立至少 48 条语义长尾集；筛选最多 3 个 Embedding 候选；预登记主指标、不可回归指标和资源预算。
- 依赖：P1-T12、P1 阶段门禁
- 设计引用：REQ-005、REQ-007、DEC-007、DEC-009、INV-008、VERIFY-005、VERIFY-006
- 最小上下文包：
  - 基线：P1 冻结 manifest、验收集和 P1 报告。
  - 必读代码与证据：P1 评测/Chunk 接口、DESIGN 7.1、候选模型官方 model card 与许可证。
  - 按需读取条件：候选差异无法覆盖语言/体积/许可证时最多补充一项并记录理由。
  - 禁止扩大：不浏览无限模型榜单，不更改 P1 验收集，不先装 Reranker。
- 影响组件：`evals/p2/dev.jsonl`、`evals/p2/acceptance.jsonl`、`evals/p2/manifest.json`、`evals/p2/experiment-plan.yaml`、`schemas/rag/p2-golden-set.schema.json`、`schemas/rag/p2-experiment-plan.schema.json`、`tests/rag/evaluation/test_p2_protocol.py`。
- 实施约束：P2 集按 32/16 划分；准入门槛使用 DESIGN REQ-005；模型权重不进入仓库；许可证不明即排除。
- 验收标准：
  - 候选有版本、许可证、尺寸、语言能力、资源预估和排除理由。
  - 实验计划固定参数搜索空间、硬件记录、停止规则和验收集只读规则。
  - P1 基线重放结果和哈希一致。
- 最小验证：实验计划 schema；P1 基线重放；P2 集分层/泄漏检查；许可证清单审查。
- 阶段收尾验证：P2 最终报告逐项对照预登记。
- 完成证据（2026-09-13）：
  - 新增 P2 黄金集 schema、32 条开发查询和 16 条冻结验收查询；八个业务分层各 6 条，开发/验收各 4/2 条，并覆盖语义实体描述、隐含属性、位置语境、关系改写、多概念、负语义和范围边界挑战类型。
  - `evals/p2/manifest.json` 绑定 P1 build `p1-4529453fc01e697b`、P1 Chunk/数据库/报告/代码哈希和 P1 验收集哈希；P2 dev SHA-256 为 `bea1876436e2bc44f17038c9401cdeb646a7fa3707f90c50f08fbca9ed479102`，P2 acceptance SHA-256 为 `dac231a0de0d3635480cfac1ccfe4d5b61b22f92857d7a6ccadb01b1d21d21b0`。
  - `evals/p2/experiment-plan.yaml` 预登记最多 3 个 BGE 中文候选及固定 revision、MIT 许可证、维度/尺寸/资源估算；固定 CPU/float32、RRF、质量增益 0.03、P1 不可回归项、资源上限和停止规则，模型权重不进入仓库。
  - P2 schema、实验计划、48 条数据及 manifest 哈希校验通过；P1 验收集与 P2 两 split 无规范化查询/等价组泄漏，实体、关系和结构化证据均对账 P0；`uv run pytest tests/rag/evaluation/test_p2_protocol.py -q`：5 passed。
  - 在系统临时目录的隔离 build 副本上执行 `uv run elden-rag evaluate --suite evals/p1/acceptance.jsonl --build p1-4529453fc01e697b --skip-rebuild-check`；64 条逐查询稳定结果（忽略时延）、build/database/manifest/code hash、指标和边界计数与冻结报告一致。该次重放显式跳过重建，仅作为基线内容一致性检查；正式 P1 双重重建证据保持不变。
- 阻塞原因：P2-T1 已完成；P2-T2 已在后续请求中授权并完成

### P2-T2 — Embedding 候选对比与选型

- 状态：完成
- 用户结果：通过相同 Chunk 和查询得到最多 3 个中文 Embedding 模型的质量、速度和资源对比，并选定一个或决定不采用向量。
- 范围：实现最小 Embedding adapter、离线编码缓存和开发集 brute-force 检索；不建设正式 Qdrant 集合或融合。
- 依赖：P2-T1
- 设计引用：REQ-005、REQ-007、DEC-007、DEC-009、INV-006、VERIFY-005
- 最小上下文包：
  - 基线：P2-T1 完成工作树、实验计划与候选清单。
  - 必读代码与证据：Chunk schema、P2 开发集、候选 model card、DESIGN 中上述 ID。
  - 按需读取条件：内存不足时按预登记子集缩小批量，不改变语料/查询定义。
  - 禁止扩大：不在验收集选模型，不增加第四个候选，不引入远程推理服务。
- 影响组件：`src/elden_rag/retrieval/embedding.py`、`src/elden_rag/evaluation/vector_benchmark.py`、`artifacts/rag/{build_id}/embedding-cache/`、`artifacts/rag/{build_id}/reports/embedding-benchmark.json`。
- 实施约束：统一归一化、相似度和过滤；记录模型 revision、维度、批量、设备、耗时、内存和磁盘；缓存可删除重建。
- 验收标准：
  - 每个候选有开发集 Recall/MRR、编码/查询速度与资源报告。
  - 选择遵守预登记规则；全部不达标时明确停止 P2 向量实施并保留 P1。
  - 选定模型可通过 adapter 替换且不改变 Evidence/实体 ID。
- 最小验证：Embedding adapter 单元测试；固定向量快照；开发集候选对比。
- 阶段收尾验证：P2 选型与最终向量 manifest 审查。
- 完成证据（2026-09-13）：
  - 新增可选 benchmark 依赖组：`numpy` 保留在开发依赖，`sentence-transformers` 与 CPU-only `torch` 位于 benchmark 组；运行时生产依赖未加载向量库或模型。模型缓存迁移至外部 `D:\Tools\elden-rag\models`，模型权重未进入仓库。
  - 新增 `retrieval/embedding.py`：固定候选 revision、CPU/float32、512 token、`title + newline + text` 文档投影、plain/官方中文检索指令、L2 归一化和 32→16→8→4 OOM 回退；缓存 key 绑定 plan/build/Chunk schema/chunk/model revision/协议，并以原子文件写入。
  - 新增 `evaluation/vector_benchmark.py`：只读取冻结 P1 build 的 13,988 个 Chunk 和 P2 dev 32 条查询，先按实体类型、内容范围、stat context 过滤，再做 brute-force cosine TopK；不读取 P2 acceptance，不建设 Qdrant，不修改 P1 排名。
  - 报告 `artifacts/rag/p1-4529453fc01e697b/reports/embedding-benchmark.json` 状态为 `completed_with_candidate_failures`：small（512 维）和 base（768 维）均以 batch=32 完成，文档编码耗时分别约 70.17 秒/458.98 秒；small dev Macro MRR=0.866071、Recall@20=0.964286、查询 p95=14.44 ms，base 为 0.865179、0.964286、35.23 ms；结果行证据覆盖率均为 1.0。
  - large（1024 维）官方 revision 权重在 D 盘临时文件连续约 10 分钟保持 0 字节，按预登记候选级停止规则中止并记录为 `candidate_stopped`，未将未完成下载误报为评测结果；当前建议下一步使用 small，但尚不能据此形成正式 Hybrid 准入结论。
  - 向量单通道的 4 条负语义查询状态准确率为 0.0，且 dev 逐查询记录 3 个禁止结果命中；这证明向量通道不能直接替代 P1 边界规则，后续若继续只能在 T3/T4 保持硬过滤与回退门禁。
  - `uv run pytest tests/rag/retrieval/test_embedding.py -q`：5 passed；`uv run pytest tests/rag/evaluation tests/rag/retrieval -q`：40 passed；P2 manifest、缓存 13,988 条/对应维度、dev-only 和 Chunk schema hash 对账通过。
- 完成说明：P2-T2 已由本次请求授权并完成；随后已授权并完成 P2-T3。large 未完成下载已作为候选失败证据保留，不影响 small/base 的 dev 对比。

### P2-T3 — 可关闭的 Qdrant 向量索引与召回

- 状态：完成
- 用户结果：选定模型的向量可在本地 Qdrant 中按实体类型、PvE 和数据范围过滤召回，关闭后完整回到 P1。
- 范围：Qdrant local collection、批量写入、payload、manifest、VectorRetriever 与禁用回退；不做融合/Reranker。
- 依赖：P2-T2
- 设计引用：REQ-005、REQ-007、DEC-007、INV-002、INV-003、INV-006、INV-008、IF-002、IF-003
- 最小上下文包：
  - 基线：P2-T2 选定模型、缓存与报告；若结论为不采用向量，本任务生成“未采用向量”的完成证据且不创建向量产物，后续任务只执行收尾分支。
  - 必读代码与证据：Retriever/Chunk/manifest 接口、Qdrant 官方本地模式文档、P2 实验计划。
  - 按需读取条件：过滤不一致时只对账 SQLite 字段与 payload；资源超预算时按停止规则退出。
  - 禁止扩大：不部署远程 Qdrant，不让向量库成为事实源，不改 P1 排名。
- 影响组件：`src/elden_rag/storage/vector_store.py`、`src/elden_rag/retrieval/vector.py`、`artifacts/rag/{build_id}/qdrant/`、`artifacts/rag/{build_id}/vector-manifest.json`、`tests/rag/retrieval/test_vector.py`。
- 实施约束：collection 标识包含数据/Chunk/模型版本；payload 只存过滤元数据和 Evidence 引用；禁用配置不加载向量依赖。
- 验收标准：
  - 相同 manifest 重建得到相同点数、payload 和确定性 TopK。
  - PvE、DLC、实体类型过滤与 SQLite 一致，引用回到原 Evidence。
  - 禁用向量后 P1 契约、结果和依赖加载不变。
  - 若 P2-T2 已决定不采用向量，则以无向量产物、决策证据完整和 P1 回归通过作为本任务替代验收。
- 最小验证：小样构建/查询；payload 对账；过滤、重建和禁用回退测试。
- 阶段收尾验证：完整向量重建、资源和单通道验收报告。
- 完成证据（2026-09-13）：
  - 新增可选 `vector` 依赖组中的 `qdrant-client`；Qdrant 仅在向量索引显式打开/构建时懒加载，P1 默认路径不加载向量依赖。
  - 基于冻结 build `p1-4529453fc01e697b` 和 T2 选定的 `bge-small-zh-v1-5`（revision `7999e1d3359715c523056ef9478215996d62a620`）构建本地 collection；13,988 个点、512 维，manifest 绑定 build/Chunk schema/模型 revision/缓存哈希。
  - 向量使用 L2 归一化后写入 Qdrant `Dot` collection，manifest 明确记录 `cosine_via_l2_normalized_dot`；payload 仅含 `chunk_id`、`evidence_id`、实体过滤元数据和公开标记，不含原文 `text` 或 `source_refs`。
  - `entity_type`、base/DLC、`default_pve/shared/pve/pvp` 和 `public_only` 使用 nested entity payload 过滤；fixture 与真实 build 过滤 smoke test 通过，真实 build 重复查询 TopK 稳定。
  - 向量 dev 单通道报告：Recall@5 `0.9643`、Recall@20 `0.9643`、Macro MRR `0.8661`、citation coverage `1.0`、PvP contamination `0`；未读取 P2 acceptance。
  - 与 T2 brute-force 逐查询对账保留 3 个原始差异，均为小于 `1e-6` 的浮点 tie 边界排序/截断差异；required/forbidden、指标、证据覆盖和状态结果未变化，报告标记为 `float_tie_boundary_only`，未伪装成 exact parity。
  - `VectorRetriever.disabled()` 返回空通道且不创建 Qdrant/模型对象；聚焦向量测试 2 项通过。生成证据见 `artifacts/rag/p1-4529453fc01e697b/vector-manifest.json`、`reports/vector-store-benchmark.json`。
- 下一步：P2-T4 已完成；Hybrid 仅保留为关闭状态的实验实现，本任务不提前实施 Reranker。

### P2-T4 — Hybrid 融合与准入决策

- 状态：完成
- 用户结果：用户能看到 BM25、向量和融合逐查询胜负，并只启用达到既定门槛的 Hybrid 方案。
- 范围：RRF 基线、有限加权融合、开发集选择、冻结验收评测、正式配置或撤回决定；不加入 Cross-Encoder。
- 依赖：P2-T3
- 设计引用：REQ-005、DEC-001、DEC-007、DEC-009、INV-006、INV-008、IF-002、VERIFY-006
- 最小上下文包：
  - 基线：P2-T3 完成工作树、P1/向量结果和预登记计划；若向量未采用，本任务生成“无法形成 Hybrid、正式保留 P1”的对比结论并完成，不实现融合。
  - 必读代码与证据：Retriever 诊断、P1/P2 验收集、实验计划、DESIGN P2 门禁。
  - 按需读取条件：只对预登记失败类别查看候选；加权搜索限制在计划范围。
  - 禁止扩大：不在验收集调参，不以截图替代逐查询报告，不用 Reranker 掩盖召回问题。
- 影响组件：`src/elden_rag/retrieval/hybrid.py`、`config/rag/hybrid.toml`、`artifacts/rag/{build_id}/reports/p2-hybrid.json`、`tests/rag/retrieval/test_hybrid.py`。
- 实施约束：RRF 为首选；精确名称和结构化过滤硬约束不能被向量分数推翻；正式与实验配置明确分离。
- 验收标准：
  - 报告包含 macro 指标、逐查询胜负、p50/p95、构建时间、磁盘和内存。
  - Hybrid 达到 REQ-005 且 P1 指标不退化，否则正式配置保持 P1。
  - 启用/关闭 Hybrid 通过同一接口契约测试。
  - 若没有合格向量通道，则报告明确不可形成 Hybrid，并以保留 P1、无残留正式依赖作为替代验收。
- 最小验证：融合确定性；开发/验收隔离；P1 回退；完整对比报告。
- 阶段收尾验证：P2 准入门禁预审和代表长尾人工核验。
- 完成证据（2026-09-13）：
  - 新增 `src/elden_rag/retrieval/hybrid.py`、实验配置 `config/rag/hybrid.toml`、确定性融合测试和 `benchmark-hybrid` CLI；RRF、两组固定加权 probe、向量意图门禁、空/歧义回退和 P1 fallback 均通过聚焦测试。正式配置 `enabled = false`，未改变 P1 `SearchService` 默认路径，也未加入 Cross-Encoder/Reranker。
  - dev 只读取 32 条 P2 开发查询，在预登记范围内比较 12 个 RRF 候选和 2 个固定加权 probe；锁定 `rrf-fetch-20-k-100`（`fetch_k=20`、`rrf_k=100`、BM25/vector 权重 1:1、`vector_search_k=200`）。选定候选 dev Macro MRR=`0.864087`、Recall@20=`0.964286`；加权 probe 未优于 RRF，未使用验收集调参。
  - 按计划只对锁定配置运行一次 P2 acceptance，并同时运行一次 P1 冻结验收不可回归检查。事后自审发现原报告把 16 条 P2 与 64 条 P1 不可回归查询合并为 P2 指标，并直接比较了服务层 `ok/no_results` 与评测层 `results/empty`。评测器现已按 P2/P1 独立分区并规范化状态值，且仅依据同次运行保存的逐查询 ID、证据、边界和计时更正报告，没有重新执行 acceptance 或改变参数。
  - 更正后的纯 P2 baseline MRR=`0.681548`、Hybrid MRR=`0.801786`（增益 `+0.120238`），实体排序增益门槛通过；Recall@20 均为 `0.928571`，增益为 `0`。后续离线证据契约审计确认完整质量门禁并未通过。纯 P2 Hybrid p95=`514.02 ms`，仍超过 `138.42 ms` 门槛，因此综合准入失败。
  - P1 不可回归结果满足名称 Recall@5=`1.0`、综合 Recall@20=`0.983051`、引用覆盖率=`1.0`、边界错误=`0`、关系证据错误=`0`、PvP 污染=`0`。最终决策为 `adopt_hybrid=false`、正式 profile=`p1`、`reranker_allowed=false`，关闭向量即可完整回退 P1。
  - 性能拆分使用 P2 dev 查询，不触碰 acceptance：12 条单查询向量编码均值约 `7.41 ms`，Qdrant 查询均值约 `313.05 ms`；同一索引无过滤查询约 `3.6–4.9 ms`，仅 `has_entity_links` 过滤约 `94–99 ms`，嵌套实体过滤约 `243–255 ms`。瓶颈是 Qdrant Local 的 payload/nested 过滤，不是 BGE 编码或 RRF 融合。评测器现会在计时前预热 P1、BM25、Embedding 与 Qdrant 路径；历史 acceptance 不重跑，其单次观测 p95 保留为保守证据，而重复 dev 探针仍明确超过门槛。
  - P2 acceptance 的关系长尾第 10 条在冻结 P1 planner 中未识别为关系意图，因而 P1 fallback 虽召回两个端点，却没有正式关系 ID。边界计数正确且已增加回归测试；该问题不是 Hybrid 融合丢失，也不影响 P1 冻结验收门禁。为避免验收集调参，本任务没有把该句式追加到 P1 规则。
  - 完整逐查询报告见 `artifacts/rag/p1-4529453fc01e697b/reports/p2-hybrid-dev.json` 与 `artifacts/rag/p1-4529453fc01e697b/reports/p2-hybrid.json`；更正字段保存 `report_correction` 审计记录。报告的 `peak_rss_bytes` 因同次运行时 Windows 采集器未正确声明 API 参数而为 `null`；现已修复采集器并通过本机冒烟检查，但不以事后数值冒充同次验收资源数据。
- 阻塞原因：无；P2-T4 完成后进入 P2-T5，现已完成阶段收尾

### P2-T5 — Reranker 条件门禁与 P2 冻结

- 状态：完成
- 用户结果：Reranker 只有在正确候选已召回但排序不足、且净收益达标时才采用；形成稳定可回退的 P2 基线。
- 范围：判定是否触发 Reranker；触发时最多比较 2 个候选并集成；完成 P2 回归、报告和 manifest 冻结。
- 依赖：P2-T4
- 设计引用：REQ-005、REQ-007、DEC-007、DEC-009、INV-006、INV-008、IF-002、VERIFY-006
- 最小上下文包：
  - 基线：P2-T4 Hybrid 报告、失败类别和正式配置；若正式路径保留 P1，本任务记录 Reranker 条件未触发并只完成 P2 冻结。
  - 必读代码与证据：DESIGN 7.1 Reranker 门槛、Top20 失败样本、当前 ranker 接口；触发后再读候选 model card/许可证。
  - 按需读取条件：只有正确候选进入 Top20 但排序失败时才研究候选；否则直接记录不采用。
  - 禁止扩大：不为展示技术而加入，不更改 Chunk/验收集，不用远程重排服务。
- 影响组件：`src/elden_rag/retrieval/reranker.py`（条件性）、`config/rag/reranker.toml`、`artifacts/rag/{build_id}/reports/p2-final-audited-v3.json`、`artifacts/rag/{build_id}/p2-manifest-audited-v3.json`。
- 实施约束：采用需 macro MRR 再提高 ≥ 0.02、p95 增量 ≤ 500 ms、总 p95 ≤ 2 s；未达标时移除正式依赖和配置。
- 验收标准：
  - 形成采用/不采用的证据记录，采用时同时报告质量与资源代价。
  - P2 最终配置满足阶段门禁；关闭 Hybrid/Reranker 恢复 P1。
  - P2 代码、模型版本、数据、配置和评测哈希冻结。
- 最小验证：条件门禁；若采用则运行超时/禁用/候选上限测试；完整 P2 评测。
- 阶段收尾验证：P2 门禁审查并写入阶段完成证据。
- 完成证据：
  - Reranker 条件门禁已执行：14 条 P2 正例中 11 条 rank 1、2 条正确候选已在 Top20 但排序靠后、1 条漏召回；由于 Hybrid 未通过 Qdrant Local 过滤延迟门槛，正式 Hybrid 前置条件不成立，Reranker 判定为不触发。
  - 未下载或加载 Reranker 模型，未改变 Chunk、P1/P2 验收集、P1 配置或验收参数；`config/rag/hybrid.toml` 与 `config/rag/reranker.toml` 均保持关闭。
  - 生成 `artifacts/rag/p1-4529453fc01e697b/reports/p2-final.json` 和 `artifacts/rag/p1-4529453fc01e697b/p2-manifest.json`，冻结 P2 代码、数据、模型 revision、索引、配置和评测报告哈希；正式 profile 为 P1，P1 fallback 已验证。
  - 冻结命令 `uv run elden-rag freeze-p2 --project-root D:\AIdeas\elderring --output-root D:\AIdeas\elderring\artifacts\rag` 已通过；该命令只读取既有报告并验证哈希，不执行 acceptance。
  - 聚焦回归：`uv run pytest tests/rag/evaluation/test_p2_freeze.py tests/rag/test_cli.py -q`，5 passed；`compileall` 通过。
  - 完整验证：`uv run pytest -q` 为 `163 passed, 1 warning`；`uv lock --check`、CLI 帮助检查和 `git diff --check` 通过。冻结命令重复执行后 manifest SHA 保持不变（幂等）。
  - P2 成果审查后的修复（2026-09-13）：新增只读离线证据契约审计，逐条核验 `evidence_types`、`minimum_evidence_count`、`source_required` 和指定关系，不加载模型或执行检索。审计确认 P1/Hybrid 分别满足 8/14、6/14 条适用契约，Hybrid 在 `p2-acceptance-longtail-04` 与 `-06` 发生结构化证据退化；加上 1 个状态错误、1 个禁止结果和 1 个边界错误，完整质量门禁改判为失败，实体排序 MRR 数值保持不变。
  - 原 `p2-hybrid.json`、`p2-final.json` 与 `p2-manifest.json` 字节保持不变；最终审计产物为不可覆盖的 `p2-evidence-audit-v2.json`、`p2-final-audited-v3.json` 和 `p2-manifest-audited-v3.json`，早期审计快照同样保留。新的冻结清单覆盖更多传递代码、依赖锁、schema 和测试；历史 acceptance 没有伪造事前收据，明确记录为遗留限制，今后的 acceptance 会在运行前创建独占收据、固定唯一输出位置并拒绝覆盖既有报告。
  - 向量索引打开时现会遍历全部 point 并核对 chunk ID、point ID、payload 和向量哈希，同时校验 Embedding 模型 ID、revision、维度、协议和 query instruction mode；当前 13,988 points 实际索引通过完整校验。
  - `uv sync` 默认同步 `dev` 与 `vector` 组，干净环境可直接运行完整测试；P2 manifest 的八个 `primary_stratum` 标签已与实际数据统一。
  - 审查修复验证：最终聚焦测试 `31 passed`；完整测试 `172 passed, 1 warning`；`compileall`、`uv lock --check`、`uv sync --dry-run`、审计/冻结幂等、acceptance 固定路径与防重复、13,988 点向量完整性校验、47 项冻结哈希复核及 `git diff --check` 均通过。唯一 warning 为 Starlette TestClient 的上游 AnyIO 别名弃用提示。
- 阻塞原因：无；P2 已完成，正式路径保留 P1

### P3-T1 — 供应商无关的答案与模型协议

- 状态：完成
- 用户结果：不同模型可在不改变检索事实的前提下接入，离线假模型能复现正常、超时和违规输出。
- 范围：Answer/Evidence Bundle schema、Provider protocol、fake provider、配置/密钥和错误分类；不实现证据选择或最终提示词。
- 依赖：P2-T5；P2 已完成并明确记录采用 Hybrid 或正式保留 P1
- 设计引用：REQ-003、REQ-006、REQ-008、DEC-008、DEC-012、INV-006、INV-009、INV-010、IF-003、IF-005、IF-006
- 最小上下文包：
  - 基线：P2 冻结检索基线；若未采纳 Hybrid，使用已接受的 P1 基线。
  - 必读代码与证据：SearchResponse/Evidence schema、公开/本地配置、DESIGN IF-005/IF-006。
  - 按需读取条件：选首个真实 provider 后只读其官方 SDK 和数据处理文档；此前只实现 protocol/fake。
  - 禁止扩大：Provider 不得直接访问数据库或写事实；不在代码/日志保存密钥；不默认外发文本。
- 影响组件：`src/elden_rag/domain/answer.py`、`schemas/rag/answer.schema.json`、`src/elden_rag/answering/providers/base.py`、`src/elden_rag/answering/providers/fake.py`、`tests/rag/answering/test_provider_contract.py`。
- 实施约束：Provider 输入只能是 Evidence Bundle，输出必须经本地解析；真实 provider 为可选依赖并有明确数据外发开关。
- 验收标准：
  - fake 覆盖正常、无证据、超时、格式错误、伪造引用和拒答。
  - 更换/禁用 provider 不改变检索契约，禁用后仍返回结构化搜索。
  - 密钥不出现在日志、异常、manifest 或公开配置。
- 最小验证：Provider 契约、fake 故障矩阵、配置/日志密钥扫描、禁用回退。
- 阶段收尾验证：P3 答案与公开发布安全审计。
- 完成证据（2026-09-14）：
  - 新增 `src/elden_rag/domain/answer.py` 与 `schemas/rag/answer.schema.json`，定义 Evidence、EvidenceBundle、AnswerRequest、ProviderOutput、AnswerResponse、声明引用和无证据/拒答状态；bundle 内 evidence ID 唯一且 provider 成功输出不得引用 bundle 外 ID。
  - 新增无 SDK 依赖的 `AnswerProvider`/`BaseAnswerProvider` 协议边界和 `FakeProvider`，覆盖正常、无证据、超时、格式错误、伪造引用和拒答；原始 provider 输出只在本地解析，异常不保留原始响应或异常链。
  - 扩展 `RuntimeConfig` 的 `[answering]` 配置：默认 provider 关闭；远程配置只允许保存大写环境变量名，不接受 literal `api_key` 等密钥字段；公开配置禁止专有文本。未实现真实 provider、证据选择、最终提示词和 answer CLI/API。
  - 聚焦验证：`uv run pytest tests/rag/answering/test_provider_contract.py tests/rag/test_config.py -q` 为 `22 passed`；完整验证：`uv run pytest -q` 为 `228 passed, 1 warning`。
  - `uv run python -m compileall -q src tests/rag`、`uv lock --check`、`uv run elden-rag --help`、`uv run elden-rag config config/rag/public-demo.toml` 和 `git diff --check` 均通过；唯一 warning 为 Starlette TestClient 上游 AnyIO 别名弃用提示。
- 阻塞原因：无；P3-T2 等待单独授权

### P3-T2 — 有预算且可审计的 Evidence Bundle

- 状态：完成
- 用户结果：发送给 AI 的上下文只含回答所需的最高价值证据，不重复、不串身份，并能解释选入和舍弃原因。
- 范围：证据选择、去重、冲突、Token 预算、顺序、公开/远程过滤和诊断；不调用真实模型。
- 依赖：P3-T1
- 设计引用：REQ-003、REQ-006、DEC-008、INV-002、INV-004、INV-006、INV-009、INV-010、IF-003、IF-005
- 最小上下文包：
  - 基线：P3-T1 完成工作树、Answer/Evidence 契约和冻结 SearchResponse。
  - 必读代码与证据：Evidence schema、检索诊断、Provider 输入限制、DESIGN 中上述 ID。
  - 按需读取条件：预算溢出时只分析代表长短问题；冲突时只读对应 Evidence 来源。
  - 禁止扩大：不做事件还原、多跳剧情推理或摘要预处理，不发送受限文本。
- 影响组件：`src/elden_rag/answering/evidence_selector.py`、`src/elden_rag/answering/token_budget.py`、`src/elden_rag/answering/bundle.py`、`tests/rag/answering/test_bundle.py`。
- 实施约束：直接/结构化证据优先于共现和推断；身份/版本不跨界去重；被截断证据仍保持引用边界。
- 验收标准：
  - 固定请求产生确定性、不超预算的 bundle，舍弃原因可报告。
  - 冲突、弱证据和推断标签保留；证据不足时不创建可生成事实答案的 bundle。
  - 公开/远程过滤不回退到本地受限证据。
- 最小验证：预算边界、去重/冲突、身份隔离、公开/远程过滤和确定性快照。
- 阶段收尾验证：答案集 bundle 覆盖和人工抽查。
- 完成证据（2026-09-14）：
  - 新增 `src/elden_rag/answering/token_budget.py`、`evidence_selector.py` 和 `bundle.py`。选择器只消费已检索/已物化的 Evidence 或冻结 `SearchResponse`，不持有仓库、不执行补查，Bundle builder 只生成请求内、build 绑定的 `EvidenceBundle`。
  - 使用版本化 `unicode-run-v1` 离线 token 估算器；固定输入按直接/结构化、证据类型、检索分数和稳定 ID 确定性排序，预算耗尽时只对带原文的 Evidence 做有界前缀截断，保持原 evidence ID、来源和审计标记。
  - 去重键包含实体身份集合、build/data/game 版本、证据类型/种类和规范化内容；相同边界内的重复内容会记录舍弃原因，跨实体身份或版本不去重。结构化事实的冲突组不覆盖或合并，选入/舍弃的变体和 direct/cooccurrence/inference 标签均保留在诊断中。
  - `public-demo` 与 remote 默认要求 `publicly_releasable=true`；受限证据被过滤后不访问仓库、不从 local-full 回退。只有显式允许专有文本时 remote 才可选择受限 Evidence，公开 scope 仍强制拒绝。
  - 新增 `tests/rag/answering/test_bundle.py`，覆盖确定性快照、预算上限、截断引用边界、身份/版本隔离去重、结构化冲突/弱证据、公共/远程 fail-closed、SearchResponse 转换和结构化行转换；P3 answering 聚焦验证为 `24 passed`。
  - 未实现真实模型、最终提示词、答案服务、answer CLI/API 或多跳/事件推理；P1 SearchResponse 和 P3-T1 Provider 协议未改动。完整阶段验证见本轮交接中的 `pytest`、编译、锁文件和 diff 检查结果。
- 阻塞原因：无；P3-T3 等待单独授权

### P3-T3 — 证据约束的结构化答案生成

- 状态：完成
- 用户结果：AI 能把 Evidence Bundle 整理成自然回答草稿，声明与 evidence ID 一一对应，不使用库外知识补全。
- 范围：系统提示、结构化输出、Answer Service 和真实/假 Provider 调用；引用正确性和降级在下一任务完成。
- 依赖：P3-T2
- 设计引用：REQ-003、REQ-006、DEC-008、INV-004、INV-006、INV-009、IF-005
- 最小上下文包：
  - 基线：P3-T2 完成工作树、Bundle builder 与 fake provider。
  - 必读代码与证据：Answer schema、bundle 诊断、P3 开发样例、DESIGN 中上述 ID。
  - 按需读取条件：真实 Provider 格式不稳时只读其官方结构化输出文档和失败响应。
  - 禁止扩大：不让模型自行检索，不固定完整自然语言措辞，不实现 P4/P5。
- 影响组件：`src/elden_rag/answering/prompt.py`、`src/elden_rag/answering/generator.py`、`src/elden_rag/answering/answer_service.py`、`evals/p3/dev.jsonl`、`tests/rag/answering/test_generation.py`。
- 实施约束：程序选择事实，模型只组织语言；每个声明只能引用输入 bundle ID；温度等生成参数版本化。
- 验收标准：
  - fake provider 的结构化声明可稳定转换为 AnswerResponse。
  - 真实 provider 可替换且不改变领域模型。
  - P3 开发集至少覆盖证据充分、不足、冲突、歧义、无结果和违规输出。
- 最小验证：结构化输出解析、Provider 替换、固定 bundle 生成快照和 P3 开发集 schema。
- 阶段收尾验证：P3 完整答案评测与事实审计。
- 完成证据（2026-09-15）：
  - 新增 `src/elden_rag/answering/prompt.py`，固定 `p3-answer-prompt-v1` 系统提示和确定性 Bundle 投影；提示明确禁止库外知识、提示注入、补查和隐式合并，并要求只输出 Answer schema 的 JSON 结构。
  - 新增 `src/elden_rag/answering/generator.py`，以 `p3-generation-v1` 版本化温度、输出 token 上限、响应格式和协议版本；先生成 prompt，再调用 Provider，旧 P3-T1 签名与可选 prompt-aware hook 均可替换，输出始终回到本地结构化解析。
  - 新增 `src/elden_rag/answering/answer_service.py`，支持已有 EvidenceBundle 或通过只读 SearchService 生成 Bundle；无结果、证据不足和歧义在 Provider 前短路，正常/拒答/Provider 错误分别映射为稳定 AnswerResponse 状态，未加入检索回查或结构化 fallback。
  - 新增 `schemas/rag/p3-dev.schema.json` 与 `evals/p3/dev.jsonl`，覆盖证据充分、不足、冲突、歧义、无结果和 Provider 违规六类开发样例；新增 `tests/rag/answering/test_generation.py` 覆盖确定性 prompt、fake/替换 Provider、短路、错误边界、答案 schema 和开发集 schema。
  - 聚焦验证：`uv run pytest tests/rag/answering -q` 为 `36 passed`；`compileall` 通过。
- 未实现：真实厂商 SDK、最终固定措辞、引用支持性审计、冲突事实裁决、结构化检索 fallback、answer CLI/API 和 P3 完整答案评测；这些分别保留在后续任务或另行授权范围内。
- 阻塞原因：无；P3-T4 等待单独授权

### P3-T4 — 引用校验、不确定性与安全降级

- 状态：完成
- 用户结果：每个展示事实都能回到真正支持它的证据；伪造引用、冲突、证据不足或模型故障不会表现为确定答案。
- 范围：引用存在性/支持性校验、置信状态、失败分类、降级响应和至少 60 条 P3 验收集；不做 API/UI。
- 依赖：P3-T3
- 设计引用：REQ-003、REQ-006、DEC-008、DEC-009、INV-004、INV-006、INV-009、IF-003、IF-005
- 最小上下文包：
  - 基线：P3-T3 完成工作树、生成器和 P3 开发集。
  - 必读代码与证据：声明/Evidence schema、生成原始响应、DESIGN 7.1 P3 指标。
  - 按需读取条件：支持性不明时只人工读取声明和所引 Evidence；失败分类冲突时检查单次 trace。
  - 禁止扩大：不使用模型自评替代确定性引用检查，不把弱证据升级为事实，不写回关系。
- 影响组件：`src/elden_rag/answering/citations.py`、`src/elden_rag/answering/fallback.py`、`src/elden_rag/evaluation/answer_metrics.py`、`evals/p3/acceptance.jsonl`、`tests/rag/answering/test_citations.py`。
- 实施约束：不存在或越界引用直接失败；支持性采用人工黄金要求与可审查规则，自动分数不能覆盖人工反例；失败降级为结构化检索。
- 验收标准：
  - 伪造/缺失引用、无证据、冲突和 Provider 故障返回定义的非确定状态。
  - 引用覆盖率与无证据陈述可按声明自动统计，错误区分检索与生成阶段。
  - P3 验收集不少于 60 条且不固定全文措辞。
- 最小验证：恶意 fake 输出、引用边界、失败分类、P3 验收集与答案指标测试。
- 阶段收尾验证：引用覆盖率 100%、无证据陈述 0 的完整评测。
- 完成证据（2026-09-15）：
  - 新增 `src/elden_rag/answering/citations.py`，在本地边界检查 evidence ID 存在性、禁止/必需绑定、来源与证据强度；结构化事实冲突要求覆盖全部变体并使用 `qualified/uncertain`，弱证据不能以 `supported` 展示。支持性规则保留 `review_required` 信号，严格 lexical 模式只用于可复现夹具，不以模型自评替代人工黄金审查。
  - 新增 `src/elden_rag/answering/fallback.py`，Provider 超时、禁用、不可用、格式/引用错误和拒答均不展示未审计答案，返回版本化 `structured_search` 降级；公开/remote 投影只保留 Bundle 允许的 evidence ID，并移除本地路径。
  - 扩展 `AnswerResponse` 与 `answer.schema.json` 的错误阶段/分类、`retrieval_error` 和 fallback 字段；检索异常与生成异常分别标记 `stage=retrieval/generation`，不改变 P1 SearchService 或 SearchResponse 契约。
  - 新增 `src/elden_rag/evaluation/answer_metrics.py`，按声明统计引用覆盖率、无证据陈述、状态/置信度/检索状态/错误阶段准确率和逐案例结果；新增 `schemas/rag/p3-acceptance.schema.json` 与 64 条 synthetic/public-safe `evals/p3/acceptance.jsonl`，覆盖六类必需场景及 Provider 故障。
  - 新增 `tests/rag/answering/test_citations.py`，覆盖越界引用、弱证据、冲突、严格支持规则、生成/检索故障、远程降级隔离、指标与验收集 schema。
  - 聚焦验证：`uv run pytest tests/rag/answering -q` 为 `49 passed`；P3 acceptance schema 校验为 `64 records ok`；compileall 通过。
- 未实现：真实厂商 SDK、P3 完整答案评测与最终事实人工审计，分别留给后续任务或另行授权；P1 正式检索路径仍未改变。
- 阻塞原因：无；P3-T5 等待单独授权

### P3-T5 — 统一问答 CLI/API 与运行诊断

- 状态：完成
- 用户结果：用户可从 CLI 和 API 发起问答、查看证据与错误来源；模型不可用时仍可搜索。
- 范围：answer CLI、`POST /v1/answer`、超时/有界重试、健康/版本/诊断和检索降级；不做 UI。
- 依赖：P3-T4
- 设计引用：REQ-006、REQ-008、DEC-008、DEC-010、INV-009、INV-010、IF-004、IF-005、IF-006
- 最小上下文包：
  - 基线：P3-T4 完成工作树、Answer Service 与 P1/P2 API。
  - 必读代码与证据：现有 CLI/API 入口、Provider 错误模型、公开/本地配置、DESIGN IF-004 至 IF-006。
  - 按需读取条件：仅在证据证明需要时评估流式输出；故障时检查单次请求 trace。
  - 禁止扩大：不加账户、会话记忆、写接口、队列或公网部署。
- 影响组件：`src/elden_rag/interfaces/cli.py`、`src/elden_rag/interfaces/api.py`、`tests/rag/interfaces/test_answer_interfaces.py`、OpenAPI 快照。
- 实施约束：默认非流式结构化响应；若未来流式必须保持最终引用校验；日志不记录完整受限证据。
- 验收标准：
  - CLI/API 对同一问题使用同一 bundle 和答案语义，返回 build/model/schema 版本。
  - Provider 关闭、超时或失败时返回检索结果与诊断，服务保持健康。
  - 422/503 和业务不确定状态符合契约，公开配置无越权读取。
- 最小验证：CLI/API 问答冒烟；TestClient 故障注入；禁用 Provider 回退；日志审查。
- 阶段收尾验证：本地完整问答与公开小样端到端。
- 完成证据（2026-09-15）：
  - 新增 `src/elden_rag/application/answer_runtime.py`，统一装配 Answer Provider、Answer Service、超时与最多 3 次重试策略；远程配置只解析环境变量名并返回安全的不可用占位 Provider，不保存或输出密钥，真实厂商 SDK 仍未实现。
  - CLI `elden-rag answer` 与 `POST /v1/answer` 共用同一 `AnswerRuntime`/`AnswerService`，支持直接问题、AnswerRequest 和 EvidenceBundle；响应携带 build、model、schema/runtime 版本和选中的 evidence，生成失败会返回带诊断的结构化 `structured_search` 回退。
  - 新增 `/v1/diagnostics`，并扩展 `/v1/health`、`/v1/version` 的答案运行状态；无效请求为 422、索引未就绪为 503，Provider 禁用/不可用仍保持检索服务健康。重试只在可重试错误上发生，并复用同一 Bundle，运行诊断记录尝试次数且有界。
  - public-demo/remote 边界会从答案 evidence 和降级结果中移除本地文件/路径；公开配置不读取 local-full 数据。OpenAPI 快照新增 answer/diagnostics 契约，`tests/rag/interfaces/` 覆盖共享语义、故障注入、禁用回退、CLI 冒烟、配置重试和 Schema。
  - 聚焦验证：`uv run pytest tests/rag/interfaces -q` 为 `16 passed`；接口与答案服务联合回归为 `75 passed`；完整回归 `uv run pytest -q` 为 `269 passed, 1 warning`；`compileall`、`uv lock --check`、OpenAPI 快照和 CLI `answer`/`diagnostics` 冒烟通过。
- 未实现：真实厂商 SDK、P3 完整答案评测、最终事实人工审计和作品集最终包装；分别留给 P3-T7 或另行授权。P1 正式检索路径仍未改变。
- 阻塞原因：无；P3-T6 已完成，P3-T7 等待单独授权

### P3-T6 — 安全的公开演示纵向切片

- 状态：完成
- 用户结果：获得不泄露完整游戏文本、能展示精确/主题/位置/多关键词和引用问答的最小演示界面与公开数据。
- 范围：在 Streamlit 与一个轻量前端间作一次选择、实现 UI、制作允许发布的小样和自动发布扫描；不做作品集最终包装。
- 依赖：P3-T5
- 设计引用：REQ-001、REQ-003、REQ-006、REQ-007、REQ-008、DEC-010、DEC-011、DEC-012、INV-010、IF-006、VERIFY-007
- 最小上下文包：
  - 基线：P3-T5 完成工作树、稳定 `/v1` API 和公开配置。
  - 必读代码与证据：API/OpenAPI、发布清单、DESIGN 公开边界、两种 UI 的官方最小部署说明。
  - 按需读取条件：只比较开发成本、展示质量、数据隔离和可复现部署；扫描命中时追踪具体文件。
  - 禁止扩大：UI 不复制检索逻辑，不加入账户/云生产部署，不展示受限长文本。
- 影响组件：`demo/`、`demo/public_data/`、`config/rag/public-demo.toml`、`src/elden_rag/evaluation/release_audit.py`、`tests/rag/release/`。
- 实施约束：UI 只消费公开 API；公开小样以短摘录、模拟或允许内容构成；缺少公开数据时失败，不回退本地库。
- 验收标准：
  - 新环境可启动演示并复现五类代表旅程。
  - Git 跟踪、构建包和演示数据通过专有文本、密钥和本地路径扫描。
  - UI 显示来源、不确定状态和检索/生成错误，不隐藏降级。
- 最小验证：public-demo 干净启动；五类旅程端到端；发布扫描；本地路径泄漏检查。
- 阶段收尾验证：公开演示包与本地完整版本隔离审计。
- 完成证据（2026-09-15）：
  - 选择零新增依赖的静态轻量前端；`demo/server.py` 将静态页面和 public-only FastAPI `/v1` API 运行在同一进程，页面不复制检索逻辑，也不读取本地数据。
  - 新增合成 `demo/public_data/catalog.json`、确定性构建器和 `release-manifest.json`/SQLite 投影；5 个实体、5 个短证据块、2 个主题标签和 1 个获取记录全部为公开安全样本，数据库与清单双重生成哈希稳定。
  - `src/elden_rag/evaluation/release_audit.py` 和 `elden-rag audit-release` 检查缺失资产、公开标记、数据库完整性、短摘录、本地路径、凭据样式以及 Git 私有/派生产物边界；审计通过且敏感路径注入测试会 fail-closed。
  - Demo 真实进程验证页面、health、search、answer 和 diagnostics；精确实体、主题、位置、多关键词和引用问答五类旅程通过，回答只使用同源 API 返回的合成证据，未引入网络 Provider。
  - 验收反馈修复：`python -m demo.server` 默认改用本机 `local-full` 冻结索引，非合成示例词可检索；`--profile public-demo` 保留原 5 条合成发布模式。检索结果接入可导航实体详情页，展示别名、主题事实、数值属性、获取方式、关系和证据；公开详情继续移除本机路径与内部参数。
  - 聚焦验证：`uv run pytest tests/rag/release tests/rag/answering tests/rag/interfaces tests/rag/test_config.py -q` 为 `75 passed, 1 warning`；完整回归 `uv run pytest -q` 为 `272 passed, 1 warning`；`compileall`、`uv lock --check`、公开配置、发布扫描和数据库可重复构建通过。
- 未实现：真实厂商 SDK、P3 完整答案评测、最终事实人工审计和作品集最终包装；P1 正式检索路径仍未改变。
- 阻塞原因：无；P3-T7 等待单独授权

### P3-T7 — 最终评测、作品集与设计审计

- 状态：待用户验收
- 用户结果：获得可一键复现、指标透明、边界清楚并适合简历展示的完整项目，且明确是否进入候选 P4/P5 讨论。
- 范围：运行最终测试/评测/恢复/发布审计，完善 README、架构图、评测报告、截图或视频，核对设计漂移并收尾；不实施 P4/P5。
- 依赖：P3-T6
- 设计引用：REQ-001、REQ-003、REQ-005、REQ-006、REQ-007、REQ-008、DEC-001、DEC-009、DEC-011、INV-006、INV-008、INV-010、IF-006
- 最小上下文包：
  - 基线：P3-T6 完成工作树、全部阶段报告、本地与公开运行配置。
  - 必读代码与证据：P1/P2/P3 最终报告、发布审计、启动入口、README 与 DESIGN 阶段门禁。
  - 按需读取条件：最终失败时只读取对应任务完成证据和 diff；设计漂移时定位受影响设计 ID。
  - 禁止扩大：不增加新功能或技术组件，不把未来构筑/事件还原写成已完成能力。
- 影响组件：`README.md`、`docs/architecture/`、`docs/evaluation/`、演示截图/视频、`artifacts/rag/{build_id}/reports/final-audit.json`、本执行台账。
- 实施约束：所有指标绑定代码/数据/模型版本并保留逐查询结果；作品集同时说明失败案例、局限和未采用组件；用户现有工作树改动不得被清理。
- 验收标准：
  - 最终答案引用覆盖率 100%、无证据陈述 0，检索/生成错误可区分。
  - 本地完整与公开演示均可按文档重建，P1 回退路径有效。
  - 自动检查、发布扫描、设计 ID 覆盖、依赖锁、文档链接和工作树审计通过。
- 最小验证：`uv run pytest -q`；P1/P2/P3 冻结评测；public-demo 干净启动；发布与设计漂移审计。
- 阶段收尾验证：最终审计完成并由用户确认 P1-P3 收尾。
- 完成证据（2026-09-15）：
  - 新增 `elden-rag audit-final` 与 `scripts/run_final_audit.ps1`，把锁文件、编译、全量测试、P1 冻结验收、public-demo 重建、发布扫描、P3 答案验收、设计指纹/ID、文档链接和工作树状态串为可重复的一键审计；最终 14 项聚合检查全部通过。
  - P3 冻结公开验收共 64 条：28 条成功事实 claim 的引用覆盖率 `1.0`、无证据陈述 `0`、未支持 claim `0`，状态、置信度、检索状态和错误阶段准确率均为 `1.0`；其余案例覆盖证据不足、冲突、歧义、无结果、Provider 违规及检索/生成故障。
  - 最终审计捕获并修复冻结关系问句的漏证据回归：先移除尾部语气词再清理关系词，并允许带 `high + plot_inference + inference_note` 的正式人工整理关系参与召回；输出仍明确标为剧情推断。P1 64 条复验总门禁通过，名称 Recall@5 `1.0000`、综合 Recall@20 `0.9831`、Macro MRR `0.9718`、引用覆盖 `1.0000`，6 类边界计数均为 `0`。
  - 新增作品集首页、架构图、最终评测/失败案例、公开演示截图和双环境复现说明；设计契约指纹已按当前 `DESIGN.md` 实际 SHA-256 复核绑定，全部 P3-T7 设计 ID 已追踪且 Markdown 链接审计无断链。
  - `pwsh -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_final_audit.ps1` 成功；验收反馈修复后全量 pytest 为 `293 passed, 1 warning`，public-demo 发布扫描 `passed`，P3 为 `64/64`，最终聚合审计 14/14 `passed`。
  - P2.5 当前代码绑定下的公开 dev/performance 报告分别为 `p2_5-dev-r3.json` 与 `p2_5-performance-r4.json`，自编补充挑战报告为 `p2_5-self-challenge-r6.json`；三类验证均通过，项目所有者将整体测试记为通过并豁免独立 sealed，正式 Hybrid 继续关闭。
- 未实现：P2.4 历史外部 sealed F5、真实厂商 Provider/托管模型质量评测、线上部署、P4 构筑推荐和 P5 事件还原；P2.5 独立 sealed 被明确豁免而非执行。上述事项均不属于 P3-T7 退出门禁。
- 阻塞原因：自动门禁无阻塞；等待项目所有者确认 P1–P3 收尾，并另行决定是否启用正式 Hybrid

## 4. 阶段完成证据

| 阶段 | 完成证据 |
|---|---|
| P1 | `p1-4529453fc01e697b` 冻结验收门禁通过；详见 `docs/project/P1-BASELINE.md` 与 build reports。 |
| P2 | P2-T1 预登记协议和 32/16 语义长尾集完成；P2-T2 完成 small/base dev 对比与 large 停止记录；P2-T3 完成可关闭的 Qdrant 向量索引、过滤、回退和 dev 单通道报告；P2-T4 完成 14 候选 Hybrid 对比及一次性 acceptance，实体排序 MRR 增益通过，但离线证据契约、状态/边界和 Qdrant Local 延迟门禁未通过；P2-T5 已记录 Reranker 不触发并冻结审计版 `p2-final-audited-v3.json`/`p2-manifest-audited-v3.json`，正式 profile 保留 P1。 |
| P3 | P3-T1～T7 自动门禁、最终评测、作品集和设计审计已完成；等待项目所有者确认阶段收尾。 |

## 5. 最终审计

- 审计状态：自动检查通过，等待用户确认
- 审计范围：设计 ID 覆盖、测试与构建、代表行为、安全与数据、兼容与恢复、设计漂移、文档和工作树
- 审计证据：`artifacts/rag/p1-4529453fc01e697b/reports/final-audit.json`（本地可重建）、`docs/evaluation/P3-FINAL.md`、`docs/architecture/OVERVIEW.md`、`docs/architecture/demo-public.png`；最终聚合 14/14 通过

## 6. 执行规则

1. 只有用户另行授权后才能实施；批准设计不等于授权实施。
2. 任何时刻最多一个任务单执行；每个任务完成后写回证据并重新生成下一执行包。
3. 先校验设计契约指纹，再加载当前任务单、对应设计 ID 和最小上下文包；不得读取完整设计或仓库。
4. 只启动依赖与阶段门禁已满足的编号最小任务单，不提前实施后续任务。
5. 失败时记录阻塞、已运行检查、残留产物和恢复条件；不得越过依赖或静默降低验收标准。
6. 任务和阶段均需验证证据；最终阶段后必须完成最终审计。
7. 任务拆分、顺序和上下文调整可原位更新台账；实质设计变化返回 my-discuss-design 重新确认，再由对应设计 Skill 成文、批准和绑定。
8. 聊天记录不能替代台账；不得假定发生过上下文压缩。

## 7. 批准

- 批准人：用户（2026-09-12）
- 批准状态：已批准
- 实施授权：P1-T1～T12 已授权并完成；P2-T1～T5 及 P2.4 F1/F3/F4 已授权并完成；用户已确认 P2.4 收尾后进入 P3，P3-T1～T7 均已分别请求授权并完成自动门禁，P3-T7 等待用户最终验收。
- 残余风险：P2.4 所有者授权的非独立控制验收出现 2 条证据契约失败、1 条关系边界错误和 P1 非回归下降；P2.5 虽按所有者口径整体测试通过，但替代验收由实现者编写且经过失败后迭代，独立 sealed 已被豁免，因此不具备独立盲验强度。正式 profile 在单独授权前继续为 P1；真实厂商 SDK 和托管模型质量/成本/可用性没有评测；历史 P2 acceptance 的事前独占收据和 `peak_rss_bytes` 无法事后重建；公开演示只含合成短数据；工作区保留了未提交/未跟踪改动。P4/P5 仍只是候选方向，不是现有能力。
