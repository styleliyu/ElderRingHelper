# 三库视觉检索与可选玩法指南的隔离验收

适用于 `player-v4`。默认只验收原版、法魂和重回巅峰。每份额外的[玩法指南](MOD-GUIDES.md)都要单独指定已核准的 `--guide-pin`。脚本只在新建的无网络 Linux 容器内驱动进程内 ASGI 请求。脚本不接受服务地址，不修改注册表原件，不启用服务端口。正式服务、远程 Docker 和存量容器都排除在操作范围之外。

## 先核对离线材料

使用独立的 Linux 测试机和已在本机备好的候选镜像。镜像应包含当前工作树的后端及运行依赖。保留原包，在私有目录另备只读副本 `$BUNDLE`。所有路径在容器内按目录解析，不沿用 Windows 绝对路径。

| 子目录或文件 | 内容 |
|---|---|
| `release/` | 已验证可搬迁的四棵索引树。含 `baseline`、`eldenring`、`convergence`、`the-hollow-throne` 各自的 `rag` 与 `detail` 及根目录的版本 2 注册表 `registry.json` |
| `release/<指南 ID>/` | 可选。每份指南有独立的 `rag`、`detail`、对应读取投影和文字向量。在同一份注册表中逐一登记，不能绑定图片、叠加层或原版基线 |
| `pins/<指南 ID>.json` | 可选。由 `prepare_mod_guide.py pin` 单独生成的可信核验文件。打包前用独立留存的摘要确认出处，保持文件与指南包、原始资料分开存放 |
| `data/` | 当前本地运行配置所需的获准资料目录 |
| `images/<库 ID>/` | 三份主库已绑定的菜单图标包。两套 Mod 另备 `images/<库 ID>.json` 映射 |
| `bge/` | 现役 ONNX 模型、分词器和 `runtime-manifest.json`，文件名与清单相符 |
| `m1/<库 ID>/` | 三份主库的文字搜图向量、词条绑定及 `visual-manifest.json` |
| `encoder/` | 文本塔 `int8.onnx` 与 `tokens.json` |
| `m2/<库 ID>/` | 三份主库的同版图标向量、选区图库和 `icon-manifest.json` |
| `sample.rgb` | 使用本机已核验的石像鬼大剑图标准备 224 × 224 的 RGB8 行优先数据，150,528 字节，不带文件头。三库预期首组含 `er:weapon:3190000` |

镜像和包先分别核对来源及版本。用 `scripts/check_serving_tree.py` 的 `--catalog-version player-v4 --check-visual upload` 及 `--registry`、`--runtime-manifest`、`--visual-base-images`、`--report` 和环境中的四个视觉目录在独立副本上做完整性检查。每份指南都加上 `--guide-pin "$BUNDLE/pins/<指南 ID>.json"`。该检查读取注册表中的本地绝对图片路径，需指向同一份可读材料。默认确认八个读取投影均已挂载，每份指南另加两个，三主库和四份指南合计十六个。搬迁选项 `--verify-relocation` 会移动文件夹，只能对另一个可写的专用副本使用。不要在训练机、开发机与正式主机之间自动传输任何资料。

## 隔离运行

在授权的独立机器上从代码根目录执行。事先设置 `BUNDLE` 为上述私有副本的绝对路径，`IMAGE` 为本地候选镜像的不可变 ID。示例沿用 [1200 MiB 内存、848 MiB Swap 和 2 vCPU 的基准](../project/SERVER-CAPACITY.md)。仅使用本机 Unix 套接字。只读挂载脚本和目录基准表，输出挂在独立的忽略目录。镜像默认用户需要能读取输入并写入这一个输出目录。

```bash
set -eu
: "${BUNDLE:?}" "${IMAGE:?}"
OUT="$PWD/artifacts/rag/v070-acceptance/linux"
mkdir -p "$OUT"
docker --host unix:///var/run/docker.sock run --rm --pull=never \
  --network none --cgroupns private --read-only --cpus 2 \
  --memory 1200m --memory-swap 2048m --tmpfs /tmp:rw,nosuid,nodev,size=64m \
  --user "$(id -u):$(id -g)" --no-healthcheck --workdir /app \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/config/rag/catalog-release.json:/app/config/rag/catalog-release.json:ro" \
  -v "$BUNDLE:/bench:ro" -v "$OUT:/app/artifacts/rag/capacity:rw" \
  --entrypoint python "$IMAGE" -m scripts.verify_visual_capacity \
  --bundle /bench --run visual-01 --rounds 24 --concurrency 4 --idle 15 --timeout 900
```

