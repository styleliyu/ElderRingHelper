# P9 角色支线流程数据化执行台账

- 执行状态：P5 审计完成，交付阻塞
- 设计文档：`DESIGN.md`
- 设计契约指纹：sha256:5f5671f383a401a0974c0026429a0a30e75f5bc1a423dcdc101f4291e5d91f1e
- 治理级别：严格
- 最后更新：2026-09-20

## 1. 执行快照

- 当前阶段：P5（审计完成，交付阻塞）
- 当前任务单：P5-T1（已完成，结论为阻塞）
- 下一任务单：无；需先修订设计或新增修复任务单
- 阻塞项：最终全量投影没有任何 `exclusive/optional/failure` 显式转移，基础分支代表旅程不能通过；现有开关只关闭支线搜索，详情 API/UI 默认 section 集仍包含 `questline`，不能满足关闭功能后恢复旧 section 集的回滚契约。
- 最近完成：P5-T1（全量验证、代表旅程、确定性、许可/发布边界、回滚与最终审计）
- 最近验证：RAG 专项 418 passed，全套 Python 478 passed，前端 91 passed；来源 18 文件、release audit、detail audit、compileall、确定性双构建和 diff-check 通过。真实详情构建为 41/43/404/404/0/475，固定“圣人桥”暖查询中位 33.435 ms。发布扫描覆盖 53 个待提交文件，未发现数据库/游戏转储、大文件、绝对本地路径、凭据、外部整表或已跟踪 artifact。代表旅程中基础直线、DLC partial、无数据和关闭搜索通过；基础分支与完整关闭/回滚失败，故不得交付。

## 2. 阶段门禁

| 阶段 | 稳定成果 | 进入条件 | 退出门禁 | 状态 |
|---|---|---|---|---|
| P1 | 固定许可来源、规范支线模型、来源清单和代表骨架数据可确定性构建。 | 设计获批并另行授权实施；基线与来源可读。 | 许可证、schema、稳定 ID、来源完整性、基础/DLC/分支代表夹具和重复构建通过。 | 已完成 |
| P2 | 本地游戏脚本可用时，阶段能绑定精确对话、说话者、条件和状态变化；不可用项有明确覆盖报告。 | P1 完成；本地源探测范围和授权边界已锁定。 | VERIFY-002/003 有结论；基础分支任务和 DLC 任务样例通过脚本追溯；猜测映射负例被拒绝。 | 已完成（降级：脚本样例保持 unknown） |
| P3 | 41 条流程骨架完成实体、地点、奖励与分支规范化，覆盖/冲突/缺口可审计。 | P1 完成；P2 可部分并入但不要求所有脚本证据已覆盖。 | 所有源记录有确定结果；端点、奖励、分支、DLC 与证据等级审计通过。 | 已完成（脚本覆盖降级并明确审计） |
| P4 | 支线数据以加法表、只读接口、检索投影和角色详情区块提供，并保持旧行为可回滚。 | P2、P3 完成；构建/详情兼容基线可用。 | API 状态矩阵、搜索质量/性能、详情 UI、profile 隔离、旧契约与回滚门禁通过；VERIFY-004 关闭。 | 实现完成；P5 复审发现完整关闭/回滚门禁缺口 |
| P5 | 全量质量报告、代表用户旅程和最终发布审计形成闭环。 | P4 完成。 | 全量测试、构建、发布边界、确定性、许可证、代表流程与工作树审计通过。 | 审计完成（交付阻塞） |

## 3. 任务单

### P1-T1 — 固定可用来源与许可证门禁

- 状态：已完成
- 用户结果：项目只从可合法使用、可重建的固定来源生成支线骨架，来源升级和禁用都有明确记录。
- 范围：固定 QuestPath-Lang 与 `er-quest-tracker` 修订版，保存来源清单、许可证/归属、文件哈希、字段计数和用途限制；只记录 SaveForge、`er-save-manager` 与无许可证项目的“仅交叉检查/禁止导入”规则，不复制其数据。
- 依赖：无
- 设计引用：REQ-002、REQ-004、REQ-006、DEC-003、DEC-004、INV-001、INV-002、MIG-002
- 最小上下文包：
  - 基线：提交 `d0f7a46523cd205a58ff1ebfc211ce6db96a4ba7`；实施前重新确认工作树并保留用户改动。
  - 必读代码与证据：`data/sources/detail-structured/README.md`、现有 source manifest 模式、DESIGN.md 中 FACT-006 至 FACT-008 的直接来源。
  - 按需读取条件：许可证文本与仓库元数据冲突时只读取该项目根许可证、包元数据和目标数据文件历史；计数漂移时只比较固定修订版与调查快照。
  - 禁止扩大：不下载游戏资产，不克隆或导入 SaveForge/`er-save-manager` 数据表，不遍历无关攻略/Wiki/视频。
- 影响组件：支线来源清单、许可证审计、构建输入配置及对应测试。
- 实施约束：网络只用于显式来源同步；固定 commit 和 SHA-256，不跟随分支；许可证不清即拒绝导入；不新增运行时联网。
- 验收标准：
  - 两个允许来源均有固定修订版、许可证、归属、文件清单、哈希和实测字段计数。
  - 禁止来源无法被误配置成构建输入；修改来源内容但不更新清单时构建失败。
  - 来源清单不含本地绝对路径、密钥或原始游戏数据。
- 最小验证：运行来源清单 schema、哈希、许可证 allowlist/denylist 和漂移夹具测试。
- 阶段收尾验证：与 P1-T2、P1-T3 一并运行 P1 schema、来源、代表构建和确定性门禁。
- 完成证据：固定 QuestPath-Lang 8d48f8d8c7f7d392ed186848e65ee5e7165ee266 与 er-quest-tracker a9d8542e5ae1625c29469ffe1bd789bb0209b446；新增 config/quest_sources.json、JSON Schema、MIT 许可证快照、离线校验器及负例测试。uv run python scripts/validate_quest_sources.py：2 个导入源、2 个 reference-only 源、18 个文件核验通过；uv run pytest tests/test_quest_sources.py -q：7 passed；compileall 与 git diff --check 通过。SaveForge GPL-3.0-only 和 er-save-manager source-available 均被门禁为 forbidden，仅可人工交叉检查。
- 阻塞原因：无

