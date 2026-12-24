# 服务器、部署与恢复

## 三库图鉴发布补充

按[图鉴手册](guides/CATALOG.md)核对当前构建。隔离容器和生产使用相同的只读数据，反馈目录分离。预先创建只读检索卷下的 onnx-runtime 挂载点。重回巅峰还需保留其声明的旧原版基线，不能随展示库指针一起替换。

公网由 Nginx 直接提供原版和法魂图片。切换前，按获准清单将新 asset_version 下的 thumb 与 detail WebP 文件发布到各自静态目录。检查路径、文件签名与读取权限，保留旧版本，禁止暴露清单、数据库和原图。用公网 URL 分别验证原版映射、法魂原生图及重回巅峰原生图。确认返回 image/webp 并验证文件头。应用内部请求无法检查静态别名路径。

## 交接速查

| 要查看什么 | 入口 |
|---|---|
| 生产 Web | [ElderRingHelper](https://rag.still-fantasy.com/ui/) |
| API 状态 | [健康检查](https://rag.still-fantasy.com/v1/health) · [数据集](https://rag.still-fantasy.com/v1/datasets) · [诊断](https://rag.still-fantasy.com/v1/diagnostics) |
| 代码与自动发布 | [GitHub 仓库](https://github.com/styleliyu/ElderRingHelper) · [发布工作流](https://github.com/styleliyu/ElderRingHelper/actions/workflows/deploy.yml) · [本地工作流文件](../.github/workflows/deploy.yml) |
| 最近确认的生产发布 | **2026-12-21 v0.3.1 三库**（后于 `1b86e56` 补充三库图鉴与机制更新），恢复版本 `8823a87` / `a25f905`。见[初次三库发布记录](archive/releases/v0.3.1/EXECUTION.md)、[性能复验](archive/releases/v0.3.1/PERFORMANCE-REVIEW.md)与[当前状态](project/CURRENT-STATE.md)。 |
| 宿主机部署入口 | 部署目录 `/opt/elder-rag`，生效组合由该目录的私有 `.env` 中的 `COMPOSE_FILE` 指定。应用回环监听 `127.0.0.1:18081`，对外由 Nginx 提供 HTTPS。 |
| 私有资料和恢复记录 | 私有根目录为 `/opt/elder-rag-private`，实际三套资料、模型、图集和反馈路径从运行组合查。发布记录位于 `releases/current-release.json` 与 `releases/rollback-release.json`。 |
| SSH 与账号 | 复用已获授权的部署身份和已核对的主机指纹。CI 由已有 `DEPLOY_*` secrets 提供连接参数。新接手者通过项目维护者获得对应服务器访问权限。 |

日常查看先打开公开入口和对应的 Actions 运行。需要定位服务器问题时，获授权后查实际容器、当前与回滚记录及可用空间。源码发布和私有资料激活各自核验。旧站点操作和历史网络表现见[部署历史](archive/DEPLOYMENT-HISTORY.md)。

现有站点按私有显式 Compose 运行原版／法魂／重回巅峰及各自资料、向量、图片、反馈挂载。下面的仓库示例不是该私有组合的完整副本。源码发布使用 `scripts/deploy_source.py` 沿用当前运行组合和已接受的系统／Python 运行时，只替换应用源码与网页资源；具体实施和真实运行结果见[部署接续记录](archive/releases/2026-10-28-search/search-serving-followup-20261028/EXECUTION.md)。私有资料与运行时升级仍需单独处理，不随源码推送更换。

## 部署边界

容器仅支持 `local-full`，镜像仅包含源码、运行配置与 Web 静态资源，不携带真实或合成数据库。默认 Compose 必须设置检索、详情、输入根三个挂载路径；缺失时配置直接失败，不回退到演示资料。应用只映射宿主机回环地址 `127.0.0.1:18081`。私有资料不得进入 Git 或 Actions 归档，公开资料校验和远程模型外发权限保持独立。

仓库同时提供 `deploy/compose.local-full.yaml` 和 Nginx 配置，供已经取得数据所有者授权的站点使用。当前按用户要求免站点密码访问，保留 HTTPS、宿主机回环监听和单 worker；它不提供账户体系，也不自动迁移私有数据。访客的 DeepSeek Key 仅进入服务端进程内存中的独立会话，不写入 `.env`、TOML、文件、数据库、日志或镜像。

### 授权后的 local-full 挂载

正式索引应放在部署目录之外，例如 `/opt/elder-rag-private/artifacts/rag/`，目录内至少包含 `current-manifest.json` 及其指向的不可变 build 目录。新实例可参考以下本地配置。生产实际绑定从生效 Compose 核对，服务器的私有 `.env` 留在宿主机：

```dotenv
ELDEN_RAG_RUNTIME_CONFIG=/app/config/rag/local-full.toml
ELDEN_RAG_ARTIFACTS_HOST_PATH=/opt/elder-rag-private/artifacts/rag
ELDEN_RAG_DETAIL_HOST_PATH=/opt/elder-rag-private/artifacts/detail-v2
ELDEN_RAG_DATA_HOST_PATH=/opt/elder-rag-private/data
```

索引和数据卷均以只读方式挂载。`local-full` 默认不携带共享 Provider 密钥；每位访客在问答页设置抽屉中临时填写自己的 DeepSeek Key。会话空闲 30 分钟或创建 8 小时后失效，手动清除和容器重启也会立即清空。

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

`deploy/compose.local-full.yaml` 使用 Linux host network，使 Uvicorn 严格监听 `127.0.0.1:18081`；CLI 不提供 worker 参数，单个容器只启动一个 Uvicorn worker。不得增加副本或使用 `--workers`，除非先另行设计共享会话存储。

## HTTPS、公开收录与线上裁剪

线上公网版与线下本地版共用同一套源码，仅通过运行开关做轻量裁剪：

- **线上网页隐藏问答入口**：`compose.yaml` 与 `deploy/compose.local-full.yaml` 默认注入 `ELDEN_RAG_UI_ANSWERING_ENABLED=false`（前端在非回环公网域名下也会默认隐藏顶栏「问答」与设置中的「API 与模型」），后端 `/v1/answer` 与只读 MCP 保持同源可用；线下本地运行默认 `ui.answering_enabled = true`，保留完整问答界面。
- **开放 SEO / GEO 收录**：现有入口关闭 Basic Auth，保留 HTTPS 与宿主机回环监听，**不再附加 `X-Robots-Tag: noindex, nofollow, noarchive`**；由 FastAPI 直接提供无 JS 可读的 `/entries/`、`/datasets/convergence/entries/`（支持 `?lang=en` 与 `hreflang`）及动态 `/sitemap.xml`。面板管理的站点只调整需要的配置，不用仓库示例覆盖整份文件；变更后先执行 `nginx -t`，成功后再 reload。源站健康与公网可用分别判断，不沿用旧 TLS／备案故障作为当前结论。

临时模型 Key 仅在服务端会话内存中使用。凭据疑似泄漏时在对应服务商轮换密钥；若另行启用共享入口密码，再按那套访问控制处理。清空全部问答会话可重启实际运行的应用容器；仓库示例命令如下，私有部署替换为实际 Compose：

```bash
docker compose -f deploy/compose.local-full.yaml restart elden-rag
```

## 恢复上一版本

发布 workflow 在替换容器前调用现有 `scripts/deployment_state.py capture`，将当前健康容器的不可变镜像 ID、实际启动命令/环境、解析后的 Compose、配置文件及两个 active manifest 冻结到 `/opt/elder-rag-private/releases/release-*`。它也绑定实际挂载的多数据集私有包。目录仅宿主管理员可访问；配置和环境不可提交或公开。数据不复制，保留不可变数据库引用及 SHA256；镜像保留独立标签，避免被 mutable tag 覆盖后失去引用。

镜像通过 `GIT_REVISION` 写入 OCI revision 标签，两个 Compose 文件通过 `ELDEN_RAG_GIT_REVISION` 传入。完成健康/profile/loopback/单 worker 门禁后，`accept --revision <SHA>` 验证运行镜像提交并记录 `current-release.json`。只有组合指纹变化才更新 `rollback-release.json`；只有镜像不同才更新旧的 `elden-rag:rollback` 标签。不要再单独依赖该 mutable 标签判断可回滚版本。

失败恢复使用已保存的 Compose 和镜像，不先 `compose down`；配置使用冻结副本，两个 current manifest 以只读文件挂载覆盖，宿主原指针不被改写。恢复前验证 Compose、配置、指针和数据库哈希，恢复后核对健康状态与镜像 ID。源码发布失败还将 `.env` 的 `COMPOSE_FILE` 指向恢复组合，避免下一条普通 Compose 命令误用失败候选。数据库被改写/删除、快照损坏或新服务无法恢复时明确失败，禁止假称回滚成功。原不可变构建和保留镜像在回滚窗口内不得清理。

恢复使用已保存组合的 capture/restore，不以 `docker compose down` 加不带数据卷的裸 `docker run` 替代；不清空资料、不挂合成数据、不恢复已撤除的产品模式。恢复后检查实际镜像、配置、数据绑定及健康状态；只有相关发布方式变化或具体疑点时才补验证，不把隔离演练变成日常固定步骤。

## GitHub Actions 自动更新

仓库中的 `.github/workflows/deploy.yml` 对 `main` 分支 push 配置了自动更新。以实际 Actions 和发布结果判断成功，推送本身不等于部署。验证阶段使用仓库内可复现的公开/无本地数据测试；依赖本机忽略数据的完整离线审计仍在有数据的开发机上执行，不会把私有数据上传到 GitHub。

1. 在 GitHub runner 上运行后端测试、公开发布审计和前端验证；
2. 在 runner 按仓库 Dockerfile 构建本次 SHA 的来源镜像，经 SSH 上传镜像及部署助手；服务器不需要访问镜像仓库；
3. 核对来源镜像与现用运行时的 Python 和全部已安装包版本；有变化时明确拒绝源码发布，需另行处理运行时升级。只从来源镜像取出源码和已构建网页，在现用运行时上离线构建应用层，保留当前系统库和依赖。清除旧应用目录后复制新目录，避免已删除文件残留；
4. 读取实际 Compose 与健康容器，复用已保存的私有配置、环境、数据集、模型、图片和两份反馈目录，只替换应用镜像。当前运行配置也保持原值，不以源码默认配置覆盖；修改规则或其他运行配置时需单独明确其影响；
5. 检查所有可用数据集的构建绑定、Hybrid、问答状态和功能能力，以及镜像 SHA、回环端口、单 worker 和挂载。记录新容器到首页及两个数据集的首次目录、名称、描述请求；
6. 检查通过才更新私有 `.env` 中的 `COMPOSE_FILE` 和已接受版本；任何失败恢复原镜像、配置及数据组合。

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

配置完成后，向 `main` 推送一次提交，或在 GitHub 的 **Actions → Verify and deploy → Run workflow** 手动执行。Action 不会修改 Nginx、证书、域名或服务器上的 `data/`、`artifacts/`；它只更新应用代码和 Docker 容器。

如果服务器上的部署目录不是 `/opt/elder-rag`，请先修改 workflow 顶部的 `DEPLOY_PATH`。服务器不需要能访问 GitHub，也不需要 Git checkout；Action 通过 SSH 上传本次提交的镜像。部署用户需要有该目录和私有发布目录的读写权限，并能执行 `docker load` 和 `docker compose`。前提是已有健康运行的私有组合，且部署目录 `.env` 有唯一显式 `COMPOSE_FILE`；它不负责第一次创建站点。

## 专用支线增表发布

仅在单独开展支线增表发布、且确认适用基线时使用本节；它不能替代当前多数据集整版发布。P9 使用 `scripts/build_quest_overlay.py` 从已核验的线上详情库副本追加支线，保留原业务表。不要使用当前 P0 整库重建替换线上详情，也不要把私有包提交到 Git。

1. 本地生成并验证候选，使用 `scripts/quest_release.py pack --candidate <目录> --archive <私有 tar.gz>` 附带许可和逐文件哈希。
2. 经私有 SSH 传输后，服务器执行 `python3 scripts/quest_release.py stage --archive <绝对路径> --sha256 <归档 SHA256>`。该步骤只暂存，不更改 current 指针；基线改变会拒绝。
3. 在 `/opt/elder-rag` 执行 `python3 scripts/quest_release.py activate --candidate <stage 返回的绝对目录>`。自动保存组合快照，启用私有配置总开关、切换指针、重建容器并验证三个代表流程；失败恢复旧组合。成功记录在 `/opt/elder-rag-private/releases/quest-release-report.json`。
4. GitHub `sync-p9-content` 使用同一流程，不再在生产机读取原始数据构建。后续源码部署携带已选择的运行时支线总开关；公共示例默认关闭。

回滚按 `deployment_state.py restore --snapshot <报告中的 rollback>` 恢复真实镜像、配置与指针。数据库包和旧构建保持不可变，不能删除仍被回滚快照引用的文件。公网域名验收必须单列；云服务商返回备案拦截页时，容器健康和源站接口成功不代表公网成功。
