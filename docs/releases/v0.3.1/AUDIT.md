# v0.3.1 阶段 1：重回巅峰标准模式输入审计报告

日期：2026-12-20。本报告基于对本地只读 Mod 源目录与原始发布归档的离线盘点，以及在私有目录 `artifacts/rag/v031-tht/audit/` 中通过 `WitchyBND 3.0.1.0` 执行的隔离解包。所有路径均采用逻辑相对路径，不包含本机绝对路径或逐条私有原文。详细带 SHA-256 摘要的私有清单保存于 `artifacts/rag/v031-tht/audit/audit-manifest.json`。

## 一、来源、版本与允许用途

| 审计项 | 实测结论 | 依据 |
|---|---|---|
| Mod 名称与代号 | 重回巅峰 MOD（ME3 包 ID：`The Hollow Throne`，缩写 `THT`） | `mod.me3`、`教程与说明.pdf`、`mod/menu/deploy/projects/THT/project.ini` |
| 作者与发行版本 | Transient Moon · `v1.17.1 (2026.9.28)` | `教程与说明.pdf` 封面、发布归档名 |
| 归档完整性校验 | 原始发布 ZIP（944,116,395 字节，SHA-256 `8aaf6438...b05b77`）与本地展开目录 `mod/` 下全部 **306** 个文件 CRC32 及字节数 **100% 一致** | `audit-manifest.json -> archive_verification` |
| 许可与允许用途 | 作者于手册第 18 页游戏内声明：“此 MOD 仅用于学习交流，不作商业用途。一切版权均归 FROMSOFTWARE 所有。” | 仅限本地学习与私有 RAG 核验（`uses=("local",)`）；不含公开展示或再分发授权；不上传原始游戏/Mod 资产 |
| 附带第三方工具许可 | Gideon UI Texture Deployer（`CC BY-NC-ND 4.0`，离线不运行）；MapForGoblins（见 `dll/MapForGoblins/LICENSE.txt`，DLL 插件不导入）；EldenRingRandomizer（见 `randomizer/LICENSE.txt`，整体排除） | 各组件根目录许可文件 |

## 二、精确原版基线核验

将重回巅峰附带的原版参数备份、随机器内置原版缓存与仓库既有原版 1.17.1 快照（exe `2.7.1.0` / Steam build `25080141` / regulation `11711000`）逐字节比对 SHA-256，**6 项全部精确一致**：

| 核验文件 | 字节数 | SHA-256 前 16 位 | 比对结果 |
|---|---:|---|---|
| `mod/bin/vanilla/regulation.bin` vs 原版 `regulation.bin` | 2,045,728 | `766521f9508de3a3` | 精确一致 |
| `randomizer/diste/Vanilla/regulation.bin` vs 原版 `regulation.bin` | 2,045,728 | `766521f9508de3a3` | 精确一致 |
| 原版 `zhocn/item_dlc02.msgbnd.dcx` | 244,448 | `f1e4a3ec1c410f50` | 精确一致 |
| 原版 `zhocn/menu_dlc02.msgbnd.dcx` | 489,744 | `09b5a66889b47fae` | 精确一致 |
| 原版 `engus/item_dlc02.msgbnd.dcx` | 322,448 | `9e8ce62da854a7f6` | 精确一致 |
| 原版 `engus/menu_dlc02.msgbnd.dcx` | 530,672 | `1ccfff5fcddd3809` | 精确一致 |

解包确认：`mod/regulation.bin` 与原版 `regulation.bin` 内部版本码均为 `11711000`，均含 194 张参数表（零缺表、零多表）。因此，重回巅峰 v1.17.1 标准模式的精确原版基线可确认绑定为 `Release("eldenring", "eldenring", "1.17.1")`。

## 三、加载顺序、覆盖方式与随机模式隔离

1. **ME3 加载顺序（`mod.me3`）**：
   - 宿主引擎为 ModEngine3（`profileVersion = "v1"`，独立存档 `ER0000.co2`）。
   - `[[packages]]` 顺序依次为：① `id = "The Hollow Throne", path = 'mod'`；② `id = "Randomizer", path = 'randomizer'`。
   - `[[natives]]` 按顺序挂载 `SeamlessCoop`（目录当前位于 `dll/disabled/`，默认未启用）、`THT Tools`、`THT Online`、`ERSoundBankLoader`、`Scripts-Data-Exposer-FS`、`MapForGoblins`、`TransmogrifyArmor`。
   - `vanilla.me3` 仅挂载 `mod/bin/vanilla` 用于修复低版本存档，不参与标准模式游玩。
