# P4-T2 词条修正反馈与离线审核

- 日期：2026-10-03。
- 目标与授权：依明确“完成P4-T2”完成 FB-011 / REQ-019；REQ-008、DEC-015、IF-014、INV-007/009、MIG-005同步核验。P4-T1已完成，本单独立验收；P3-T1/T3及P3阶段覆盖阻塞、P4-T3/T4未实施保持。
- 基线：HEAD `866d8a82097a69ee7fa96b3634651ef73542dc22`；保留已有P10/P3、随机、设置与主页修改。没有切换知识库指针、部署或调用外部模型。

## 结果与接口

详情底部提供默认折叠的“提交词条修正意见”。后端能力`entry_feedback=true`才显示；默认关闭、旧能力缺字段和诊断失败均隐藏。支持自由说明及最多三条HTTP(S)参考链接，显式说明不填写个人信息。仅使用安全DOM和纯文本回执，链接不抓取、不自动跳转。失败保留页内草稿；相同内容重试沿用随机幂等key，编辑产生新key；在途提交禁用控件，离页取消请求，成功后清空。草稿不写localStorage。

`POST /v1/entry-feedback`接收`schema_version=1/entity_id/build_id/content/reference_urls`及16–128位ASCII `Idempotency-Key`。说明1–4000个Unicode码点、链接合计2048码点、body≤16KiB，无附件、个人信息字段或任意额外字段。新的提交核验当前详情构建、实体和profile；public使用原只读public过滤，不回退本地源。事务提交后201返回opaque `receipt_id/status=submitted`；同key同payload200原回执，冲突或新提交build过期409；跨源403，关闭404，输入422，过大413，频率429，存储/容量503。所有响应no-store，不把正文或路径放入错误或日志。已持久化回执在同profile下可跨build变化重放。

事实库、检索与MCP没有反馈读取入口；意见只进独立`feedback.sqlite3`。离线accepted只是审核决定，后续修正仍须正常数据构建和验收。

## 本地启用与安全边界

示例仅用于另行允许的本地验收配置；仓库默认配置保持关闭：

```toml
[feedback]
enabled = true
directory = "artifacts/rag/p10/feedback"
allowed_origins = ["http://127.0.0.1:8000"]
trusted_proxies = []
```

启用要求明确origin；公网反代需填写精确HTTPS origin并按实际socket peer配置代理CIDR。缺Origin时仅允许有效同源Referer，不依赖Host、宽泛CORS或历史Basic Auth。`elden-rag serve`在反馈启用时设置`proxy_headers=False`；直接用其他ASGI启动器也必须禁用代理头预处理，保持真实peer用于allowlist验证。代理链从右向左解析至第一个不可信地址；任意客户端X-Forwarded-For不能重置限额。

单worker。滚动10分钟每客户端5次、UTC日全站500次；回执、幂等hash、计数在SQLite事务内一起提交。每日随机盐HMAC不存原IP；前一日盐用于跨午夜窗口，旧客户端计数仅留窗口所需时间，次日新写清理过期盐和日计数。重启不重置日额度，同key重试不耗额度。

独立私有目录拒绝静态目录、源码/数据目录或事实库目录重叠。Windows新目录移除继承、仅授予当前账号，启动检查已有ACL，已有不安全目录拒绝而不静默修改；POSIX目录0700、库0600。SQLite schema_version=1，未知版本拒绝；DELETE journal、synchronous=FULL，预留整个库大小及页日志开销，总目录含库、journal/WAL及管理员日志100MiB上限。无反馈正文应用日志。容量满拒绝新写，不自动删除旧意见。

## 离线管理、保留与回滚

```powershell
uv run elden-rag feedback --directory artifacts/rag/p10/feedback list
uv run elden-rag feedback --directory artifacts/rag/p10/feedback export --output <新的私有JSONL路径>
uv run elden-rag feedback --directory artifacts/rag/p10/feedback review <receipt_id> accepted
uv run elden-rag feedback --directory artifacts/rag/p10/feedback backup --output <新的私有SQLite路径>
uv run elden-rag feedback --directory <空私有目录> restore --source <备份SQLite路径>
uv run elden-rag feedback --directory artifacts/rag/p10/feedback prune --confirm
```

