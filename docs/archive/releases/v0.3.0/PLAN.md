# v0.3.0 多数据集架构与验收

从 main bdc8f23 起步。保留 Gemini 双语、加载、HTTP 及 v0.2.7～11。只交付本地架构与评测，禁止改写候选、默认指针或线上环境。v0.3.1 单独核验标准模式及授权。图像检索留到 v0.5.0。

## 审计

执行 scripts/audit_dataset_schema.py 前按[上版环境](../v0.2.11/EXECUTION.md)设置 v029/pair 与单线程变量。脚本先核对 v0.2.8 锁和预建索引，再只读检查四个 SQLite 文件。[字段字典](SCHEMA.md)包含实测行数、列类型、主外键、可空性。四库声明外键均通过。原版与法魂分别有 451、532 组重复中文名，chunk_entities 未发现孤儿。原版 chunks 来源含 9 种 dataset 值，法魂只有 convergence。来源命名空间不能直接当游戏或发布 ID。原版 is_dlc 非空，法魂可空。法魂缺阵营表，支线与配方表为空，structured_issues 有 2327 行，不能把未覆盖机制解释为不存在。

- 原始输入由 P0 Entity、TextDocument 等承载。scripts/build_convergence_dataset.py 先 normalize，再经 ChunkBuilder、EntityLinker、关系候选和 SQLiteBuilder 输出检索库。ConvergenceDetailBuilder 绑定本次分块和参数哈希，独立导入详情。ingest/dataset_diff.py 固定两侧身份及法魂规则，仅供旧库。
- schema.sql 是检索投影，schema_v2.sql 是独立详情投影，另有运行时扩展表。两侧有重复实体、别名与证据。entry_enrichments、detail_records 等 JSON 不受列级外键完整保护。实体形态、同名别名、原文分块和目录文章均有不同粒度，目录数不能当实体数。
- serving_projection.prepare_search / prepare_catalog 构建结构检索、目录和只读加速文件。向量 manifest 绑定检索库 ID、摘要、编码协议和行序。interfaces/datasets.py 挂载独立子应用，模型一致才共享编码器。HTTP 的法魂装备提示和差异标识继续仅用于法魂。图标包不在锁定组合内，不声称已验证素材。

## 验收

1. 新库提供发布身份、基线、语言、范围、能力、来源和图标契约。拒绝错误基线、缺证继承、同名或同 ID 自动匹配、未经许可的资源。保留旧注册方式。
2. 在全新目录生成隔离第三库，真实挂载检索、详情、目录、向量。验证路由、构建归属、跨库首查、返回原库、双语、错误绑定和撤出。禁止回退至样例。
3. 同机相同输入，独立进程重复双库与三库测试。报告启动、切换首查、串行与并发 2 延迟、工作集峰值及页错误。检查两旧库同请求业务响应。不设事后性能阈值。小库结果不能外推完整 Mod 或服务器容量。
4. 回放已曝光的 570 + 309 项，要求业务差异为零。全量测试与 v0.2.11 的 61 项阻塞逐项比较，单列新增失败。保留质量与缺译已知限制。