2. **文件级覆盖机制**：
   - ME3 通过虚拟文件系统以 `mod/` 内文件替换原版同名容器。
   - 参数层面，`mod/regulation.bin` 为完整 194 表容器快照（2,095,920 字节，SHA-256 `57ecbc150aff0c0d...`）。
   - 文本层面，`mod/msg/zhocn/` 与 `mod/msg/zhotw/` 各自为完整 `item_dlc02.msgbnd.dcx`（78 个 FMG，39,471 行）与 `menu_dlc02.msgbnd.dcx`（53 个 FMG，147,071 行），包含 base / dlc01 / dlc02 全部层级。未提供的语言包（如 `engus`）在游戏中回退原版。
3. **随机模式严格隔离与负例定位**：
   - 已校验 `mod/regulation.bin` 与 `mod/bin/mod/regulation.bin` 逐字节完全一致（`57ecbc150aff0c0d...`），且与 `mod/bin/randomizer/regulation.bin`（2,095,904 字节，`fe4ef8b980a3c278...`）不同。
   - 已检查 `randomizer/` 下不存在任何运行随机器生成的 `regulation.bin`、`msg/`、`event/`、`map/`、`script/`、`spoiler_logs/` 或 `.seed` 产物。
   - 隔离解包对照确认：`mod/regulation.bin` 与 `mod/bin/randomizer/regulation.bin` 精确仅在 `SpEffectParam.param` 存在差异——后者移除了 202 行（行号 7000、7010、7020…）的 `spCategory` 区域敌人加成配置（与手册第 13 页“敌人加成功能与随机 MOD 冲突”一致）。上述 202 行及 `randomizer/` 内建文件留作阶段 5 随机模式负例与隔离测试输入，绝不进入标准模式构建。

## 四、文件盘点汇总（共 2,342 个文件）

| 归类 | 数量 | 涵盖范围与处理策略 |
|---|---:|---|
| **标准模式生效文件（`active`）** | **297** | `mod/regulation.bin`（1）、简繁消息包 `mod/msg/{zhocn,zhotw}/*`（4）、详情增量大图标 `mod/menu/deploy/projects/THT/solo/*.tpf.dcx`（14）、通用图集/布局 `mod/menu/hi/*`（2）、界面 GFX（6）、事件脚本 `mod/event/*.emevd.dcx`（40）、对话脚本 `mod/script/talk/*`（7）、AI Lua 脚本（12）、地图实例 `mod/map/*`（98）、渲染参数（1）、动作/角色/过场/模型/音效/特效等二进制游玩资源（112） |
| **参考与核验文件（`reference`）** | **11** | `mod.me3` / `vanilla.me3`（2）、`mod/bin/mod/regulation.bin`（1）、`mod/bin/vanilla/regulation.bin`（1）、`教程与说明.pdf`（1）、Gideon 部署器与许可/项目文件（6） |
| **明确排除文件（`excluded`）** | **2,034** | `mod/bin/randomizer/regulation.bin`（1，随机专用参数）、`randomizer/` 随机器主体与规则（261）、`randomizer/diste/Vanilla/` 随机器内置原版缓存（1,683，仅用于基线哈希交叉核验）、`dll/` 原生插件（35）及本机运行日志（49）、`bin/` ME3 二进制（3）、启动器与快捷方式（2） |

## 五、解包盘点摘要（参数、文本、图标）

