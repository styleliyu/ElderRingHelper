# v0.2.4 设计 · 法魂去重对照、职业导引与褪色者包补全

状态：**已定稿（2026-11-27）**，对应 [PRD](PRD.md) 的三阶段技术实现方案。跨数据集原则沿用 [DATASETS.md](plans/DATASETS.md)。

---

## 阶段 1：质变收拢、索引减负、跨集对照与褪色者包清点

### 1.1 法魂武器质变彻底收拢与孤立文本清理
- **涉及模块**：[convergence.py](../src/elden_rag/ingest/convergence.py)、[convergence_affinities.py](../src/elden_rag/ingest/convergence_affinities.py)
- **430 条孤立质变文本（`no_param_row`）**：
  - 在 `convergence.py` 导入 `Weapon` 家族文本行时，若 `record_id` 为纯数字、`int(record_id) % 10000 != 0`、`record_id not in tables["EquipParamWeapon"].rows`，且其基础行 `str((int(record_id) // 10000) * 10000)` 存在于 `EquipParamWeapon` 中，判定为游戏中不可用的残留质变文本行。
  - 不再为这类行生成独立 `Entity`、`NumericStat` 与检索文档，统一记入构建报告 `issues`（`kind: "orphan_weapon_affinity_text"`）以保持可追溯性。
- **22 条显式 `originEquipWep` 改名／括号后缀质变**：
  - 扩展 `affinity_groups(table, names, issues, names_en=None)`：当 `originEquipWep == base_id`、`wepType` 及 `originEquipWep1..25` 校验全部通过，但 `name.endswith(base_name)` 不满足时，按顺序补充两条严格规则：
    1. 中文括号后缀：`name.startswith(f"{base_name}（") and name.endswith("）")`（如 `3181500 大剑（狩猎神祇）` → `3180000 大剑`，modifier=`狩猎神祇`）；
    2. 英文底名后缀匹配：当 `names_en` 存在且 `en_name.endswith(base_en)` 且 `en_name != base_en`（如 `66530300 Quality Reed Great Katana` → `66530000 Reed Great Katana`），从英文或中文前缀提取 modifier 并核验同根下 modifier 唯一性。
  - 其余 8 条 `originEquipWep == key` 的独立自根武器（如 `托莉夏香炉` 四形态、`守卫枪剑`、`王室分刃` 等）保持独立不合并。

### 1.2 法魂检索／向量索引减负
- **目标**：消除 4,125 条武器质变行与 1,232 条骨灰强化行在检索文档与 BGE 向量库中的重复编码。
- **规则**：
  - 详情库（`detail-v2`）继续完整保留所有参数行与各级数值配置，确保详情页强化／质变切换与数值筛选口径无损。
  - 检索文档与向量索引（`rag`）仅为主身份（`identity_primary=True` 或无 `identity_id` 的独立词条）生成主检索文档，并将非主形态的有效别名（如 `+10`、具体质变名）汇总入主身份别名表，确保精确查名仍可命中对应词条并定位到具体形态。
  - 构建前后记录法魂 `rag` 目录体积、向量条数及服务常驻 RSS／Swap 对比。

### 1.3 跨数据集身份映射与原版／Mod 差异对照
- **离线比对工具**：新增独立离线比对模块（如 `src/elden_rag/ingest/dataset_diff.py`），在离线构建阶段读取原版与法魂的已验证参数表（`EquipParamWeapon`、`EquipParamProtector`、`Magic`、`EquipParamGoods`、`EquipParamAccessory`）与详情库文本／获取记录。
- **身份映射规则**：
  - 仅对经同表族 `entity_id` 及类型校验确认的对象建立跨集映射（`paired_entity_id`）；无法可靠确认身份的不生成伪造对照链接。
- **字段级差异与状态模型**：
  - `mod_diff_status` 取值：`unchanged`（沿用原版）、`modified`（Mod 改动）、`added`（Mod 新增）、`partial`（部分已比较／未确认）。
  - 对 `modified` 词条输出结构化 `diff_items`：`[{field, label, vanilla_value, mod_value, delta, unit, category}]`（涵盖需求属性、基础攻击／防御、重量、蓝耗／精力耗、异常累积、描述变更、获取方式变更等），保留来源引用且不将缺失值写成 0。
  - 将 `mod_diff_status` 写入 `catalog.sqlite3` 的 `facet` 表（`kind='mod_diff'`），将完整对照区块写入详情库 `sections`（`kind='dataset_diff'`），运行时零跨库拼接。

### 1.4 原版褪色者包（Tarnished Pack）补漏
- 编写只读清点脚本对照本地 2.7.1.0 游戏解包数据（`CharaInitParam`、`EquipParamWeapon`、`EquipParamProtector`、`EquipParamGoods`、`GR_MenuText.fmg.xml` 及物品文本）与当前原版详情库：
  - 核对 2 个新职业（`3010 伊德斯骑士`、`3011 重装骑士`）、全部新武器／盾牌／防具及托雷特外观的词条完整度；
  - 补齐缺失获取记录（如 `银槽铠甲（轻装）` 等）与缺失 WebP 图标；
  - 保持并入原版数据集，不另建独立数据集。

---

## 阶段 2：职业独立分类与双数据集职业页

