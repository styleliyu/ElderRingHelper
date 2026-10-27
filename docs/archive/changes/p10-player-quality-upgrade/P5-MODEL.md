# P5 受控模型评测与人工审阅

2026-10-03，依据“完成P5”独立接续已完成的P4-T4。P5-T1本地入口已实现；P5-T2已准备证据草稿，缺具体供应商/模型、价格与预算、外发许可和人工审核，保持阻塞。P3-T1/T3覆盖门禁不变，P6未实施。不把模拟传输当真实模型，不由代理冒充人工审阅者。

## 实现与边界

新增`evaluation/answer_live.py`、`evaluation/answer_review.py`及`interfaces/answer_live_cli.py`，在原CLI注册`benchmark-answer-live`和`review-answer-run`。复用EvidenceBundle、PromptBuilder、OpenAICompatibleProvider、结构解析和引用审计；使用固定证据快照，不重新检索或自动选择模型。不新增依赖、事实库表、Web/API字段或默认联网行为。

计划严格拒绝未知字段，绑定每案完整Bundle哈希、来源会话/问题族、dev/regression、人工预期及外发/许可审核依据。public-demo中夹带私有证据直接拒绝；local-full不能因本地可读而自动外发。仅本次具体计划经审核后才可标记authorized。旧EvalCase的not_authorized不改写。

必须指定供应商、模型、HTTPS地址、凭据环境变量**名称**、请求数（包含重试）、重试数、输入/输出上限、超时、币种/费用上限、输入/输出单价、价格来源/核查日期。还须提供供应商token计数上界及输出限额语义的核查依据`token_bound_ref`，明确消息额外开销`input_overhead_tokens`及支持的`output_limit_field`（max_tokens或max_completion_tokens）。不假定所有兼容端点的计费/分词相同。

输入预算使用完整提示UTF-8字节数加已核验消息开销，不使用原有四字符估算器作为收费硬上界。计划模型必须适用这个上界；无法验证时不执行。输出限额实际写入请求。费用用Decimal保守预留，失败/超时也占用完整上界，不因没有usage或重启释放；实际返回用量及其估算费用另记，未知用量单列。若服务返回用量超出约定，标记usage_limit_violation并停止后续请求；这能检测供应商违约，但不能撤销已发生的费用。实际账单仍须核对。

默认dry-run不读密钥、不创建run、不联网；输出可检查的计划/代码/配置/提示/证据指纹、每案阻塞、费用上界及可能提前停止的提示。缺必填字段拒绝退出2，已成型但审核未齐的计划dry-run退出1；均为零请求。执行前所有案例完成预检，任何许可/输入缺口均拒绝整批。

## 持久化与恢复

真实run只能写Git忽略路径，run ID不能逃逸路径。`manifest.json`独占创建并保存完整计划与当前源码树指纹；不覆盖已有run。每次请求前独占创建并fsync `attempt-N.json`，再发送；响应、耗时、usage、实际模型标识和输出存`response-N.json`，每案终态存`result-ID.json`，汇总另存不覆盖的`report-UUID.json`。日志/终端不输出问题、证据、答案或密钥，异常不透传供应商原文。敏感模式扫描不是任意个人信息识别器，内容外发仍依赖逐Bundle审核。

运行中使用独占`running.lock`阻止并发执行。`--resume`要求计划、源码、配置引用及提示完全一致；仅继续从未请求过的案例，已有终态不重发。最后响应已落盘则恢复该响应；仅有预留记录则记interrupted_unknown，不猜测服务是否收到请求，也不自动再发。失败重试只在最初运行中按明确限额执行。预算停止保留原案例分母，不能借resume扩容。

进程强制终止可能留下锁；必须先确认该run没有仍在运行的进程，再由操作者移走精确的`running.lock`，然后resume。损坏/部分写入文件拒绝恢复，不静默覆盖。原run保留审计；新计划需要新run ID。返回的model revision不可锁定时明确标注无法完全重放；供应商声明版本也不冒充独立核验。

## 人工审阅与分母

`review-answer-run --template`输出未审核模板：审核人/日期为空、full_answer_read=false、判断未填，不能直接导入作为完成记录。人工阅读manifest中证据与各result中**完整answer和claims**后填写。

审阅绑定run manifest、完整结构输出（包括answer/claims）及Bundle哈希；修改答案、证据或来源计划后旧审阅失效。spans使用Python Unicode字符偏移，按顺序无缝覆盖整个answer，每条事实尽量单独划段，非事实也需标记nonfactual；每个结构claim另按索引恰好审核一次。这样正文中未列入claims的断言也进入人工检查。支持项须引用Bundle内证据，不能伪造证据ID。人工可填supported/unsupported/uncertain；条件遗漏、过度确定、重大误导、是否达到预期分别记录。

程序能检查覆盖与哈希，不能证明填写者确为人类，也不能自动判定nonfactual标注是否诚实；本次未填任何真实人工判断。审阅文件独占保存在`review-ID/`，新修订使用新ID。成功答案未审核时不计通过。完整答案通过率分母是全部计划案例；片段支持率和claim支持率各用已人工审核的事实片段/claim，引用率用结构审计claim，非ok率按全部案例计算并保留逐类状态。流程完成与质量通过分开；预算停止/未知中断仍使流程incomplete。独立评测始终incomplete，不用同会话样本声称泛化提升。

## 本次本地准备

忽略目录`artifacts/rag/p10/p5/`保存：

