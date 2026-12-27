# M03 · 原版世界地图与获取位置

打开[世界地图](http://127.0.0.1:5198/ui/?dataset=eldenring#/map)，从地区放大到单个标记，或用搜索框按物品、地区、地点与别名查找。全览时先看地区，进入局部后显示可点击的聚合数字。点数字继续放大，多个目标在同一点时逐项列出。键盘可以用方向键、加减键、Home 和 Esc。触屏可拖动和双指缩放。

## 如何读图

| 想看什么 | 入口 | 位置能说明什么 |
|---|---|---|
| 地点 | [史东薇尔城](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=史东薇尔城) | 圆点对应地点词条的参照。地点即使未关联物品，也可从同版词条定位 |
| 重名地点 | [画家的破屋](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=画家的破屋) | 同层两个重名地点会按相对方位显示为地表偏北、偏南，第三处在幽影之地。赐福用单独标记，不能凭名称并入地点 |
| 获取线索 | [名刀月隐](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?entity_id=er%3Aweapon%3A9060000) | 有关联地点的物品可定位到盖尔坑道。地点边不能证明副本内的具体位置 |
| 只有地名 | [玛雷家行刑剑](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=玛雷家行刑剑) | 获取文字提及日荫城（城墙）。可查回对应记录，不合并到实测距离中。见[地名导航](NAMED-REFERENCES.md) |
| 赐福与距离 | [夜与火之剑](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=夜与火之剑) | 金焰表示对应赐福的传送参照。选「附近物品」后按直线距离找相关记录 |
| 按地区和方式筛选 | [盖利德的武器](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?region=Caelid&entity_type=weapon) | 菱形表示物品参照。查询商店或首领奖励时，不借用该物品的野外拾取位置 |

「图内标记」列出当前图层和视野里的标记。拖动时清单跟随变化，可切到「所有匹配」查看视野外的结果。「查图中地区」则按视野内的地区重查全部获取线索，包含没有标记的记录。切换标记类型只影响图中标记及其清单。

一次查一件物品时，若没有可定位的标记，页面会核对获取文字中的地名或人物名。例如[剑骸大剑](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=剑骸大剑)可以接着搜摩恩城，[暗月大剑](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=暗月大剑)可以接着搜大教堂，[猎犬长牙](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=猎犬长牙)可以打开达瑞威尔的词条。[尸山血海](http://127.0.0.1:5198/ui/?dataset=eldenring#/map?q=尸山血海)目前没有获取记录，可以直接读词条。名字必须在同版资料中唯一匹配。这些入口不产生坐标，也不计入位置覆盖。

按物品查找与查某一条获取记录可以得到不同数量的结果。两份 Mod 的[获取指引](MOD-MAP.md)使用各自的文字资料。

## 本机底图

首次加载时，地图可以先于线索索引显示。在这段时间可以切层、平移或缩放。收到同一版次的线索后再按所选视野展示标记，底图和线索版次不一致时只显示文字目录。

本次本机预览使用[原版 v1.14 的三张已揭示地图](https://www.reddit.com/r/fromsoftware/comments/1fvihbr/elden_ring_all_item_images_icons_and_maps_v114/)，词条和参照来自原版 1.17.1。每层按 12 张本机地理裁图拟合平移量，另外 692 张去重裁图中心都在同一像素。此结果验证坐标框架和裁切偏移，不能证明游戏改版前后每个物品的位置相同。素材、清单、校准文件和瓦片只保留在忽略目录。使用边界见[来源核对](SOURCES.md)。

| 图层 | 原图像素 | 地点与物品参照 | 赐福参照 | 合计 |
|---|---:|---:|---:|---:|
| 交界地地表 M00 | 9,389 × 9,119 | 599 | 232 | 831 |
| 地下 M01 | 9,389 × 9,119 | 66 | 23 | 89 |
| 幽影之地 M10 | 4,879 × 5,940 | 64 | 94 | 158 |

1,078 个标记分为 281 个地点参照、448 个物品参照和 349 个赐福参照。地点和物品各有一个主条带两个位置。392 组赐福线索里有 43 组保留文字查询。其余 349 组涵盖 3,485 条不同路线和 994 个物品主条，按赐福相加会重复计算。

在本机版本的 448 个物品参照中，[独立核对](../../../src/elden_rag/storage/landmark_acquisitions.py)从场景宝物、掉落槽位、旗标、方法和实际物品成员找到 352 个可绑定获取行的参照，340 个还具备当前可见线索，其中 307 个拾取、33 个宝箱。按地区、获取方式、具体记录和成员筛选菱形时再逐一与同版路线取交集。无相应记录时保留主条的参照阅读，不把该点配给另一条路线。已确认的地点边、带距离的赐福和文字提及独立处理。

### 在已准备的私有目录复算

在根目录用 [校准脚本](../../../scripts/calibrate_wiki_basemap.py) 和 [瓦片构建脚本](../../../scripts/build_wiki_basemap.py) 处理既有 PNG。仅使用允许的本机输入。文件名见构建脚本的 `SOURCES`。以下 `$source` 为三张图所在目录，`$detail` 为包含 `current-manifest.json` 的原版详情库目录。两个输出必须是新路径。

```powershell
$work = Join-Path 'artifacts/rag' ('basemap-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
uv run --offline --no-sync --with pillow==13.0.0 python -B scripts/calibrate_wiki_basemap.py --source $source --detail $detail --output "$work/alignment.json"
if ($LASTEXITCODE -ne 0) { throw 'Calibration failed' }
uv run --offline --no-sync --with pillow==13.0.0 python -B scripts/build_wiki_basemap.py --source $source --calibration "$work/alignment.json" --output "$work/map" --workers 2
```

复核构建结果后，只给本机预览进程传入 `ELDEN_RAG_WORLD_MAP`（`map/manifest.json` 绝对路径）和 `ELDEN_RAG_WORLD_MAP_SHA256`（该清单的固定 SHA-256）。本批共有 1,106 张 WebP。最高分辨率的 804 张瓦片逐块解码后，200,217,842 个 RGBA 像素与输入一致。底图包摘要用于版本和内容核验，不签发精确点位或公开许可。

[底图接口](../../../src/elden_rag/interfaces/wiki_basemap.py)限定本机原版直连，`GET /v1/map/basemap` 返回同版元数据，前端按需加载视野内的瓦片。服务不挂载原图和清单目录，转发、跨站或摘要不符时拒绝访问。撤回配置并重启预览即可停用底图。缺底图时只显示地区目录与可用文字线索。

浏览器复核可用 `uv run --offline --no-project --with playwright python -B scripts/smoke_wiki_browser.py --port 5198 --case original_atlas --case visible_regions --case map_sources --chromium $chromium`。脚本检查三层切换、放大、词条联想、同名地点、获取记录回跳、商人筛选及返回视野。`$chromium` 指本地浏览器可执行文件。

## 现有地点和赐福查询

`GET /v1/map/landmarks` 返回本版地点与物品参照，`GET /v1/map/grace-pins` 返回赐福参照。图层数字统计标记，列表默认按物品主条分页。切到「按线索」恢复逐条浏览。地区用于筛选和缩放。

- `GET /v1/map/graces` 只按赐福中英文名筛 `q`，物品类型、地区、获取方式和本篇或 DLC 过滤作用于关联线索。`identity=text` 的组只能按原名称查回，重名不合并到推测的实体。
- `GET /v1/map/routes?grace_id=…&within_m=50&group_by=article` 先按选定赐福的直线距离筛选，再按物品主条分页，最近线索在前。`within_m` 为 1 至 10,000 的整数，仅在指定赐福时有效。距离不表示步行长度和可达性。
- `total` 是所有命中线索数，`article_total` 是所有命中主条数，`article_route_totals` 只记录这一页各主条命中的线索数。查看其余来源时移除 `group_by`，保留地域、距离等筛选并传 `entity_id`。不能混用分组前后、不同赐福或不同距离的游标。
- 精确获取记录可保留实际成员、`record` 和 `edition` 的词条链接。版次或记录不符时回到获取章节并提示，禁止按同名或相近地点改选其他记录。

### 图中地区和距离

拖动、缩放和换层只改变视野。点「查图中地区」才会重查。范围按当前层视口内的地区示意锚点计算，即使若干地区共用一个标签，也会把其中位于视口内的每个地区计入一次。按物品查看时，同一物品在多个地区的获取记录归入同一主条，可展开逐条核对。右侧数字统计查询条件命中的线索，与地图里物品坐标的数量无关。

- 单区沿用 `region`。多区使用 `regions=Limgrave%7CStormhill%7CWeeping`，取 2 到 40 个不同地区原始 ID 的并集，再应用其他条件。不能同时传入 `region` 和 `regions`。结果中的地区可逐个移除。清空地区后才恢复全域。
- 多区适用于 `routes`、`places` 和 `graces`。不向精确点位接口请求多区结果，也不会移除多区约束后调用该接口。
- 「关卡前方 25 米内有哪些武器」先定位同版赐福。未命中时仅去掉距离上限查最近一条，保留其余条件。当前原版最近的匹配约在 35 米，玩家可选择是否扩大距离。同名赐福须先选定其中一处，再按半径查询。

## 精确拾取点的输入与版本

[逐条投影复核](PICKUP-PROJECTION.md)显示，2,338 条原版拾取记录中有 2,093 条能换算平面坐标，仍缺逐条地图层级与可达性依据。另查得的 50 条地名候选已全部在同页同一点有赐福参照，保留一个标记。

`GET /v1/map/markers` 只供本机回环直连，默认关闭。文字线索、地点关系、游戏三维坐标和参照点均不能单独启用精确点位。底图另行授权。

两个独立的本机 JSON 文件均须在文件之外提供审核版摘要。禁止用待核文件自算摘要代替审批。

| 进程环境变量 | 内容 |
| --- | --- |
| `ELDEN_RAG_MAP_POINTS` | 点位文件绝对路径，格式 `map-points-v1` |
| `ELDEN_RAG_MAP_POINTS_SHA256` | 点位文件审核版的 SHA-256，小写 64 位 |
| `ELDEN_RAG_MAP_REVIEW` | 独立复核文件绝对路径，格式 `map-point-review-v1` |
| `ELDEN_RAG_MAP_REVIEW_SHA256` | 复核文件审核版的 SHA-256，小写 64 位 |

完整字段见 [PointManifest 与 PointReview](../../../src/elden_rag/storage/map_points.py)。在项目根目录可只读查看结构。

```powershell
uv run --offline --no-sync python -B -c "import json; from elden_rag.storage.map_points import PointManifest, PointReview; print(json.dumps([m.model_json_schema() for m in (PointManifest, PointReview)], indent=2))"
```

- 两份文件共用 `dataset_id=eldenring`、`game_version=1.17.1`、详情构建 `build_id`、详情数据库指纹 `detail_sha256` 和资料版次 `revision`，各自声明 `display_allowed=true` 和 `authorized_by`。复核文件还须用 `points_sha256` 绑定点位文件原始字节。
- 点位编制人 `prepared_by` 与点位授权人均不得兼任复核人 `reviewed_by` 或复核授权人。人员使用稳定内部编号，比较时忽略大小写。程序只能检查编号分离，实际独立性与展示权仍由审核流程确认。
- 两份文件的每张图均以 `space` 指定库、构建、投影版次 `frame_id`、图页 `map_id`、世界层 `map_layer`、整数楼层 `floor` 和正整数尺寸 `width`、`height`。同页 `projection_sha256` 绑定同一套校准参数。原点在左上，坐标满足 `0 ≤ x < width`、`0 ≤ y < height`。服务仅核对绑定，投影精度和地标误差须在入库前独立实测。
- 点位页 `markers` 与复核页 `approvals` 逐点对应。每条记录重复图页范围字段，尺寸只在 `space` 填写。全包 `marker_id` 唯一。只收 `target / exact / verified`，每条审核须有可展示的 `review_id`、`authorization_id`、`independent=true`、`decision=approved`、`display_allowed=true`。
- 主条、成员、`route_id`、`acquisition_id`、获取方式须与同版 [MapReader](../../../src/elden_rag/application/map_routes.py) 的可见成员获取记录完全一致，仅限 `pickup` 和 `chest`。名称、类型及本体或 DLC 归属取自当前目录。

## 失效与回退

每个文件最多 16 MiB，要求两个不同的本机普通文件。每次访问核对两份摘要，同一目录、数据库身份、路线索引和固定版本可复用已验证的关联。未配置、代理转发、公网模式、版本不符、复核撤销、重复键、错层、摘要变化或任一目标失效都会整包停用。先验证全包，再按请求筛选。

撤回时移除运行进程可访问的任一文件，或撤销固定配置并重启相应进程。文件与固定摘要均未变化时，系统无法感知线下撤销。恢复前应重新核对两份文件与各自批准的摘要。

## 接口核验

筛选条件与 `GET /v1/map/routes` 一致，点位接口不接受 `cursor`、`limit`、重复或未知参数。返回 `dataset_id`、`build_id`、`availability` 与 `sheets`。每张图含 `space` 及 `source.markers`、`source.approvals`、`source.routes`，供[前端按层聚合](../../../web/src/map/spatial.ts)。不返回人员、私有路径或原始游戏坐标。

| 条件 | 结果 |
| --- | --- |
| 无可用包或缺读取资格 | `no_data`、空图页，`map_markers=false`。已可用的文字路线继续保留 |
| 有效但筛选无命中 | `empty`、空图页 |
| 有效且命中 | `available`，只返回命中目标及对应审核和路线。同页同一路线只列一次 |

有效包使文字接口报告 `marker_status=verified_subset`。该状态只表示库内有获准点位，不能说明当前每条线索均有坐标。

以下[合成测试](../../../tests/rag/interfaces/test_map_points.py)用进程内客户端验证双楼层、同点多物品、成员过滤、撤回及文字回退，无需真实资料或监听端口。

```powershell
uv run --offline --no-sync python -B -m pytest -p no:cacheprovider -q tests/rag/interfaces/test_map_points.py tests/rag/interfaces/test_map_routes.py
```
