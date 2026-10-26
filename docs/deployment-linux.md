# Linux 服务器部署

> 最新发布（2026-10-26）：法魂 v16 已按用户授权上线，保留原版入口。实际应用快照、独立法魂挂载、单 worker、容器内存/交换空间设置、源站与公网检查及完整恢复点见[法魂发布记录](changes/convergence-import/RELEASE.md)。本次使用私有显式组合文件，后续自动源码部署须先同步代码与挂载配置；下方“保持不上线”和原文包待接入为此前阶段。

> 法魂（2026-10-26）已在本地接入规范词条、基础数值、多数据集切换与问答链路，见[实施记录](changes/convergence-import/IMPLEMENTATION.md)。资料覆盖、真实模型、Linux 容器与组合回滚仍待验收；用户选择暂不配置真实模型，保持不上线。服务器仅做受信连接下的只读 Python 版本核对，未上传、修改或部署；原版 current 保持。

> 最新发布（2026-10-25）：图片功能随应用 `5767546` 已上线，图片版本 `ei-a84fe1a9f66b1962`；独立静态目录、只读挂载与公网桌面/手机验收通过，知识库保持。详见 [词条图片发布记录](changes/entry-images/RELEASE.md)；本页较早版本按其日期读取。

> 更新：2026-10-23。本页维护部署、挂载与组合回滚方法；最近发布证据统一见 [首页修正任务](changes/home-search/TASKS.md#发布结果)，当前能力见 [当前状态](project/CURRENT-STATE.md)。运行仅支持 local-full。下方旧版本按日期保留，不据历史记录恢复已撤除的模式或重新执行发布。

## 历史发布（2026-10-23）

应用 `c8b1771` 通过 [Actions 39913755325](https://github.com/styleliyu/ElderRingHelper/actions/runs/39913755325) 发布；源站与公网浏览器验收通过。镜像 `elden-rag:local-full`，RAG `p1-0d775fe66c5c919f` 和 detail `p5-ec97c0f387025d57` 保持。版本、快照、回滚路径及页面检查由首页任务维护，不在本手册重复抄写。

## 历史发布（2026-10-22）

应用 `5484667` 通过 [Actions 39725249231](https://github.com/styleliyu/ElderRingHelper/actions/runs/39725249231) 发布，镜像 `elden-rag:local-full`、健康、回环端口与源站有效 TLS 通过。人物目录页面/API 撤下、普通词条关系保留。恢复点及独立验收见 [该次发布记录](changes/retrieval-quality/RELEASE.md)。当时本机公网 HTTPS 握手失败；后续访问结论见当前发布。

## 历史发布（2026-10-12）

应用 `3d25d67` 已通过 [Actions 38160877340](https://github.com/styleliyu/ElderRingHelper/actions/runs/38160877340) 部署。私有检索 `p1-db6ca646892d43cc` 与详情 `p5-b88a7d71aeeadff2` 已隔离验证后激活；4553 词条、人物详情、静态资源与源站 HTTPS 通过，混合检索实查无降级。公网仍为备案 HTTP 403 / HTTPS 握手失败。详见 [当前发布记录](project/CURRENT-STATE.md)。

镜像从现有锁文件导出 `onnx` 依赖组；模型不打包进镜像或 Git。服务器 `.env` 将 `ELDEN_RAG_ONNX_MANIFEST` 设为 `/app/artifacts/rag/onnx-runtime/runtime-manifest.json`，资源随只读检索卷挂载，tokenizer 使用相对路径。后续源码部署保留该环境及已选数据目录。公开模式不启用本地向量。

## 历史应用发布（2026-10-03）

应用`10f74767f9d016a3b3e4cae2c714270f74ded07d`已通过[Actions 37127452659](https://github.com/styleliyu/ElderRingHelper/actions/runs/37127452659)部署。后端217项、Web167项、发布审计和隔离Docker回滚验证通过；实机revision、healthy、local-full、回环端口、搜索/人物目录/随机详情、静态资源及源站有效TLS通过。生产检索`p1-d0902c127b0685ea`与详情`p5-e6a815ba6eb75c10`保持。

反馈提交和玩家进度/提示分级仍默认关闭；前者需要独立持久写卷与同源/代理配置，后者需要生产支线验收和开关启用。本次没有激活本地P10数据候选。Windows公网复测仍HTTPS握手失败、HTTP 403，不能将源站成功等同于公网可达。精确验证与统一待办见[当前状态](project/CURRENT-STATE.md)顶部；下文部署记录按各自日期保留。

## 当前入口策略（2026-09-26）

用户明确要求取消密码验证，已移除线上站点和仓库 Nginx 示例的 `auth_basic` / `auth_basic_user_file`。当前页面、静态资源和 API 无需站点密码；HTTPS、noindex、回环上游与原有应用会话机制继续生效。后续部署不得按下文历史 R0 步骤自动恢复 Basic Auth；重新启用须有新的用户要求。

线上仅修改 `/www/server/panel/vhost/nginx/rag.still-fantasy.com.conf`，原配置备份于 `/root/elder-rag-no-auth-20260926T055409Z/`，同目录有原始 SHA256 和 `verification.json`。实际 Nginx `-t` 与 reload 成功；源站使用有效 TLS、无凭据请求 `/` 返回 307，`/ui/`、health、diagnostics、实际 JS/CSS 均为 200，无 `WWW-Authenticate`。原认证文件保留用于必要时恢复，不读取或输出密码。

Windows 独立外网 HTTPS 检查仍为 TLS 握手失败，不能将源站通过等同于公网可达。首次执行的验证脚本因服务器 Python 3.6 不支持 `capture_output` 而失败，已自动恢复配置；调整脚本兼容性后重新应用并完成上述验证。

## 部署边界

容器仅支持 `local-full`，镜像仅包含源码、运行配置与 Web 静态资源，不携带真实或合成数据库。默认 Compose 必须设置检索、详情、输入根三个挂载路径；缺失时配置直接失败，不回退到演示资料。应用只映射宿主机回环地址 `127.0.0.1:18081`。私有资料不得进入 Git 或 Actions 归档，公开资料校验和远程模型外发权限保持独立。

仓库同时提供 `deploy/compose.local-full.yaml` 和 Nginx 配置，供已经取得数据所有者授权的站点使用。当前按用户要求免站点密码访问，保留 HTTPS、宿主机回环监听和单 worker；它不提供账户体系，也不自动迁移私有数据。访客的 DeepSeek Key 仅进入服务端进程内存中的独立会话，不写入 `.env`、TOML、文件、数据库、日志或镜像。

### 授权后的 local-full 挂载

正式索引应放在部署目录之外，例如 `/opt/elder-rag-private/artifacts/rag/`，目录内至少包含 `current-manifest.json` 及其指向的不可变 build 目录。服务器 `/opt/elder-rag/.env` 使用以下本地配置；该文件不进入 Git，GitHub Actions 更新跟踪文件时也会保留它：

```dotenv
ELDEN_RAG_RUNTIME_CONFIG=/app/config/rag/local-full.toml
ELDEN_RAG_ARTIFACTS_HOST_PATH=/opt/elder-rag-private/artifacts/rag
ELDEN_RAG_DETAIL_HOST_PATH=/opt/elder-rag-private/artifacts/detail-v2
ELDEN_RAG_DATA_HOST_PATH=/opt/elder-rag-private/data
```

索引和数据卷均以只读方式挂载。`local-full` 默认不携带共享 Provider 密钥；每位访客在问答页设置抽屉中临时填写自己的 DeepSeek Key。会话空闲 30 分钟或创建 8 小时后失效，手动清除和容器重启也会立即清空。

## local-full 上线流程

先在隔离状态下完成预检，不要直接切换 Nginx：

```bash
cd /opt/elden-rag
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

### 可选密码保护（当前关闭）

以下凭据创建、认证配置及 401 验收仅用于另行要求恢复密码保护的场景，当前上线跳过本小节。仓库 Nginx 示例已移除认证指令；恢复时需在 HTTPS server 中显式增加 `auth_basic` 和 `auth_basic_user_file`。

创建 Basic Auth 文件并限制权限（用户名仅为示例）：

```bash
sudo install -d -m 0750 -o root -g www-data /etc/nginx/auth
sudo htpasswd -c /etc/nginx/auth/elden-rag.htpasswd friend
sudo chown root:www-data /etc/nginx/auth/elden-rag.htpasswd
sudo chmod 0640 /etc/nginx/auth/elden-rag.htpasswd
```

恢复保护时，确认 `/etc/letsencrypt/live/rag.still-fantasy.com/` 下证书有效，在适用的 Nginx 示例中补齐上述认证指令后执行 `sudo nginx -t`；面板管理的线上站点仅修改精确指令，不覆盖整份配置。切流前备份原配置，再 reload。启用 HTTPS server 级 Basic Auth 后，页面、静态资源和全部 `/v1` 路径均受保护，并统一返回 `X-Robots-Tag: noindex, nofollow, noarchive`。

上线验收矩阵：

```bash
# 三类匿名外部请求都必须是 401；-k 只可用于隔离预检，正式证书验收不要使用。
curl -sS -o /dev/null -w '%{http_code}\n' https://rag.still-fantasy.com/
curl -sS -o /dev/null -w '%{http_code}\n' https://rag.still-fantasy.com/ui/assets/index.js
curl -sS -o /dev/null -w '%{http_code}\n' https://rag.still-fantasy.com/v1/health

# 认证请求应成功，并带 noindex；实际静态资源名从 /ui/ HTML 读取。
curl --fail -u friend https://rag.still-fantasy.com/v1/health
curl -I -u friend https://rag.still-fantasy.com/ | grep -i x-robots-tag

# 公网地址不得监听应用端口；输出必须仍为 127.0.0.1:18081。
ss -ltnp | grep 18081
```

用两个独立浏览器配置不同测试 Key，分别读取设置状态并完成一次问答；模型 ID 和会话状态必须各自保持，任一响应、浏览器 Local/Session Storage、容器日志和挂载目录都不得出现 Key。上游测试只访问固定的 `https://api.deepseek.com`，网页不能提交其他 `base_url` 或未批准模型。

凭据疑似泄漏时，用 `sudo htpasswd /etc/nginx/auth/elden-rag.htpasswd friend` 轮换共享入口密码并 reload Nginx。需要撤销单个朋友时，本方案的共享 Basic Auth 不足，必须轮换共享密码或另行设计个人账户。清空全部问答会话使用：

```bash
docker compose -f deploy/compose.local-full.yaml restart elden-rag
```

### 恢复上一版本

不再提供回滚到演示模式。发布前保存上一镜像、Compose 配置、环境文件及数据指针，失败时使用 `scripts/deployment_state.py` 的 capture/restore 机制恢复已保存组合；见下文工作流。不得以清空数据路径或改挂合成资料替代恢复。恢复后核对镜像、local-full、数据构建、健康状态及回环监听；当前没有发布或切换数据授权。

## 服务器前置条件

- 64 位 Linux；
- Docker Engine；
- Docker Compose v2（使用 `docker compose` 子命令）；
- 已有 Nginx 可增加一个独立域名的反向代理；
- 云安全组/主机防火墙允许 TCP 80/443；SSH 端口应只允许受信来源，不要开放 18080。

## 首次上线

把仓库放到服务器的专用目录（示例为 `/opt/elden-rag`），然后在仓库根目录执行：

```bash
cd /opt/elden-rag
docker compose build --pull
docker compose up -d
docker compose ps
curl --fail http://127.0.0.1:18081/v1/health
```

如果服务器访问官方 PyPI 较慢，可在阿里云主机上使用镜像加速构建（只影响构建阶段，不写入运行时配置）：

```bash
ELDEN_RAG_PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple \
  docker compose build --pull
docker compose up -d
```

健康检查通过后，在独立域名的 Nginx `server` 块中增加反向代理（把 `rag.example.com` 换成实际域名）：

```nginx
server {
    listen 80;
    server_name rag.example.com;

    location / {
        proxy_pass http://127.0.0.1:18081;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Port $server_port;
        proxy_buffering off;
    }
}
```

Compose 默认把 `FORWARDED_ALLOW_IPS` 限定为本机与 Docker 私有网段，配合上述转发头可确保 `/ui` 等重定向保留公网 HTTPS 地址；不要把服务端口直接映射到公网。

用 `nginx -t` 校验后再 reload，并沿用服务器现有方式配置 TLS。完成后可访问站点根路径、`/v1/docs` 和 `/v1/health`。

如果 80 端口已被占用，可通过环境变量换端口：

```bash
ELDEN_RAG_HTTP_PORT=18082 docker compose up -d
```

此时同步修改 Nginx 的 `proxy_pass`。除非明确要绕过 Nginx，否则不要把 `ELDEN_RAG_BIND_ADDRESS` 改为 `0.0.0.0`。

## 更新、观察与回滚

更新代码后重新构建并原地替换：

```bash
cd /opt/elden-rag
docker compose build --pull
docker compose up -d
curl --fail http://127.0.0.1:18081/v1/health
```

查看状态和日志：

```bash
docker compose ps
docker compose logs --tail=200 elden-rag
```

上线前先给当前镜像打保留标签：

```bash
docker image tag elden-rag:local-full elden-rag:rollback
```

若新版本健康检查失败，可停止 Compose 服务，并用保留镜像启动同一只读服务：

```bash
docker compose down
docker run -d --name elden-rag-rollback --restart unless-stopped \
  --read-only --tmpfs /tmp:rw,size=64m --cap-drop ALL \
  -p 127.0.0.1:18081:8000 elden-rag:rollback
curl --fail http://127.0.0.1:18081/v1/health
```

确认新版本恢复后，删除临时回滚容器再重新运行 Compose。不要把 `.env`、Provider 密钥、`data/` 或 `artifacts/` 复制进镜像。

## GitHub Actions 自动更新

仓库中的 `.github/workflows/deploy.yml` 会在 `main` 分支 push 后执行以下流程。验证阶段使用仓库内可复现的公开/无本地数据测试；依赖本机忽略数据的完整离线审计仍在有数据的开发机上执行，不会把私有数据上传到 GitHub。

1. 在 GitHub runner 上运行后端测试、公开发布审计和前端验证；
2. 通过 SSH 将本次提交的源码归档上传到服务器 `/opt/elder-rag`；
3. 只更新归档中的跟踪文件，保留服务器上的 `data/`、`artifacts/` 和本地覆盖文件，然后重新构建 `local-full` 镜像并启动 Compose；
4. 检查 Docker healthcheck 和 `http://127.0.0.1:18081/v1/health`；
5. 新版本不健康时，用部署前的镜像尝试回滚。

### 一次性配置 SSH

不要把服务器密码写入 GitHub。建议为 Action 单独创建一把 ED25519 密钥，并把公钥加入部署用户的 `~/.ssh/authorized_keys`。在本机生成密钥：

```powershell
ssh-keygen -t ed25519 -f "$HOME\.ssh\elder-rag-actions" -C "elder-rag-github-actions"
```

将公钥追加到服务器（下面命令会要求你当前的 SSH 登录凭据）：

```powershell
Get-Content "$HOME\.ssh\elder-rag-actions.pub" |
  ssh root@47.98.36.158 "umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys"
```

把私钥内容作为 GitHub 仓库的 **Settings → Secrets and variables → Actions → New repository secret** 保存。需要添加这些 secrets：

| Secret | 内容 |
| --- | --- |
| `DEPLOY_HOST` | 服务器 IP 或主机名，例如 `47.98.36.158` |
| `DEPLOY_PORT` | SSH 端口；默认 `22`，也可以不填 |
| `DEPLOY_USER` | 能执行 `docker compose` 的部署用户；当前可先使用已有管理用户，后续建议改成专用用户 |
| `DEPLOY_SSH_KEY` | `elder-rag-actions` 私钥的完整内容，包括首尾行 |
| `DEPLOY_KNOWN_HOSTS` | 在确认指纹后执行 `ssh-keyscan -H -p 22 47.98.36.158` 的完整输出 |

`DEPLOY_KNOWN_HOSTS` 是必须项，Action 会启用严格主机密钥校验，避免 runner 被错误服务器劫持。不要直接把 `ssh-keyscan` 的输出当作安全证明，先在可信终端核对服务器 SSH 指纹。

配置完成后，向 `main` 推送一次提交，或在 GitHub 的 **Actions → Verify and deploy → Run workflow** 手动执行。Action 不会修改 Nginx、证书、域名或服务器上的 `data/`、`artifacts/`；它只更新应用代码和 Docker 容器。

如果服务器上的部署目录不是 `/opt/elder-rag`，请先修改 workflow 顶部的 `DEPLOY_PATH`。服务器不需要能访问 GitHub，也不需要 Git checkout；Action 通过 SSH 上传本次提交的源码归档。部署用户需要有该目录的读写权限，并能无密码执行 `docker compose`。


## P9 总开关与当前面板站点修复（2026-09-26）

`[search].quest_enabled` 是支线总开关，省略或设为 `false` 都关闭支线。
关闭时角色详情不包含 `questline`（包括显式 include 请求），搜索不读取支线投影，问答检索不产生新增支线证据，UI 不渲染支线标题或占位。已有 SQLite 数据保留。
`quest_search_enabled` 只控制总开关开启后的搜索子功能，不能重新打开总开关。
启用必须同时完成分支与数据交付验收；当时两个 profile 都默认关闭。此为 2026-09-26 的记录，当前开关以 local-full.toml 为准。

### R0 历史变更清单（2026-09-26 曾应用，密码验证现已取消）

以下保留当时的实施与验收记录，不代表当前入口策略；当前以本文开头的取消密码验证记录为准。本节变更曾在用户授权后应用，服务器侧验收通过；独立外部验收仍受 TLS/网络问题阻塞。目标站点由面板管理，不能直接用仓库中的完整 Nginx 示例覆盖。首次凭据已由服务器生成高强度随机密码，仅存放于 root-only 文件；后续可在服务器交互修改。密码不通过聊天、Git、命令参数或 CI 日志传递。宿主 Nginx worker 为 `www`，不要套用示例的 `www-data` 组。

1. 备份下列两个精确文件到站点专属、带时间戳的 root-only 备份目录，并记录原始 SHA256；应用前若内容与备份时不同则停止并重新审查。记录当前有效配置和 Nginx master 使用的二进制/配置路径。
   - `/www/server/panel/vhost/nginx/rag.still-fantasy.com.conf`
   - `/www/server/panel/vhost/nginx/proxy/rag.still-fantasy.com/83aec554bd5578569516136d5d735e01_rag.still-fantasy.com.conf`
2. 在 `/etc/nginx/auth/elden-rag.htpasswd` 创建站点凭据；目录 root 与宿主 worker 所属组可访问，文件仅 root 可写、worker 可读。首次采用服务器随机密码与 SHA-512 crypt 哈希，明文仅保留于 `/root/elder-rag-access.txt`（0600）。后续修改使用交互式 `htpasswd`；若已有文件则保留原用户，禁止 `-c` 覆盖。
3. 在站点 `server` 内增加以下配置，保留原证书、面板 include 与监听设置：

```nginx
auth_basic "Elden RAG private";
auth_basic_user_file /etc/nginx/auth/elden-rag.htpasswd;
add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
```

4. 在现有反代 `location ^~ /` 内增加 HTTP 跳转，并在已有 `add_header X-Cache` 同级补齐响应头；该 location 已有自己的 `add_header`，不能仅依赖 server 继承：

```nginx
if ($scheme = http) { return 308 https://$host$request_uri; }
add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
add_header Strict-Transport-Security "max-age=31536000" always;
```

5. 现有 `if ($static_fileosIzHKhu = 0)` 内也声明了 `add_header Cache-Control`，须在该块同时增加上述两条 header，防止非静态路径丢失保护头。检查完整 include 展开结果，无 `auth_basic off` 或其他应用路由绕过；保留 ACME 验证能力。
6. 用实际 Nginx 二进制和配置执行 `-t`，成功后才 reload；语法失败则恢复两个备份文件，不 reload。reload 或冒烟失败时恢复这两个精确文件，再执行 `-t` 与 reload，验证原站点恢复；不删除其他配置或认证文件。
7. 独立外部网络验证 HTTP 仅跳 HTTPS、HTTPS 页面/真实静态资源/API 匿名 401、认证成功、noindex/HSTS 和有效 TLS，宿主应用仍只监听 loopback。服务器自测仅作为预检。当前 Windows 外部 TLS 问题尚待验收，不用 `-k` 代替证书验证。

本次备份目录为 `/root/elder-rag-r0-20260926T042729Z`（0700），原始配置哈希保存在该目录。账号为 `elderrag`，密码通过已有 SSH 权限读取 `/root/elder-rag-access.txt`，不要将输出贴回聊天或纳入日志。Nginx `-t` 与 reload 成功；服务器 HTTPS 页面、真实 JS/CSS、health/diagnostics 匿名均 401，认证分别 200（根路径 307 跳转），均带 noindex；HTTP 308 跳 HTTPS，端口仍为 127.0.0.1:18081，原应用镜像保持 healthy。

独立 Windows 请求：DNS 正确指向服务器；直接 HTTPS、指定 IP/SNI 的 HTTPS 均握手失败。HTTP 403 的正文已核实为 `Non-compliance ICP Filing`，指向阿里云备案拦截页；用户确认域名未备案、供自己与朋友使用。因此 HTTP 阻塞已定位到平台备案拦截，HTTPS 是否同因仍不能仅凭 EOF 确认。Nginx 登录保护不会消除现有平台拦截；公网验收继续阻塞，未关闭 TLS 验证。[阿里云备案信息核查说明](https://help.aliyun.com/en/icp-filing/basic-icp-service/special-verification-icp-registration-information/)可用于核对处理路径；账户侧备案处理或托管变更不在本轮修改范围。应用部署、数据激活仍是另一步授权。

## 发布组合快照与回滚（已部署，2026-09-27 复验）

2026-09-27 应用提交 `7f84fe31a1f51a7c045a4039812ecefef88fc80d` 经 [Actions 36306484403](https://github.com/styleliyu/ElderRingHelper/actions/runs/36306484403) 完成验证、隔离回滚演练与生产发布，实机镜像 revision、healthy、搜索/详情/静态资源及源站有效 TLS 检查通过。保留现有生产数据和支线开关；本地 P10 详情候选基线不同，未直接替换。完整缺口与发布记录见 [当前状态](project/CURRENT-STATE.md)。独立 Windows 公网 HTTPS 握手失败、HTTP 403 仍待处理。

发布 workflow 在覆盖源码前运行 `scripts/deployment_state.py capture`，将当前健康容器的不可变镜像 ID、实际启动命令/环境、解析后的 Compose、配置文件及两个 active manifest 冻结到 `/opt/elder-rag-private/releases/release-*`。目录仅宿主管理员可访问；配置和环境不可提交或公开。数据不复制，保留不可变数据库引用及 SHA256；镜像保留独立标签，避免被 mutable tag 覆盖后失去引用。

镜像通过 `GIT_REVISION` 写入 OCI revision 标签，两个 Compose 文件通过 `ELDEN_RAG_GIT_REVISION` 传入。完成健康/profile/loopback/单 worker 门禁后，`accept --revision <SHA>` 验证运行镜像提交并记录 `current-release.json`。只有组合指纹变化才更新 `rollback-release.json`；只有镜像不同才更新旧的 `elden-rag:rollback` 标签。不要再单独依赖该 mutable 标签判断可回滚版本。

失败恢复使用已保存的 Compose 和镜像，不先 `compose down`；配置使用冻结副本，两个 current manifest 以只读文件挂载覆盖，宿主原指针不被改写。恢复前验证 Compose、配置、指针和数据库哈希，恢复后核对健康状态与镜像 ID。数据库被改写/删除、快照损坏或新服务无法恢复时明确失败，禁止假称回滚成功。原不可变构建和保留镜像在回滚窗口内不得清理。

已增加 `scripts/verify_deployment_rollback.py`：使用独立 Compose 项目、独立镜像仓库名、48 MiB/0.15 CPU/32 PID 限额、非 root 用户、无网络/无端口和合成 SQLite 数据执行演练。该演练只复用现有 Python 基础镜像，不挂载正式配置或数据；结束后删除该次项目的容器与镜像标签，保留报告。CI 已增加相同演练门禁。快照工具新增 `--image-repository` 支持隔离标签，默认生产标签行为不变。

演练验证 A→B、重复 B 保留 A 回滚、不健康候选恢复 A 的镜像/配置/SQLite 指针、宿主 B 文件保持不变、恢复后可再次 capture。该结果证明组合回滚机制，不代替候选游戏数据与真实应用的 R6 验收。


### 私有支线不可变包发布

P9 使用 `scripts/build_quest_overlay.py` 从已核验的线上详情库副本追加支线，保留原业务表。不要使用当前 P0 整库重建替换线上详情，也不要把私有包提交到 Git。

1. 本地生成并验证候选，使用 `scripts/quest_release.py pack --candidate <目录> --archive <私有 tar.gz>` 附带许可和逐文件哈希。
2. 经私有 SSH 传输后，服务器执行 `python3 scripts/quest_release.py stage --archive <绝对路径> --sha256 <归档 SHA256>`。该步骤只暂存，不更改 current 指针；基线改变会拒绝。
3. 在 `/opt/elder-rag` 执行 `python3 scripts/quest_release.py activate --candidate <stage 返回的绝对目录>`。自动保存组合快照，启用私有配置总开关、切换指针、重建容器并验证三个代表流程；失败恢复旧组合。成功记录在 `/opt/elder-rag-private/releases/quest-release-report.json`。
4. GitHub `sync-p9-content` 使用同一流程，不再在生产机读取原始数据构建。后续源码部署携带已选择的运行时支线总开关；公共示例默认关闭。

回滚按 `deployment_state.py restore --snapshot <报告中的 rollback>` 恢复真实镜像、配置与指针。数据库包和旧构建保持不可变，不能删除仍被回滚快照引用的文件。公网域名验收必须单列；云服务商返回备案拦截页时，容器健康和源站接口成功不代表公网成功。
