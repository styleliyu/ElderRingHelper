# 服务器、部署与恢复

## 线上版本与隔离复验

[v0.9.0](releases/v0.9.0/EXECUTION.md) 通过源码更新沿用 v0.8.0 的十库挂载、运行环境与反馈目录。先保存当前十库组合的恢复点，核对检索和详情版本、功能开关、模型及图像挂载。回退应恢复切换前的组合。七库命令仅供历史复验。

对外服务设置 `ELDEN_RAG_PUBLIC_BASE_URL`。核对 `/v1/datasets` 与 `/v1/datasets?include_unavailable=true` 的图鉴策略一致。`guide_text_only_v1` 的 `mounted` 仅用于核实私有挂载，访客可用功能以 `capabilities` 为准。部署助手核对七份图鉴各自的目录、名称、正文和来源，拒绝丢失已有策略、挂载变化或样本漂移。原版出现 `reading_collections` 时，另查 `/v1/reading/collections`。原版地图、私人索引和审批文件均不进源码包。详见[交接步骤](HANDOFF.md)和[当前状态](project/CURRENT-STATE.md)。

### v0.7.0 七库基线的复验

按[图鉴手册](guides/CATALOG.md)和[目录版本表](../config/rag/catalog-release.json)核对每层构建与摘要。隔离容器使用获准材料的独立只读副本和空反馈目录。采用嵌套挂载时，先在只读检索卷下创建对应的 `onnx-runtime` 目录。重回巅峰的 `baseline` 在 `player-v5` 与展示原版的两层指纹一致，仍要按发布树保留基线目录。复测 `player-v4` 时使用该版声明的旧原版基线。不要单独改动基线指针或跨版拼接映射、视觉包与数据库。

公网由 Nginx 直接提供原版和法魂图片。切换前，按获准清单将新 asset_version 下的 thumb 与 detail WebP 文件发布到各自静态目录。检查路径、文件签名与读取权限，保留仍被服务或回退快照引用的版本，禁止暴露清单、数据库和原图。用公网 URL 分别验证原版映射、法魂原生图及重回巅峰原生图。确认返回 image/webp 并验证文件头。应用内部请求无法检查静态别名路径。

## 额外挂载玩法指南

按[玩法指南的构建与撤回演练](guides/MOD-GUIDES.md)准备候选。四份指南分别使用独立目录和反馈路径，共用已核准的 BGE 运行时。每份核验文件单独保存在只读发布树外，并按获准的摘要确认。同名指南换版时先在新文件撤回旧登记。三库和七库注册表分别留存。指南仅覆盖已收录的双语摘录和带出处的文字关联，不支持图标检索、跨库对照或全量补正筛选。核对战技关联时保留原文、来源和适用版本，缺少参数证据时不借用其他库的数值。

### 重建与验收读取投影

使用拟发布提交的代码重建本版 `serving-reads.sqlite3`。七库与重回巅峰的独立基线各有 `rag` 和 `detail` 两层，共 16 份。旧版可兼容读取，但本次验收需要生成规则、构建号和数据库摘要全部匹配，叠加层还须绑定对应基线文件。新投影可在读取装备详情前筛选质变与强化等级。旧文件缺少这两列时，运行时仍能解压逐行核对。

在隔离机的仓库根目录使用 Bash 和同版依赖的 Python 3.11。`PINS` 指向独立核验目录，`RUNTIME` 是 BGE 运行时清单，`REPORTS` 是树外新建的私有报告目录。搬迁验证需要在 `TREE` 同级临时目录创建完整副本，请预留写权限和磁盘空间。

- **重建**时，`SOURCE_TREE` 指向已获准的同版输入，`TREE` 指向源目录外尚不存在的新目录，`REGISTRY` 指向为新目录准备的版本 2 注册表。核验进程必须能直接读取登记的图片映射。脚本复制两层输入和基线证明，跳过旧读取投影与报告。指南原审批包和报告留在原处。
- **复验**已建好的候选时，取消设置 `SOURCE_TREE`，让 `TREE` 指向包含 `registry.json` 的隔离候选。纯三库复测使用对应登记并将 `GUIDES` 设为 `()`。复测 `player-v4` 时同步更换目录版本、输入与报告目录。

