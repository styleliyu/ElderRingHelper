# P4 手动进度与提示分级交付

2026-10-03，依用户明确“完成P4-T3,P4-T4”完成两项本地实现与验收。P4-T2与Wiki前置已完成；本任务独立接续，不关闭P3-T1/T3及P3覆盖门禁，不实施P5/P6、激活数据或部署。

## 范围与方案

`web/src/quest-player/state.ts`计算手动状态、互斥冲突与候选，`storage.ts`负责浏览器记录和版本冲突，`view.ts`在构造DOM前决定可见内容。详情页复用现有安全Wiki步骤渲染器及mentions，不新增生产依赖、事实库表、写入API或来源数据。`config.py`新增默认false的`ui.quest_player_enabled`；既有`/v1/diagnostics`仅添加可选布尔能力，旧配置/客户端兼容。

实施顺序：先完成手动状态/存储与独立开关，再接入分级DOM过滤，最后完成真实资料旅程、关闭与回滚验证。此前P4-T1/T2和所有既有工作区修改保留。

初始阶段/条件均未知。玩家主动选当前阶段、标记完成/未完成、确认条件和分支；候选只依据原显式normal/optional/exclusive/failure/terminal边，不从显示排序推测流程。未完成/未满足阻塞，unknown保持待确认；可选/失败/互斥分支还需主动选择。终止分支仍以来源阶段和显式条件判断，不自动标记整条支线完成。互斥多选、替代结局同时完成或选择与完成记录矛盾会暂停候选并要求复核；仍可撤销、取消选择或修正状态。

本地三个记录槽可切换。它们只是浏览器手动记录，不对应读取到的游戏存档。撤销仅限本页最近30次变更，刷新后保留进度而清空撤销历史；重置需两次确认，只影响当前支线/槽/版本。操作后恢复控件焦点，支线首次仍折叠。

## 提示与数据边界

- low：只有中性阶段编号、手动状态及候选类型，不挂载原文、标题、奖励、地点、链接或分支说明。
- stage：当前与手动已完成阶段可以逐一主动揭示；此前未分级自由文本整段隐藏。明确点击“主动揭示阶段原文（可能提及后续剧情）”后才复用原步骤。目录仅包含已揭示且仍符合当前/完成资格的阶段；指向未来未揭示阶段的整个分支行被过滤。
- full：主动选择“完整流程·揭示全部剧情”后显示全部；该明确偏好可随当前记录恢复。切回low立即移除所有原内容DOM。

独立“依据与出处”区可能含未来对话，玩家模式下整体不渲染；步骤内依据只随已揭示阶段出现。普通折叠、URL锚点与浏览器返回不会替玩家揭示原文。当前已揭示自由文本仍可能提及后续剧情，不声称自动语义脱敏、全站防剧透或游戏脚本条件均已验证。搜索、随机、人物星图、词条概览和其他区块不属于局部保护范围，界面明确提示。

服务仍发送原只读详情响应，浏览器内存可以持有完整资料；保护对象是本页支线DOM、辅助阅读和复制文本，不是网络权限。进度与选择不发往服务。所有原文继续使用安全文本节点/已审核mentions，不以CSS隐藏或折叠冒充过滤。

## 存储、兼容与开关

localStorage前缀`elden-rag:quest-player:v1:`，键后为JSON数组`[profile, quest_id, slot, version]`。version优先详情data_version，缺则详情build_id；都缺使用临时模式。值含schema_version=1、上下文、SHA256完整支线语义指纹及ID/选择，无原文、密钥、旗标或个人信息。指纹覆盖全部提供字段，正文、条件、分支或依据变化都要求复核。

坏JSON、未知ID/枚举或同版本语义冲突不自动覆盖；用户可先在浏览器工具查看旧记录，再主动重置当前键。发现旧版本提示复核，但不导入或删除旧记录。存储禁用/超额时明确临时模式；写失败保留此前持久化记录。跨标签storage事件或写前检测到旧值变化时冻结旧页修改、提示刷新。浏览器localStorage没有多键事务，写前比较与事件能防常见旧页覆盖，不承诺跨进程同时写入的原子CAS。

本轮实际仓库配置保持关闭。管理员后续本地启用示例（须绑定已验收的Wiki详情库，不能仅切开关假设数据具备）：

```toml
[search]
quest_enabled = true

[ui]
quest_player_enabled = true
```

可用能力还必须满足detail开关。开关关闭时不读取、枚举、修改或删除进度；恢复P3默认折叠Wiki。既有master gate关闭时API不提供流程。诊断读取/摘要失败时页面不挂载原流程及独立依据、不读写进度；其他详情仍可读。没有新增公开进度API。

## 资料与验证

本次复用已验收的不可变Wiki库`p5-537db4bd7c10f002`；未重建数据，未切正式两库指针。P9原来源和脚本unknown/partial边界保持，P3-WIKI原三流程审核仍有效。

