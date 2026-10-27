# P3-T5 全人物目录与已审核关系星图

- 日期：2026-09-30
- 状态：P3-T5已完成。全目录、已审核关系层、逐项结论、独立构建、权限、旧库和页面验收通过；剧情覆盖仍partial。
- 交付目标：冻结484候选完整保留、逐项分类与范围明确的关系审阅结论可查；整体目录/星图、筛选、分页、邻域和出处导航可用。
- 当前构建：`p5-3ac01c0fff6a8f4d`，忽略目录`artifacts/rag/p10/p3/character-reviews-v3/detail`。正式指针未激活。

## 当前结果与覆盖边界

| 项目 | 结果 |
|---|---:|
| 冻结候选 / 本体 / DLC | 484 / 381 / 103 |
| 分类审核记录 | 484/484 |
| 具名剧情角色 / 匿名或类型 / 占位 / 非人物 | 251 / 209 / 16 / 8 |
| 逐项关系审阅结论 | 484/484；范围见下文 |
| 有已审关系 / 关系未知 / 形态关系未明 / 同名歧义 | 66 / 94 / 52 / 39 |
| 匿名或类型 / 占位 / 非人物的关系结论 | 209 / 16 / 8；保留，不从分母删除 |
| 新增local-only边 / 原有边 / 合计 | 54 / 22 / 76 |
| 逐条审阅的多候选英文物品文本 | 224；接受、拒绝、歧义决定均保存 |
| public关系边 | 22；本地关系结论不进入public |

本任务交付完整冻结目录和**有证据的关系层**。`directory_review.scope=catalog_identity_and_selected_relationship_evidence`明确限定审阅范围：逐ID核对名称、分类、既有人工身份映射及已审关系端点，逐条审阅224条多候选英文物品文本，并保存每项有边或无可用边的原因。原22条审核边保留，新增54条逐条绑定原始记录SHA256；P9已审`character_entity_ids`仅用于具体任务人物端点，不从同名推断其他形态的身份。

未穷尽全部单候选文本、未命中对话、未纳入端点或隐含剧情。无命中不是无关系，愿望不是既成关系，比喻不是生物亲属，族群不是同名NPC，人物的原形态关系也不自动复制到所有形态。关系覆盖继续`partial`，API的`coverage.status`继续`incomplete`；**484条结论齐备不等于484个人的全部剧情关系已知**。这满足REQ-011对完整目录、已审核边及明确未知的要求，不作完整剧情知识声明。

## 数据、接口和构建边界

- `config/p10_character_classification_reviews.jsonl`绑定逐ID名称证据和分类理由；分类审核恢复点为`character-directory-v6/{candidates.jsonl,summary.json}`，分类输入SHA256为`02a0e36c9da9db67d9d701e754023174df1c656af283eddb467ec54f8a872048`。
- `config/p10_character_relationship_reviews.json`保存54条边、484条目录结论、224条逐来源决定及原文哈希；不保存游戏原文。当前SHA256为`b4a4fa25a551a4154046d7fc525e9aeac803f40469cfdadaf1ba55bbe3c76279`。
- 原文只写本地忽略库。导入核验候选全集、分类、证据、来源路径和哈希、端点、方向、事实/推断、事件名称、P9映射哈希及逐项边归属，失败拒绝构建。审核模块使用独立输入错误，避免直接导入产生循环依赖。
- 新表`character_directory_reviews/character_relation_reviews`采用加法方式，原P0与旧表列保持；schema SQL和审核/来源输入哈希进入build ID，避免不同结构共用不可变构建ID。旧库缺表返回pending；旧reader忽略新增表。
- `GET /v1/characters/graph`默认100、最多200节点，按scope/type/name/relation_type过滤，游标绑定build/profile/筛选，非法422、错用或过期409。页内边必须双端完整，跨页查原邻域；旧邻域scope标识保留。
- 节点加法字段`classification/relation_review_result/relation_review_note`展示分类与无边原因。public只用已绑定库的可访问数据，新增local-only边及本地结论均不投影；旧库不读取冻结清单作运行期回退。
- Web全局“人物”入口有目录/星图、筛选、分页、词条及邻域导航，未知可发现、图有截断说明，画布失败保留键盘链接。沿用Cytoscape，未新增生产依赖。