```bash
set -eu
: "${TREE:?}" "${RUNTIME:?}" "${REPORTS:?}"
test ! -e "$REPORTS/tree.json"
test ! -e "$REPORTS/catalog.json"
CATALOG_VERSION=player-v5
GUIDES=(reforged-guide graceborne-guide clever-guide onimusha-guide)
pins=()
for guide in "${GUIDES[@]}"
do
  pins+=(--guide-pin "${PINS:?}/$guide.json")
done
if [[ -n ${SOURCE_TREE:-} ]]
then
  test ! -e "$TREE"
  test ! -e "$REPORTS/build.json"
  PYTHONPATH="$PWD/src" python -B -m scripts.check_serving_tree "$SOURCE_TREE" \
    --build-to "$TREE" --catalog-version "$CATALOG_VERSION" \
    --registry "${REGISTRY:?}" --runtime-manifest "$RUNTIME" "${pins[@]}" \
    --report "$REPORTS/build.json"
  cp -- "$REGISTRY" "$TREE/registry.json"
fi
PYTHONPATH="$PWD/src" python -B -m scripts.check_serving_tree "$TREE" \
  --catalog-version "$CATALOG_VERSION" \
  --registry "$TREE/registry.json" --runtime-manifest "$RUNTIME" "${pins[@]}" \
  --report "$REPORTS/tree.json" --verify-relocation
```

确认 `tree.json` 中的发布身份、构建号、读取投影数及 `relocation_verified=true`。将核验通过的候选整树只读挂载到隔离服务，保留 `baseline` 相对路径。容器内路径与核验机不同时，另备运行注册表，逐库核对目录、向量清单、模型、图像映射与反馈路径。使用独立的空反馈目录。在同一终端将 `PORT` 设置为该实例的回环端口，再执行以下命令。启用图标检索时另按[视觉容量演练](guides/VISUAL-REHEARSAL.md)核验模型与视觉接口。

```bash
[[ "${PORT:?}" =~ ^[0-9]{1,5}$ ]]
URL="http://127.0.0.1:$PORT"
PYTHONPATH="$PWD/src" python -B -m scripts.smoke_catalog_release "$URL" \
  --catalog-version "$CATALOG_VERSION" \
  --registry "$TREE/registry.json" --check-images "${pins[@]}"
PYTHONPATH="$PWD/src" python -B -m scripts.audit_player_catalog_repair --base-url "$URL" \
  --catalog-version "$CATALOG_VERSION" --workers 4 --max-linked-extra 10000 \
  --strict --output "$REPORTS/catalog.json" "${pins[@]}"
```

验收应覆盖新增指南的目录、查询、来源、旧链接、无图状态与账户无关的只读访问。撤回时先在隔离环境加载原三库注册表，验证 `/v1/datasets`、目录、站点地图与 `/llms.txt` 一起移除指南。在 Linux 限制内复测并发、冷启动、切库、进程重启和故障回退。三库的视觉容量报告只说明该次受测组合。

## 交接速查