list默认100、最多200项，仅元数据，支持status/offset；export为一致事务快照中的全部记录，不在终端打印用户文本。新导出和备份独占创建并限制文件权限，禁止覆盖已有输出，备份须在独立目录。SQLite backup和integrity_check校验后恢复到空目标；管理员离线关闭服务后执行恢复。90天不是自动TTL；只有显式prune删除早于90天的意见，不清空当前额度，也不影响知识库。到期清理是逻辑删除，不承诺旧备份或SQLite空闲页的物理擦除。

关闭`feedback.enabled`隐藏表单并返回404，保留已有库；应用/Web回滚与反馈数据分开，不能删除反馈目录或把它装入镜像/Git/静态资产。回滚后仍可使用当前离线管理工具审阅或备份。当前未启用线上写入，部署、私有卷挂载和线上恢复另行授权。

## 验证与恢复点

本地证据目录：`artifacts/rag/p10/p4-feedback/`（Git忽略）。

| 验证 | 结果与证据 |
|---|---|
| Python聚焦 | `uv run pytest tests/rag/storage/test_feedback_repository.py tests/rag/interfaces/test_entry_feedback.py tests/rag/interfaces/test_ui_shell.py tests/rag/test_config.py -q --junitxml=artifacts/rag/p10/p4-feedback/final-focused.xml`：64 passed / 1 POSIX权限检查按平台跳过 / 1依赖弃用warning；覆盖并发幂等、跨重启与午夜额度、500次日额度、XSS/SQL文本、输入/代理/跨源/关闭、容量和磁盘/不可写故障，以及审核/90天清理/备份恢复 |
| Web | `npm --prefix web run verify`：23文件、151测试、typecheck/build/静态发布审计通过；反馈10项含重试key、编辑、故障草稿、Unicode、离页取消和真实client header |
| 真实Edge | 1440/360px，真实public-demo API：201持久化、丢失回执后200原回执、连续点击单请求、键盘展开、纯文本、无横向溢出；`browser.json`及两张截图 |
| 全量Python | `uv run pytest -q --junitxml=artifacts/rag/p10/p4-feedback/full.xml`：744 passed / 1 failed / 2 skipped，720.75s。唯一失败为UI能力列表旧断言未包含新增`entry_feedback=false`；已更新并在最终64项聚焦中复验通过。没有把该次全量写成零失败；最终小范围加固、双profile/hash与回执跨build检查均由最终聚焦覆盖，未重复12分钟全量 |
| 兼容与隔离 | 默认关闭不创建库；public实体/详情build绑定与原详情响应不变；已有意见在关闭后保留；审核不写事实 |
| 文档 | 六阶段21任务、P1-T1原文、FB-011关联及契约指纹已核对；原始严格校验器的历史设计任务编号约束和P3前序阶段要求列为显式例外，记录于`document-checks.json` |

改动文件：`src/elden_rag/domain/entry_feedback.py`、`storage/feedback_repository.py`、`interfaces/feedback.py`、`interfaces/feedback_cli.py`、`interfaces/api.py`、`interfaces/cli.py`、`config.py`；Web `entry-detail/feedback.ts`、`entry-detail/page.ts`、`api/client.ts`、`api/types.ts`、`styles.css`及聚焦回归测试、UI能力断言。生产依赖与知识schema不变。

P4-T2已完成本地实现及验收；最终聚焦、Web和真实浏览器证据齐备，发布边界审计passed。POSIX权限分支在Windows未运行，Windows真实私有ACL与不安全已有目录拒绝通过；满盘通过SQLite提交故障注入验证，未填满实际磁盘。原始全量单项断言失败及后续复验均保留。恢复点为本文件与上述忽略证据目录；下一步仍受P4-T3单项授权和P3门禁约束。
