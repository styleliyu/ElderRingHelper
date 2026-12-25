# 七库视觉检索与隔离容量验收

v0.7.0 使用 `--catalog-version player-v5`。Linux 三档容量和七库快照恢复结果见[服务器容量与恢复实测](../project/SERVER-CAPACITY.md)。以下容量脚本在新建的无网络容器内发起进程内 ASGI 请求。它不接受服务地址，不修改原注册表，也不打开服务端口。快照恢复用独立的回环服务另行验证。

| 核验范围 | 本轮预期 |
|---|---|
| 三个游戏库 | 原版 3,961 条、法魂 5,772 条、重回巅峰 4,301 条。共 14,034 条，其中 10,178 条有主图。共享同一图标的词条分别计数 |
| 四份[玩法指南](MOD-GUIDES.md) | 法环重铸、GRACEBORNE、Clever 招式包、鬼武者共 238 条。提供带出处的双语摘录和已审核的文字关联，不提供图标检索、跨库对照或全量武器补正数据 |
| 七库合计 | 14,272 个目录主条。三主库与独立基线共 8 份读取投影，四份指南各 2 份，共 16 份 |

容量脚本省略版本时沿用 `player-v4`。旧版复测要换回完整的旧包、匹配的图像映射与向量，并设置新的运行编号。目录检查和接口验收脚本另有默认值，所有命令都显式指定同一版本。三库或七库取决于发布树、注册表与逐份 `--guide-pin`，切换版本不会自动增减指南。

## 已完成的 Windows 对照

在提交 `288129c` 上，用同一组七库 HTTP 请求分别测试内嵌词表和外置词表。每组在 Windows 本机运行单个服务进程，各完成 2,005 次请求，均为 0 错误。两组返回的结果 ID、顺序、条件、状态及总数摘要全部一致。

| 进程内存指标 | 内嵌词表 | 外置词表 | 本次减少 |
|---|---:|---:|---:|
| 峰值工作集 | 1,561.1 MiB | 1,363.8 MiB | 197.3 MiB |
| 结束前私有字节 | 1,261.0 MiB | 1,036.6 MiB | 224.4 MiB |

私有字节取结束前的采样值。延迟有波动，尚不能认定外置版更快。上述结果仅覆盖这批请求和 Windows 进程指标。Linux cgroup v2 在 1,200、1,600 和 1,800 MiB 三个上限下均完成六阶段测试。根据换页压力和主机余量，本版采用 1,800 MiB。

## 先核对离线材料

使用独立的 Linux 测试机和已在本机备好的候选镜像。按 [Dockerfile](../../Dockerfile) 和 [运行依赖清单](../../requirements-runtime.txt) 核对同一版本的源码、Python 3.11、FastAPI 测试客户端、ONNX Runtime、NumPy 与 tokenizers。容器外的目录检查使用同版源码和已备妥依赖的 Python。图标处理和模型导出离线完成，预演和服务无需安装 PyTorch、Transformers、Pillow 或 pytest。演练时单独只读挂载脚本与[目录版本表](../../config/rag/catalog-release.json)。

保留原包，在私有目录另备只读副本 `$BUNDLE`。容器内按目录解析，不沿用 Windows 绝对路径。

| 子目录或文件 | 内容 |
|---|---|
| `release/` | 已验证可搬迁的四棵索引树。含 `baseline`、`eldenring`、`convergence`、`the-hollow-throne` 各自的 `rag` 与 `detail` 及根目录的版本 2 注册表 `registry.json` |
| `release/<指南 ID>/` | 可选。每份指南有独立的 `rag`、`detail`、对应读取投影和文字向量。在同一份注册表中逐一登记，不能绑定图片、叠加层或原版基线 |
| `pins/<指南 ID>.json` | 可选。由 `prepare_mod_guide.py pin` 单独生成的可信核验文件。打包前用独立留存的摘要确认出处，保持文件与指南包、原始资料分开存放 |
| `data/` | 当前本地运行配置所需的获准资料目录 |
| `images/<库 ID>/` | 三份主库已绑定的菜单图标包。两套 Mod 另备 `images/<库 ID>.json` 映射 |
| `bge/` | 现役 ONNX 模型、分词器和 `runtime-manifest.json`，文件名与清单相符 |
| `m1/<库 ID>/` | 三份主库的文字搜图向量、词条绑定及 `visual-manifest.json` |
| `encoder/` | M1 内嵌版使用原始 `int8.onnx` 和 `tokens.json`。低内存外置版使用新 `int8.onnx`、原分词器 `tokens.json`、`tokens.u8` 和 `encoder-layout.json`，四个文件同目录 |
| `intent/model.json` | 可选的意图分类器。启用后必须覆盖所有挂载库 |
| `scaling/scaling-manifest.json` | 可选的武器补正索引清单。同目录放三份 `<detail 数据库 SHA-256>.sqlite3`，分别匹配本版三个主库的详情数据库 |
| `m2/<库 ID>/` | 三份主库的同版图标向量、选区图库和 `icon-manifest.json` |
| `sample.rgb` | 使用本机已核验的石像鬼大剑图标准备 224 × 224 的 RGB8 行优先数据，150,528 字节，不带文件头。三库预期首组含 `er:weapon:3190000` |