三条选择依据沿`config/quest_representatives.json`：勒缇娜`er:npc:122800`（本体、正常/失败/终止）、米莉森`er:npc:134800`（本体、互斥结局）、龙飨女巫`er:npc:140600`（DLC、可选/多种互斥/终止）。真实API稳定阶段数5/8/9，满足所需边类型；unknown及坏数据另用明确夹具验证。浏览器手动选择是工程验收脚本，不表示真实玩家完成了游戏任务或完整脚本语义验证。

证据目录：`artifacts/rag/p10/p4-player/`，仅本机忽略目录，真实资料截图不纳入Git或公开发布。

| 检查 | 实际结果 |
|---|---|
| 聚焦Python：`uv run pytest tests/rag/interfaces/test_quest_player.py tests/rag/interfaces/test_ui_shell.py tests/rag/application/test_quest_feature_gate.py tests/rag/test_config.py -q --junitxml=artifacts/rag/p10/p4-player/focused.xml` | 45 passed；含独立/master/detail八组合、旧配置默认false、严格布尔、REST旧接口和无进度写API；现有Starlette弃用warning1 |
| `npm --prefix web run verify` | 24文件/167测试，typecheck/build/audit通过；16项新增状态/存储/DOM/页面开关测试。日志web-verify.log |
| 真实Edge1440/360×三条流程 | 六旅程通过：键盘展开、low无原内容DOM、stage主动揭示、full显式、刷新、切槽、撤销、两步重置及作用范围、互斥冲突/撤销、边类型与无横向溢出；browser.json与六张截图，JS异常0 |
| 真实服务关闭与整版回滚 | 独立开关false恢复5阶段Wiki；master false给0阶段；另从HEAD `866d8a82097a69ee7fa96b3634651ef73542dc22`读取172份旧源码/Web及40份配置/schema，在独立忽略目录构建旧Web、运行旧API/reader和同一Wiki库，恢复5阶段；三组合均0进度读/写且已保存记录不变。browser.json、rollback-code.json、rollback-build.log |
| `uv run pytest -q --junitxml=artifacts/rag/p10/p4-player/full.xml` | 763 passed、2 skipped、1现有Starlette弃用warning，753.99s；无失败。跳过为本机符号链接权限、POSIX权限分支；对应Windows反馈ACL测试通过。full.xml/full-test.log |
| `uv run elden-rag audit-release --project-root . --report artifacts/rag/p10/p4-player/release-audit.json` | 9文件、0违规、passed |
| compileall / diff / 文档 / 不可变输入 | 结果见document-checks.json与final-checks.json；六阶段21任务、P1-T1原文及正式配置/两库指针/既有Wiki库哈希保持 |

首轮Python八个新gate测试因测试夹具未指定`public_only=True`失败，生产隔离正确拒绝；修正夹具后45项全通过。首轮浏览器测试服务传入facade且未显式detail开启，按旧装配规则关闭详情；改用项目正常service+config装配后真实API及六旅程通过。整版回滚首次只复制旧源码/Web，缺旧代码默认读取的query-rules配置；补充HEAD配置/schema快照后成功启动并通过回滚，未更改原配置。上述均未修改生产隔离/装配规则来放宽验证。

旧严格文档校验器原始结果保留：语义校验仅因DESIGN既有任务编号引用返回非零；执行audit同项及P4四任务“前序P3未关闭须阻塞”共5项。沿原交付惯例只对既有历史/范围引用和所有者明确单项授权记录窄例外，未改校验器或删除P3阻塞。独立检查确认6阶段/21任务、P1-T1逐字保持、53个本地链接、需求映射、契约指纹及6个受保护输入哈希通过；无其他执行audit错误。精确原始错误与例外理由见document-checks.json，不能将例外检查表述为原严格校验无错误。

## 回滚与恢复点

独立功能回滚：`ui.quest_player_enabled=false`并重启，保持master设置，回到已交付Wiki；所有本地进度保留。master回滚：`search.quest_enabled=false`停止原流程API/检索/问答输出，也使玩家能力false。整版回滚：恢复旧代码/Web与原不可变详情库组合；新字段为可选、进度只是浏览器加法键，旧客户端和旧库不依赖它，无数据库迁移或删除。本轮实际运行HEAD旧代码/reader及旧Web，在loopback端口8786读取同一Wiki库完成验收，0进度读写且原记录保留；这是本地回滚能力验证，未回滚线上站点或覆盖工作区。

恢复依据：本说明、EXECUTION任务证据、三条既有Wiki API、上述测试/脚本/报告与protected.json文件哈希。临时loopback服务和独立headless浏览器在验收后关闭，不保留线上运行。

当前阻塞：本两任务无；P3-T1/T3与P3阶段仍阻塞。P4四项功能工程齐备，但阶段状态保留前序P3未关闭的门禁，P5/P6未实施且未获得本轮授权。下一步按用户后续范围继续，默认不启用或部署玩家模式。