## 验证证据

- `uv run pytest tests/rag/ingest/test_character_reviews.py tests/rag/application/test_relation_graph.py tests/rag/storage/test_detail_sqlite.py -q`：27 passed，219.65s。包含来源篡改、缺候选、未审、伪造完整覆盖、错误端点/边归属/证据和重复来源负例。
- 恢复旧邻域scope标识后，服务回归：10 passed，0.42s；Web128测试及typecheck/build/静态发布审计通过。
- `uv run python scripts/build_p10_character_reviews.py --output-root artifacts/rag/p10/p3/character-reviews-v3/detail`：新独立构建`p5-3ac01c0fff6a8f4d`，分类484、新边54。
- `uv run python scripts/accept_p10_character_reviews.py --manifest artifacts/rag/p10/p3/character-reviews-v3/detail/current-manifest.json --report artifacts/rag/p10/p3/character-reviews-v3/acceptance.json`：passed；484唯一分页、54条新增边的证据及邻域、local/public REST、SQLite完整性/FK和P3-T4旧库均通过。local76/public22/legacy22，未知保持incomplete。
- `audit-detail-v2`的`detail-audit.json`：六类检查passed，新表哈希绑定，原RAG投影保持，public边界无违规。来源独立审计在`character-relation-reviews-v5/summary.json`，54边/484结论/224来源；此审计本身不等于已构建，实际构建由前两项证明。
- Edge真浏览器绑定本轮真实库：1440px与360px各验证100项目录、4节点友人图、1项无边小壶和结盟人物键盘跳转，共8项；无横向溢出、无Runtime异常，图已就绪。最终`character-reviews-v3/browser-final.json`及六张`-final.png`保留。
- 本轮全量命令：`uv run pytest -q --junitxml=artifacts/rag/p10/p3/character-reviews-v2/pytest-full.xml`：699 passed、1 skipped、1 warning，644.95s。跳过为现有Windows符号链接权限，warning为上游Starlette/AnyIO弃用；未隐藏失败。最后仅恢复旧scope标识及修正数据证据，服务10项回归和最终新库验收再次通过，无须重复无关全量。

最终逐字来源复核发现GoodsCaption:8169的Master称呼不能独立证明导师身份，已将卢瑟特—瑟濂边修正为钥匙任务支持的支线关联；不继续保留过度推断。新库、全部54边邻域/REST、public隔离、六类详情审计与真实浏览器再次通过。前版构建和报告保留为历史，最终采用上述v3。

## 回滚与恢复

仅本地独立构建/验收，未切换正式检索或详情指针、未部署。回滚使用旧Web、代码与旧构建组合；详情关闭开关同时撤下新增路由，旧邻域保留。冻结v3、原P0、P3-T4不可变库、正式两库指针和public资产均与原保护哈希一致；旧reader可读新库原22条关系，六阶段21任务及P1-T1全文保持。最终检查见`character-reviews-v3/final-checks.json`。新独立库与原证据保留，不覆盖历史报告。

本单强制验收已关闭；完整剧情关系仍有明确局限。P3-T1仍有230路径、687地点及条件/语义缺口，P3-T3仍有48映射及完整实战语义缺口；P3阶段不关闭，不启动P4。其他关系资料与身份歧义明确留待有新证据时补充，不通过改分母或共现造边掩盖。

## 历史工程记录（2026-09-29）

以下0分类、22边和无新表的记录仅适用于初始工程验证；不能覆盖上述2026-09-30新库和审阅结论。初始全量及浏览器记录保留为历史。

### 初始工程结果


