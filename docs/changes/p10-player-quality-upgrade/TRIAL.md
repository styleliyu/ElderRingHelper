# P10 本地实际试用

P1-T1记录入口保留。2026-09-26已收到首轮14项真实反馈并归档为允许未知字段的草稿，见 [P1基线](P1-BASELINE.md)；本模板继续用于新的完整实际试用。自动校验通过只代表格式合格，不代表任务解决、语义正确或P1完成；不要求固定人数或条数。

## 1. 保存范围

原问、结果和个人判断只保存在 Git 已忽略的 `artifacts/rag/p10/`，默认归你所有，不上传、不公开。不要记录姓名、联系方式、密码、Cookie、请求头或密钥。不要导出 HAR 或整个聊天历史。只保存本次搜索的响应正文和必要的操作说明。

撤回试用时可在文件管理器中核对并删除本次会话的记录和结果文件；保留其他会话。校验入口只读，失败也不会改写原始文件。公开或模型外发需以后逐项审核，可外发不等于可公开。常见凭据扫描不能识别所有秘密或身份信息，保存前仍需人工检查。

## 2. 打开当前本地应用

从仓库根目录按 [README](../../../README.md#p4p6-接口详情与-web-ui) 的方式运行已有应用：

```powershell
$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\data).Path
uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000`，进入检索页。若 Web 尚未构建，先执行 README 中的 `npm --prefix web ci` 和 `npm --prefix web run verify`。服务缺少数据时依 README 的构建流程处理，不能改用公开演示并将其当作完整数据结果。此次先使用本地检索、详情与关系，不需要启用远程问答或填写密钥。

## 3. 自己提问，保存实际结果

先检查目录的忽略规则：

```powershell
git check-ignore artifacts/rag/p10/raw/trials.jsonl
```

命令应输出该路径。记录目录和空模板已准备在 `artifacts/rag/p10/raw/`；若需另建会话，复制模板到新文件，不覆盖旧记录。其他检出环境可在检查忽略规则后创建该目录，从 [空模板](TRIAL.template.json) 复制到本地再填写。

选择一个你确实想完成的目标，用自己的话提问：

- 根据记得的效果或用途找到物品。
- 确认某件装备的获取方式和必要条件。
- 比较自己关心的装备属性、适用场景或限制。
- 查清人物之间的关系，并判断证据能支持到什么程度。

这些只是任务目标，不是指定问句。受到本列表引导的提问填写 `task_guided`；事先自己产生的问题填写 `spontaneous`。首轮本人使用填 `self_trial`。当前 P9 台账有私有源站验收证据，但本轮尚未核验本地支线可用性；首轮先做以上非支线任务，保留支线覆盖缺口。

每次尝试后：

1. 原样记录输入，不润色；同一目标下的改问保持相同 `session_id`、`problem_group`，递增 `attempt_order`。
2. 用浏览器开发者工具 Network 找到本次搜索请求，复制 **Response 正文**到本地 `raw/results/` 下的 `.json` 文件；不要复制请求头。从响应读取 `build_id`，不能使用另一次构建的 manifest 值代替。失败请求保存错误正文或 `.txt` 操作记录；如果无法核实 build，保留草稿，校验前补齐版本。
3. 保存筛选条件、分页/详情操作和看到的情况到 `.txt` 或 `.md`，在 `result_refs` 一并引用。浏览器可复制搜索链接，但不对外分享含私人问题的链接。
4. 本人选择 `solved` / `partly_solved` / `not_solved` / `uncertain`，并在 `outcome_notes` 说明为什么。找到一条结果不自动等于完成任务。
5. 记录实际使用日期、代码与配置指纹。若浏览的是其他服务，必须使用该服务版本和配置，不能用本机值冒充。

本机版本命令：

```powershell
git rev-parse HEAD
git status --short
Get-FileHash config/rag/local-full.toml,config/rag/ranking.toml,config/rag/lexical.toml -Algorithm SHA256
```

哈希填入时转为小写。`config_sha256` 至少包含实际 profile 及其使用的配置文件；若使用本地覆盖，记录其指纹而不复制密钥。工作树若有运行相关改动，另存差异说明/本地补丁并加入结果引用，不能只靠 HEAD 表示运行版本。

## 4. 记录格式与校验

`raw/trial-template.json` 是空模板，不是真实记录，留空字段会被拒收。填写后另存 `raw/trial-001.json`。字段约定见 [TrialRecord](../../../src/elden_rag/evaluation/trial_records.py)：

- `schema_version` 固定为 `1`；三个 ID 使用匿名 ASCII 编号，不填参与者姓名。
- `occurred_on` 使用 `YYYY-MM-DD`；`attempt_order` 从 `1` 开始。
- `query`、`task_goal`、`outcome_notes` 为非空原始记录。
- `code_revision` 为完整 40 位提交；`build_id` 来自实际响应；`profile` 为实际 `local-full` 或 `public-demo`。
- `config_sha256` 是配置标签到 64 位小写 SHA-256 的映射。
- `result_refs` 是相对于 `artifacts/rag/p10/` 的文件路径，例如 `raw/results/trial-001.json`；必须存在且为 UTF-8 JSON/TXT/Markdown。不接受根目录外文件、网络路径或符号链接逃逸。

将手动填写的 JSON 追加为单行 JSONL（重复执行会追加重复记录，校验器会拒收）：

```powershell
$trialRecord = Get-Content -Raw -Encoding UTF8 artifacts/rag/p10/raw/trial-001.json | ConvertFrom-Json
$trialLine = $trialRecord | ConvertTo-Json -Depth 20 -Compress
Add-Content -LiteralPath artifacts/rag/p10/raw/trials.jsonl -Value $trialLine -Encoding UTF8
uv run python -m elden_rag.evaluation.trial_records artifacts/rag/p10/raw/trials.jsonl --report-root artifacts/rag/p10
```

退出码 `0` 表示格式通过；`1` 表示需修正，会显示行号和错误类别，不回显原问、密钥或私有路径。原始文件不被修改。空文件不会被算作完成。

完成后在当前任务提供记录文件路径即可。下一步人工核验预期、证据、许可和版本，再按同会话/问题族的连通分组冻结案例。已曝光首轮反馈只用于dev/regression；独立保留集不足时显示incomplete，不阻挡已授权的工程复现，但不能宣传独立质量提升。不要把功能愿望或历史字段不全的草稿硬填进严格TrialRecord；P1的工程查询与真实试用分开记录。