1. **参数表变化概况**：194 张参数表中 **96 张**相对原版存在二进制变化，**98 张**逐字节未变。核心 21 表均通过 XML 解析与无重复行校验：
   - 变动密集表：`EquipParamWeapon`（3,638 行，改 3,113，+2 新增：`3120000` 风暴王剑、`42010800` 魔力魔像大弓）、`ReinforceParamWeapon`（950 行，改 234，+11）、`SpEffectParam`（12,041 行，改 831，+687）、`NpcParam`（7,074 行，改 5,671，+29）、`ShopLineupParam`（3,609 行，改 1，+2,313 万能商人扩展行）。
   - 道具/护符/战灰/法术/战技/骨灰：`EquipParamAccessory`（+1：`1500` 化身护符，改 12）、`EquipParamGoods`（+3，改 168）、`EquipParamGem`（+3，改 8）、`Magic`（+3，改 32）、`SwordArtsParam`（+8，改 46）、`BuddyParam`（+14，改 19）。
   - 初始职业：`CharaInitParam` 3000–3011 共 12 个原版职业保留，仅 `3007`（武士）调整初始箭矢配置（`equip_Arrow`/`arrowNum`/`equip_SubArrow`/`subArrowNum`）。
   - 地图掉落与赐福：`ItemLotParam_map`（改 10，+47，原版独有 1 行 `101730` 指向 `Goods:8222` 需在阶段 3 核查而非盲判删除）、`ItemLotParam_enemy`（5,135 行与原版完全一致）、`ShopLineupParam_Recipe`（188 行完全一致）、`BonfireWarpParam`（+7 新增赐福，改 40）。
   - 无名新增防具行：`EquipParamProtector` 存在 4 条无 `ProtectorName` 对应的新增行（`20000/20100/20200/20300`），阶段 2 按无展示名参数行拒收并记录定位。
2. **文本与复用 ID / 噪声分布**：
   - `zhocn` 全部 78+53 个 FMG 零解析冲突（`issues=0`）。
   - 发现明确复用原版 ID 替换或重命名记录：`GoodsName` 共 13 组基行（含 `98` 无上卢恩复用 `[ERROR]`、`2990` 原初卢恩替换交界地卢恩、`7050` 普拉顿桑克斯的吐息、以及 10 组骨灰替换/扩展，合计 113 条含 +1～+10）；`GemName` 4 处改名/替换 + 3 处新增；`ArtsName` 7 处改名 + 11 处新增（其中 `1165` 罗蕾塔的斩击与原版 `118` 拆分为同名异物）。
   - `PlaceName` 新增 2,468 条中，仅 6 条为真实新增赐福/地点，其余 2,462 条为 `90000–90008` 图例标签及 `9000000–9300031` 地图标记标注文本，阶段 2 须严格过滤拒收并保留统计。
3. **图标资产**：
   - `mod/menu/deploy/projects/THT/solo/` 解包得到 **14 张** `1024×1024` `DX10 (BC7_UNORM)` 详情增量大图标（`MENU_Knowledge_18940.dds`、`MENU_Knowledge_40001.dds`～`40013.dds`）。
   - `mod/menu/hi/01_common.tpf.dcx` 与 `01_common.sblytbnd.dcx` 为菜单通用图集与布局，待阶段 4 与实体 `iconId` 映射及许可边界一并核对。

## 六、缺失资料清单与影响评估

| 缺失项（逻辑路径） | 缺失原因 | 对后续阶段与展示的影响 |
|---|---|---|
| `mod/msg/engus/item_dlc02.msgbnd.dcx` | 作者未提供英文物品消息覆盖包 | 新增或复用 ID 替换的词条无 Mod 英文名与英文描述；仅已确认匹配且未改名的原版词条可通过显式审核继承原版英文名；不伪造未译词条的英文译名 |
| `mod/msg/engus/menu_dlc02.msgbnd.dcx` | 作者未提供英文菜单消息覆盖包 | 新增赐福菜单、连战及词条说明以中文为权威来源 |
| `mod/menu/hi/00_solo.tpfbhd` / `00_solo.tpfbdt` | Mod 为减包体积改由 Gideon 工具现场合并原版游戏归档 | 仅 14 张增量详情大图标直接随 Mod 提供；其余沿用原版 `iconId` 的图标须在阶段 4 明确区分来源归属、内容摘要与本地展示审核，禁止未审核跨库混用归属 |
| EMEVD / TalkESD 结构化触发解析器 | 仓库当前无 EMEVD/TalkESD 自动语义解析器（延续既有 P9/v0.3.0 边界） | 40 个 `.emevd.dcx` 与 7 个 `.talkesdbnd.dcx` 的动态事件触发（如连战解锁、万能商人开关、废案支线流程、部分 Boss 掉落事件）不可凭参数表臆断，须标注为事件未结构化核验或引用作者手册并区分证据级别 |
| 独立作者变更 JSON / 数值映射表 | 仅有图文 `教程与说明.pdf`（含表 1～表 18） | 作者说明仅作辅助核验与解释线索，所有数值、战技、获取差异均以解包后的参数与消息 XML 为第一手事实依据 |
