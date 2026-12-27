# 山猪骑士的追忆 · 商店槽 101932 离线复核

[返回专题统计](TOPICS.md) · [供货证据](PROVIDERS.md) · [来源边界](SOURCES.md) · [Wiki 总纲](README.md)

2026-12-27 在本机只读核对了[原版清单](../../../config/rag/catalog-release.json)固定的 `player-v5` 检索库与详情库，游戏资料版为 `1.17.1`。**留存参数指向一件带战灰的定制武器，消耗一份追忆，另付卢恩为 0。** 当前运行库能证明这件配置存在，缺少商店槽把该配置和这份材料连在一起的正式记录。专题仍计 50 个可定位奖励，`er:goods:2002900` 组保留 `pending_custom_rewards=1`。

## 逐项核对

| 角色 | 可见成员与主条 | 核对结果 |
| --- | --- | --- |
| 消耗的追忆 | `er:goods:2002900` | 材料组 900054 的首格为道具类别，数量 1，其余五格为空。 |
| 基础武器 | `er:weapon:3500000` | 定制参数 4400039 的基础武器。详情库同一武器的本机 `shared` 装备记录含该定制编号、标准配置、强化 0 和对应战灰。 |
| 配置中安装的战灰 | `er:gem:400000` | 定制参数中的 `gemId`。战灰参数指向战技 4000。 |
| 战灰对应战技 | `er:skill:4000` | 两库均有该武器、该战灰与这项战技的确切兼容关系。单独一条兼容关系不足以证明兑换时已经安装，安装依据来自定制参数。 |
| 基础武器默认战技 | `er:skill:101` | 武器参数及两库的默认槽均指向 101。这是查看基础武器时可能看到的默认项，不能替代上面的战灰战技。 |

以上五个成员都能回到各自的同版正文。基础武器、战灰和战技只用于辨认组合，不另计可兑换物。没有使用名称相似、相邻商品编号或奖励条数来推断关联。

## 哪些证据可以重现

1. `b8173e6` 的本机表快照通过修订、许可及文件摘要检查。`shop_rows.tsv` 第 486 条与留存 `ShopLineupParam` 101932 的类型、配置编号、库存标记、可售数量、标价和解锁字段相符。该槽位于 `OpenTranspositionShop` 的 101898–101949 区间内。区间实际有 51 行，末项为 101948。该槽的商户记录与开店记录的谈话编号一致。仅凭这些信息无法判断玩家当前能否打开菜单或是否还有库存。
2. 普通商品表的 `equipType=5`、`equipId=4400039`、`mtrlId=900054` 同属一行。计价类型为卢恩，标价 0，售卖数量和单套数量均为 1。当前有库存标记，零解锁标记不能消除其他菜单或进度条件。
3. 详情构建绑定的参数清单可以逐文件验证定制武器、基础武器、战灰、战技和材料组。另从详情库读取同版、仅本机的 `computed_json.equipment.custom_variants` 及标准强化行，核对参数行、来源摘要和可见性。两库的战技关系都要能追到本版登记的参数来源。
4. **材料绑定仍有缺口。** 构建清单列有配方表 `ShopLineupParam_Recipe`，没有普通商品表 `ShopLineupParam` 的独立文件摘要。表快照中的商品行也没有 `mtrlId`。本次复算与同版供货审查保存的普通商品表及材料表摘要一致，只能说明两次所用文件相同。这不增加一份独立的材料归属证据，也不产生登记或授权。
5. 两库均缺 101932 获取记录，开店区间文件也没有对应的同版运行库来源登记。现有[普通商品导入](../../../src/elden_rag/ingest/player_acquisition.py)只为类型 0 至 4 选择实体前缀。类型 5 引用的是定制配置，不能直接拼成武器实体或获取编号。已映射的 101933 使用另一个材料组 900055，只可辅助核对来源登记。它不能证明 101932 的材料、价格或成品身份。

## 如何离线复算

在仓库根目录使用已有本机原版目录。将 `$vanilla` 指向包含 `rag` 和 `detail` 的父目录。若已有[供货审查](PROVIDERS.md)批次，`$previous` 只填该批次名，`$batch` 填尚未使用的新复核批次名。没有旧批次时可省略 `--provider-run`，此时文件一致性标为 `retained_only`。

~~~powershell
uv run --offline --no-sync python -B -m scripts.audit_wiki_custom_exchange --release $vanilla --provider-run $previous --run $batch
uv run --offline --no-sync python -B -m scripts.audit_wiki_custom_exchange --release $vanilla --provider-run $previous --check-run $batch
$env:ELDEN_RAG_MAP_TEST_ROOT = $vanilla
$env:ELDEN_RAG_PROVIDER_REVIEW = $previous
uv run --offline --no-sync python -B -m pytest -q tests/rag/evaluation/test_wiki_custom_exchange.py tests/rag/storage/test_topic_remembrances.py tests/rag/application/test_topic_remembrances.py --tb=short
~~~

[离线脚本](../../../scripts/audit_wiki_custom_exchange.py)默认只打印状态。带 `--run` 时仅在忽略目录 `artifacts/rag/wiki-custom-exchange/` 新建私有复核文件，同名文件不会覆盖。`--check-run` 根据当前输入重新计算并逐字节比对。报告按单件配置记录各成员角色，固定为 `review_only`、`runtime_eligible=false`、`acquisition_id=null`、`official_rewards_added=0`，不包含正文、商户姓名或机器路径。[回归用例](../../../tests/rag/evaluation/test_wiki_custom_exchange.py)包含错版、误用相邻材料、额外成本、默认战技混淆、隐藏来源和报告漂移。未设置原版目录时实库用例跳过。

## 何时可以移除待补

- 先让获准的同版构建正式绑定普通商品表、开店范围和逐行来源，将商店槽、单件定制配置及完整费用作为一条可撤回关系保存。必须能复核原始行与材料组的直接关联。
- 对类型 5 独立解析定制配置，保留基础武器、强化等级、战灰与战技的各自角色。只有正式导入存在真实获取锚点并且本机可见时，才可让玩家通过它定位组合。成员链接只能用于关联阅读。
- 复核两库、词条详情、追忆专题及反查的一致性。同一组合只计一次，新增正式记录与移除对应待补应一起验收。来源撤回、编号错版、材料解释不全或成员不可达时停止展示该组合。脚本对版本、映射或登记变化会停止复用旧结论，需重新核验。
