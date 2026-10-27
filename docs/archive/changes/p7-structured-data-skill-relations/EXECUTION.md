# P7 执行记录

## 当前结论

P7-A、P7-B、P7-D 已实现；P7-C 的非索引存储、读取接口和折叠展示已实现。仓库中没有设计所述的用户源图，因此 `skill_reference_values.jsonl` 保持为空，不臆造倍率、削韧或动作阶段数值。

## 已完成

- 从武器关联的 `SpEffectParam` 生成七类异常状态积累，并让伤害属性/异常状态进入结构化检索。
- 为 196 个战技建立中英文规范实体和官方说明，为 487 件装备建立内置战技关系；专属一对一战技支持跳转到武器详情锚点。
- 建立独立的玩家参考值表和详情 DTO；该表不进入 chunks、FTS、主题标签或回答证据。
- 从 `NpcParam` 与 `ItemLotParam_enemy` 构建 15 条去重关系，覆盖 12 个生物和 15 个物品；只接受稳定名称 ID 或唯一英文精确匹配，不保存掉落率或权重。
- 生物与物品详情从同一条关系双向读取并提供跳转；没有关系时不生成空栏目。
- 核心与详情构建 ID 纳入当前 P0 内容指纹，避免输入变化后碰撞旧不可变构建；文件时间戳不参与标识。

## 构建结果

- schema v1：`p1-d0902c127b0685ea`
- schema v2：`p5-d07d5aa6eb0b1b07`
- P0：4,442 个实体、1,587 条数值、487 条武器—战技关系、15 条生物—掉落物关系。

## 验证记录

- `uv run python scripts/validate_p0_knowledge.py`：通过，输出可重复，关系端点无悬空。
- `uv run elden-rag build`：通过。
- `uv run elden-rag build-detail-v2`：通过。
- `uv run elden-rag audit-detail-v2`：通过，无违规项。
- 重写内容相同的 P0 产物后重复构建：两套构建 ID 均保持不变。
- `npm --prefix web run verify`：通过；14 个测试文件、81 个测试通过，类型检查、生产构建和发布边界审计通过。
- `uv run pytest tests/rag -q`：344 个测试全部通过；仅保留 Starlette 上游弃用警告。
- `uv run python -m compileall -q src tests/rag scripts`：通过。

## 待办与边界

- 用户重新提供 v1.16 参考表源图后，按“武器—战技—动作阶段”人工双检转录，并重新执行 AC-07/AC-08。
- 不导入掉落率、掉落权重、刷取效率或基于名称的模糊推断。