## 选择布局与独立审批摘要

目录版本和 M1 布局可以分别选择。比较两种布局时准备两份只读副本，只更换 `encoder/`，保持三库的 `visual-manifest.json`、图标、向量、指南、分类器、补正索引和请求参数一致。每组都使用新容器和不同的 `RUN`。

- **内嵌版**沿用各库视觉清单批准的原始模型和分词器，省略 `--encoder-layout-sha256`。
- **外置版**用 [prepare_visual_encoder.py](../../scripts/prepare_visual_encoder.py) 在离线准备环境创建。`--source` 指向原始内嵌版目录，`--encoder-sha256` 和 `--tokenizer-sha256` 使用获准的原始模型与分词器摘要，`--output` 指向源目录外的新路径。准备工具将 256,000 × 768 的 uint8 词表移入 `tokens.u8`，并验证还原后与原始模型逐字节一致。独立核准并留存工具输出的 `layout_sha256`。运行时按 `m1-external-token-v1` 校验原始模型、分词器、外置模型和词表的摘要。
- **恢复内嵌版**时换回完整的原始 `encoder/`，清除外置布局摘要并重启。仅删除摘要会使外置模型按原始模型摘要校验，M1 将无法通过检查。

下面三个参数可单独选用，每项至多传一次，值为 64 个小写十六进制字符组成的 SHA-256 摘要。摘要来自独立留存的审批记录，避免在演练时从待验文件重新计算后直接作为批准值。脚本从只读包的固定位置加载普通文件，拒绝路径跳转。省略某个参数就不启用对应选项。

| 容量参数 | 示例使用的 Bash 变量 | 受批准的文件 | 子进程配置 |
|---|---|---|---|
| `--encoder-layout-sha256` | `APPROVED_LAYOUT_SHA256` | `encoder/encoder-layout.json` | 仅在开启 M1 时设置 `ELDEN_RAG_VISUAL_ENCODER_ROOT` 及所选的 `ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256` |
| `--intent-sha256` | `APPROVED_INTENT_SHA256` | `intent/model.json` | `ELDEN_RAG_INTENT_MODEL` 和 `ELDEN_RAG_INTENT_SHA256` |
| `--scaling-sha256` | `APPROVED_SCALING_SHA256` | `scaling/scaling-manifest.json` | `ELDEN_RAG_SCALING_MANIFEST` 和 `ELDEN_RAG_SCALING_SHA256` |

## 在宿主机核对只读副本

下面两段 Bash 在同一个终端从仓库根目录依次执行。将 `BUNDLE` 设为只读副本的绝对路径，`IMAGE` 设为本机候选镜像的不可变 ID，`RUN` 设为新运行编号，例如 `seven-v5-inline-01` 或 `seven-v5-table-01`。按上表设置本次启用的审批变量，清除不启用的变量。注册表中的图片绝对路径应指向宿主机的同一份副本。核验文件名按实际批准的文件填写。只验三库时改用对应副本和注册表，将 `GUIDES` 改为 `()` 并换一个 `RUN`。