### P1-T2 — 建立支线领域模型与稳定 ID 契约

- 状态：已完成
- 用户结果：直线、可选、互斥、失败和终止流程都能由同一结构表达，且每个字段可追溯来源与证据等级。
- 范围：新增 `Questline`、`QuestStage`、类型化条件/状态变化/奖励引用、`QuestTransition`、`QuestDialogueLink` 及对应 P0 schema；不实现外部源全量导入、SQLite 或 UI。
- 依赖：P1-T1
- 设计引用：REQ-001、REQ-002、REQ-004、DEC-001、DEC-002、INV-001、INV-003、INV-004、INV-005、INV-006、IF-001、IF-002
- 最小上下文包：
  - 基线：P1-T1 已固定的字段清单和许可边界。
  - 必读代码与证据：`src/elden_rag/domain/p0.py`、`schemas/p0.schema.json`、`src/elden_rag/ingest/p0_adapter.py` 及其目标测试。
  - 按需读取条件：只有现有 `SourceRef` 无法表达字段级证据时读取来源领域模型；只有现有稳定 ID 规范冲突时读取对应生成函数。
  - 禁止扩大：不读取详情 UI、检索排序、全部历史或外部旗标表。
- 影响组件：P0 领域模型、JSON schema、adapter、校验器、模型测试。
- 实施约束：保持 `P0Snapshot` 加法兼容；证据等级与断言类型分离；名称歧义不能生成实体 ID；分支必须是显式边。
- 验收标准：
  - 基础直线、互斥/失败、DLC、缺失脚本证据和同一对话多阶段五组夹具均可表达。
  - 悬空端点、无来源字段、非法证据升级、无效分支类型和重复稳定 ID 被拒绝。
  - 旧 P0 夹具不增加必填输入即可继续加载。
- 最小验证：运行新增领域/schema/adapter 单测和既有 `tests/rag/ingest/test_p0_adapter.py`。
- 阶段收尾验证：与 P1-T1、P1-T3 一并运行 P1 schema、来源、代表构建和确定性门禁。
- 完成证据：新增 Questline、QuestStage、QuestCondition、QuestStateChange、QuestRewardRef、QuestTransition、QuestDialogueLink 与字段级 QuestFieldEvidence；稳定 ID、guide/game_script/reviewed_derivation/unknown 分层、脚本事实/说话者门禁、显式 normal/optional/exclusive/failure/terminal 分支、来源绑定和端点完整性均由 Pydantic 与 P0Adapter 校验。P0 JSON Schema 增加对应定义，四类 JSONL 为可选加法输入，旧 fixture/全量 P0 可省略。uv run pytest tests/rag/ingest -q：43 passed；compileall 与 git diff --check 通过。
- 阻塞原因：无

### P1-T3 — 生成代表流程骨架并通过 P1 门禁

- 状态：已完成
- 用户结果：至少一个基础直线任务、一个基础分支任务和一个 DLC 任务能从固定来源重复生成规范流程骨架。
- 范围：实现 QuestPath-Lang 转换器和 `er-quest-tracker` 有界补充适配器，生成代表 `questlines`/`quest_stages`/`quest_transitions`；不做脚本级旗标或说话者绑定，不全量发布 41 条流程。
- 依赖：P1-T2
- 设计引用：REQ-001、REQ-002、REQ-004、REQ-006、DEC-001、DEC-003、INV-001、INV-003、INV-005、IF-001、MIG-002
- 最小上下文包：
  - 基线：P1-T2 模型与 P1-T1 固定来源。
  - 必读代码与证据：新支线模型/校验器、两个允许来源中的字段定义与各一个代表记录、`scripts/build_p0_knowledge.py` 的确定性输出模式。
  - 按需读取条件：字段冲突时读取该字段在两个固定来源的原始代表记录；稳定 ID 碰撞时读取现有 ID 生成约定。
  - 禁止扩大：不解析 `TalkESD`/EMEVD，不修改 SQLite、检索或 UI，不根据来源文本猜测旗标。
- 影响组件：支线转换器、P0 构建脚本、质量报告、代表夹具和测试。
- 实施约束：攻略字段一律标记 `guide`；来源冲突并列报告，不静默覆盖；相同输入必须稳定排序和稳定 ID。
- 验收标准：
  - 三类代表流程生成合法、可遍历且带字段级来源的规范记录。
  - 同一输入两次构建的文件哈希、计数、ID 和报告一致。
  - P1-T1/T2 的许可证、悬空、分支和旧 P0 回归全部通过。
- 最小验证：运行三个代表来源夹具、重复构建和 P0 旧输入兼容测试。
- 阶段收尾验证：运行 P1 全部目标测试、`uv run python scripts/validate_p0_knowledge.py` 和两次代表构建比较。
- 完成证据：实现 config/quest_representatives.json、QuestPath/er-quest-tracker 只读转换器与 build_quest_skeletons.py；代表覆盖勒缇娜基础主线、米莉森基础互斥分支、龙飨女巫 DLC 分支。真实固定源构建生成 3 questlines、22 stages、27 transitions、0 dialogue links，tracker 补充 2 rewards/1 failure condition；所有攻略字段为 guide/reviewed_derivation，game_script=0、speaker unavailable 明示。两次构建逐文件 SHA-256 一致，build_fingerprint=sha256:cd9143a5b2b27ea3a09a69618e47f3a415ca5b6f6210dec049871af107b9a81b。validate_quest_sources 18 文件通过；validate_p0_knowledge valid/deterministic；uv run pytest -q：444 passed、1 个既有依赖弃用警告；git diff --check 与发布边界扫描通过。
- 阻塞原因：无

### P2-T1 — 验证本地脚本输入与只读解析路径

