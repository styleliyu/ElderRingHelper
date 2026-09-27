# P3 Wiki 支线交付记录

- 目标：完成 P3-T4，连续阅读阶段、确定映射的正文跳转、返回阶段恢复。
- 当前状态：P3-T4完成；用户明确指定本任务，P3-T3与P3-T1的全范围缺口仍独立阻塞，不解除P3退出门禁。
- 方案：复用 P9 已审阅流程与稳定 ID；离线 `quest_mentions.jsonl` 绑定原文字段、Unicode code point 偏移、唯一实体和既有证据。加法只读表保留旧库可读；旧响应仍以纯文阅读。前端以安全 DOM 展示目录、步骤、条件、警告、分支和可展开出处，使用浏览器历史项恢复展开/阶段/焦点/滚动。
- 边界：无新增来源或生产依赖；不改剧情、原 P0、冻结分母、当前数据指针或部署；不实施 P4 的进度和防剧透过滤。
- 已完成：Wiki布局、安全mentions投影、导航恢复、独立包/详情库、真实API与浏览器代表旅程、兼容/关闭/隔离/详情审计。读取P9第14节交付记录，核验41流程、43关联角色、404稳定阶段、448显式转移；CodeGraph核对直接调用链。默认配置总开关仍关闭，只在本地验收服务显式启用。
- 修改文件：domain/entry_detail.py、domain/quest_text.py；ingest/quest_mentions.py、quest_detail.py；application/entry_detail_service.py；storage/detail_builder.py、detail_repository.py、schema_v2.sql；scripts/build_p10_quest_mentions.py、accept_p10_quest_wiki.py；对应ingest/application/storage测试；Web api/types.ts、entry-detail/{registry,quest-text,quest-navigation,page}.ts、app.ts、styles.css、quest-wiki.test.ts；本目录设计、执行、反馈和状态文档。部署及已有P1/P2/P3修改保留。
- 关键命令与结果：详见下表；完整本地记录在`artifacts/rag/p10/p3/wiki-v1/`，均为Git忽略产物。
- 决策：明确指定 P3-T4 允许独立接续；对应计划依赖将具体化为已完成 P2-T4 + 本单 P9 门禁，P3-T3 不冒称完成。
- 当前阻塞：本单无；全范围获取/敌人数值、关系与P3阶段另保留阻塞。
- 下一步：P3-T5任务包可接续准备，本轮不执行。数据激活/部署不包含在本次交付。

## 行为与边界

展开后先看阶段目录，再按稳定阶段阅读步骤；目录与原始显式分支均可定位阶段，不按显示顺序生成剧情分支。精确相同的next/hint或recap/guide_outcome不重复铺陈；仅省略与正文完全相同的guide_instruction，真实条件、未知条件、警告与分支仍保留。没有可靠下一步时不造正文。阶段证据与许可来源折叠可查，来源URL仅允许HTTP/HTTPS。

服务端从可选离线侧车导入片段，绑定整字段SHA256、原始label、code point半开偏移、可访问实体、证据和reviewed状态。构建在全部实体名称/别名中校验唯一性；原文变更、偏移漂移、未知证据、无端点、未审核或重叠拒绝导入。服务端再次校验文本与权限；前端以Array.from保持中文/emoji偏移，用textContent/TextNode创建正文和链接。歧义、重叠的跨目标片段和无权限目标不取第一个；旧库无表/旧响应无mentions继续纯文。

当前审核包仅覆盖勒缇娜、米莉森、龙飨女巫三条代表流程。405个扫描候选经过工程来源走读；393片段保留，其中242确定映射、151歧义纯文；排除12个普通动词、泛指传送门和骨灰语境中人物子串候选。唯一名称匹配是校验条件，不是自动语义审核；不把此包称为41流程全部正文链接覆盖，也不提升P9的partial攻略/脚本状态。

导航状态仅存在浏览器history.state，包含实体、profile、详情build/data_version、展开、阶段ID、焦点ID与滚动；不同版本/profile不恢复旧状态。首入默认折叠，直接阶段链接主动展开；浏览器返回或“返回支线步骤”恢复原项，修改资料条件后目录保留条件。滚动写每200ms最多一次，相同状态不重复写；点击即时保存最新位置。真实浏览器发现每帧replaceState会触发导航限流，已修复并加入回归；不以放宽滚动断言掩盖。无localStorage进度、无服务写入、无防剧透承诺，P4仍未实施。

## 数据与验证

独立详情库：`p5-537db4bd7c10f002`。新输入包`wiki-v1/quest`复制固定P9已审阅输入，新增393条侧车，原41/404/448/0条流程/阶段/转移/对话保持，完整计数见`build.json`。原装备、敌人、11331获取记录、187制作与旧投影保留；原P0、冻结v3、当前两库指针及public-demo共24个受保护文件哈希不变。