```bash
set -eu
: "${BUNDLE:?}" "${IMAGE:?}" "${RUN:?}"
[[ $RUN =~ ^[A-Za-z0-9-]+$ && $RUN =~ [A-Za-z0-9] ]]
CATALOG_VERSION=player-v5
OUT="$PWD/artifacts/rag/v070-acceptance/linux"
mkdir -p "$OUT"
test ! -e "$OUT/$RUN"
test ! -e "$OUT/$RUN-tree.json"
GUIDES=(reforged-guide graceborne-guide clever-guide onimusha-guide)
host_pins=()
container_pins=()
for guide in "${GUIDES[@]}"
do
  host_pins+=(--guide-pin "$BUNDLE/pins/$guide.json")
  container_pins+=(--guide-pin "/bench/pins/$guide.json")
done
host_layout=()
model_pins=()
if [[ -n ${APPROVED_LAYOUT_SHA256:-} ]]
then
  host_layout+=("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256=$APPROVED_LAYOUT_SHA256")
  model_pins+=(--encoder-layout-sha256 "$APPROVED_LAYOUT_SHA256")
fi
if [[ -n ${APPROVED_INTENT_SHA256:-} ]]
then
  model_pins+=(--intent-sha256 "$APPROVED_INTENT_SHA256")
fi
if [[ -n ${APPROVED_SCALING_SHA256:-} ]]
then
  model_pins+=(--scaling-sha256 "$APPROVED_SCALING_SHA256")
fi
env -u ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256 \
  -u ELDEN_RAG_INTENT_MODEL -u ELDEN_RAG_INTENT_SHA256 \
  -u ELDEN_RAG_SCALING_MANIFEST -u ELDEN_RAG_SCALING_SHA256 "${host_layout[@]}" \
  PYTHONPATH="$PWD/src" \
  ELDEN_RAG_VISUAL_ROOT="$BUNDLE/m1" \
  ELDEN_RAG_VISUAL_ENCODER_ROOT="$BUNDLE/encoder" \
  ELDEN_RAG_ICON_ROOT="$BUNDLE/m2" \
  ELDEN_RAG_ICON_GALLERY_ROOT="$BUNDLE/m2" \
  python -B -m scripts.check_serving_tree "$BUNDLE/release" \
  --catalog-version "$CATALOG_VERSION" --registry "$BUNDLE/release/registry.json" \
  --runtime-manifest "$BUNDLE/bge/runtime-manifest.json" "${host_pins[@]}" \
  --check-visual upload --visual-base-images "$BUNDLE/images/eldenring" \
  --report "$OUT/$RUN-tree.json"
```

