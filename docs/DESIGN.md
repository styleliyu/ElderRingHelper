# v0.2.5 设计 · 职业导引精修、战技／战灰跨集对照与残余缺口处理

状态：**已定稿（2026-11-28）**，对应 [PRD](PRD.md)。

---

## 一、法魂职业导引多链模型与同套展开

### 1.1 领域模型扩展（向后兼容）
- **模块**：[src/elden_rag/domain/entry_detail.py](../src/elden_rag/domain/entry_detail.py)、[web/src/api/types.ts](../web/src/api/types.ts)
- 新增轻量模型 `ClassGuideEntityRef(name: str, entity_id: str)`，在 `ClassGuideItem` 中新增可选字段：
  - `linked_entities: tuple[ClassGuideEntityRef, ...] = ()`
- 当条目唯一对应 1 个词条时，沿用原有 `entity_id`；当条目对应多形态武器（如 `王室分刃` 2 形态、`托莉夏香炉` 4 形态）、单行合写多武器（如 `石像鬼大剑/戟`）或整套防具（如 `黑刀套装` → 头盔／铠甲／臂甲／腿甲）时，保留主名称与地点文本，并将各真实词条写入 `linked_entities`。

### 1.2 确定性解析规则（不猜补）
- **模块**：[src/elden_rag/ingest/starting_classes.py](../src/elden_rag/ingest/starting_classes.py)
- **防具整套展开**：
  - 从已有 `armor` 主身份实体构建 `id // 10000` 套装分组（排除含 `（轻装）` / `(Altered)` 的改制件），按槽位（头／身／手／腿，即 `id % 1000` 升序）排序。
  - 匹配顺序：
    1. 套装中文词干（去尾 `套装`/`套`）前缀命中唯一最佳组；
    2. 英文平行名词干（去尾 `Set`）前缀命中唯一最佳组（覆盖 `满月女王套装` → `Queen's ...`、`幼年狮子套装` → `Young Lion's ...`、`马雷家套装` → `Marais ...`）；
    3. 经原文核验的显式单件译差映射（`凯丹腿甲` → `凯丹长裤`）。
- **推荐武器多链与译差解析**：
  1. 唯一中文／英文名匹配 → 单 `entity_id`；
  2. 同名多独立形态武器（同中文名且同英文名、均为主身份，如 `王室分刃`×2、`流电剔骨之刃`×2、`枯死之杆`×2、`守卫枪剑`×2、`王子之刃`×2、`托莉夏香炉`×4）→ 按 `entity_id` 升序生成多链 `linked_entities`（标注形态序号或保留原名）；
  3. 单行合写多武器（按 `/`、`与` 拆分并核验每一段均能唯一命中武器实体，如 `石像鬼大剑/戟`、`死王子杖与家族头连枷`、`众使者的笛子与秘文剑`）→ 生成多链 `linked_entities`；
  4. 英文平行名或经核验单字译差（`罗泽斯的斧` → `罗泽司的斧` / `Rosus' Axe`）→ 单 `entity_id`。
- **单件指南获取同步（[src/elden_rag/ingest/convergence_sources.py](../src/elden_rag/ingest/convergence_sources.py)）**：
  - `guide_acquisitions()` 复用上述同套展开、同名多形态、合写拆分与 2 条已核验译差映射，将原版未绑定的整套防具与多形态／合写武器指南按 `in_game_guide` 来源级别安全回填至对应单件词条的 `acquisitions`。

### 1.3 前端渲染（[web/src/entry-detail/registry.ts](../web/src/entry-detail/registry.ts)、[web/src/styles.css](../web/src/styles.css)）
- `renderGuideItemRow()`：
  - 若 `item.entity_id` 存在，沿用单链接渲染；
  - 若 `item.linked_entities` 非空，主名称保留纯文本（或整套名），同行／紧随其下以紧凑小标签链接（`.class-guide-sublinks`）渲染全部子词条链接，保留原推图顺序、默认折叠行为及点击跳转返回恢复机制。

---

## 二、跨数据集对照扩面（`SwordArtsParam` + `EquipParamGem`）

- **模块**：[src/elden_rag/ingest/dataset_diff.py](../src/elden_rag/ingest/dataset_diff.py)
- 扩展 `PARAM_TABLES_FOR_DIFF` 与 `_PARAM_BACKED_TYPES`：新增 `"SwordArtsParam"`、`"EquipParamGem"` 以及 `"skill"`、`"ash_of_war"`。
- **战技（`prefix == "skill"`，`SwordArtsParam`）比对字段**：
  - `useMagicPoint_L1`（轻战技专注消耗）、`useMagicPoint_L2`（主战技专注消耗）、`useMagicPoint_R1`（衍生轻击专注消耗）、`useMagicPoint_R2`（衍生重击专注消耗）— `ignore_negative=True`；
  - `usePoint_L1/L2/R1/R2`（战技消耗点数）— `ignore_negative=True`；
  - `artsSpeedType`（发动速度类型）、`isRefRightArts`（引用右手战技）、`isGrayoutLeftHand`/`isGrayoutRightHand`/`isGrayoutBothHand`（手部可用限制）。
- **战灰（`prefix == "gem"`，`EquipParamGem`）比对字段**：
  - `swordArtsParamId`（绑定战技编号）；
  - `spEffectId0` / `spEffectId1` / `spEffectId2`（附加效果编号，`ignore_negative=True`）；
  - `configurableWepAttr00..23` 汇总为 `configurable_affinity_count`（可赋予质变数，仅当集合变化时展示变化摘要）；
  - `canMountWep_*` 汇总为 `compatible_weapon_type_count`（可装备武器类数，仅当集合变化时展示变化摘要）。

---

## 三、法魂废弃旧圣杯瓶过滤与构建脚本修复

- **模块**：[src/elden_rag/ingest/convergence.py](../src/elden_rag/ingest/convergence.py)
- 导入 `Goods` 家族文本时，若 `record_id` 落在 `200 <= int(record_id) <= 235`、不在 `EquipParamGoods` 中，且同名圣杯瓶已存在于 `EquipParamGoods` 的 `1000–1035` 区间，判定为法魂已废弃的旧圣杯瓶文本（`kind: "orphan_legacy_flask_text"`），不再生成独立重复词条。
- **离线双库构建脚本**（[scripts/build_v025_pair.py](../scripts/build_v025_pair.py)）：
  - 以本地保留的 `artifacts/rag/v0.2.4-candidate/{eldenring,convergence}` 作为基线与向量复用源，重建法魂完整候选并刷新原版 `dataset_diff` 区块；
  - 自动在 `eldenring/rag/` 下预建空 `onnx-runtime/` 挂载占位目录；
  - 构建验收完成后清理临时解压目录（`_raw_convergence` / `convergence-stage`），避免占用大量本地磁盘。
