# 法魂来源准备结果

> 后续用户明确先提取、查重分离后置，并授权做好离线初版。当前进度以 [原始提取](EXTRACTION.md) 和 [初版数据集](INITIAL-DATASET.md) 为准；下文整表隔离是上一轮检查器的历史行为，本轮原始行集已完整保留重复表与重复记录。

更新：2026-10-25。本轮完成来源盘点、隔离提取和离线核查，以及分类关联筛选、装备数值布局修正；没有构建或启用法魂运行库，也没有发布 UI。执行范围见 [TASKS.md](TASKS.md)。

## 已取得的输入

- 用户来源：`D:\Game\EldernRing\fh`；`version.txt` 标记 `3.0.2.0`。它是这个整合包的版本标记，不据此证明组件全部来自未修改的官方发行包。
- ME3：`me3/convergence.me3` 的 `package.path=./../mod`。YAFSML：`yafsml/YAFSML.ini` 的 `[mod] Convergence=../mod`。两条配置均指向 `mod/`；没有启动游戏去验证运行时加载情况。
- 版本标记、两份 ME3 配置与 YAFSML 配置另存于 `artifacts/rag/convergence-20261025/launch-configs/`，供后续核对本次来源环境。
- 活动参数候选为 `mod/regulation.bin`。根 `regulation.bin.prev`、简中文本 `.bak`、`.smithbox` 和 `_DSAS_CACHE` 不作为活动内容覆盖。
- `mod/param/` 的 12 份文件均位于 `drawparam/`，扩展名为 `.gparam.dcx`；此次盘点没有在该目录发现另一套松散游戏参数表。DLL、脚本等运行时作用仍单独保留为未核查范围。
- 已复制简中、英文各 item/menu 两个消息包与参数文件至 `artifacts/rag/convergence-20261025/`，并只解包副本。检查脚本逐字节验证了这五份副本与来源一致；没有修改游戏目录或既有原版来源。
- 原始 Mod 盘点包含 `map/` 845 文件、`event/` 535 文件、`script/` 71 文件、`menu/` 101 文件。数量只说明文件存在，不代表已解析或对应到有效词条。

参数内部 revision 为 `11711000`，与既有原版参数源标记相同。版本号兼容只提供比较线索，不能证明该整合包的精确原版基线、每个松散文件的继承规则或运行时数值已确认。

## 提取与检查产物

| 产物 | 内容与口径 |
|---|---|
| `artifacts/rag/convergence-20261025/` | 原始副本、259 份 FMG XML、194 份参数 XML及浏览器预览证据 |
| `artifacts/rag/convergence-audit-final-20261025/report.json` | 来源尺寸/时间、语言和层、参数比较候选、隔离问题、未完成边界 |
| `artifacts/rag/convergence-audit-final-20261025/text-rows.jsonl` | 258 张无重复 ID 文本表的 324634 条原始行；保留空文本、占位符、语言、表和层；不是实体数或可发布词条数 |
| `scripts/inspect_convergence_import.py` | 可重跑的离线检查器；输出必须是新的独立忽略目录，拒绝覆盖旧报告或写入来源；不改变 current、数据库或向量 |

文本表为简中 131 张、英文 128 张，其中英文一张有重复 ID 而整表隔离。仅按显式空值/占位规则筛出的候选文本为简中 54067 行、英文 50191 行，仍可能含内部文本，未完成实体/正文审核。

特别注意：Mod 的 `_dlc02` 文本层在两个语言中各有 1099 条非占位候选，不能复用原版“dlc02 主要是 dummy”的规则直接丢弃。这里的 `base/dlc01/dlc02` 只记录来源层，不代表内容归属；尚未决定 Mod 有效文本覆盖合并规则，空文本也保留。

## 差异候选与异常

字段比较先展开各表自己的默认值，忽略编辑器行名，并规范数字表示；仅对相同参数表的相同行 ID 做比较。报告保留比较输入路径、行数、字段变动样例和 `identity_status=unreviewed`。

| 表 | 原版行 | Mod 行 | 共同行 ID 中字段不同 | 仅在 Mod 中的 ID |
|---|---:|---:|---:|---:|
| EquipParamWeapon | 3636 | 4872 | 3499 | 1368 |
| EquipParamProtector | 838 | 978 | 837 | 140 |
| EquipParamGoods | 2329 | 3791 | 2186 | 1462 |
| Magic | 317 | 736 | 299 | 419 |
| SwordArtsParam | 278 | 393 | 269 | 115 |

