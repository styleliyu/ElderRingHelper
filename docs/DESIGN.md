# v0.2.4 设计 · 口语检索与名称判定

状态为**方案草案**。本页从[PRD](PRD.md)的候选范围出发，具体改动以复现结果为准。

## 先定位失败发生在哪一步

| 现象 | 从哪里查 | 判断依据 |
|---|---|---|
| 用途描述漏召回或混入近义结果 | [查询规划](../src/elden_rag/retrieval/planner.py)、[条件语言](../src/elden_rag/retrieval/condition_language.py)、[搜索编排](../src/elden_rag/application/search_service.py) | 判定是查询未表达目标、候选未召回、证据准入被挡，还是目标已召回但排序靠后。优先修动到的环节。 |
| 虚构名称有主结果 | [精确召回](../src/elden_rag/retrieval/exact.py)、[名称纠错](../src/elden_rag/retrieval/fuzzy.py)、[搜索结果组织](../src/elden_rag/application/search_results.py) | 核对是否已有可信名称锚点或别名、哪个通道将弱结果提升为主结果，以及纠错和正常结果是否走了各自的边界。 |
| 来源齐全但获取线索难用 | [获取构建工具](../scripts/build_acquisition_followup.py)、[获取审核配置](../config/acquisition_followup.json)、[详情服务](../src/elden_rag/application/entry_detail_service.py) | 先核对资料集、实体、获取记录和适用条件，再判断是资料缺口还是展示问题。改资料时保持同轮检索和详情配套。 |

### 检索与证据

- 基于可核实的效果和适用条件扩展既有规则。用同类物品、语义相近但条件不同的负例核对，避免放开整个用途类别或对单个词条写特例。
- 区分按名称查找和按描述找一类物品。保留范围过滤、真实同名多解和有效的纠错建议，避免对描述检索整体收紧来修正虚构名称场景。
- 优先沿用现有 API 和[搜索页面](../web/src/search/page.ts)的返回状态与空结果反馈。只有确认为展示问题时再改页面。规则或数据的改动需核对原版、法魂各自的效果，涉及资料时保留来源和未知状态。

### 验证与发布

- 用开发样本复现并定位，核对所用资料集的实际检索与详情构建。按改动范围复用[描述检索测试](../tests/rag/retrieval/test_description_repair.py)、[条件检索测试](../tests/rag/retrieval/test_query_conditions.py)和[名称纠错测试](../tests/rag/retrieval/test_fuzzy.py)。独立验收由新样本覆盖真实名称、虚构名称、同名多解和用途描述，正例看名次与证据，无匹配题单独记误召。上版独立题用于追溯历史结果，按[评测约定](../evals/README.md#标注语义)保留验收隔离。
- 以现有流程交付代码；只有确需新资料时才构建成对候选，再按实际授权激活。线上核对入口、版本、数据绑定和恢复方式见[服务器与部署](deployment-linux.md)。