- 状态：已完成
- 用户结果：明确知道本机能否从合法本地输入解析对话树和事件状态；缺失能力不会被伪装成已验证流程。
- 范围：在明确的数据根和仓库已有工具中探测 `TalkESD`、EMEVD/事件脚本、参数定义和解析能力，记录版本/哈希/缺口；若可用，建立最小只读适配接口；不下载游戏资产、不引入生产依赖。
- 依赖：P1 阶段门禁
- 设计引用：REQ-003、REQ-006、DEC-004、INV-002、INV-003
- 最小上下文包：
  - 基线：P1 已完成模型；当前本地数据根配置和源清单。
  - 必读代码与证据：`data/sources/detail-structured/source_manifest.json`、仓库现有本地参数读取入口、支线条件/对话接口。
  - 按需读取条件：发现明确的脚本文件或仓库工具时只读取其格式说明、调用入口和一个小样例；需要新依赖时停止并提交必要性/许可证/回滚影响。
  - 禁止扩大：不扫描整个用户目录，不联网下载专有文件，不绕过加密，不读取 SaveForge/`er-save-manager` 数据作为输入。
- 影响组件：本地源探测、可选脚本适配器、来源报告和测试。
- 实施约束：只读、显式路径、哈希记录；缺失时输出 `unavailable`/`partial`，不得阻塞攻略骨架后续工作。
- 验收标准：
  - VERIFY-002 有可重复的“可用/不可用/部分可用”结论和证据。
  - 可用路径只读取授权本地数据；不可用路径仍产生确定的覆盖报告。
  - 无本地输入时 `public-demo` 和旧构建继续成功。
- 最小验证：运行源探测正反例、profile 边界和无输入降级测试。
- 阶段收尾验证：与 P2-T2、P2-T3 一并运行代表任务脚本追溯、负例与专有数据边界审计。
- 完成证据：新增有界只读 `LocalQuestScriptSource`、确定性 capability probe 与 CLI；仅使用仓库声明输入及显式 `ELDEN_RAG_DATA_ROOT`，报告只含逻辑路径和 SHA-256。当前 `local-full` 结论为 partial：TalkMsg=1、相关参数定义=2，TalkESD=0、EMEVD=0，且仓库无这两种格式的解析适配器；`public-demo` 为 unavailable 且资产计数 0。报告双跑指纹 sha256:73d80a0b8d520bf91f8a5cbc72272e0199d3be96fb812e11ef0899217c3ccc0d；目标测试 5 passed，compileall 与 git diff --check 通过。VERIFY-002 已形成可重复结论，不将 WitchyBND 的 BND/PARAM 能力误报为 ESD/EMEVD 解析能力。
- 阻塞原因：无

### P2-T2 — 提取条件、状态变化与精确对话绑定

- 状态：已完成（降级）
- 用户结果：有一方证据的阶段可以显示真实触发条件、状态变化和相关对话，没有证据的字段保持未知。
- 范围：从可用本地 `TalkESD`/事件脚本建立条件操作、状态写入和 `TalkMsg` 引用；保留脚本位置、操作方向和源哈希；不做角色/阶段最终归属和 UI。
- 依赖：P2-T1
- 设计引用：REQ-003、DEC-004、INV-001、INV-003、INV-006、IF-002
- 最小上下文包：
  - 基线：P2-T1 解析接口与 P1 代表流程。
  - 必读代码与证据：P2-T1 的最小适配器、`src/elden_rag/ingest/chunking.py` 对话文档 ID 规则、一个基础分支与一个 DLC 任务的脚本片段。
  - 按需读取条件：发现条件组合或旗标操作语义不明确时，只扩大到该状态机的调用/写入上下文；冲突时读取对应游戏版本参数定义。
  - 禁止扩大：不按消息 ID 前缀归人，不复制外部旗标表，不扫描无关地图事件。
- 影响组件：脚本提取器、条件/状态/对话中间记录、质量报告和目标测试。
- 实施约束：读条件与写状态分开；未知操作保留原始类型但不生成用户事实；完整对话仍由既有 document ID 提供。
- 验收标准：
  - 代表任务的前置条件、后置状态和对话 ID 可追溯到脚本位置及源哈希。
  - 条件/状态颠倒、消息 ID 猜测、缺失文档和冲突写入负例被隔离。
  - VERIFY-003 形成基础与 DLC 的明确结论，无法验证项保持 `unknown`。
- 最小验证：运行脚本操作、条件/写入方向、对话引用存在性和负例单测。
- 阶段收尾验证：与 P2-T1、P2-T3 一并运行代表任务脚本追溯、负例与专有数据边界审计。
- 完成证据：新增 parser-neutral `extract_script_evidence` 与 `extract_quest_script_evidence.py`；读条件、写状态、精确 TalkMsg 引用分开记录，保存逻辑脚本路径、脚本位置和 SHA-256；缺失文档、非法路径/哈希、未知操作和冲突写入均隔离。无本地脚本中间输入时，基础分支与 DLC 代表分别输出 `unknown/script_operations_unavailable`，未生成 `game_script` 事实。目标测试（含 T1）10 passed；P2 阶段收尾测试通过。
- 阻塞原因：无；脚本样例验证受 P2-T1 的本地输入缺失影响，保持 unknown

### P2-T3 — 审核说话者与阶段证据归属

- 状态：已完成（降级）
- 用户结果：代表流程中的精确对话显示可靠说话者和阶段归属，歧义内容有清晰提示而非错误归人。
- 范围：将 P2-T2 中间记录映射到角色实体与阶段，增加有界人工覆盖和冲突报告；不修改全局对话 chunk 的 `speaker`，除非同一证据可普遍证明且另有兼容测试。
- 依赖：P2-T2
- 设计引用：REQ-003、REQ-004、DEC-001、DEC-004、INV-003、INV-004、INV-006、IF-002
- 最小上下文包：
  - 基线：P2-T2 追溯记录和 P1 代表阶段。
  - 必读代码与证据：角色实体/别名映射、支线对话链接模型、代表任务脚本上下文和现有人工覆盖配置模式。
  - 按需读取条件：同一脚本组涉及多角色时读取直接调用链和相邻状态节点；实体歧义时读取对应稳定游戏 ID 映射。
  - 禁止扩大：不进行全文相似度自动归属，不批量改写所有对话 speaker，不创建无来源人物关系。