### 2.1 `class` 实体类型与数据构建
- **领域与目录扩展**：在领域类型表、目录投影与前端 `ENTITY_TYPES` 中新增 `class`（展示名：`职业`），纳入一级分类筛选与搜索。
- **原版 12 职业构建**：
  - 数据源：原版 `CharaInitParam.param.xml`（ID `3000–3011`）+ `GR_MenuText.fmg.xml`（中英文名称与简介）。
  - 实体 ID：`er:class:{id}`（如 `er:class:3010`）。
  - 详情区块（`kind='starting_class'`）：`level`、9 项基础属性（`vigor`、`mind`、`endurance`、`strength`、`dexterity`、`intelligence`、`faith`、`arcane`）、初始装备列表（按槽位映射为真实 `entity_id` 链接：右手／左手武器与盾牌、头／身／手／腿防具、初始法术与道具）。
- **法魂 27 职业构建与双纸条解析**：
  - 数据源：法魂 `CharaInitParam.param.xml`（ID `3000–3009, 3012–3028`）+ 初始双纸条：
    - 纸条 1：`er:goods:8800–8826`（`说明：XX之路`，27 张）；
    - 纸条 2：`er:goods:8870–8895`（`说明：XX的武器`，26 张；`8826 囚犯` 无此纸条）。
  - **严格保序解析**：按纸条原文段落与行序（即推图难易顺序）拆出：
    - `summary`：职业主属性与伤害类型简介；
    - `spell_runes`（仅法系／祷告系）：按纸条原顺序列出各阶法术卢恩及获取地点，绑定卢恩 `entity_id` 与地点 `entity_id`；
    - `armor_sets`：按纸条空行分段保留套装分组（逐件列出或整套列出均忠实保留），绑定防具与地点 `entity_id`；
    - `recommended_weapons`（前 26 职业）：按纸条 2 原顺序列出推荐武器及获取地点，绑定武器与地点 `entity_id`。
  - 未能可靠匹配 `entity_id` 的行保留原文文本，不猜补；同时将解析结果回填核对，消化此前剩余的 93 条未绑定职业指南。

### 2.2 前端职业详情渲染（按需展开）
- **原版职业页**：首屏展示职业名称、标签（`职业` / `游戏原版`）、简介、等级与 9 项属性网格，下方以双栏卡片展示初始武器／盾牌、初始防具与法术链接。
- **法魂职业页**：
  - 首屏常驻：职业名称、简介、等级与 9 项属性（高亮主属性）、紧凑的开局装备与法术链接。
  - 导引区：按纸条天然段落渲染 2～3 个**默认折叠的 `<details>` 区块**（不一次性展开海量链接）：
    - `法术卢恩路线 · N 阶`（仅法系／祷告系有）
    - `推荐防具套装 · N 套`
    - `推荐武器清单 · N 件`（囚犯无此区）
  - 展开状态与滚动位置写入页面导航状态缓存，点击词条链接返回后自动恢复原展开区块与阅读位置（复用现有支线返回机制）。

---

## 阶段 3：筛选／对照前端、图片去重直出与发布

### 3.1 前端“只看 Mod 新增／改动”筛选与详情对照 UI
- **筛选控件**（[web/src/search/page.ts](../web/src/search/page.ts)）：仅在 `dataset === "convergence"` 时显示 **「只看 Mod 新增／改动」** 勾选框，通过既有目录／搜索筛选参数传递 `mod_diff=changed`（命中 `added` + `modified`），URL 可保存、可分享、刷新可恢复。
- **目录行状态徽标**：法魂目录与搜索行右侧展示轻量的 `Mod 新增` / `Mod 改动` / `沿用原版` 标签（不喧宾夺主）。
- **详情页差异对照**（[web/src/entry-detail/](../web/src/entry-detail/)）：
  - 存在跨集映射时，详情顶栏展示 `查看原版对应词条 ↗`（法魂侧）或 `查看法魂版本 ↗`（原版侧）按钮，点击切换到目标数据集的对应详情页。
  - 存在 `dataset_diff` 区块且有字段改动时，渲染折叠式「与原版差异对照 · N 项改动」表格（字段｜游戏原版｜法魂 Mod｜变化），标注比较范围边界。

### 3.2 图片共享去重与 Nginx 法魂静态直出
- **离线图片去重**：比对原版与法魂 WebP 图集的内容 SHA256，对像素完全一致的文件在服务器端采用硬链接或共享存储池去重，减少重复磁盘占用。
- **Nginx 静态直出**：在服务器面板 Nginx 站点配置中新增 `location ^~ /datasets/convergence/media/entry-images/`，使用 `alias` 直接指向法魂图集只读目录（配置 `Cache-Control: public, max-age=31536000, immutable`、`X-Content-Type-Options: nosniff`），彻底绕开反向代理与 `proxy_temp_dir` 缓冲。

### 3.3 验证与发布边界
- **自动化测试**：
  - 后端：质变归组与孤立文本过滤单测、主身份检索／别名回归、跨集 diff 单测、`class` 实体与 27 职业双纸条解析测试、`mod_diff` 筛选接口测试。
  - 前端：职业分类筛选、法魂职业页默认折叠与展开返回恢复测试、“只看 Mod 新增／改动”开关与 URL 同步测试、详情差异对照与双向跳转测试。
- **构建与上线**：离线成对构建原版与法魂候选（`rag` + `detail-v2` + `catalog.sqlite3` + `serving-reads.sqlite3`），在本地核验通过后按 [服务器与部署](deployment-linux.md) 流程推送代码、上传并激活私有数据与 Nginx 静态规则，最后执行公网 HTTPS 浏览器复验。