七库验收时使用已登记四份指南的独立 `$BUNDLE`，保留上述容器限制，将最后一行替换为以下参数。请按实际核验文件名填写，容器中的绝对路径须落在 `/bench` 内，相对路径从 `--bundle` 解析。

```bash
  --bundle /bench --run visual-guides-01 --rounds 24 --concurrency 4 --idle 15 --timeout 900 \
  --guide-pin /bench/pins/reforged-guide.json \
  --guide-pin /bench/pins/graceborne-guide.json \
  --guide-pin /bench/pins/clever-guide.json \
  --guide-pin /bench/pins/onimusha-guide.json
```

启用指南时会检查包和核验文件所在挂载均为只读。核验文件必须是普通文件，不接受符号链接或置于 `release/`、`data/`、图片与模型目录中的文件。漏传、重复、额外注册或版本不一致都会中止。指南身份、构建、两个数据库摘要、向量清单及发布范围通过核对后才启动应用。只在新报告目录生成容器内使用的注册表和每库独立的反馈目录。

不要加 `--init`。脚本要求自身为 PID 1、只有回环网卡、cgroup v2 配额与预期一致且初始 OOM 事件为零。已存在的运行编号会被拒绝。若另有获批的独立配额测试，可用 `--memory-mib` 校验指定内存上限，脚本本身没有调整配额的能力。

## 切换、回退和读数

1. 每次使用全新的应用进程，顺序为常规检索、完整视觉、只停上传、只留文字搜图、全部撤回、重启完整视觉。图库和文字模型独立配置。移除 `ELDEN_RAG_ICON_GALLERY_ROOT` 只停上传，移除 `ELDEN_RAG_ICON_ROOT` 停相似和上传，移除 `ELDEN_RAG_VISUAL_ROOT` 同时停用全部视觉能力。单独移除 `ELDEN_RAG_VISUAL_ENCODER_ROOT` 或其文件校验失败时，仍可使用已核对的 M2 包。修改配置后重启。
2. 所有库均检查能力、版本、目录总数、搜索和详情。三份主库另查文字首组、上传首组、相似排除和空白拒识，停用的视觉入口首轮应返回 503。每个进程都用核验文件中的真实查询和词条 ID 检查指南。首轮复用 `smoke_catalog_release.py` 的 `verify_guide_api`，检查前三命中、中英文正文、出处与版次。指南不得启用图标、视觉检索或资料库对照，任何轮次都不会向指南发起视觉请求。预热、并发和空闲唤醒后复核有序词条签名。接口异常、降级、串库、排序变化、超时或 OOM 均会中断。
3. `workers.jsonl` 记录输入与代码摘要、依赖版本、线程、各进程时长。带指南时每次启动前复核核验文件和两份注册表摘要，收尾时再次检查全部已记录的输入，包括两层指南清单、数据库、读取投影和向量清单。只在所有步骤完成且末行有 `phase=complete` 时再看性能结果。各阶段文件记录应用初始化、逐库逐接口请求数、错误数、响应字节与成功请求 P50/P95。取最近秩，首轮含预期的 503，首次模型推理计入首查。补充的空白及相似性冒烟不并入延迟样本。每加一份指南，每轮增加三个文字请求。比较配置时保持库集合、轮数和并发度一致，按库和接口拆分读数。
4. `samples.jsonl` 每秒记录整个容器内存当前值、历史峰值、匿名页、文件页、Swap、主缺页、CPU 微秒和限流。阶段文件中的 `delta` 相对阶段起点，采样文件中的 `delta` 相对该子进程启动前。内存以字节计，峰值按整个容器累计，`max` 仅表示触限次数。观察 Swap 持续增长与尾延迟、主缺页的关系，核对重启后占用和恢复时间。
5. 进程冷启动不清理宿主文件缓存。该结果涵盖进程内 ASGI、序列化及并发等待，不含公网、反向代理和其他生产服务负载。若持续换页并伴随尾延迟恶化，或回退后功能与基线不符，保留旧组合。不要从 Windows 工作集或单个通过标志推断生产容量。

只检查脚本逻辑时可在开发机运行 `uv run python -m pytest -q tests/rag/release/test_visual_capacity.py tests/rag/release/test_visual_capacity_guides.py`。这组回归使用合成数据和模拟计数，不启动 Docker，也不提供实际 Linux 容量结论。