- 影响组件：支线对话映射、人工覆盖配置、冲突审计及测试。
- 实施约束：自动映射必须有稳定 ID 链；人工覆盖必须附证据与审核说明；歧义保持可空 speaker。
- 验收标准：
  - 代表基础/DLC 任务的阶段—对话—说话者链可反向追溯。
  - 多角色、重复对话和未知说话者场景不会错误合并。
  - P2 专有数据、受限来源和路径扫描无违规。
- 最小验证：运行角色归属正反例、人工覆盖、重复对话和悬空端点测试。
- 阶段收尾验证：运行 P2 全部目标测试和代表任务端到端审计，记录 VERIFY-002/003 结论。
- 完成证据：新增显式阶段映射与 `attribute_dialogue_evidence`；同一精确对话可关联多个阶段；说话者仅接受 game-script 稳定链或带来源/说明的 reviewed_derivation 覆盖；未知说话者、未映射阶段、冲突说话者和 guide 覆盖均不会绑定。未修改全局 dialogue chunk 的 speaker。目标测试 5 passed；与 T1/T2 合计 `tests/rag/ingest` 60 passed。
- 阻塞原因：无；当前没有可供归属的脚本对话，代表流程归属保持 unknown

### P3-T1 — 全量转换流程骨架并规范角色与地点

- 状态：已完成
- 用户结果：调查确认的 41 条基础/DLC 流程都有规范骨架，角色和地点链接尽可能落到现有实体，未映射项透明可查。
- 范围：全量运行允许来源转换，建立角色/地点稳定映射、冲突与未映射清单；不把名称相似度当成最终实体身份，不要求全部阶段已有脚本证据。
- 依赖：P1 阶段门禁
- 设计引用：REQ-001、REQ-002、REQ-004、REQ-006、DEC-002、DEC-003、INV-001、INV-003、INV-004、INV-005、MIG-002
- 最小上下文包：
  - 基线：P1 转换器、固定来源和代表构建证据。
  - 必读代码与证据：P1 转换器/报告、现有实体和地点稳定 ID、两个来源的全量目标文件。
  - 按需读取条件：只有映射歧义时读取候选实体的小范围别名/游戏 ID；只有来源记录冲突时读取冲突字段原文。
  - 禁止扩大：不读取检索/UI，不爬取 Wiki 补空，不以无许可证数据填补 DLC。
- 影响组件：全量支线构建、实体/地点映射、人工覆盖、覆盖报告和测试。
- 实施约束：输出顺序确定；所有未映射与冲突有稳定问题 ID；基础/DLC 和证据等级分开统计。
- 验收标准：
  - 固定来源中的全部流程和阶段均有“生成/拒绝/隔离”确定结果，目标 41 条骨架无静默丢失。
  - 已映射角色/地点端点存在且无歧义；未映射项可由问题 ID 追溯。
  - 两次全量转换内容指纹与报告一致。
- 最小验证：运行全量转换、端点、歧义、DLC 分布和确定性测试。
- 阶段收尾验证：与 P3-T2、P3-T3 一并运行全量支线审计、P0 构建和旧数据回归。
- 完成证据：新增 `config/quest_full.json`、全量转换器和 `write_quest_skeleton_build`；默认 CLI 入口 `uv run python scripts/build_quest_skeletons.py --mode full` 对固定 QuestPath-Lang 全部 41 条来源流程生成确定结果，产出 41 questlines、404 stages、404 transitions、0 dialogue links，并将来源范围校正为基础 30 / DLC 11。41 条流程的角色端点均为 P0 实体；在无安全一一对应依据时不强绑地点，仅对 Alexander、Latenna、Boggart 的 19 个阶段地点进行显式 tracker 对齐，385 个地点缺口、71 个攻略分支候选、0 个角色缺口和 0 个 tracker 步骤缺口均进入稳定问题/候选报告。所有阶段保持 `script_verification_status=unverified`，`game_script=0`，默认顺序边标记为 `reviewed_derivation`，攻略分支未升级为脚本事实。全量构建指纹为 `sha256:9825a7c7ed0b0b62f56f70e2712948676d071eb2f507528d50eaa73fc44d17de`；`questlines.jsonl`、`quest_stages.jsonl`、`quest_transitions.jsonl` 双跑内容一致。`tests/rag/ingest/test_quest_skeletons.py`：3 passed；相关 `tests/rag/ingest` 与来源测试：68 passed；全套 `uv run pytest -q`：460 passed、1 个既有依赖弃用警告；compileall、ruff、git diff --check 通过。
- 阻塞原因：无

### P3-T2 — 规范奖励并生成可追溯任务获取记录

- 状态：已完成
- 用户结果：阶段奖励可链接到现有物品，可靠奖励同时出现在物品获取方式中，歧义奖励不会误绑。
- 范围：合并两个允许来源的奖励字段，映射既有实体；对有稳定端点和允许来源的记录生成 `quest_reward` acquisition；不覆盖现有拾取/商人/Boss 获取记录。
- 依赖：P3-T1
- 设计引用：REQ-001、REQ-002、REQ-004、DEC-003、INV-001、INV-003、INV-004、MIG-001
- 最小上下文包：
  - 基线：P3-T1 全量阶段、问题报告和实体映射。
  - 必读代码与证据：`src/elden_rag/domain/p0.py` 的 `Acquisition`、`scripts/build_p0_knowledge.py` 获取构建、两个来源的奖励字段和现有物品实体索引。
  - 按需读取条件：奖励名称多候选时读取对应官方物品 ID/别名；同一奖励多次出现时读取阶段/数量上下文。
  - 禁止扩大：不猜测未写明奖励数量，不修改其他 acquisition 类型，不从限制性旗标表补奖励。
- 影响组件：奖励映射、`quest_reward` 生成、获取审计、详情兼容和测试。
- 实施约束：阶段引用是奖励来源的一部分；guide-only 奖励仍显示证据标签；歧义项不生成 acquisition。
- 验收标准：
  - 代表奖励从阶段和物品两端可追溯到相同来源，现有 acquisition 不被覆盖。
  - 歧义、未知、重复和多数量奖励有确定行为。
  - `quest_reward` 计数、未映射计数和来源等级进入报告。