`GET /v1/characters/graph` 从当前已绑定的详情仓库读取人物候选，按本体/DLC、原实体类别、名称、关系类型过滤，默认100、最多200项分页。游标绑定构建、profile与筛选；参数非法返回422，过期或错用游标返回409。返回页面节点、双端均在当前页的审核边、审核覆盖摘要和截断提示；跨页关系沿词条原有一/二跳邻域查阅。边保留方向、事实/剧情推断和出处，public投影沿既有服务去除原文摘录及本地路径。无边候选仍在目录，候选类别不会冒充已核定的人物身份。

Web新增全局“人物”入口，提供目录/星图切换、筛选、分页、词条和邻域跳转。图仅按需加载已有Cytoscape依赖；画布不可用时保留可键盘操作的人物链接。当前页未展示的跨页边有明确提示。没有新增生产依赖、SQLite表或公共旧字段变更；关闭详情投影会同时移除新增路由，旧邻域接口保持。

### 固定分母与审核事实

只读审核命令：`uv run python scripts/audit_p10_character_directory.py`。脚本先核验冻结关系清单哈希、484个唯一ID，再对P3-T4独立库逐项核对实体与已有关系端点；输出在忽略目录 `artifacts/rag/p10/p3/character-directory-v1/`，`candidates.jsonl` 为逐项恢复点，`summary.json` 为汇总。输出目录已存在时拒绝覆盖。

| 检查 | 结果 |
|---|---:|
| 冻结候选与详情库逐ID相符 | 484/484 |
| 本体 / DLC | 381 / 103 |
| P0类别：character / boss / creature | 127 / 31 / 326 |
| 已有审核关系边 | 22；涉及15个候选 |
| 逐候选分类审核已完成 | 0/484 |
| 逐候选关系覆盖审核已完成 | 0/484 |

`candidates.jsonl` 对每项保存原类别、名称、范围、已有关系ID和两类待审状态。P0类别及22条有证据的边不能证明其余候选不是人物、也不能证明任何人物的剧情关系已穷尽；无边不等于无关系。16个“Someone Yet Unseen”等占位名称及同名多形态候选仍保留在冻结分母，不能按名称合并或悄悄排除。未引入自动共现关系；`REQ-011` / FB-003 完整验收尚未通过。

### 验证与回滚

- `uv run pytest tests/rag/application/test_relation_graph.py -q`：8 passed，覆盖孤立、方向、公开来源投影、分页/游标和待审状态。
- `uv run pytest tests/rag/interfaces/test_entry_detail_interfaces.py::test_character_graph_rest_pages_filters_and_preserves_isolates -q`：1 passed，实际构建中484候选、22边、100项分页及422/409通过。
- P3-T4独立库在local/public两个读取profile下各走完5页，均得484个唯一候选；public的关系类型筛选返回3节点/2边，摘录0项、无本地路径。public 100节点首页30次服务调用中位数9.64ms、最大17.79ms，JSON 31,150字节（本机进程内测量，不作为线上延迟承诺）。
- `npm --prefix web run verify`：19文件127测试通过；typecheck、构建和静态发布审计通过。
- `uv run pytest -q --junitxml=artifacts/rag/p10/p3/character-directory-v1/pytest.xml`：687 passed、1 skipped、1 warning，650.45s；最后一次筛选条件整理后再跑服务/HTTP/关闭开关聚焦10 passed、1 warning。跳过项及warning为现有测试环境状态。
- Edge真浏览器以CDP设置1440px和360px视口，目录均加载2项夹具；360px `innerWidth=scrollWidth=360`，图视图状态为已就绪且保留2个键盘人物入口。截图在忽略目录 `character-cdp-1440.png`、`character-cdp-360.png`、`character-graph-cdp-360.png`。这些是页面工程验证，不替代真实资料审核。

回滚只需撤下新增Web入口及`/v1/characters/graph`路由；也可使用既有详情开关关闭加法路由。原P0关系配置、冻结清单、P3-T4独立库、当前指针和public发布资产均未修改。P3-T1获取全范围及P3-T3敌人实战语义缺口继续阻塞阶段退出。后续须按逐项清单核定人物/非人物/形态与关系来源，生成带证据的新审核记录和独立构建，再复核完整目录与零边原因；不能用本轮工程通过替代该门禁。
