# Linux 服务器部署

## 部署边界

容器默认使用 `public-demo` profile：仅打包仓库跟踪的公开 SQLite、发布清单和 Web 静态资源，不读取或上传 `data/`、`artifacts/`、本地配置与密钥。默认只把应用映射到宿主机回环地址 `127.0.0.1:18081`，避免绕过现有 Nginx 直接暴露 Uvicorn。经数据所有者明确授权后，也可以通过服务器本地 `.env` 切换到只读挂载的 `local-full` 索引；私有索引仍须位于代码目录之外，且不得进入 Git 或 GitHub Actions 归档。

本方案不包含域名、TLS、账户体系、私有数据的自动迁移或远程回答 Provider。需要这些能力时，应在上线后另行增加反向代理、证书和私有卷设计。

### 授权后的 local-full 挂载

正式索引应放在部署目录之外，例如 `/opt/elder-rag-private/artifacts/rag/`，目录内至少包含 `current-manifest.json` 及其指向的不可变 build 目录。服务器 `/opt/elder-rag/.env` 使用以下本地配置；该文件不进入 Git，GitHub Actions 更新跟踪文件时也会保留它：

```dotenv
ELDEN_RAG_RUNTIME_CONFIG=/app/config/rag/local-full.toml
ELDEN_RAG_ARTIFACTS_HOST_PATH=/opt/elder-rag-private/artifacts/rag
ELDEN_RAG_DETAIL_HOST_PATH=/opt/elder-rag-private/artifacts/detail-v2
ELDEN_RAG_DATA_HOST_PATH=/opt/elder-rag-private/data
```

索引和数据卷均以只读方式挂载。`local-full` 默认仍不启用远程回答 Provider；如需问答能力，应另行使用服务器环境变量提供凭据，禁止把密钥写入 `.env`、TOML、镜像或仓库。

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
docker image tag elden-rag:public-demo elden-rag:rollback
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
3. 只更新归档中的跟踪文件，保留服务器上的 `data/`、`artifacts/` 和本地覆盖文件，然后重新构建 `public-demo` 镜像并启动 Compose；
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
