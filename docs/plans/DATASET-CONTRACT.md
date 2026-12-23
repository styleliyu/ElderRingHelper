# v0.3.0 数据集接入契约

本版为新适配器提供离线校验模型与运行注册 v2。新增[标准库实体图、字段和迁移边界](STANDARD-STORE.md)。旧库仍从 P0 和已有构建器生成，不原地迁表。参见[实测字段字典](../archive/releases/v0.3.0/SCHEMA.md)、[运行库审计](../archive/releases/v0.3.0/PLAN.md)、[范围约定](DATASETS.md)。以下是标准层逻辑关系，物理 SQLite 投影见字段字典。

```mermaid
erDiagram
    GAME ||--o{ DATASET : contains
    DATASET ||--o{ RELEASE : versions
    RELEASE o|--o{ RELEASE : baseline
    RELEASE ||--o{ BUILD : projects
    RELEASE ||--o{ ENTITY : owns
    ENTITY ||--o{ NAME : localized
    ENTITY ||--o{ MAPPING : target
    ENTITY o|--o{ MAPPING : original
    ENTITY ||--o{ CONFIG : variants
    CONFIG ||--o{ FACT : measurements
    ENTITY ||--o{ ROUTE : acquired
    ROUTE ||--o{ CONDITION : requires
    ENTITY ||--o{ EDGE : from
    ENTITY ||--o{ EDGE : to
    RELEASE ||--o{ SOURCE : scopes
    SOURCE ||--o{ EVIDENCE : locates
    EVIDENCE ||--o{ FACT : supports
    EVIDENCE ||--o{ EDGE : supports
    EVIDENCE ||--o{ MAPPING : reviews
    MAPPING ||--o{ INHERIT : allows
    EVIDENCE ||--o{ INHERIT : supports
    EVIDENCE ||--o{ ASSET : authorizes
    ASSET ||--o{ FILE : renditions
    ASSET ||--o{ ICON_LINK : reused
    ENTITY ||--o{ ICON_LINK : displays
    BUILD ||--o{ CHUNK : indexes
    CHUNK ||--o{ CHUNK_ENTITY : links
    ENTITY ||--o{ CHUNK_ENTITY : indexed
```

## 新适配器数据字典

以[离线模型](../../src/elden_rag/domain/dataset.py)为公共校验边界。标准记录按第三范式拆分，适配器按键引用，避免在每个属性重复写实体名、发布版本说明、资源文件和授权。Python 输入可嵌套这些引用，发布时连同原始依据留在私有构建目录。服务只查已决的有效投影。

| 对象 | 身份与列语义 | 约束与转换 |
|---|---|---|
| Release / Publication | game + dataset + release。scope 为 snapshot、overlay 或 excerpt。baseline 为精确原版发布。languages 列出有资料的语言，不保证全译 | 数据版本、产品版本、代码提交、RAG/详情构建号独立。发布 ID 不可重用。构建另绑定 SHA-256，基线未知只可作为独立资料，不能补原版 |
| Address / 名称 | 发布 + entity，稳定 URL 用 dataset + entity。名称键增加语言、类型、原文和证据。表名、完整行号、形态、原始语言独立留存 | 中文、英文、别名和规范化检索串分开。形态与目录主词条分开。不得把内部 identity_id 直接当跨库 ID |
| Mapping | target、可选 original、status、proof | matched、removed 都要双方精确地址和审核依据。removed 的目标地址为墓碑，不建详情。new 需明确新增依据。unknown 不生成链接。允许原版被多个 Mod 分别引用 |
| Slot / Fact | 实体、field、form、affinity、level、context、unit、route 决定一个有效值。level 为非负整数，context 取 shared/pve/pvp | 重量为游戏重量单位，消耗按 FP 或精力点数，百分比与倍率显式区分。适配器先统一量纲。基础形态显式命名。只在同一配置内组合条件。known 允许 0 或 false，unknown 未知、uncollected 未收录、na 不适用、absent 明确不存在均无值 |
| Route / Edge | 获取途径 ID 绑定目标、来源实体、动作、条件组、证据。关系键含有向两端、种类、形态、途径 | 购买、掉落、制作、职业初装、战技绑定分开。不同商店、掉落组、任务分支分别有 ID。先验证全部端点与触发条件，按路径求值。不能拼接多条路线 |
| Evidence | owner、source、revision、locator、license、uses、reviewed | 来源定位到文件摘要、表/行、文本段、事件或作者说明版本。local 只用于本地，display 仅允许展示，redistribute 另核。未知权限默认阻止。审核布尔值由维护者据实际许可填写，程序不判断法律授权 |
| Icon | 发布内 asset 独立于文件摘要。文件分 original、thumbnail、detail。记录 SHA-256、像素宽高、alpha、来源证据 | 仅接受已审、允许展示的绑定。实体与图标多对多，外观槽位区分性别和形态。摘要去重只共享字节，不共享归属或权限。失效时跳过图，禁止未经核验跨库借图；跨库复用原版图标须通过独立版本化许可映射清单声明，头部绑定目标库构建号与原版图包清单摘要、逐条记录来源条目/变体与核验依据，不连带暴露未核验 alternatives，校验失败整份拒绝 |