- 最小验证：运行奖励实体映射、重复/歧义、acquisition 加法兼容和来源测试。
- 阶段收尾验证：与 P3-T1、P3-T3 一并运行全量支线审计、P0 构建和旧数据回归。
- 完成证据：新增奖励记录解析、P0 物品实体映射、`quest_reward` acquisition 增量输出和 `merge_quest_reward_acquisitions` 加法合并保护。全量固定构建产出 41 questlines、404 stages、404 transitions、9 个规范阶段奖励和 9 个 `quest_reward` acquisition；3 个已选 tracker 文件的 11 条奖励进入审计，其中 9 条映射到唯一 P0 物品、2 条（Alexander 的两个无阶段端点奖励）保持未映射，0 条歧义绑定；全部 11 个固定 tracker 文件的 42 条奖励进入库存报告，未选中的 31 条明确保持 audit-only。奖励数量遵循来源字段：声明数量保留，缺失数量为 `null`，并以 `Mushroom ×10` 回归测试覆盖；既有 acquisition 不被覆盖，重复相同记录幂等，ID 冲突直接失败。全量报告指纹为 `sha256:b8266b3d627d3be907ef96298559852715b8005f7b4ec1f4a476f6064696b915`；`tests/rag/ingest/test_quest_skeletons.py` 4 passed，相关 ingest/来源测试 69 passed，P0 适配/知识回归 32 passed，全套 pytest 461 passed（1 个既有依赖弃用警告），来源门禁、compileall、ruff、CodeGraph sync 和 diff-check 通过。
- 阻塞原因：无

### P3-T3 — 合并脚本证据并通过覆盖质量门禁

- 状态：已完成（降级）
- 用户结果：每条流程和阶段都清楚显示当前证据覆盖，攻略骨架、脚本事实和未知项不会混淆。
- 范围：把 P2 的可用脚本证据合并到全量骨架，解析显式分支，输出覆盖/冲突/隔离报告并通过 P3 门禁；不因追求覆盖率而自动升级 guide 数据。
- 依赖：P2 阶段门禁、P3-T2
- 设计引用：REQ-001、REQ-002、REQ-003、REQ-004、DEC-001、DEC-004、INV-001、INV-003、INV-004、INV-005、INV-006
- 最小上下文包：
  - 基线：P2 完成证据、P3-T1/T2 全量骨架和奖励映射。
  - 必读代码与证据：支线证据合并器、覆盖报告、P2 代表追溯和 P3 全量问题报告。
  - 按需读取条件：证据与攻略冲突时只读取该阶段的双方来源和脚本上下文；分支图异常时读取对应相邻阶段/转移。
  - 禁止扩大：不调整检索/UI，不用推断填满覆盖率，不忽略 `unknown`。
- 影响组件：证据合并、分支图、覆盖/冲突报告、P0 输出和测试。
- 实施约束：游戏脚本证据不覆盖攻略原文，两者并列并按用途消费；冲突阻止事实升级但不删除骨架。
- 验收标准：
  - 每条流程/阶段有证据状态，基础/DLC、字段类型和未验证项可统计。
  - 显式分支端点完整，异常循环/悬空/互斥缺失被报告或阻止发布。
  - P3 全量构建确定且旧 P0 记录数量/ID 无意外变化。
- 最小验证：运行证据优先级、冲突、分支图、覆盖统计和旧 P0 回归测试。
- 阶段收尾验证：运行新增支线审计、`uv run python scripts/validate_p0_knowledge.py`、两次全量构建比较和 P0 目标测试。
- 完成证据：新增 `src/elden_rag/ingest/quest_evidence_merge.py` 与 `scripts/merge_quest_script_evidence.py`。合并器只接受显式 `stage_by_evidence_id` 和完整 `SourceRef`，可将条件读取、状态写入和精确 TalkMsg 归属转换为脚本事实；未映射、缺来源、未知操作和冲突均写入 `quest_evidence_issues.jsonl` 并保持隔离，攻略字段不被覆盖。固定 P3-T2 产物生成 P3-T3 报告 `artifacts/rag/p9-questlines-p3-t3-check/quality_report.json`：41 questlines、404 stages、404 transitions、0 dialogue links，基础/DLC 30/11，404 stages 为 `unverified`，game-script 0，显式转移端点错误 0，循环 0，guide branch candidates 71 且未升级。P3-T2 输入的 questline/stage/transition/dialogue/reward JSONL 与 P3-T3 输出逐文件哈希一致；两次 P3-T3 构建全部输出与报告哈希一致，build_fingerprint=`sha256:42fdf844ac586bdd89e382a9ac5c1b2ce286324c39209af0da3d932d9b8db1a7`。新增专项测试 4 passed；`uv run pytest tests/rag/ingest -q` 顺序运行 66 passed；`validate_quest_sources.py` 验证 18 文件；`validate_p0_knowledge.py` 输出 valid/deterministic；P0 只读回归单独通过；compileall、专项 ruff 和 git diff --check 通过。报告不含绝对盘符或用户目录路径。
- 阻塞原因：无；当前本地脚本输入不可用，按 P2 降级边界保留 unknown/unverified，不阻塞 P3 骨架与审计完成

### P4-T1 — 扩展详情存储与只读 API

- 状态：已完成
- 用户结果：角色详情接口能返回有序支线、显式分支、链接实体和准确的数据状态，不把错误或权限限制显示成空数据。
- 范围：schema v2 增加支线表/索引，只读仓储与 `questline` detail section；保持旧字段和旧构建可读；不实现搜索或 UI。
- 依赖：P2、P3 阶段门禁
- 设计引用：REQ-001、REQ-005、REQ-006、REQ-007、DEC-006、INV-002、INV-004、INV-005、INV-007、IF-003、MIG-001、MIG-003
- 最小上下文包：
  - 基线：P3 规范 JSONL 与审计通过；当前 schema v2 构建 ID 和详情契约基线。
  - 必读代码与证据：`src/elden_rag/storage/schema_v2.sql`、`src/elden_rag/storage/sqlite_builder.py`、只读仓储、`src/elden_rag/domain/entry_detail.py`、`EntryDetailService` 及目标测试。
  - 按需读取条件：只有旧构建缺表语义不明确时读取现有 optional table 兼容模式；响应膨胀时读取详情分页/上限约定。
  - 禁止扩大：不修改检索融合、问答提示词或无关详情 section。