先核对报告中的版本、全部读取投影和 `visual` 下的三库。外置版还要核对 `visual_encoder_layout_sha256` 与独立批准值一致。意图分类器和补正索引的实际挂载由下一步的容量脚本核验。`assets` 按库内图像摘要去重，`bindings` 可能包含变体。统计主图覆盖时仅保留无变体标记的记录，再按库和词条 ID 去重。任一检查失败都应先核对该版构建与材料。`--verify-relocation` 在同级临时目录复制[待验的文件树](../deployment-linux.md#额外挂载玩法指南)。源目录保持原位，父目录需要写权限和容纳完整副本的空间。不要在训练机、开发机与正式主机之间自动传输任何资料。

## 隔离运行

示例采用 [1,800 MiB 内存、848 MiB Swap 和 2 vCPU](../project/SERVER-CAPACITY.md)。容器的 `--memory-swap` 包含内存，脚本的 `--memory-mib` 要与 `--memory` 对应。仅使用本机 Unix 套接字。当前用户需要能读取输入并写入独立的输出目录。

```bash
docker --host unix:///var/run/docker.sock run --rm --pull=never \
  --network none --cgroupns private --read-only --cpus 2 \
  --memory 1800m --memory-swap 2648m --tmpfs /tmp:rw,nosuid,nodev,size=64m \
  --user "$(id -u):$(id -g)" --no-healthcheck --workdir /app \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/config/rag/catalog-release.json:/app/config/rag/catalog-release.json:ro" \
  -v "$BUNDLE:/bench:ro" -v "$OUT:/app/artifacts/rag/capacity:rw" \
  --entrypoint python "$IMAGE" -m scripts.verify_visual_capacity \
  --bundle /bench --catalog-version "$CATALOG_VERSION" --run "$RUN" \
  --memory-mib 1800 --rounds 24 --concurrency 4 --idle 15 --timeout 900 \
  "${container_pins[@]}" "${model_pins[@]}"
```

启用指南时会检查包和核验文件所在挂载均为只读。核验文件必须是普通文件，不接受符号链接或置于 `release/`、`data/`、图片与模型目录中的文件。漏传、重复、额外注册或版本不一致都会中止。指南身份、构建、两个数据库摘要、向量清单及发布范围通过核对后才启动应用。只在新报告目录生成容器内使用的注册表和每库独立的反馈目录。

不要加 `--init`。脚本要求自身为 PID 1、只有回环网卡、cgroup v2 配额与预期一致且初始 OOM 事件为零。已存在的运行编号会被拒绝。若另有获批的独立配额测试，可用 `--memory-mib` 校验指定内存上限，脚本本身没有调整配额的能力。

## 切换、回退和读数

每个阶段都启动一个全新的应用进程。三项视觉能力仅面向三个主库。意图分类器和补正索引一旦选用，六个阶段都必须持续挂载，七库演练中分类器覆盖全部七库，补正索引只覆盖三个主库。指南和独立基线都不挂载补正索引。

| 阶段 | M1 文字搜图 | M2 相似图标 | M2 上传搜图 | 已选外置布局时传递摘要 |
|---|---|---|---|---|
| `baseline` | 关 | 关 | 关 | 否 |
| `candidate` | 开 | 开 | 开 | 是 |
| `no-upload` | 开 | 开 | 关 | 是 |
| `text-only` | 开 | 关 | 关 | 是 |
| `rollback` | 关 | 关 | 关 | 否 |
| `restart` | 开 | 开 | 开 | 是 |

`rollback` 仅验证同一目录版本关闭视觉能力后的常规检索。若要撤回意图分类器或补正索引，用新编号重新运行并省略对应参数。撤回指南或整包恢复需要另行装载留存组合，按[部署与恢复手册](../deployment-linux.md#恢复上一版本)复验。

### 先核对实际加载

在 `$OUT/$RUN` 中逐行核对 `workers.jsonl`、采样和阶段报告的 `catalog_version`。父进程会拒收版本不匹配或缺失的子进程报告。

1. `workers.jsonl` 首行的 `options` 记录所选参数，`sha256` 按包内相对路径记录已核验的输入。选用补正时，清单中的来源集合必须匹配三个主库的详情数据库摘要，并逐个核对同目录索引。
2. 使用任一新选项时，各阶段的 `<阶段名>.jsonl` 会写入 `phase=models`。探针执行前后均检查搜索服务实际持有的分类器、补正索引及外置编码器布局。分类器摘要或所需 BGE 绑定不符、索引未加载或挂错详情库、布局与预期不符，都会使演练失败。正常服务可能退回原始补正数据，因此一次搜索成功不足以证明已加载索引。
3. 核对各阶段的 `models` 与 `complete` 两条记录。汇总文件 `workers.jsonl` 的完成行中，`model_sha256` 记录本次选择的审批摘要，`loaded_models` 按阶段列出 `intent`、`scaling` 和 `encoder_layout` 实际匹配的库 ID。检查 `candidate` 和 `restart` 时，七库全选应分别为 7、3、3 个库。`baseline` 和 `rollback` 应分别为 7、3、0 个库。内嵌版的 `encoder_layout` 始终为空，M1 的开关状态另看数据集能力和实际请求。未选用任何新参数时保留原报告格式。

### 再看功能与资源

1. 图库和文字模型独立配置。手动验证降级时，移除 `ELDEN_RAG_ICON_GALLERY_ROOT` 只停上传，移除 `ELDEN_RAG_ICON_ROOT` 停相似和上传，移除 `ELDEN_RAG_VISUAL_ROOT` 同时停用全部视觉能力。若只撤掉 M1，移除 `ELDEN_RAG_VISUAL_ENCODER_ROOT` 及布局摘要，保留视觉清单和已核对的 M2 包。修改配置后重启。
2. 所有库均检查能力、版本、目录总数、搜索和详情。三份主库另查文字首组、上传首组、相似排除和空白拒识，停用的视觉入口首轮应返回 503。每个进程都用核验文件中的真实查询和词条 ID 检查指南。首轮复用 `smoke_catalog_release.py` 的 `verify_guide_api`，检查前三命中、中英文正文、出处与版次。指南不得启用图标、视觉检索或资料库对照，任何轮次都不会向指南发起视觉请求。预热、并发和空闲唤醒后复核有序词条签名。接口异常、降级、串库、排序变化、超时或 OOM 均会中断。
3. `workers.jsonl` 记录输入与代码摘要、依赖版本、线程、各进程时长。带指南时每次启动前复核核验文件和两份注册表摘要，收尾时再次检查全部已记录的输入，包括两层指南清单、数据库、读取投影和向量清单。只在所有步骤完成且末行有 `phase=complete` 时再看性能结果。各阶段文件记录应用初始化、逐库逐接口请求数、错误数、响应字节与成功请求 P50/P95。取最近秩，首轮含预期的 503，首次模型推理计入首查。补充的空白及相似性冒烟不并入延迟样本。每加一份指南，每轮增加三个文字请求。比较配置时保持库集合、轮数和并发度一致，按库和接口拆分读数。
4. `samples.jsonl` 每秒记录整个容器内存当前值、历史峰值、匿名页、文件页、Swap、主缺页、CPU 微秒和限流。阶段文件中的 `delta` 相对阶段起点，采样文件中的 `delta` 相对该子进程启动前。内存以字节计，峰值按整个容器累计，`max` 仅表示触限次数。观察 Swap 持续增长与尾延迟、主缺页的关系，核对重启后占用和恢复时间。
5. 进程冷启动不清理宿主文件缓存。该结果涵盖进程内 ASGI、序列化及并发等待，不含公网、反向代理和其他生产服务负载。若持续换页并伴随尾延迟恶化，或回退后功能与基线不符，保留旧组合。不要从 Windows 工作集或单个通过标志推断生产容量。

只检查脚本逻辑时可在开发机运行 `uv run python -m pytest -q tests/rag/release/test_visual_capacity.py tests/rag/release/test_visual_capacity_guides.py tests/rag/release/test_visual_capacity_models.py`。这组回归使用合成数据和模拟计数，不启动 Docker，也不提供实际 Linux 容量结论。
