# P9 角色支线流程数据化执行台账

- 执行状态：私有源站修复发布完成；公网验收受外部拦截
- 设计文档：`DESIGN.md`
- 设计契约指纹：sha256:5f5671f383a401a0974c0026429a0a30e75f5bc1a423dcdc101f4291e5d91f1e
- 治理级别：严格
- 最后更新：2026-09-26（R1–R6 修复上线及私有源站验收完成）

## 1. 执行快照

- 当前阶段：R1–R6 应用/数据修复已上线，私有源站验收通过；R0 公网验收仍受阿里云域名备案拦截。
- 部署版本：052b43a004a2fc85dd6d3cfd18d0bc7c6ca493c3，GitHub run 36220696923 全部成功。生产详情 p5-e6a815ba6eb75c10；原 RAG p1-d0902c127b0685ea 保持不变。
- 已解决：统一关闭、组合回滚、线上基线对齐、显式分支、只追加支线的数据包与实际生产激活。历史 P1–P5 台账保留作为原始审计记录；最终结论以第 14 节为准。
- 验收：生产 43 个关联角色、3 个代表流程、支线搜索、3 个真实 HTTP MCP 调用通过；页面/API/静态资源匿名 401，认证后可用，noindex 生效。当前/回滚快照完整性均通过。
- 保留限制：没有 TalkESD/EMEVD，攻略流程保持 partial，404 阶段脚本未验证、对话关联为零；不宣称游戏脚本验证完成。公网 HTTP 403 备案拦截、HTTPS EOF，与源站功能验收分开记录。
- 下一步：如需要朋友通过公网域名访问，需要确定可用的托管/接入方式；当前应用及数据无需因此整体回滚。该外部条件不列为代码修复未完成。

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

## 8. GitHub / 服务器复核与后续计划（2026-09-26）

### 8.1 调查范围与结论

- 用户本轮要求：调查 GitHub、服务器版本并生成接下来计划。已执行只读 GitHub API、Git 远端查询、SSH 状态/哈希/数据库元数据查询与 HTTP GET；未修改服务器、触发工作流、上传数据或切换构建。
- 决策建议：保留 P9 底层实现，不立即整体回滚；先恢复既定入口保护和真正的功能关闭能力，再修复分支与数据交付。当前代码已部署，P9 内容未成功激活，不应将“部署成功”解释为“P9 已交付”。
- 原 P5 结论继续有效：显式分支和完整关闭行为仍阻塞交付。原 13 张任务单的历史证据不改写为成功发布。

### 8.2 已核实基线