- `prepare-draft.py`：只读当前词法库并冻结具体案例；首次环境缺ELDEN_RAG_DATA_ROOT时拒绝，随后按P1既有说明显式绑定仓库data后成功。
- `plan-draft.json`：5条engineering-dev-v2名称查询；供应商/模型/价格/预算为null，expectation_review=pending，remote_use=not_authorized。
- `preparation.json`：原案例、配置、SQLite及每案Bundle/提示哈希；6/11/2/11/10条证据，共40条，全部为私有证据，未外发。

检索build为`p1-db6ca646892d43cc`，SQLite SHA256为`c9322cfcf73415e45f7a3e09a0eee5cfcd013aaa81f0d649a88dbfdc8b1a81f5`。这不是未激活P3详情库的质量验收；原名称搜索预期需人工调整为回答语义预期。模型与价格未选定，未编造价格来源。原案例文件与当前两库指针未改。

## 操作入口

先在本地草稿填齐已确认的运行条件，逐案核验许可和预期；本次草稿不能直接执行。不要把密钥写入JSON或命令参数。

```powershell
uv run elden-rag benchmark-answer-live --plan artifacts/rag/p10/p5/plan-draft.json --run-id actual-001
# 核对dry-run后，显式执行；密钥由计划指定的环境变量提供
uv run elden-rag benchmark-answer-live --plan artifacts/rag/p10/p5/plan-draft.json --run-id actual-001 --execute
# 仅恢复同计划、同源码且未请求的案例
uv run elden-rag benchmark-answer-live --plan artifacts/rag/p10/p5/plan-draft.json --run-id actual-001 --execute --resume
uv run elden-rag review-answer-run --run-dir artifacts/rag/p10/answer-live/actual-001 --template artifacts/rag/p10/answer-live/actual-001/human-review.json
# 人工完整填写后导入
uv run elden-rag review-answer-run --run-dir artifacts/rag/p10/answer-live/actual-001 --review artifacts/rag/p10/answer-live/actual-001/human-review.json
```

完整字段定义见LivePlan/LiveCase与HumanReview/CaseReview；这些是加法离线JSON格式v1，不改变旧TrialRecord、EvalCase或线上持久化。

## 验证与回滚

- 聚焦：`uv run pytest tests/rag/evaluation/test_answer_live.py -q`：40 passed，XML在本地`focused.xml`。涵盖缺项、价格、许可、public隔离、默认零联网、真实请求输出限额、费用/重试、usage超界、日志脱敏、并发锁、旧run保护、源码变化、中断两种恢复路径、审阅全覆盖/哈希/伪造引用/模板拒绝和准确分母。
- 既有模型及接口回归：首次29个新测试连同answering、test_answer_interfaces及test_answer_sessions共95 passed/1已有Starlette弃用警告，20.43s。
- 全量Python：792 passed、2 skipped、1已有Starlette弃用警告，762.58s，见`full-suite.xml`。本次全量收集时包含29个新测试；随后恢复/模板/审阅计数细化由最终40项新测试和全部旧模型/接口合计106 passed（23.88s，1相同警告）覆盖，见`final-regression.xml`，不把全量数字改写为包含后增测试。两跳过分别为本机无符号链接创建权限、Windows不适用POSIX mode检查。
- `uv run elden-rag audit-release --project-root .`：passed，9文件、0违规。
- 未填草稿dry-run被拒绝（退出2），未解析凭据或发送请求。P5-T2真实请求数0，实际成本0，无真实答案或人工通过率。

本轮无Web变动，不重复浏览器旅程。回滚仅撤销CLI中两处注册/分派及三个新增模块；保留此前用户的CLI反馈功能与全部既有工作区修改，保留本地run证据。无需数据库迁移、切换指针或部署；不要用整文件reset覆盖并行已有工作。

## 恢复点与未完成项

P5-T1工程齐备；P5-T2需要项目所有者给出供应商/模型、可用配置或环境变量名称、预算与币种、允许外发的Bundle范围。选型后核查官方价格及token/限额语义、完成预期和许可审核，再检查具体dry-run并执行。成功答案必须由人工逐项审阅；缺任何一项不关闭P5，不开启P6，也不把P3遗留覆盖写成已解决。

## 继续完成P5/P6后的恢复点

最新“直接完成整P5与P6吧”已授权继续全部工程与审计，允许P6独立接续；上段“不开启P6”由该最新授权更新，P5真实语义和P3数据总门禁仍保持。当前进程没有可用的已知供应商凭据，配置默认disabled，Web BYOK只在服务内存；未从无关应用或账号中搜取密钥，也未联系第三方。

为减少待选项，已核查DeepSeek官方文档并另存`artifacts/rag/p10/p6/model-candidate.json`，原草稿不变。候选模型`deepseek-flash`，按峰时缓存未命中输入US$0.30/百万token、输出US$1.20/百万token准备保守计价；拟定5次请求、0重试、每次输入上限100000、输出2048、总上限US$0.25。这是待审核候选，不伪装成用户已确认预算。[官方模型与价格](https://api-docs.deepseek.com/quick_start/pricing/)

API文档支持`max_tokens`，当前默认thinking模式；正式执行应冻结实际模式与输出需求。[官方Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) 其token说明给出字符换算近似值并以返回usage为准，尚不能据此声称字节计数/消息开销已得到严格上界核验，因此候选`token_bound_ref`和开销仍为空、dry-run拒绝执行。[官方token说明](https://api-docs.deepseek.com/quick_start/token_usage/)

2026-10-03核查不代表未来价格不变。若用户提供另一供应商，按实际配置重新绑定价格/模式/许可；无凭据或人工输入时不把候选改成运行成功。P6工程对照和逐需求审计见[P6-AUDIT.md](P6-AUDIT.md)。
