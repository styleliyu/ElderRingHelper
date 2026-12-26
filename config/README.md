# 配置说明

启动服务或修改搜索规则看「现用配置」，重建资料看「数据构建配置」，复现指定阶段的评测看「旧实验配置」。生产的实际绑定由生效的私有 Compose 和运行配置决定。[服务器与部署](../docs/deployment-linux.md)

## 现用配置

| 文件 | 用途 |
|---|---|
| [`rag/local-full.toml`](rag/local-full.toml) | 仓库提供的本地完整服务配置，管理数据根、详情、Hybrid、Web、MCP、问答和反馈的开关。 |
| [`rag/hybrid-serving.toml`](rag/hybrid-serving.toml) | Hybrid 启用时，搜索服务默认加载的配置，管理向量召回、融合和证据准入。 |
| [`rag/query-rules.toml`](rag/query-rules.toml) | 查询意图和口语条件的规则。 |
| [`rag/lexical.toml`](rag/lexical.toml) · [`rag/ranking.toml`](rag/ranking.toml) · [`rag/fuzzy.toml`](rag/fuzzy.toml) | 分别用于词法检索、排序和名称纠错。词法与纠错配置也用于准备对应索引。 |

## 数据构建配置

这些文件供构建脚本和资料审核使用。内容修改经相关构建生效，核对搜索与详情使用的资料配对。[数据层](../docs/guides/DATA-MODEL.md) · [详情构建](../docs/guides/DETAIL-BUILD.md)

| 文件 | 用途 |
|---|---|
| [`acquisition_followup.json`](acquisition_followup.json) | 获取资料补全批次的审核输入，由[获取资料构建脚本](../scripts/legacy/build_acquisition_followup.py)读取。 |
| [`rag/chunking.toml`](rag/chunking.toml) | 文本分块配置，法魂构建通过它生成检索用的证据块。 |
| [`p0_sources.json`](p0_sources.json) · [`github_p0_sources.json`](github_p0_sources.json) · [`p0_entity_overrides.json`](p0_entity_overrides.json) · [`p0_character_relationships.json`](p0_character_relationships.json) | 原版早期构建的来源、实体修订和人物关系输入。 |
| [`quest_sources.json`](quest_sources.json) · [`quest_representatives.json`](quest_representatives.json) · [`quest_full.json`](quest_full.json) | 支线来源、代表流程与全量映射，由[支线构建脚本](../scripts/build_quest_skeletons.py)使用。 |
| [人物传记](character_biography_reviews.json) · [人物对白](character_dialogue_reviews.json) · [身份审核](character_identity_reviews.json) · [菈妮对白](ranni_dialogue_review.json) | 人物内容审核与归属输入。 |
| [人物阵营](character_faction_reviews.json) | 人物阵营审核资料。仓库内未找到按此文件名直接读取的入口，使用时按对应构建批次核对。 |
| [P10 人物分类](p10_character_classification_reviews.jsonl) · [人物关系线索](p10_character_relation_search_terms.json) · [人物关系审核](p10_character_relationship_reviews.json) · [敌人阶段](enemy_phase_reviews.json) | 人物分类、关系审核及敌人形态的补全输入。 |

## 旧实验配置

| 文件 | 用途 |
|---|---|
| [`rag/hybrid.toml`](rag/hybrid.toml) | 历史 Hybrid 基线，供旧基准、测试和阶段审计使用。现行服务加载上文的 `hybrid-serving.toml`。 |
| [P2.1](rag/hybrid-p2_1.toml) · [P2.2](rag/hybrid-p2_2.toml) · [P2.3](rag/hybrid-p2_3.toml) · [P2.4](rag/hybrid-p2_4.toml) · [P2.5](rag/hybrid-p2_5.toml) | 各轮 Hybrid 实验的参数，仍由对应评测命令和测试按原路径读取。 |
| [`rag/reranker.toml`](rag/reranker.toml) | P2 重排实验配置，供历史阶段冻结流程和测试读取。 |

复现实验时，从[评测说明](../evals/README.md)找到目标阶段，再核对它绑定的配置和样本。