参数行包含强化、质变、内部配置与占位等，不能把以上数字写成“新增武器/法术数”。相同行号不能证明身份相同；字段相同也不能证明间接依赖、获取或实际效果不变；缺行不直接解释为移除。

发现两处重复 ID：

1. `ItemLotParam_enemy.param.xml`：4631 行中 ID `340051304` 出现两次，物品、权重、数量、旗标等字段存在冲突。整表隔离，不能按字典后写覆盖，不能把任一行当作确定掉落来源。下一步应保留行次序/出现位置并核查游戏加载语义。
2. 英文 `WeaponName.fmg.xml`：5419 行中 ID `7090000` 出现两次，文本均为 `Zephyr Blades`。虽然内容一致，本轮严格检查仍保留重复问题并隔离整表；后续可在明确记录重复事实的适配器中处理，原始文件不改。

YAFSML 配置声明哥布林地图、覆盖显示、商人等额外 DLL，但核查时部分所指文件（如 `mod/dll/MapForGoblins.dll`）不存在。只能记录为配置线索，不能当作已取得哥布林地图数据或运行效果证据。ME3 与 YAFSML 的组件配置也不完全相同。

## 复现与下一步

消息包与参数先复制到新的工作目录，再在实际终端中使用本机工具只解包：

```powershell
& 'D:\AIdeas\elderring\tools\WitchyBND-3.0.1.0\WitchyBND.exe' -s -c -p -u 'D:\AIdeas\elderring\artifacts\rag\convergence-20261025\regulation.bin'
```

四份消息包用同样参数逐个处理。该工具在本环境中要求实际终端，普通重定向输出会报 `PromptPlus requires a terminal/console without redirection environment!`，本次最终通过 PTY 完成参数解包；以实际 XML 及后续解析结果验证完成，不能只信命令退出码。已有提取结果无需再解包。

```powershell
uv run python scripts/inspect_convergence_import.py --mod-root 'D:\Game\EldernRing\fh' --snapshot-root artifacts/rag/convergence-20261025 --original-params data/sources/eldenring-local-params --output artifacts/rag/convergence-audit-next
```

下一阶段先确定完整/增量文本覆盖规则并处理重复行；按明确的参数命名空间建立武器、法术、道具等来源身份候选，选取沿用、修改、新增与 ID 复用样本人工核查；之后再形成独立检索/详情候选与数据集绑定。地图、事件、对白及掉落条件单独解析，不能直接继承原版获取方式或阵营。多数据集切换、对照链接和正式激活仍未实现，相关待定设计见 [DATASETS.md](../dataset-and-character-graph/DATASETS.md)。

## 本地 UI 验证

- 武器、盾牌、防具、护符、战灰拆为可直接选择的类别，保留多选。选择武器时自动展开武器类型与固有效果；人物/生物/首领关联阵营。无关筛选隐藏；主动取消类别后清理不适用条件，旧分享链接中的已选条件保留可移除。
- 装备数值去除逐项大框，按攻击、能力需求、补正、减伤、异常等分组横排；重量和防御强度用短行，物理和能力值按固定顺序显示。原值、零、未知与单位均保留，不改计算。
- `npm run verify`：183 项通过，类型检查、构建和发布审计通过。
- 真实本地资料浏览器验证使用既有配套候选及图片资源，1440/390/360px 检查分类显隐、展开、搜索进入“失乡骑士大剑”及数值布局，无横向溢出。报告 `artifacts/rag/convergence-20261025/ui-verification.json`，截图 `weapon-filters-*.png`、`character-filters-*.png`、`weapon-stats-*.png`。
- 新检查器测试覆盖默认值展开、数值格式等价、重复拒绝、空值保留、整表隔离和输出防覆盖；最终专项 5 项通过。全量结果见 TASKS。
- Python 全量回归：901 通过、2 跳过、1 条既有 Starlette/AnyIO 弃用警告，951.31 秒；全量收集后新增的检查器隔离/防覆盖用例包含在上述最终专项中。

以上均为本地结果；没有提交、推送、部署或把法魂候选接入线上。