| 对象 | 观察结果 | 证据与限制 |
|---|---|---|
| GitHub main / 本地 HEAD | 同为 `4f2b54c78a761a823c5789fe5dc0e43e3c17c58d`，提交时间 2026-09-20T10:28:41Z；无开放 PR | GitHub REST 与 `git ls-remote`；[提交](https://github.com/styleliyu/ElderRingHelper/commit/4f2b54c78a761a823c5789fe5dc0e43e3c17c58d) |
| 最新应用部署 | Verify and deploy 成功 | [运行 35505182429](https://github.com/styleliyu/ElderRingHelper/actions/runs/35505182429)；只证明现有部署门禁通过 |
| 最新 P9 数据同步 | Sync P9 questline content 失败，失败于构建步骤，退出码 2 | [运行 35505260844](https://github.com/styleliyu/ElderRingHelper/actions/runs/35505260844)；日志明确为缺少 P0 JSONL/quality report 和 normalized documents；临时资产清理步骤被跳过 |
| 运行服务 | healthy；`local-full`；应用包版本 `0.1.0`；正式检索为 P1；应用端口仅绑定 loopback | SSH 查询 Compose、`/v1/version`、`/v1/diagnostics`；包版本不能证明部署提交 |
| 线上检索 / 详情 | RAG `p1-d0902c127b0685ea`；详情 `p5-d07d5aa6eb0b1b07` | 活跃指针与 diagnostics 一致；详情库无 `quest*` 表；扫描详情根只发现该旧构建 |
| 线上 P9 行为 | 勒缇娜、米莉森、龙飨女巫和无支线代表角色均返回 `questline=unavailable` | 只读取 API 状态与计数，未导出完整游戏内容 |
| 源码一致性 | 主机上的详情服务、搜索服务、全量映射配置、同步 workflow 哈希与本地 Git blob 一致；运行容器中的两个服务文件也一致 | 抽样验证，不能代替完整发布版本证明；镜像未记录 Git revision 标签 |
| 镜像回滚 | 当前容器、`public-demo`、`rollback` 标签均指向 `sha256:0f21a6f91f90935d746a915311b4655a47e5b19de830120c0dc48c93ef12cb80` | 现有 rollback 标签不能恢复到 P9 前；本轮未枚举/试运行全部历史镜像 |
| 构建输入 | 服务器数据挂载缺少 `p0/entities.jsonl`、`p0/pve_stats.jsonl`、`normalized/documents.jsonl`、结构化来源 manifest；参数目录存在 | 当前 RAG/详情构建目录仅见 manifest 与 SQLite，未见原构建 chunks/link 等旁路文件；仅补 P0 文件不能保证重建成功 |
| 基线关联 | 旧详情 manifest 的 `base_build_id` 为 `p1-4529453fc01e697b`，活跃 RAG ID 不同 | 尚未证明二者内容不兼容；后续须按指纹、文档/实体 ID 和所需构建资产核对，不能直接替换本机详情库 |
| 入口保护 | 从服务器对 HTTPS 域名的 `/`、`/v1/health`、`/v1/diagnostics` 匿名 GET 均为 200，未见 `X-Robots-Tag`；生效 Nginx 配置无 `auth_basic` 指令 | 与 `docs/deployment-linux.md` 约定不符；Windows 外部请求 TLS 握手失败，未完成独立公网可达性验收，不据此推断所有公网来源均可访问 |

本轮 GitHub CLI 原登录失效；使用 Git 已有凭据仅在子进程内完成同一 GitHub 仓库的只读查询，未输出凭据或改写登录配置。

本轮前序代码复核已通过 Python 478 tests、Web 91 tests/typecheck/build/release audit、18 个固定来源文件校验；支线报告输出哈希匹配。实际为 41 流程、404 阶段、363 normal/41 terminal、0 显式分支、0 对话链接、404 unverified；只有 19 阶段具有地点实体链接，9 条奖励分布于 3 条流程。这些验证不等于生产数据激活验收。

### 8.3 待执行任务单

以下为调查时建立的任务单；实施进度以第 9 节为准。不通过降低原分支或回滚契约换取交付；若拟降低契约，应另行修订设计。外部配置变更、推送、部署和数据传输必须在具体方案可审查后取得对应授权。

| ID / 优先级 | 用户结果与范围 | 依赖 | 验收与停止条件 |
|---|---|---|---|
| R0 / 最高 | 恢复文档约定的受保护 local-full 入口。针对实际生效的面板 Nginx 配置准备最小变更、备份与恢复步骤，补齐 Basic Auth/noindex；避免直接覆盖整份站点配置 | 无；独立于 P9 模型修复 | 授权应用后，独立外部网络匿名页面/静态资源/API 均 401；认证后成功且带 noindex；TLS 有效、loopback 端口保持。证书/网络阻塞单独记录；不得把服务器自身请求当公网验收 |
| R1 / 高 | 提供统一 P9 总开关，默认关闭；关闭后搜索不产生支线候选、默认及显式请求不暴露支线数据、UI 不留下标题或占位区块；保留既有数据 | 可本地准备；生产落地前先完成 R0、R2 | 覆盖开/关 × 新/旧/无支线数据库，REST/MCP/问答证据与前端保持一致；原精确搜索和其他详情区块不回退。与原 INV-007/MIG-003 对齐，子搜索开关不得绕过总开关 |
| R2 / 高 | 建立可证明的发布版本与可用回滚。记录 Git SHA、不可变镜像 ID、配置版本及 RAG/详情指针；保护最后一个不同的已验收版本，避免反复部署相同镜像覆盖 rollback | 无；生产变更前置 | 隔离环境验证应用+配置+数据组合回退；失败部署保留原服务。补入 P9 无本地数据测试和功能关闭测试；main push 自动部署存在，推送前须确认部署授权 |
| R3 / 高 | 明确数据交付方案，消除服务器隐式依赖本机输入。首选在具有合法完整输入的开发/构建环境产出经审计的不可变详情包，再经授权的私有通道传输到候选目录 | R2；R4 最终产物用于交付 | 对比线上 RAG 与候选详情的基线/内容指纹、实体/文档 ID 及所需旁路资产；不能仅比较 build ID，也不能直接覆盖当前指针。不上传原始游戏数据或用公开 Release 传递私有包。若必须服务器构建，先明确全部输入、传输边界和授权 |
| R4 / 高 | 补齐真实全量配置的有来源分支映射；保留 guide/reviewed_derivation 与 game_script 的语义区分 | 无，可在本地准备；遵循现有逐任务执行规则 | 先通过米莉森基础分支与 DLC 分支，再审阅 71 个候选并逐项记录映射/非分支/未解决结论；不能按显示顺序或关键词自动猜测。验证互斥/可选/失败/终止语义及奖励所属路线，存在未解决的代表分支则继续阻塞 |
| R5 / 高 | 将数据同步改成“候选构建/导入 → 审计 → 隔离启动 → 显式激活 → 验收”，避免生产指针先切换再发现错误 | R1–R4 | 复用现有不可变构建/原子选择能力；不直接把生产输出根交给会自动选择构建的 builder。失败保留/恢复原指针和服务；加入错误包、基线不符、启动失败、旅程失败的演练。临时资产按精确 ID 和保留策略处理，禁止无范围清理 |
| R6 / 最终 | 重新完成交付门禁，再分两步上线：先部署默认关闭代码，数据候选验收后才启用 P9 | R0–R5 | 六类旅程（直线、基础分支、DLC、partial、无数据、完整关闭）通过；固定角色/阶段/地点/奖励查询、旧精确排序、公开/本地边界、冷暖延迟、响应大小与完整回滚有证据。记录实际 Git SHA、镜像、RAG/详情 build ID、报告指纹并更新本台账 |

建议执行顺序：R0 入口保护 → R2 发布/回滚保障 → R1 默认关闭 → R3 数据基线与交付方案 → R4 分支 → R5 候选激活流程 → R6 最终验收与经授权上线。

### 8.4 下一执行包与恢复条件

- 下一步：从 R0 的实际配置差异、备份和外部验收方案开始；只读调查已完成，不重跑 P9 同步 workflow 来探测问题。
- 不建议现在整体回滚：线上 P9 内容尚未激活，现有服务健康，且 rollback 标签并非旧版本。若后续必须退回 P9 前，`d0f7a46523cd205a58ff1ebfc211ce6db96a4ba7` 仅是候选源码基线，必须重新构建并验证与现有配置/数据的兼容，不能宣称是已验证回滚包。
- 暂不要求补齐全部脚本证据；继续明确显示 partial/unverified。地点/奖励覆盖缺口保持量化，不以“41 条已接入”代替字段覆盖完成。
- 当前阻塞：入口保护与手册不符；无已验证的独立回滚镜像；统一关闭缺失；真实分支缺失；服务器重建输入不完整；候选数据与线上检索基线关联尚待验证。
- 本轮修改仅为此执行台账；未改 DESIGN 契约、生产代码、GitHub 状态、Nginx、容器或构建指针。


## 9. 修复执行记录（2026-09-26）

- 最终目标：修复第 8 节交付阻塞，默认关闭未验收的支线能力，最终在有版本证明和可恢复组合的前提下上线。
- 实施授权：用户“开始修复”授权本地实现与验证。未据此执行 main 推送、生产部署、Nginx reload 或私有数据传输。
- R1 当前实现：`[search].quest_enabled=false` 为统一总开关，省略同样默认关闭；仓储元数据、搜索子开关及 attach 均不能覆盖总开关。详情在组成和显式 include 选择时均过滤支线，保持其他 section；REST/MCP 共用服务，问答检索共用搜索门禁；不删除或迁移 SQLite。
- 配置兼容：既有 TOML 无需新增必填键，但过去隐式启用的支线将默认关闭，这是预期修复；重新启用必须显式设为 true，并完成 R4–R6。搜索子开关保留，可单独关闭搜索而保留已启用详情。
- R1 测试：覆盖详情 available/empty/unavailable/error 与默认/显式请求的关闭；缺少开关默认关闭；REST/MCP 开关一致；投影重复 attach 与问答检索门禁；真实填充投影关闭；前端缺少 section 时无标题/占位。CI 增加两份无需本地游戏数据的支线回归测试。
- R0 准备：重新只读核对实际站点和反代配置；预期认证文件不存在，宿主 worker 为 www。精确变更、header 继承处理、凭据创建边界、备份/恢复和外部验收写入 `docs/deployment-linux.md` 的“R0 待授权变更清单”。尚未应用或执行 Nginx -t/reload，外部 TLS 验收仍未完成。
- 修改文件：`src/elden_rag/config.py`、`application/search_service.py`、`application/entry_detail_service.py`、`interfaces/api.py`；两个 runtime TOML；三个支线应用测试文件、配置测试、Web 详情测试；部署 workflow 的 hermetic 测试列表；部署说明及本台账。未修改 DESIGN、分支数据、数据同步工作流或部署回滚实现。
- 验证证据：`uv run pytest -q`：499 passed，302.96s；全量收集后新增的两项测试及相关回归分别由 `tests/rag/application/test_quest_search.py`（6 passed）与 `test_quest_feature_gate.py` / `test_questline_detail.py` / `tests/rag/test_config.py`（40 passed）覆盖。`npm --prefix web run verify`：92 passed，typecheck/build/release audit 通过；`git diff --check` 通过。仅有既存 Starlette anyio 弃用警告。DESIGN 文件 SHA256 与契约指纹一致。
- 重要决策：保留原 P5“交付阻塞”结论；R1 本地关闭修复不等于 R2 镜像/配置/数据组合回滚或 R6 已发布。R0 需要访问凭据安排与正式配置变更授权，先准备可审查差异，不覆盖面板完整配置。
- 下一步：R0 的正式配置变更与访问凭据安排待确认；下一本地执行包为 R2（发布 SHA/镜像/配置/指针快照，不同版本 rollback 保护，失败恢复与隔离验证）。当前 Windows 未发现 Docker CLI，组合回滚运行验证需具备 Docker 的隔离环境，不能拿生产服务作试验。随后推进 R3–R6；不要重跑当前 P9 同步流程来探测缺失输入。


## 10. R0 应用与 R2 本地实现（2026-09-26）

- 授权：用户“允许，开始下一步”明确授权上一轮提出的生产 Nginx 变更。本轮应用该配置，未推送 main、部署应用代码、切换数据构建或运行 P9 同步。
- R0 结果：两个精确配置文件在 `/root/elder-rag-r0-20260926T042729Z` 备份并保存原始 SHA256；实际 Nginx `/www/server/nginx/sbin/nginx -c /www/server/nginx/conf/nginx.conf` 检查和 reload 成功。账号 elderrag；随机密码仅在服务器 `/root/elder-rag-access.txt`（0600），认证文件 root:www/0640，目录 0750。未向工具输出或仓库写入密码/哈希。
- R0 验证：服务器自身对 `/`、`/ui/`、`/v1/health`、`/v1/diagnostics` 和真实 JS/CSS 请求均匿名 401，认证成功（根路径 307，其余 200），noindex/HSTS 存在；HTTP 返回 308。应用 healthy，镜像仍为原 `sha256:0f21a6f91f90935d746a915311b4655a47e5b19de830120c0dc48c93ef12cb80`，端口保持 loopback。
- R0 未完成项：独立 Windows HTTPS（含指定 IP/SNI 和 Python TLS）握手失败；HTTP 返回中间层 Beaver 403；网页工具无法访问。没有用服务器自身请求代替外部验收，也没有关闭证书验证。应用配置已生效，但 R0 外部验收门禁保留。
- R2 本地实现：`scripts/deployment_state.py` 保存健康运行版本的镜像 ID、OCI revision、配置文件及指纹、实际环境/命令、Compose 与 RAG/详情 active manifests；保留镜像标签。恢复前校验快照及数据库完整性，以冻结的配置/指针只读挂载恢复，保留宿主数据指针。相同组合重复发布不覆盖最后不同的回滚记录。
- R2 workflow：覆盖源码前先 capture；构建/启动/门禁失败恢复冻结组合；accept 校验目标 Git SHA 后才记录已验收版本。Dockerfile 与两个 Compose 增加 revision 传递；CI 加入快照回归测试。未在生产执行此新 workflow。
- R2 验证：`uv run pytest -q tests/test_deployment_state.py tests/rag/interfaces/test_private_deployment.py`：14 passed；Git Bash 对远程部署正文 `bash -n` 通过；新增脚本/测试 compileall 通过；diff-check 通过。未重复运行上一轮已通过且未改动的 Web/R1 全量测试。
- R2 限制：本机无 Docker CLI，因此真实镜像/配置/数据嵌套挂载、失败启动后的组合回滚尚未实测；不把 mock/文件测试写成真实 Docker 演练通过。R2 保持“本地实现，待隔离验收”，R3–R6 依赖门禁尚未满足。
- 修改文件：新增 `scripts/deployment_state.py`、`tests/test_deployment_state.py`；修改 `.github/workflows/deploy.yml`、`Dockerfile`、`compose.yaml`、`deploy/compose.local-full.yaml`、部署说明与本台账。保留上一轮全部 R1 改动。
- 下一执行包：在可用的隔离 Docker 环境完成 R2 组合回滚与失败/重复发布演练，完成 R0 独立外部验收，再进入 R3 数据基线对齐。生产应用部署与数据激活仍需对应授权。


## 11. R2 隔离演练与公网阻塞定位（2026-09-26）

- 用户要求“开始下一步”；本轮执行 R2 隔离验证与 R0 排查，未部署正式应用或切换正式数据。
- R0 新证据：Windows 匿名 HTTP 403 正文为 `Non-compliance ICP Filing`，iframe 指向阿里云备案拦截页；用户明确确认域名未备案，供自己和几个朋友使用。HTTP 阻塞已查明；HTTPS EOF 是否由同一机制引起未单独证明。公网验收保留为外部阻塞，不以更改 TLS/Nginx 掩盖，不代办备案或调整云资源。
- R2 新增：`scripts/verify_deployment_rollback.py`，独立 Compose 项目、镜像标签与临时目录，非 root UID/GID 1000，48 MiB/0.15 CPU/32 PID、无网络与端口，只使用合成 SQLite 与配置；不挂载正式数据。`deployment_state.py` 新增 `--image-repository`，演练不触碰正式 rollback 标签。CI 已加入相同隔离演练。
- 实际环境：服务器既有 Docker / Compose v2.27.0，复用已存在 Python 应用镜像；在独立容器中注入故障，不向正式服务注入故障。不另行安装 Docker 或下载应用基础镜像。
- 演练结果：A 健康版本 capture → 发布 B → accept 校验 B → 重复 B 不覆盖 A rollback → 启动不健康候选 → restore 恢复 A 镜像/配置/两个 SQLite 指针 → 宿主 B 配置/指针不变 → 对恢复后的容器再次 capture 和完整性校验，全部通过。
- 过程修正：首次演练因临时 Compose 文件名为 compose.json，未显式设置 COMPOSE_FILE，capture 找不到配置而失败；补齐 COMPOSE_FILE/PROJECT_NAME 后通过，随后明确非 root 用户复测再次通过。失败与成功运行均清理各自容器和标签，未删除其他资源。
- 最终通过项目：`r2-check-2e3298362cae`；服务器报告 `/tmp/elder-rag-r2-tools-girqxsw6/run/report.json`，本地报告 `artifacts/rag/p9-r2-rollback-validation/nonroot-report.json`（ignored）。该项目剩余容器和镜像标签均为零。
- 正式服务核验：仍 healthy；镜像 `sha256:0f21a6f91f90935d746a915311b4655a47e5b19de830120c0dc48c93ef12cb80`；StartedAt `2026-09-20T06:21:21.418904452Z`，RestartCount=0。没有改动生产代码、配置或数据指针。
- 本地验证：快照/私有部署测试 15 passed；Python 3.6 语法检查、远程部署 Bash 语法检查、diff-check 通过。未重复无变更的 R1/Web 全量验证。
- 结论：R2 组合回滚机制已完成本地实现与实际隔离容器验收；合成数据演练不等于真实游戏候选包、生产工作流发布或 R6 交付验收。R0 公网阻塞不妨碍继续 R3 的只读基线对齐与本地候选包设计。
- 下一执行包 R3：读取线上与本机 RAG/详情 manifest 的数据库/文档/实体基线指纹，明确可构建候选包及依赖；先形成兼容性报告，禁止直接覆盖线上指针或上传原始数据。R4 分支、R5 候选激活与 R6 仍待完成。


## 12. R3 数据基线复核与交付方案（2026-09-26）

- 本轮边界：只读线上元数据与数据库哈希，在本地进行完整 SQLite 对比并形成候选包方案；未上传数据、构建新正式库或切换任何 current 指针。保留已有改动及新出现的 `p10-player-quality-upgrade` 未跟踪目录，未修改其内容。
- 已证明本地镜像可代替线上完整数据调查：线上 RAG `p1-d0902c127b0685ea` 实际 DB SHA256 `b58780790f1cef4ff4a50b20047759a327b45c8b08aea529cb551e6a786e0e71`；详情 `p5-d07d5aa6eb0b1b07` 实际 SHA256 `445476e183ef1ab3e8b891fa30d400ccd308489719a8cbb19f5a7d4375ed065a`。二者与本地对应 DB 和声明 manifest 完全一致，无需导出线上游戏正文。
- 当前候选为 `p5-2a4e6f70c75f847e`，实际 SHA256 `c7a25c0040c76b4127434e07d0dc80ed11c11e61ca1f66d3e8698f9c6c579488`，声明的基线仍是旧 `p1-4529453fc01e697b`，不修改历史声明。
- 内容证据：13,988 个 chunks 去除 build_id 后所有列完全一致；候选与线上详情的 stats、acquisitions、relations、chunk_entities、detail_records、recipes、recipe_ingredients 等共有表内容相同。当前线上 RAG/详情组合共有实体没有修改，详情只多 39 个补充实体及对应别名，因此旧 base_build_id 不同本身不能推断内容不兼容。
- 引用证据：候选所用 43 个角色、8 个地点、9 个奖励实体、43 个搜索角色均存在于当前 RAG，缺失数为零。对话/说话者引用数为零，不宣称已有脚本或对话证据。
- 阻止直接整库替换的实质差异：候选相对线上详情新增 72 个技能实体、144 别名、5 事实；修改 2 个实体 subcategory；新增 structured_entities/facts/issues；weapon_skill_relations 从 487 扩至 9,547 且列结构改变。来源增加 6 行，也不能不加区分全部归为支线来源。这些非支线变化不得随本修复包静默发布。
- 输入可用性：线上 source_artifacts 声明的六项文件，在本地旧 RAG 构建中全部找到实际 SHA256 匹配副本；但当前 entities、theme_tags、weapon_skill_bindings、quality_report、p0_schema 与线上输入哈希不同。不能简单补齐旁路文件后用当前全量 P0 冒充线上重建。
- R3 决策：保持当前 RAG；以已核实的线上详情本地副本为不可变输入，在独立候选目录追加 R4 审计通过的六张 quest 表及必要来源。原业务表、列和内容哈希保持不变（新构建身份元数据除外）。新 manifest 记录实际基线和 P9 输入/审计指纹，不篡改旧候选基线。该方案沿用 schema-v2 加法契约，不引入非支线迁移；具体包构建与安全激活在 R5 实现。
- 包边界：私有包包含候选 SQLite、manifest、质量报告、必要许可归属；不包含原始游戏转储、原始旁路 JSONL、凭据或无关输入。因库中保留私有既有正文，只能在单独授权后通过私有通道传输；先进入候选目录，基线、哈希、路径、引用和非支线保真门禁通过后才允许显式激活。当前没有生成或发布可上线包。
- 可复现工具：新增 `scripts/audit_detail_compatibility.py`，只读打开 SQLite，先核验实际数据库哈希，再比较表结构/业务行指纹、增删改计数和支线引用，不输出游戏正文；新增五项回归测试并纳入 CI。
- 证据路径：`artifacts/rag/p9-r3-compatibility/REPORT.md`、`comparison.json`、`input-inventory.json`、`server-hashes.json`、`server-manifests.json`，均 ignored。comparison.json SHA256 为 `a3a1d84c2843c42d7f41021edfb40c14728c7e1738abb29eac324273aa888c2c`。
- 验证命令：`uv run python scripts/audit_detail_compatibility.py --rag-dir artifacts/rag/p1-d0902c127b0685ea --current-detail-dir artifacts/detail-v2/p5-d07d5aa6eb0b1b07 --candidate-dir artifacts/rag/p9-p5-detail-validation/p5-2a4e6f70c75f847e --output artifacts/rag/p9-r3-compatibility/comparison.json`；针对性测试通过，diff-check 通过。原 R1/Web 验证条件未变，不重复全套。
- 下一执行包：R4 先审阅米莉森与 DLC 分支代表的固定许可来源及 71 个候选，记录映射/非分支/未解决结论；有明确来源才写 reviewed_derivation，保留 unknown/game_script 边界。随后 R5 按本方案实现保留线上业务数据的候选包，R6 验收实际候选与应用组合。


## 13. R4/R5 修复及发布准备（2026-09-26）

- 用户已明确授权完成后续工作并直接发布；私有数据库通过 SSH 传输，不进入 Git 历史或公开制品。保留 P10 未跟踪目录。
- R4：固定许可来源的 71 个候选已逐项归类为 41 mapped、30 not_branch，配置绑定每项攻略文本 SHA256；文本或候选清单漂移会拒绝构建。41 条流程使用显式边，死亡 s99 不再自动成为正常后继。修正米莉森、瑟濂、柏克、赛尔维斯、菈雅及 DLC 互斥/可选路线；龙飨女巫区分未用秘药和用药后的坦白选择。Warrior Jar Shard 缺乏可靠阶段映射，撤回错误的正常阶段奖励绑定，保留 unmapped。
- 当前投影：41 流程、404 阶段、448 转移、8 已映射奖励。脚本证据仍为零，对话关联仍为零；所有未验证脚本状态保留，不把攻略审阅提升为 game_script。
- R5：新增 build_quest_overlay.py，从已核验线上详情副本追加六张 quest 表及必要来源，不重建 P0/装备/技能；完整比较业务行和 schema，仅允许更新构建身份。生成新 manifest、实际 RAG 基线、质量报告和兼容性报告，不自动选择生产指针。
- 候选：p5-e6a815ba6eb75c10，位于 ignored 的 artifacts/rag/p9-r5-candidates。私有包 SHA256：04acf98c1549922d3a6009770f9300eda50acea0672576fc87e436e6628f6670。仅包含 SQLite、manifest、报告与两项 MIT 许可。
- quest_release.py 实现严格归档成员白名单、文件哈希、SQLite/语义 manifest/逐表哈希/引用/线上基线/非支线保真验证，先不可变暂存，再显式激活。激活前冻结真实镜像+配置+指针，失败自动恢复并还原宿主指针/开关；成功保存代表流程验收结果。旧 sync-p9-content 工作流已移除线上原始数据重建逻辑，改为校验和激活不可变包。
- 后续应用部署保留已显式选择的私有 quest_enabled 状态；公共示例及未设置开关时仍默认关闭。
- 验证：全量后端 517 passed / 1 新测试 Windows 跨盘路径失败；修正测试注入方式后 ingest+snapshot 17 passed，发布包专项 4 passed（含实际私有候选重复构建一致性、质量篡改、路径穿越/符号链接拒绝）。Web verify 92 passed，typecheck/build/audit 全过，静态边界零违规。Python 3.6 语法校验通过。
- 实际候选 REST+UI 验收：关/开两种配置下，3 个角色详情均返回 200，支线分别隐藏/可用（阶段 5/9/10），Millicent 搜索候选由 0 变为 2，UI 200。报告 artifacts/rag/p9-r5-candidates/journey-report.json；未修改本地已有 RAG current 指针。
- 正在进行：服务器私有候选暂存、GitHub CI/应用部署、生产激活及 R6。域名未备案的阿里云拦截仍是独立公网阻塞，服务器内部验收不能冒充公网验收通过。


## 14. R6 生产发布与最终验收（2026-09-26）

- 发布提交：`052b43a004a2fc85dd6d3cfd18d0bc7c6ca493c3`（fix: repair quest branches and transactional private releases）。GitHub 私有仓库确认完成；[工作流 36220696923](https://github.com/styleliyu/ElderRingHelper/actions/runs/36220696923) verify/deploy 均 success，包含 hermetic backend、真实 Docker 隔离故障回滚、公共示例审计及 Web verify。
- 生产镜像：`sha256:2ff63008c1e37eb5f72d49d0fee1f84969c7f03e3c3650f0526d6c813f166255`，OCI revision 与发布提交一致，容器 healthy，仍绑定 `127.0.0.1:18081`，local-full、单 worker。
- 私有包通过 SSH 上传至 `/opt/elder-rag-private/p9-incoming-20260926/quest-release.tar.gz`；服务器使用已发布 `quest_release.py stage` 校验归档/逐文件/语义 manifest/SQLite/逐表哈希/实际基线/引用/原数据保真。暂存后显式 activate，成功启用私有配置总开关。
- 生产详情：`p5-e6a815ba6eb75c10`，数据库 SHA256 `96f9684f86838beba371ba4f7d9c7d8e6ae879c461eef10b6cae2ef03b700b38`；新增六张 quest 表、6 个必要来源，已有来源 modified/removed 均为零，其余业务表结构和去除 build_id 的业务行全部相同。41 流程、404 阶段、448 转移、0 对话关联。
- 原 RAG 未切换：`p1-d0902c127b0685ea`，实际数据库 SHA256 `b58780790f1cef4ff4a50b20047759a327b45c8b08aea529cb551e6a786e0e71`。
- 源站实际 HTTPS/Nginx 验收：根路径、UI、health、diagnostics、MCP、实际 JS/CSS 共 7 条路径匿名均 401；认证后根路径 307、页面/API/资产 200。MCP 普通 GET 无合适 Accept 时 406 是协议响应，另用真实 MCP HTTP Client 完成 3 次 get_entry_detail，全部成功。所有上述路径 noindex 生效；凭据只在服务器内存中用于验收，未输出或提交。
- 实际用户旅程：43 个角色详情均成功；勒缇娜/米莉森/龙飨女巫为 partial，阶段数 5/9/10。Millicent 支线搜索开启，返回 2 个候选；没有正常边流入 s99，米莉森背叛结局没有后继到协助结局。此前本地实际候选已验证开关两态、4 类非支线详情与 MCP 一致性。
- 回滚：当前快照 `/opt/elder-rag-private/releases/release-jetkyamm`；支线激活前快照 `/opt/elder-rag-private/releases/release-qd9wz2lj`（同一已修复应用镜像、总开关关闭、旧详情 `p5-d07d5aa6eb0b1b07`）。两者配置/Compose/指针/实际 DB 哈希完整性复验通过。执行 `cd /opt/elder-rag && python3 scripts/deployment_state.py restore --snapshot /opt/elder-rag-private/releases/release-qd9wz2lj` 可恢复该完整组合。旧应用镜像及更早发布快照仍保留。
- 新增失败激活回归：模拟代表流程验收失败，证明宿主配置、指针字节和运行时快照均恢复；测试使用 Linux 发布包 LF 换行，避免 Windows 测试环境伪造不同输入。此测试及本节记录不改变生产应用代码。
- 收尾验证：private_deployment、deployment_state、quest_release、quest_skeletons 四组最新测试 26 passed；diff-check 通过。
- 最终边界：源站修复上线完成，不建议整段回滚。公网复测 HTTP 403 / Server Beaver / 明确 ICP 拦截标记，HTTPS 仍 EOF；因此不能声称朋友通过该域名已可访问，也不把源站通过等同公网通过。脚本和对话证据仍缺失，保留 partial/unknown。
- 验收材料：服务器 `/opt/elder-rag-private/releases/{quest-release-report.json,p9-r6-origin-report.json}`；本地 ignored 的 `artifacts/rag/p9-r5-candidates/{journey-report.json,full-journey-report.json,server-origin-report.json,server-mcp-report.json,server-release-state.json,public-ingress-report.json}`。P10 未跟踪目录保持未修改、未提交。