- 影响组件：详情数据库、builder、repository、领域 DTO、详情服务/API 和契约测试。
- 实施约束：表和 section 加法兼容；按角色、流程、顺序建立有界索引；`available/partial/empty/restricted/unavailable/error` 状态不可合并。
- 验收标准：
  - 代表角色返回有序阶段、显式分支、地点/奖励链接和证据标签。
  - 无数据、部分覆盖、public 限制、旧构建缺表和存储错误分别返回正确状态。
  - 旧客户端、旧数据库和无支线角色保持兼容。
- 最小验证：运行 SQLite builder/repository、详情 DTO/API 状态矩阵和旧构建兼容测试。
- 阶段收尾验证：与 P4-T2、P4-T3 一并运行构建、API/UI、搜索、profile、性能和回滚门禁。
- 完成证据：新增 `src/elden_rag/ingest/quest_detail.py` 作为 P3 JSONL 的只读校验/导入边界；schema v2 增加 `questlines`、`questline_characters`、`quest_stages`、`quest_transitions`、`quest_dialogue_links` 及有界索引，builder 记录 quest input/source manifest 和质量计数，repository 提供按角色、流程、阶段的只读查询与 profile 过滤。`EntryDetail` 增加 `questline` 区块及 `available/partial/empty/restricted/unavailable/error` 状态，服务层只投影稳定 ID、可读名称、实体链接、字段证据和 dialogue document ID，不投影原始路径/旗标/完整对话。`tests/rag/storage/test_quest_detail.py`：2 passed；`tests/rag/application/test_questline_detail.py`：6 passed；详情/接口聚焦回归：41 passed；全量 `uv run pytest -q`：473 passed、1 个既有依赖弃用警告；compileall、专项 ruff、git diff --check 通过。旧 schema v2 数据库缺表读取保持 `unavailable`，无支线角色返回 `empty`，构建参数未提供 quest root 时不导入支线数据。
- 阻塞原因：无；P4-T2/T3 依赖已满足并已完成

### P4-T2 — 增加有界支线检索投影

- 状态：已完成
- 用户结果：按角色、阶段、地点或奖励可以找到对应支线，精确实体搜索仍优先，内部旗标不会泄漏到结果或回答证据。
- 范围：生成受控流程/阶段文本投影，接入现有候选与命中原因，增加固定查询集和功能开关；不索引原始旗标、脚本路径或重复完整对话。
- 依赖：P4-T1
- 设计引用：REQ-005、REQ-006、REQ-007、DEC-005、INV-002、INV-003、INV-007、IF-004、MIG-003
- 最小上下文包：
  - 基线：P4-T1 存储/API 和当前检索基准。
  - 必读代码与证据：`src/elden_rag/retrieval/` 的候选/排序/去重、支线规范记录、现有基准命令和开发查询集。
  - 按需读取条件：精确实体排序回退时读取名称命中优先级；体积/延迟超预算时读取 SQLite 查询计划与候选上限。
  - 禁止扩大：不重写全局排序，不索引内部旗标，不修改问答风格或实体身份。
- 影响组件：支线搜索投影、检索通道/命中原因、配置、评测集和测试。
- 实施约束：独立开关和候选上限；先合并同一 `quest_id`/`stage_id` 再分页；只输出可读字段与来源标签。
- 验收标准：
  - 固定角色/阶段/地点/奖励查询召回目标，精确实体名排序不回退。
  - 原始旗标、脚本路径和受限来源内容不可搜索且不进入 EvidenceBundle。
  - 关闭开关恢复旧索引/检索行为；VERIFY-004 记录体积与冷/暖延迟。
- 最小验证：运行投影字段、排序、去重、禁用、泄漏负例和小型检索基准。
- 阶段收尾验证：与 P4-T1、P4-T3 一并运行构建、API/UI、搜索、profile、性能和回滚门禁。
- 完成证据：schema v2 增加 `quest_search_documents` 加法表及实体/范围索引；builder 只从可读的角色、流程、阶段、地点、奖励和显式分支摘要生成受控 `text_zh`/`text_en`，字段、证据等级和无路径来源标签单独保存，不复制内部旗标、脚本路径或完整对话。`SearchService` 增加独立 `quest_search_enabled`、固定 200 行候选上限、同实体合并、`quest_id`/`stage_id` 命中原因和安全来源引用；旧 schema v1 搜索库通过已验证的 schema v2 详情仓储桥接，详情库缺失时自动回到旧检索路径。精确实体名仍优先，显式非角色过滤不误收支线角色，public-only 只接受公开投影。`tests/rag/application/test_quest_search.py`：5 passed；真实 P3 构建生成 475 条投影文档，字段投影检查无 `path` 键；“圣人桥”召回 1 个支线候选、暖查询中位约 29.7 ms，“亚历山大”首位通道仍为 `exact` 且保留 `questline`，关闭开关候选数为 0。CLI `build-detail-v2 --quest-root ...` 与 `audit-detail-v2` 通过，审计 violations=0。
- 阻塞原因：无

### P4-T3 — 在角色详情展示流程与证据状态

- 状态：已完成
- 用户结果：角色详情以可读顺序展示阶段、触发、地点、对话、结果、奖励和分支，并清楚标注攻略提示、脚本验证和未知项。
- 范围：实现 `questline` 区块、分支/证据标签、实体跳转、partial/empty/restricted/unavailable/error 状态和移动端/可访问性测试；不重做全站视觉系统或地图。
- 依赖：P4-T2
- 设计引用：REQ-005、REQ-006、REQ-007、DEC-001、DEC-005、INV-003、INV-005、INV-006、INV-007、IF-003、MIG-003
- 最小上下文包：
  - 基线：P4-T1 API 响应和 P4-T2 命中路由；代表角色响应夹具。
  - 必读代码与证据：现有详情 section 渲染/来源标签/实体链接组件及其测试、`questline` DTO。
  - 按需读取条件：分支展示或长流程影响布局时读取现有折叠/分页组件；可访问性失败时读取项目内相同控件模式。
  - 禁止扩大：不实现地图、任务编辑、存档读取或无关页面重设计。