| 验证 | 实际结果与记录 |
|---|---|
| `uv run python scripts/build_p10_quest_mentions.py --quest-root artifacts/rag/p9-r4-reviewed --entities data/p0/entities.jsonl --reviewed artifacts/rag/p10/p3/wiki-v1/reviewed.jsonl --output-root artifacts/rag/p10/p3/wiki-v1/quest` | 校验passed；原输入不可变，新文件绑定哈希；review.json记录排除/歧义 |
| `DetailSQLiteBuilder(...quest_root=wiki-v1/quest, include_crafting=True, enemy_source_manifest_path=enemies-v1/source-manifest.json)` | 独立输出wiki-v1/detail，31.59s；build.json绑定输入与表哈希；未切实际当前指针 |
| `uv run python scripts/accept_p10_quest_wiki.py --detail-root artifacts/rag/p10/p3/wiki-v1/detail --quest-root artifacts/rag/p10/p3/wiki-v1/quest --protected artifacts/rag/p10/p3/wiki-v1/protected.json --output-root artifacts/rag/p10/p3/wiki-v1/acceptance` | 43角色HTTP、404阶段原文/稳定ID/448转移对照、393片段、29链接目标HTTP、3关闭样例、旧库与public-demo passed；acceptance/report.json、examples.json |
| 聚焦pytest | 初轮43 passed；旧overlay兼容及mentions复核36 passed；新增跨目标冲突后35 passed。最终复核日志与全量另列，不把不同批次相加 |
| `npm run verify`（web） | 最终18文件124测试、typecheck/build/audit:release passed；静态发布违规0、source maps 0；web-verify-release.log |
| 真实Edge浏览器（loopback服务） | 三流程×1440/360共6旅程；默认折叠、Enter展开、目录焦点/地址锚点、正文跳转及返回展开/焦点/滚动均passed；browser-final.json、六张*-final.png；不是新用户试用记录 |
| `uv run elden-rag audit-detail-v2 --output-root artifacts/rag/p10/p3/wiki-v1/detail --report artifacts/rag/p10/p3/wiki-v1/detail-audit.json` | 六类检查passed：schema/manifest、quality、SQLite与外键、计数/表哈希、原RAG投影、public边界 |
| HEAD旧reader读取新库；新服务读取P9旧库 | 均passed；旧reader读取勒缇娜5阶段，新服务在旧库给空mentions |
| 与P3敌人库的业务行比较（忽略build_id） | 17张非支线业务表逐行相同，19648个旧来源全部保持；business-row-comparison.json |
| `uv run pytest -q --junitxml=artifacts/rag/p10/p3/wiki-v1/pytest-final.xml` | 最终683 passed/1 failed/1 skipped/1 warning，615.84s；仅既有`test_nginx_protects_the_entire_https_site_and_marks_it_noindex`失败，因独立授权移除Basic Auth，与Wiki无关。首次681 passed/2 failed中的空mentions兼容回归已修复，最终全量通过；日志/XML保留 |

首次独立构建发现QuestMentionRecord序列化未转换为JSON字典，已修复；实际侧车构建、SQLite读取与API验收均复核。首次全量发现旧overlay测试传入轻量实体时，空mentions仍建立名称目录；现在空侧车直接返回，旧包入口恢复兼容。上述失败日志保留，最终结论以复核结果为准。

最终源码复核：上述ingest/application/storage三文件聚焦37 passed、1 warning（30.37s）；acceptance-final/report.json再次通过43角色、404阶段、448转移、393片段与29目标HTTP。最终Web构建的六旅程记录为browser-release.json及六张*-release.png。final-checks.json记录设计语义/执行契约、diff、compileall、忽略规则、28个文档链接、24文件哈希、六阶段21任务与P1-T1原文哈希均通过；本次本地预览服务及独立headless浏览器已关闭。

## 回滚与恢复

既有数据库列不变，增加可选表不要求修改不可变旧库；schema-v2保持，旧reader实际读取新库通过。关闭既有quest master gate即可停止API/检索/答案支线输出；本地验收关闭样例通过，真实配置仍为false。撤下侧车并另构新包恢复纯文链接；整版回滚用旧代码/Web与旧数据指针组合，不在旧build内删除表或覆写数据。浏览器历史项只包含上述导航状态，不包含原文或账号信息。

恢复依赖`protected.json`、`reviewed.jsonl`、`quest/`、`build.json`、`acceptance/`与P9原输入。用户已有代码/部署修改保留，不执行整体git reset、数据激活、部署、模型调用或反馈写库。全阶段退出仍需P3-T1/T3缺口与P3-T5；本单完成不能替代这些门禁。
