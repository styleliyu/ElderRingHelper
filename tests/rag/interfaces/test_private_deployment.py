from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_private_compose_is_local_full_loopback_single_worker_and_read_only() -> None:
    compose = _read("deploy/compose.local-full.yaml")

    assert "network_mode: host" in compose
    assert "/app/config/rag/local-full.toml" in compose
    assert "- 127.0.0.1" in compose
    assert '"18081"' in compose
    assert "workers" not in compose.casefold()
    assert compose.count(":ro\"") >= 3
    assert "read_only: true" in compose
    assert "ELDEN_RAG_PROVIDER_CREDENTIAL" not in compose
    assert "api_key" not in compose.casefold()


def test_nginx_protects_the_entire_https_site_and_marks_it_noindex() -> None:
    nginx = _read("deploy/nginx/rag.still-fantasy.com.conf")

    assert "listen 443 ssl" in nginx
    assert 'auth_basic "Elden RAG private";' in nginx
    assert "auth_basic_user_file /etc/nginx/auth/elden-rag.htpasswd;" in nginx
    assert 'add_header X-Robots-Tag "noindex, nofollow, noarchive" always;' in nginx
    assert "proxy_pass http://127.0.0.1:18081;" in nginx
    assert "return 301 https://$host$request_uri;" in nginx
    assert "location /v1" not in nginx
    assert "auth_basic off" not in nginx


def test_image_and_ui_contain_no_private_data_or_shared_key_configuration() -> None:
    dockerfile = _read("Dockerfile")
    html = _read("web/index.html")

    assert "config/rag/local-full.toml" in dockerfile
    assert "COPY data/" not in dockerfile
    assert "COPY artifacts/" not in dockerfile
    assert "PROVIDER_CREDENTIAL" not in dockerfile
    assert 'name="robots" content="noindex, nofollow, noarchive"' in html


def test_runbook_contains_security_rotation_session_clear_and_public_rollback() -> None:
    runbook = _read("docs/deployment-linux.md")

    for expected in (
        "Basic Auth",
        "nginx -t",
        "127.0.0.1:18081",
        "空闲 30 分钟",
        "创建 8 小时",
        "轮换",
        "清空全部问答会话",
        "回滚到 public-demo",
        "撤销所有私有挂载",
        '"profile":"public-demo"',
    ):
        assert expected in runbook