- 影响组件：详情页、支线 section、样式、路由和前端测试。
- 实施约束：默认按稳定显示顺序；分支使用显式标签，不用缩进猜测；未知/partial 可见；完整对话按现有内容许可与折叠策略展示。
- 验收标准：
  - 代表直线、分支、DLC、partial 和无数据角色页面行为正确，实体/奖励/地点链接可用。
  - 各 API 状态不被吞成空白；键盘、屏幕阅读器、移动/桌面视图可用。
  - 关闭功能后页面恢复旧 section 集，不残留空标题或错误链接。
- 最小验证：运行支线组件、状态矩阵、分支、链接、可访问性和路由测试。
- 阶段收尾验证：运行 `uv run elden-rag build-detail-v2`、详情审计、固定搜索基准、相关 Python 测试和 `npm --prefix web run verify`，关闭 VERIFY-004。
- 完成证据：Web 类型增加支线状态、证据、阶段、条件、状态变化、对话归属、奖励和显式转移 DTO；详情注册表新增 `questline` section，按稳定顺序渲染阶段、地点/奖励实体链接、分支类型、攻略/脚本/人工推导/未知标签及 `partial/empty/restricted/unavailable/error` 文案。渲染层不显示原始阶段 ID、对话 document ID 或本地路径；使用状态语义、`aria-live`、有序列表和键盘可达链接。新增移动/桌面通用样式和页面状态矩阵/链接/泄漏/可访问性测试。`npm --prefix web run verify`：typecheck 通过、14 个测试文件 91 tests passed、Vite build 通过、release audit violations=0。
- 阻塞原因：无

### P5-T1 — 完成全量验证、代表旅程与发布审计

- 状态：已完成（审计结论：阻塞交付）
- 用户结果：支线能力有完整的正确性、许可、专有数据边界、兼容和回滚证据，可安全交付或明确阻塞。
- 范围：执行全量构建/测试/审计、代表人工旅程、许可证和发布边界扫描、确定性重建、回滚演练与 diff 自审；不在审计阶段新增范围或静默修正设计漂移。
- 依赖：P4 阶段门禁
- 设计引用：REQ-001、REQ-002、REQ-003、REQ-004、REQ-005、REQ-006、REQ-007、INV-001、INV-002、INV-003、INV-004、INV-005、INV-006、INV-007、MIG-003
- 最小上下文包：
  - 基线：P1-P4 阶段完成证据、开放问题清单和固定代表查询/角色集。
  - 必读代码与证据：各阶段完成证据、新增支线审计报告、变更文件 diff 和发布边界配置。
  - 按需读取条件：失败时只读取对应失败组件、测试和直接依赖；发现契约漂移时停止并返回设计修订。
  - 禁止扩大：不读取无关历史、不顺手重构、不以删除失败测试或降级门禁换取通过。
- 影响组件：全变更范围的验证报告、执行台账和交付文档。
- 实施约束：区分本次回归、既有失败和环境限制；未验证项保持开放；不得发布或部署。
- 验收标准：
  - 全部设计 ID 有实现/验证证据，所有 VERIFY 有结论，残余风险明确。
  - 基础直线、基础分支、DLC、partial、无数据和关闭功能六类旅程通过。
  - 工作树不包含原始游戏转储、外部整表、受限内容、本地路径、生成数据库或秘密；回滚恢复旧行为。
- 最小验证：运行新增支线审计、目标 Python/前端测试、确定性重建、许可证/路径扫描和功能关闭 smoke。
- 阶段收尾验证：运行 `uv run pytest tests/rag -q`、`uv run pytest -q`、`uv run python -m compileall -q src tests/rag scripts`、`uv run elden-rag build`、`uv run elden-rag build-detail-v2`、`uv run elden-rag audit-detail-v2`、`npm --prefix web run verify`、固定搜索基准与 `git diff --check`。
- 完成证据：
  - 正确性与构建：`uv run pytest tests/rag -q` 为 418 passed；`uv run pytest -q` 为 478 passed；两者只有同一条 Starlette/anyio 既有弃用警告。`uv run python -m compileall -q src tests/rag scripts`、`npm --prefix web run verify`（14 files / 91 tests、typecheck、Vite build、release audit）和 `git diff --check` 均通过。`uv run elden-rag build` 成功生成 `p1-e6169fea062b73f6`；该基础构建不含 P1-T5 chunks/link 资产，详情门禁正确拒绝，将输入切换为已验证的 `p1-4529453fc01e697b` 后，`build-detail-v2` 和 `audit-detail-v2` 通过，详情计数为 41 questlines、43 character links、404 stages、404 transitions、0 dialogue links、475 search documents，violations=0。
  - 确定性与证据边界：两次独立全量骨架及合并构建的 8 个输出逐文件 SHA-256 相同，骨架指纹 `sha256:b8266b3d627d3be907ef96298559852715b8005f7b4ec1f4a476f6064696b915`，合并指纹 `sha256:42fdf844ac586bdd89e382a9ac5c1b2ce286324c39209af0da3d932d9b8db1a7`。范围为基础 30/DLC 11、阶段 286/118；404 个阶段均为 `unverified`，`game_script=0`，质量状态明确为 `degraded_script_coverage`，没有把 71 个攻略分支候选升级为脚本事实。
  - 许可与发布边界：`validate_quest_sources.py` 验证 2 个允许导入源、2 个仅参考源及 18 个固定文件；CLI `audit-release` 与 Web release audit 均为 passed。对 53 个待提交文件的复扫未发现 SQLite/游戏转储/可执行或密钥文件、超过 1 MiB 文件、绝对本地路径、凭据模式、被跟踪的 `artifacts/` 或外部源整表；本轮临时详情数据库已移动到被忽略的 `artifacts/rag/p9-p5-detail-validation/`。
  - 代表旅程：勒缇娜基础直线为 `partial`、5 个有序阶段；米莉森基础分支为 `partial`、9 个有序阶段；龙飨女巫 DLC 为 `partial`、10 个有序阶段；无支线角色 `er:npc:120000` 为 `empty`。阶段地点查询“圣人桥”召回亚历山大，10 次暖查询中位 33.435 ms、最大 34.751 ms。关闭搜索开关后候选数为 0；隔离输出根可在支线构建 `p5-2a4e6f70c75f847e` 与无支线数据构建 `p5-67ede66b85804598` 间原子切换，回切后亚历山大状态为 `empty`。
  - 设计覆盖结论：REQ-002/003/004/006、DEC-001/002/003/004/005、INV-001/002/003/004/006、IF-001/002/003/004、MIG-001/002 及 VERIFY-001/002/003/004 有通过或明确降级证据；REQ-001/005、DEC-006、INV-005/007、MIG-003 未通过最终旅程，REQ-007 因完整关闭行为缺口未通过。