| 要查看什么 | 入口 |
|---|---|
| 生产 Web | [ElderRingHelper](https://rag.still-fantasy.com/ui/) |
| API 状态 | [健康检查](https://rag.still-fantasy.com/v1/health) · [数据集](https://rag.still-fantasy.com/v1/datasets) · [诊断](https://rag.still-fantasy.com/v1/diagnostics) |
| 代码与自动发布 | [GitHub 仓库](https://github.com/styleliyu/ElderRingHelper) · [发布工作流](https://github.com/styleliyu/ElderRingHelper/actions/workflows/deploy.yml) · [本地工作流文件](../.github/workflows/deploy.yml) |
| 七库数据基线 | **v0.7.0**，`f209eb4`，`player-v5` 和四份双语指南。备用组合保留七库并关闭视觉能力。见[交付记录](releases/v0.7.0/EXECUTION.md)。 |
| 宿主机部署入口 | 部署目录 `/opt/elder-rag`，生效组合由该目录的私有 `.env` 中的 `COMPOSE_FILE` 指定。应用回环监听 `127.0.0.1:18081`，对外由 Nginx 提供 HTTPS。 |
| 私有资料和恢复记录 | 私有根目录为 `/opt/elder-rag-private`，各库资料、模型、图集和反馈路径从运行组合查。发布记录位于 `releases/current-release.json` 与 `releases/rollback-release.json`。 |
| SSH 与账号 | 复用已获授权的部署身份和已核对的主机指纹。CI 由已有 `DEPLOY_*` secrets 提供连接参数。新接手者通过项目维护者获得对应服务器访问权限。 |

日常查看先打开公开入口和对应的 Actions 运行。需要定位服务器问题时，获授权后查实际容器、当前与回滚记录及可用空间。源码发布和私有资料激活各自核验。旧站点操作和历史网络表现见[部署历史](archive/DEPLOYMENT-HISTORY.md)。

多库站点的私有 Compose 显式挂载各自的资料、向量、图片和反馈。源码发布使用 `scripts/deploy_source.py` 沿用当前组合和已接受的系统与 Python 运行时，只替换应用源码与网页资源。历史操作见[部署接续记录](archive/releases/2026-10-28-search/search-serving-followup-20261028/EXECUTION.md)。私有资料与运行时升级需单独处理。

## 部署边界

容器只支持 `local-full`。镜像内有源码、运行配置和 Web 静态资源。数据库、模型和获准资料需另行挂载。Linux 示例要求显式设置检索、详情、输入根和私有反馈目录。缺失时配置直接失败。应用只监听宿主机回环地址 `127.0.0.1:18081`。私有资料不得进入 Git 或 Actions 归档，公开资料校验和远程模型外发权限保持独立。

仓库同时提供 `deploy/compose.local-full.yaml` 和 Nginx 配置，供已经取得数据所有者授权的站点使用。当前按用户要求免站点密码访问，保留 HTTPS、宿主机回环监听和单 worker；它不提供账户体系，也不自动迁移私有数据。访客的 DeepSeek Key 仅进入服务端进程内存中的独立会话，不写入 `.env`、TOML、文件、数据库、日志或镜像。

### 授权后的 local-full 挂载

正式索引应放在部署目录之外，例如 `/opt/elder-rag-private/artifacts/rag/`，目录内至少包含 `current-manifest.json` 及其指向的不可变 build 目录。新实例可参考以下本地配置。生产实际绑定从生效 Compose 核对，服务器的私有 `.env` 留在宿主机：

```dotenv
ELDEN_RAG_RUNTIME_CONFIG=/app/config/rag/local-full.toml
ELDEN_RAG_ARTIFACTS_HOST_PATH=/opt/elder-rag-private/artifacts/rag
ELDEN_RAG_DETAIL_HOST_PATH=/opt/elder-rag-private/artifacts/detail-v2
ELDEN_RAG_DATA_HOST_PATH=/opt/elder-rag-private/data
ELDEN_RAG_FEEDBACK_HOST_PATH=/opt/elder-rag-private/feedback/eldenring
ELDEN_RAG_PUBLIC_BASE_URL=https://rag.still-fantasy.com
```

索引、配置和数据卷均以只读方式挂载。预先创建反馈目录，让容器内应用用户有写入权限。根库的反馈目录单独挂在 `/app/artifacts/feedback`，各子库按注册表的 `feedback_root` 分开挂载。反馈不得与数据、索引、图集、站点静态目录或其他库的反馈目录重叠。演练用独立的空反馈目录，切换与回退保留原反馈，禁止在生产写入测试反馈。

`local-full` 默认关闭共享问答模型。访客主动配置的临时 Key 只存于独立服务端会话，空闲 30 分钟或创建 8 小时后失效，手动清除和容器重启也会立即清空。

## 服务器前置条件

- 64 位 Linux；
- Docker Engine；
- Docker Compose v2（使用 `docker compose` 子命令）；
- 已有 Nginx 可增加一个独立域名的反向代理；
- 云安全组/主机防火墙允许 TCP 80/443；SSH 端口应只允许受信来源，保持应用端口 18081 只监听回环。

## local-full 上线流程

以下为新实例使用仓库单数据集示例的基本步骤，需先提供配套资料。既有多数据集站点按实际 Compose 与授权更新，不直接执行此示例覆盖现有组合：

```bash
cd /opt/elder-rag
test -r /opt/elder-rag-private/artifacts/rag/current-manifest.json
test -r /opt/elder-rag-private/artifacts/detail-v2/current-manifest.json
docker compose -f deploy/compose.local-full.yaml config >/dev/null
docker compose -f deploy/compose.local-full.yaml build --pull
docker compose -f deploy/compose.local-full.yaml up -d
curl --fail http://127.0.0.1:18081/v1/health
curl --fail http://127.0.0.1:18081/v1/diagnostics | grep '"profile":"local-full"'
ss -ltnp | grep '127.0.0.1:18081'
```

`deploy/compose.local-full.yaml` 使用 Linux host network，明确指定 Uvicorn 监听 `127.0.0.1:18081`。桥接部署只允许把容器的 `8000/tcp` 发布到同一回环地址。单个容器只启动一个 Uvicorn worker。不得增加副本或使用 `--workers`，除非先另行设计共享会话存储。

### 七库视觉与容量

仓库示例默认只有原版，视觉和跨库对照均关闭。多库实例用 `ELDEN_RAG_DATASETS_CONFIG` 指向只读挂载的版本 2 注册表。七库组合包含原版、法魂、重回巅峰与四份独立指南。核对 `/v1/datasets` 的实际列表、版本、基线和能力，逐库复查健康、详情、目录和搜索。若另有整包清单，使用 `ELDEN_RAG_RELEASE_MANIFEST` 指向只读挂载内的清单。其 `files` 数组逐项记录相对清单目录的 `path` 与 `sha256`，涵盖各库、基线、向量、图像映射与模型等实际文件。

| 准备启用的能力 | 私有只读输入与核对项 |
|---|---|
| 文字搜图 | `ELDEN_RAG_VISUAL_ROOT` 下每库的视觉清单、词条和向量，另需 `ELDEN_RAG_VISUAL_ENCODER_ROOT` 中匹配摘要的文本塔与分词器 |
| 相似图标 | 保留视觉根目录，增加 `ELDEN_RAG_ICON_ROOT` 中匹配词条摘要的图标清单与向量。该能力可独立于文字编码器运行 |
| 图片上传检索 | 在相似图标基础上配置 `ELDEN_RAG_ICON_GALLERY_ROOT`，逐库核对图库摘要。停上传时只移除图库开关并重启 |
| 跨库对照 | `ELDEN_RAG_COMPARISON_ROOT` 与已批准的 `ELDEN_RAG_COMPARISON_SHA256` 成对设置，核对清单与对照数据库摘要 |

文字搜图可在独立离线环境用 [prepare_visual_encoder.py](../scripts/prepare_visual_encoder.py) 外置词表。用 `--source` 指定原目录，`--encoder-sha256` 和 `--tokenizer-sha256` 指定已批准的原始摘要，`--output` 指定源目录外的新路径。保留以下两种布局以便切换。

- **外置版**将新 `int8.onnx`、原 `tokens.json`、`tokens.u8` 与 `encoder-layout.json` 放在同一个 `ELDEN_RAG_VISUAL_ENCODER_ROOT`。把独立核准的 `layout_sha256` 传给 `ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256`，保留各库原始视觉清单。编码器校验失败时对应库停用文字搜图，相似和上传按各自输入检查。
- **恢复内嵌版**时换回包含原始 `int8.onnx` 与 `tokens.json` 的完整目录，同时移除布局摘要并重启。仅清除摘要会导致外置模型与原始摘要不匹配。

按[视觉容量演练](guides/VISUAL-REHEARSAL.md)在隔离副本确认三主库连同独立基线的 8 份读取投影及每份指南新增的 2 份投影。完整七库应核对 16 份投影和 14,272 个目录主条。目录检查、接口冒烟、全目录审计与容量脚本均显式指定 `--catalog-version player-v5`。`scripts/verify_visual_capacity.py` 省略版本时默认 `player-v4`，其余三个脚本默认 `player-v3`。先确认每份报告属于同一候选，再按[公开页面检查](guides/PUBLIC-PAGES.md)复验站点地图、双语链接、出处和撤回后的目录。目录搬迁只在专用可写副本执行。

旧 `scripts/verify_linux_capacity.sh` 适用 v0.3.1 旧包，依赖开发工具。当前候选镜像由 [Dockerfile](../Dockerfile) 按 [requirements-runtime.txt](../requirements-runtime.txt) 安装运行依赖，包含 FastAPI、ONNX Runtime、NumPy 和 tokenizers。模型、索引、图标和图库独立只读挂载。演练脚本和目录版本表也从外部只读挂载。服务运行无需 PyTorch、Transformers、Pillow 或 pytest。若现用镜像的 Python 或已安装包与来源镜像不同，先另行验证运行时升级，保留源码发布的版本检查。

v0.7.0 上线采用 1,800 MiB 内存和 848 MiB Swap，合计 2,648 MiB。仓库通用示例保留原始设置。两者的适用范围见[容量实测](project/SERVER-CAPACITY.md)。更换组合时检查实际 cgroup 限制、换页和 OOM 事件，按需撤回上传、相似或全部视觉能力。源码发布沿用当前限额。

## 检索的两个可选组件

两个组件可独立启用。把只读挂载中的文件路径和独立批准的 SHA-256 摘要成对传给应用容器，摘要使用 64 位小写十六进制。停用某个组件时同时移除它的两项环境变量并重启。

| 组件 | 文件路径与摘要 | 缺配或校验失败 |
|---|---|---|
| 意图分类器 | `ELDEN_RAG_INTENT_MODEL` 指向模型 JSON，`ELDEN_RAG_INTENT_SHA256` 对应训练输出的 `output_sha256` | 都不设置时只用规则。缺一项、文件无效或摘要不匹配会阻止搜索服务初始化。加载后若 BGE 不匹配、推理失败或置信度不足，保留规则结果 |
| 武器补正索引 | `ELDEN_RAG_SCALING_MANIFEST` 指向 `scaling-manifest.json`，`ELDEN_RAG_SCALING_SHA256` 对应构建输出的 `manifest_sha256` | 都不设置时直接核对来源。缺一项、摘要或构建不匹配时，受影响的库记录警告并回读已核验的来源行，响应可能变慢 |

### 离线训练与计分

分类器只辅助规则尚未确定的单句问题。完整名称、显式筛选和已识别的战技关系继续按规则处理。以下命令分别用于训练及给已有预测计分，输入均为私有 UTF-8 JSONL，`MODEL` 指向尚不存在的文件。冻结验收题与训练数据分开保存。

```bash
PYTHONPATH="$PWD/src" python -B -m scripts.train_search_intent \
  --train "${TRAIN:?}" --features text-bge --output "${MODEL:?}"
PYTHONPATH="$PWD/src" python -B -m scripts.score_search_intent \
  --gold "${GOLD:?}" --predictions "${PREDICTIONS:?}"
```

- 训练行需要唯一 `id`、问题 `q`、标签数组 `labels` 和已解析的规范化名称数组 `resolved_names`。无名称用 `[]`。开发集须覆盖[全部八类意图](../src/elden_rag/retrieval/intent_classifier.py)。
- `--features text` 只用文本。`text-bge` 每行还须提供 `vector`，即以 `plain` 模式编码的 512 维单位查询向量。训练和服务使用同一 `BAAI/bge-small-zh-v1.5`，修订号为 `7999e1d3359715c523056ef9478215996d62a620`。训练脚本只接收预计算向量。
- 真值行含 `id`、`dataset`、`lang`（`zh`、`en` 或 `mixed`）和 `labels`。预测行含 `id`、目标数组 `goals`，可附耗时 `ms`。两侧 ID 集合须完全一致。比较规则与分类器时分别计分，核对各库和语言的完整命中数与 F1。全部预测带耗时才报告 P50 和 P95。

### 构建与校验补正索引

用上文核验过的 `TREE`，将 `SCALING_OUT` 设为树外的新目录。

```bash
PYTHONPATH="$PWD/src" python -B -m scripts.prepare_scaling_indexes \
  --tree "${TREE:?}" --catalog-version player-v5 --output "${SCALING_OUT:?}"
```

清单与三份 `<详情数据库 SHA-256>.sqlite3` 同目录保存。索引绑定各主库的详情构建、补正分级及所需基线。更换详情库或基线时重新构建和审批。四份指南不挂载补正索引。

验收时按[视觉容量演练](guides/VISUAL-REHEARSAL.md)传入选用的 `--intent-sha256` 和 `--scaling-sha256`。采用外置词表时再传 `--encoder-layout-sha256`。核对七库分类器和三个主库补正索引的实际加载记录。发布快照会拒绝缺配或摘要不符的显式配置，即使应用能回读来源也须先处理。

## HTTPS、公开收录与线上裁剪

线上公网版与线下本地版共用同一套源码，仅通过运行开关做轻量裁剪：

- `compose.yaml` 与 `deploy/compose.local-full.yaml` 默认注入 `ELDEN_RAG_UI_ANSWERING_ENABLED=false`，隐藏线上问答与 API 设置入口。核对诊断中的 `answering.ui_enabled` 与健康接口的问答状态。界面开关只影响显示，`/v1/answer` 仍按后端配置和访客会话处理。只读 MCP 以实际诊断开关为准。
- 当前公开站点关闭 Basic Auth，保留 HTTPS、宿主机回环监听和受控转发头。正式组合向应用传入 `ELDEN_RAG_PUBLIC_BASE_URL=https://rag.still-fantasy.com`，其他站点换为自己的 HTTPS 源站。禁止把本机回环地址、内部端口或任意来访 Host 作为正式规范地址。
- `/entries/`、`/datasets/{id}/entries/`、`/llms.txt`、`/robots.txt` 和 `/sitemap*.xml` 均由 FastAPI 动态提供。Nginx 将这些路径连同查询参数转发给回环服务。保留原有访问控制与请求限制，禁止使用静态站目录、SPA 回落或指向私有目录的别名处理这些路径。只把已核验的版本化图标放在公开媒体目录。
- 授权验收时分别检查源站和正式域名。确认 `/robots.txt` 指向正式 `/sitemap.xml`，按其返回的索引逐个检查分片，或直接检查单库 URL 集。对照实际挂载的目录和 `/llms.txt`，抽查中英页面的 `?lang=en`、规范链接和 `hreflang` 互链。网页入口只提交规范 `/ui/`。禁止对这些公开页面统一附加 `noindex`。爬虫指令不能代替私有接口权限检查。
- 按应用的 `Cache-Control` 缓存公开页面和发现文件，按语言参数和资料库区分缓存。切换或回退后核对旧页面与分片的缓存有效期。仅带不可变版本号的公开图标使用长期缓存。上传、反馈、问答会话、设置和私有响应不得进入共享缓存。

面板管理的站点只调整需要的配置。若使用示例中的 `$connection_upgrade`，先核对 Nginx 的 `http` 级配置已定义该变量。变更后先执行 `nginx -t`，成功后再 reload。源站健康与公网可用分别判断。

临时模型 Key 仅在服务端会话内存中使用。凭据疑似泄漏时在对应服务商轮换密钥；若另行启用共享入口密码，再按那套访问控制处理。清空全部问答会话可重启实际运行的应用容器；仓库示例命令如下，私有部署替换为实际 Compose：

```bash
docker compose -f deploy/compose.local-full.yaml restart elden-rag
```

## 恢复上一版本

预演时分开验证三个层次，分别保存结果。

1. **停用视觉能力。** 容量脚本的 `rollback` 在同一目录版本内关闭视觉开关。核对原有搜索、目录和详情可用，停用的视觉接口按预期拒绝请求，随后验证重启。
2. **撤回指南。** 改用同一目录版本的独立三库副本与注册表，去掉指南核验参数。复查三库构建和能力，确认撤回的指南不再出现在服务登记、搜索入口和公开目录中。保留各自的反馈目录和只读包。
3. **恢复完整组合。** 在独立环境装载先前留存的镜像、配置、数据库指针、基线、注册表、图像映射及所需模型与向量。按该组合原有的版本和能力复查。旧目录契约的兼容演练不能替代当前快照的实际恢复。恢复点以实际接受过的组合为准。

发布流程在替换容器前调用 `scripts/deployment_state.py` 的 `capture`，先核对所有绑定挂载的来源、目标、读写方式及内存限制，再把健康容器的不可变镜像 ID、实际命令、环境、解析后的 Compose、配置及两个活动指针冻结到 `/opt/elder-rag-private/releases/release-*`。配置和环境仅限宿主管理员访问。镜像保留独立标签。数据库按不可变引用和 SHA256 校验。快照还核对注册表、显式发布清单所列的文件及已启用的意图模型、补正索引、视觉与对照输入。未列入清单的其他私有文件仍由发布者独立保留与核验。

镜像通过 `GIT_REVISION` 写入 OCI revision 标签，两个 Compose 文件通过 `ELDEN_RAG_GIT_REVISION` 传入。完成健康/profile/loopback/单 worker 门禁后，`accept --revision <SHA>` 验证运行镜像提交并记录 `current-release.json`。只有组合指纹变化才更新 `rollback-release.json`；只有镜像不同才更新旧的 `elden-rag:rollback` 标签。不要再单独依赖该 mutable 标签判断可回滚版本。

失败恢复直接使用已保存的 Compose 和镜像。配置使用冻结副本，两个 current manifest 以只读文件挂载覆盖，保留宿主原指针。恢复前验证 Compose、配置、指针、数据库及已记录发布文件的哈希，恢复后核对健康、镜像 ID、挂载和内存限制。源码发布失败优先尝试恢复容器，再将 `.env` 的 `COMPOSE_FILE` 指向恢复组合。任何一步失败都要明确报告，特别要检查宿主配置写入失败时的实际容器与后续 Compose 选择。原不可变构建和保留镜像在回滚窗口内不得清理。

恢复使用已保存组合的 capture/restore，不以 `docker compose down` 加不带数据卷的裸 `docker run` 替代；不清空资料、不挂合成数据、不恢复已撤除的产品模式。恢复后检查实际镜像、配置、数据绑定及健康状态；只有相关发布方式变化或具体疑点时才补验证，不把隔离演练变成日常固定步骤。

## GitHub Actions 自动更新

按[发布工作流](../.github/workflows/deploy.yml)（`785ed03` 起），每次运行都先用仓库内可复现的输入验证，私有包另在授权环境验收。

| 触发方式 | 验证通过后 |
|---|---|
| 推送到 `release/**` 或在非 `main` 分支手动运行 | 只验收 |
| 推送到 `main`，最新提交消息不含 `[skip deploy]` | 自动部署源码 |
| 推送到 `main`，最新提交消息含 `[skip deploy]` | 只验收，避免重复部署 |
| 在 `main` 手动运行 `workflow_dispatch` | 部署源码，即使最新提交含 `[skip deploy]` |

若整包已单独上线且通过公网验收，可将带 `[skip deploy]` 的同一提交快进到 `main`。合并或压缩提交时重新核对最终提交消息，工作流只检查推送后的最新提交。核对 Actions 的验证与部署作业和实际运行镜像，分别记录结果。

需要部署时，完整流程如下。

1. 在 GitHub runner 上运行后端测试、公开发布审计和前端验证。
2. 在 runner 按仓库 Dockerfile 构建本次 SHA 的来源镜像，经 SSH 上传源码、已构建网页、提交与运行时签名组成的压缩包及部署助手。
3. 核对提交号与现用运行时的 Python 和全部已安装包版本。有变化时停止源码发布，另行处理运行时升级。服务器在现用运行时上离线构建应用层，清除旧应用目录后复制新目录，避免已删除文件残留。
4. 读取实际 Compose 与健康容器，保留私有配置、环境、数据集、模型、图片和每库反馈目录，只替换应用镜像。修改规则或其他运行配置时单独评估并演练。
5. 检查所有可用库的构建、版本、基线、Hybrid、问答后端与网页状态、视觉与对照能力，以及镜像 SHA、回环端口、单 worker、挂载和内存限制。记录新容器到首页及每库首次目录、名称、描述请求的耗时。
6. 检查通过才更新私有 `.env` 中的 `COMPOSE_FILE` 和已接受版本。替换期间发生失败时尝试恢复原镜像、配置及数据组合。

旧版诊断的 `capabilities.mcp_http` 记录挂载开关，新版记录当前请求的访问权限。公开读取使用独立详情库时，已挂载且对当前请求关闭的 MCP HTTP 会同时报告 `mcp_http_policy=public_split_mounted_v1`。首次切换允许这种情况下的 `true` 转为 `false`。后续切换须保持策略和权限一致，撤掉挂载或重新开放访问都会触发回退。

新发布的 Compose、部署助手、结果及恢复点保存在 `/opt/elder-rag-private/releases/source-<SHA前12位>-*/`。源码流程不切换数据、不重建资料、不修改原反馈目录；旧恢复点所引用的资源必须继续保留。

### 一次性配置 SSH

不要把服务器密码写入 GitHub。建议为 Action 单独创建一把 ED25519 密钥，并把公钥加入部署用户的 `~/.ssh/authorized_keys`。在本机生成密钥：

```powershell
ssh-keygen -t ed25519 -f "$HOME\.ssh\elder-rag-actions" -C "elder-rag-github-actions"
```

将 `$ElderDeployTarget` 设为已授权部署用户和主机的 SSH 配置别名，再追加公钥：

```powershell
Get-Content "$HOME\.ssh\elder-rag-actions.pub" |
  ssh $ElderDeployTarget "umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys"
```

把私钥内容作为 GitHub 仓库的 **Settings → Secrets and variables → Actions → New repository secret** 保存。需要添加这些 secrets：

| Secret | 内容 |
| --- | --- |
| `DEPLOY_HOST` | 已核对的部署服务器地址 |
| `DEPLOY_PORT` | SSH 端口；默认 `22`，也可以不填 |
| `DEPLOY_USER` | 已授权且能执行 `docker compose` 的部署用户 |
| `DEPLOY_SSH_KEY` | `elder-rag-actions` 私钥的完整内容，包括首尾行 |
| `DEPLOY_KNOWN_HOSTS` | 在确认指纹后执行 `ssh-keyscan -H -p <端口> <服务器地址>` 的完整输出 |

`DEPLOY_KNOWN_HOSTS` 是必须项，Action 会启用严格主机密钥校验，避免 runner 被错误服务器劫持。不要直接把 `ssh-keyscan` 的输出当作安全证明，先在可信终端核对服务器 SSH 指纹。

Action 在 runner 构建源码镜像，从中提取应用源码、编译后的前端文件和 Python 运行时签名，再上传压缩包。服务器先核对提交号和现有运行时签名，然后复用已上线的运行镜像和数据挂载构建源码层。

仅需验收时推送到 `release/**`。手动部署时，在 GitHub 的 **Actions → Verify and deploy → Run workflow** 选择 `main`。源码流程更新应用代码和 Docker 容器，保留 Nginx、证书、域名及服务器上的 `data/`、`artifacts/`。

部署目录与 `/opt/elder-rag` 不同时，先修改 workflow 顶部的 `DEPLOY_PATH`。服务器可在没有 GitHub 连接与 Git 工作区的情况下处理上传的源码包。部署用户需要有该目录和私有发布目录的读写权限，并能执行离线镜像构建和 `docker compose`。首次创建站点需单独操作。源码流程要求已有健康运行的私有组合，且部署目录 `.env` 有唯一显式 `COMPOSE_FILE`。

## 专用支线增表发布

仅在单独开展支线增表发布、且确认适用基线时使用本节；它不能替代当前多数据集整版发布。P9 使用 `scripts/build_quest_overlay.py` 从已核验的线上详情库副本追加支线，保留原业务表。不要使用当前 P0 整库重建替换线上详情，也不要把私有包提交到 Git。

1. 本地生成并验证候选，使用 `scripts/quest_release.py pack --candidate <目录> --archive <私有 tar.gz>` 附带许可和逐文件哈希。
2. 经私有 SSH 传输后，服务器执行 `python3 scripts/quest_release.py stage --archive <绝对路径> --sha256 <归档 SHA256>`。该步骤只暂存，不更改 current 指针；基线改变会拒绝。
3. 在 `/opt/elder-rag` 执行 `python3 scripts/quest_release.py activate --candidate <stage 返回的绝对目录>`。自动保存组合快照，启用私有配置总开关、切换指针、重建容器并验证三个代表流程；失败恢复旧组合。成功记录在 `/opt/elder-rag-private/releases/quest-release-report.json`。
4. GitHub `sync-p9-content` 使用同一流程，不再在生产机读取原始数据构建。后续源码部署携带已选择的运行时支线总开关；公共示例默认关闭。

回滚按 `deployment_state.py restore --snapshot <报告中的 rollback>` 恢复真实镜像、配置与指针。数据库包和旧构建保持不可变，不能删除仍被回滚快照引用的文件。公网域名验收必须单列；云服务商返回备案拦截页时，容器健康和源站接口成功不代表公网成功。