## 决策顺序

1. 先锁定游戏、模式、基线、加载顺序、有效文件、允许用途和修订。记录缺译与无法解析的行。禁止从文件缺失推断删除或继承。仅把确认作用范围完整的资料标 snapshot。
2. 由人工映射或经审核的完整表键及覆盖规则确认身份。复用 ID、同名、同图均只产生候选。未确认、缺映射、版本不符时禁止对照。跨库变化独立记录，保留双方值、单位、证据、规则版本与审阅结果。
3. 调用 effective 对单目标求值。仅 matched 的 overlay 可按 Inherit 逐槽位显式引用一个原版事实。规则本身也需 Mod 侧审核证据。返回事实保留原 owner，按目标地址写投影，同时保存映射和规则。重复、本地覆盖与继承冲突、基线无值或多值均要求先消歧。快照或摘录只消费本地事实。
4. 变化按字段族独立判断。需验证强化、质变、曲线、修正、效果和触发依赖，任何依赖不全只标部分比较，身份相同不代表数值沿用。保留冲突原始来源，自动提取与反馈先进入待审。参数支持数值，文本支持文案，事件支持条件，经验建议单列。程序不会代替适配器验证游戏加载规则或依赖完备性。
5. 离线构建 RAG、详情、目录与向量。chunk 来源的 dataset 标当前运行库，原始出处保留在 Evidence，不能伪造旧来源。详情绑定同批 RAG。图标沿用[既有流程](../archive/changes/entry-images/IMPLEMENTATION.md)，保留透明源图与比例，缩略 160px、详情最长边 1024px，不升采样。按构建和实体绑定 WebP。模型渲染、截图、图像检索均不在本版。

## 注册、迁移与回退

- 从已验证 v1 私有注册文件复制到新目录，保留旧文件和全部原始路径。先把相对路径解析为绝对路径。另存根库与各子库的 current、build manifest、配置、目录、向量、模型、图片包摘要和回退命令。冻结反馈目录，不复制覆盖反馈。正式候选使用独立只读目录，切换注册文件只在新进程生效。
- v2 保留 v1 子库路径、构建 ID、label 和 require_hybrid。在顶层加 base，在每个子项加 publication，二者均为 Publication。示例由 [registration](../../scripts/benchmark_datasets.py) 生成，示例的 excerpt 不宣称旧库完整。v1 仍可读。不得将评测目录或样例注册到日常配置。
- 在独立进程验证所有路径和绑定。检查 /v1/datasets 返回语言、范围、发布、能力、api_prefix，检查各前缀 diagnostics、目录、搜索、详情、图片与反馈隔离。缺任一必需项、摘要不符、出现串库或质量回归就停止。服务器验收另见[容量基准](../project/SERVER-CAPACITY.md)。不得以关闭向量或跳过完整性校验替代验收。
- 独立更新时生成新发布与路径，仅替换对应子项及摘要。若更新原版，先审核所有引用旧版本的 overlay，不匹配则阻止整组启用。保留旧应用和数据组合，切回时恢复旧应用版本、旧注册路径和全套旧指针，重启后逐库核对构建、端点和样例。撤出的前缀应 404，旧链接提示不可用，不跳回其它资料。不得删库、改写历史或回滚用户反馈。本地只验证隔离进程重新加载与撤出，线上切换需要另行授权。