- 阻塞原因：
  - 最终全量投影的转移类型只有 `normal` 与 `terminal`；米莉森和 DLC 代表都没有 `exclusive/optional/failure` 转移，无法满足显式分支和基础分支旅程门禁。恢复条件是经设计确认后，为允许来源中的分支建立可审计的显式 reviewed-derivation 映射，或修改“全量显式分支”的验收契约；不得在 P5 审计中临时猜测。
  - `quest_search_enabled=false` 只恢复旧搜索行为；详情服务仍把 `questline` 放入角色默认 section 集，无支线构建也返回 `empty` section，页面不会恢复旧 section 集。恢复条件是新增统一的支线详情/API/UI 功能开关与端到端关闭测试，或修订 MIG-003/P4-T3 回滚契约。

## 4. 阶段完成证据

| 阶段 | 完成证据 |
|---|---|
| P1 | P1 三任务完成：两项 MIT 导入源固定修订版并经许可/哈希门禁，GPL/source-available 参考源禁止导入；支线领域/schema/adapter 加法兼容；三类代表流程确定性构建通过。验证：来源 18 文件通过，P0 valid/deterministic，代表构建双跑同指纹，Python 全套 444 passed。专有游戏数据、外部整表、绝对本地路径和生成 artifacts 均未进入待提交文件；P2 的 TalkESD/事件脚本可用性仍待后续验证。 |
| P2 | P2-T1/T2/T3 已完成（降级）：探测报告确认当前仓库与显式本地根无 TalkESD/EMEVD 及解析适配器；parser-neutral 条件/状态/精确 TalkMsg 追溯、冲突隔离、显式阶段/说话者归属与人工审阅门禁已实现。基础分支与 DLC 代表均明确保持 unknown，不升级为 game_script。验证：`tests/rag/ingest` 60 passed、全套 pytest 459 passed、来源门禁 7 passed、compileall/ruff/diff-check 通过；探测双跑指纹 sha256:73d80a0b8d520bf91f8a5cbc72272e0199d3be96fb812e11ef0899217c3ccc0d。 |
| P3 | P3-T1/T2/T3 已完成（T3 为脚本输入不可用下的降级完成，coverage/branch/conflict/isolation 报告已生成） |
| P4 | P4-T1/T2/T3 实现完成：schema v2 支线表与详情状态矩阵、受控检索投影及旧库桥接、角色详情 UI/无障碍展示均通过；真实构建 41/43/404/404/0/475 计数、搜索开关/精确优先级/路径泄漏、API partial 状态、CLI 构建审计、478 个 Python 测试和 91 个前端测试通过，VERIFY-004 已关闭。P5 复审确认搜索开关有效，但默认详情 section 集无法随功能关闭而恢复旧行为，回滚门禁需重开。 |
| P5 | 审计已完成但阻塞交付：测试、构建、确定性、许可和发布边界通过；显式分支与完整功能关闭/回滚门禁失败。 |

## 5. 最终审计

- 审计状态：已完成，结论为阻塞交付
- 审计范围：设计 ID 覆盖、测试与构建、代表行为、安全与数据、许可证与归属、基础/DLC 覆盖、兼容与运维、设计漂移、文档和工作树
- 审计证据：
  - 通过：字段级来源/证据分层、许可固定、公开/本地边界、确定性、引用完整性、基础与 DLC 覆盖、详情状态矩阵、受控检索、旧数据加法兼容、全套测试与构建审计。
  - 降级但符合既定边界：本机无 TalkESD/EMEVD 输入和解析器，404 个阶段保持 `unverified`，精确对话/说话者/脚本状态覆盖为 0，用户界面返回 `partial` 而非伪装成已验证。
  - 阻塞：41 条最终流程没有显式分支转移；关闭支线搜索或回滚到无支线数据构建仍不能从默认角色详情中移除 `questline` section。以上分别违反 INV-005/REQ-001/REQ-005 与 MIG-003/INV-007/REQ-007，P5 不得标记为可交付。
  - 残余风险：详情响应在代表角色上约 106–169 KiB；当前固定查询性能通过既有 P4 水平，但尚无更严格响应体预算。该项不是本次阻塞主因。

## 6. 执行规则

1. 只有用户另行授权后才能实施；批准设计不等于授权实施。
2. 任何时刻最多一个任务单执行；每个任务完成后写回证据并重新生成下一执行包。
3. 先校验设计契约指纹，再加载当前任务单、对应设计 ID 和最小上下文包；不得读取完整设计或仓库。
4. 只启动依赖与阶段门禁已满足的编号最小任务单，不提前实施后续任务。
5. 失败时记录阻塞与恢复条件，不越过依赖。
6. 任务和阶段均需验证证据；最终阶段后必须完成最终审计。
7. 任务拆分、顺序和上下文调整可原位更新台账；实质设计变化返回 my-discuss-design 重新确认，再由对应设计 Skill 成文、批准和绑定。
8. 聊天记录不能替代台账；不得假定发生过上下文压缩。

## 7. 批准

- 批准人：用户
- 批准状态：已批准
- 实施授权：已授权
- 残余风险：当前明确缺少 TalkESD/EMEVD 输入与解析器，404 个阶段为攻略骨架而非脚本验证；全量显式分支和统一详情/API/UI 关闭开关仍是交付阻塞项。外部来源已固定修订版并通过许可/哈希门禁。
