# 图鉴缺口的离线复核

本页补充[图鉴维护与验收](CATALOG.md)和[数据集契约](../plans/DATASET-CONTRACT.md)。审核使用本地、只读、同一发行组合的输入。报告含私有实体引用和版本信息，请仅放在 Git 忽略的 `artifacts/rag/` 下。下列命令不构建新索引，也不更改运行中的注册表。

## 复验命令

在仓库根目录启用已配置项目依赖的 Python 3.11 环境。以下 PowerShell 变量只供这次复验使用。注册表采用版本 2。原版详情目录和图包分别包含 `current-manifest.json`、`manifest.json`。重回巅峰标准库旁应有同版 `overlay-manifest.json`。

~~~powershell
$python = Get-Command python -CommandType Application | Select-Object -First 1 -ExpandProperty Source
$env:PYTHONPATH = (Resolve-Path -LiteralPath 'src').Path
$registry = (Resolve-Path -LiteralPath '<本次本地注册表文件>').Path
$detail = (Resolve-Path -LiteralPath '<原版详情目录>').Path
$images = (Resolve-Path -LiteralPath '<原版已审核图包目录>').Path
$standard = (Resolve-Path -LiteralPath '<重回巅峰标准库文件>').Path
$run = Join-Path 'artifacts/rag' ('catalog-gaps-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
$shared = @('--registry', $registry, '--base-detail', $detail)

& $python scripts/audit_catalog_gaps.py @shared --base-images $images `
    --tht-standard $standard --sample-size 30 --review-all --output "$run/catalog.json"
if ($LASTEXITCODE -ne 0) { throw '图鉴审核未完成' }

& $python scripts/prepare_comparisons.py discover @shared --output "$run/references.json"
if ($LASTEXITCODE -ne 0) { throw '比较引用审核未完成' }
(Get-Content -LiteralPath "$run/references.json" -Raw -Encoding UTF8 | ConvertFrom-Json).summary
~~~

每次使用新路径。缺少重回巅峰标准库时可省略 `--tht-standard`，此时标准层检查值为 `null`，仍需补验。快速抽查可省略 `--review-all`，获取行和目录仍全量扫描，只有词条详情按样本检查。固定样本按类别轮取，优先武器、防具、护符、消耗品和骨灰。每库最多取指定数量，库内相同输入可复现。

## 如何核对报告

| 审核对象 | 报告字段与判读 |
|---|---|
| 获取行 | `acquisitions.totals` 分开统计原始行和展示保留行。被过滤的行按 `filtered_by_method` 和 `filtered_by_reason` 分类。原因描述当前证据缺口，不能用于推断地点、掉落率或前置条件。 |
| 原始实体和目录主条 | `entities_fully_filtered` 统计原始实体。`articles_fully_filtered` 按当前目录归组，只有所有成员的行都被过滤才计入。两者都只统计至少有一条原始获取记录的对象。 |
| 实际详情 | `review.sample` 保留定向抽查清单。`review.every_filtered_article` 为真时，`review.acquisition` 才覆盖全部被过滤主条。原版同实体、同构建下的单一场景事件地点或已核验拾取地图可独立产生 `partial`。必须保留条件未确认提示，不能把过滤行里的角色、概率或触发条件带回正文。 |
| 重回巅峰商人 | `checked_for_global_merchant` 分别记录已扫描的标准、检索、详情行数。任一层发现万能商人逐件路线即失败。兑换和复制的商店记录也要查，地图掉落表与配方表有各自的编号范围。 |
| 英文和同名 | `missing_english_ids` 统计空白或缺失值。技术占位文本需要再查原始消息表。`collision_groups` 按类型、中文名和中文消歧提示分组。需同时检查英文副标题、装备提示、地点角色及地图信息。同名、同坐标或同图均不足以确认同一实体。 |
| 图标 | `catalog.imaged` 计有图主条，`images.checked_urls` 计已检查的不同资源地址，含变体、缩略图与大图。命令核对清单、构建、文件存在及非空。图像解码、像素和内容检查需另行离线复验。 |

跨库比较使用 `references.json`。`both_in_catalog` 只看旧引用两端自身是否都是主条。`summary.<资料库>.unlisted` 只统计有原版目标、至少一端未直接列作主条的候选，保留原始目标和原始状态。

- `member` 表示能在目录找到归属主条，`excluded` 表示有详情实体但没有目录归属，`missing` 表示实体不存在。
- `existing_primary_hint` 表示两端所归属的主条间已有旧线索，`needs_review` 表示尚待独立审查。`by_reason` 计行数，`distinct_pairs` 按两端主条组合去重。缺失和未收录的端点不计入主条组合。
- `catalog_review.flags` 提示多重归属、同一主条组合出现不同状态或两端类别集合无交集。一行可能命中多项。`pair_rows` 包含同一组合内的主条直接引用。
- 这些记录只供审核。保留发布版本、原始引用及批准证据。主条归组不会自动生成匹配、删除判定或展示授权。先核对 `exact_baseline`，再按数据集契约复核两端。

## 本轮复核基线

下表记录 `player-v4` 冻结输入配合本轮展示逻辑的结果。换版本后重新运行命令。

| 资料库 | 原始获取行 | 保留行 | 全部过滤的实体 / 主条 | 其中详情仍无获取信息 | 缺英文名 | 同名同提示组 | 有图主条 / 总数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 原版 | 11,331 | 7,606 | 227 / 220 | 214 | 0 | 0 | 2,983 / 3,961 |
| 法魂 | 7,064 | 2,370 | 756 / 754 | 754 | 2 | 74 | 4,149 / 5,772 |
| 重回巅峰 | 11,355 | 5,158 | 677 / 655 | 655 | 182 | 54 | 3,033 / 4,301 |

- 原版另有 6 条独立地理线索，其中 4 条能打开地点，2 条有核验过的拾取地图。三库合计仍有 1,623 个被过滤主条缺获取信息。
- 法魂 11 组同名主条已有不同英文副标题，逐条对照同版原始中英文消息记录后保留现有展示。双 Mod 共 9 组同名同提示地点，7 组位置相同、2 组缺位置，均无可区分的地点链接。暂保留各自归属。
- 重回巅峰 423 条未直接列作主条的旧引用全部落在原版目录成员上。169 行归到已有 87 对主条线索，254 行归到待审 252 对。需独立核验多对一、一对多及成员状态不同的情况。

## 下次生成后的专项复验

1. 原版技能只在同一授权消息包、记录和参数引用下恢复被纯占位层遮挡的有效名称。有效新名称优先，显式空文本表示删除。冲突、真实改名、无授权或无基础行均不得从旧层补写。重回巅峰需同时通过标准模式、同版消息及字段级继承审核。地点目录后缀保留在审计差异里，不能由名称相同推导出完整沿用。

   直接从 P0 重建与复制历史候选库是两条路径。使用 `scripts/build_player_repair_v2_candidates.py` 复制历史候选时，显式追加 `--reviewed-skill-sources data/sources`，并指定全新的 `--output-pair` 目录。工具会核验原版检索和详情库中的同源别名、原始证据、参数与中英文消息。仅名称证据使用 `other` 类型，不补写简介和效果。复验两份构建清单中的 `options.player_repair_v2.reviewed_skill_titles`、英文别名、全文索引及目录。省略开关可复现旧构建行为。重回巅峰应绑定对应的原版基线重新生成。
2. 按[图鉴维护手册](CATALOG.md)在新目录生成图包后检查 `image-audit-report.json` 中原版 `skill_derivation.base_parameter_review`。原版参数目录默认查找同一来源根下的 `detail-structured/source_manifest.json`，也可传 `--base-parameter-manifest`。找不到默认清单时跳过直接补图，清单与版本或参数摘要不符时停止。只允许唯一直接战灰且已有审核通过、编号一致的缩略图和大图，保留既有图片和冲突未决状态。
3. 本轮只读复核发现 40 处地点目录注记、原版与重回巅峰各 1 处同源英文占位，以及原版 13 个可复用已审战灰图的技能。以上属于后续生成时的复核目标。现有包的缺口与图标覆盖量仍以上表为准。再次跑两份报告，检查新旧差异对应的证据和实际词条，避免直接按总量推定修复成功。

可先用合成数据验证入口、过滤、版本绑定及拒绝路径。

~~~powershell
& $python -m pytest -q tests/rag/application/test_acquisition_clues.py `
    tests/rag/evaluation/test_catalog_gaps.py tests/rag/evaluation/test_comparison_inventory.py `
    tests/rag/ingest/test_tht_place_names.py tests/rag/ingest/test_original_skill_names.py `
    tests/rag/ingest/test_original_native_text.py tests/rag/ingest/test_prepare_catalog_images.py `
    tests/rag/ingest/test_original_title_repair.py
~~~
