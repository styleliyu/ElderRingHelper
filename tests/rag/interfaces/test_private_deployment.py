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
    assert "mem_limit: 1200m" in compose
    assert "memswap_limit: 2048m" in compose
    assert "ELDEN_RAG_FEEDBACK_HOST_PATH:?" in compose
    assert compose.count(':rw"') == 1
    assert ':/app/artifacts/feedback:rw"' in compose
    assert "ELDEN_RAG_PUBLIC_BASE_URL:" in compose
    assert "ELDEN_RAG_UI_ANSWERING_ENABLED:-false" in compose
    assert "ELDEN_RAG_VISUAL_ROOT" not in compose
    assert "ELDEN_RAG_ICON_GALLERY_ROOT" not in compose
    assert "ELDEN_RAG_PROVIDER_CREDENTIAL" not in compose
    assert "api_key" not in compose.casefold()


def test_nginx_serves_https_without_basic_auth_and_allows_indexing() -> None:
    nginx = _read("deploy/nginx/rag.still-fantasy.com.conf")
    entry_images_nginx = _read("deploy/nginx/entry-images.location.conf")

    assert "listen 443 ssl" in nginx
    assert "auth_basic" not in nginx
    assert "X-Robots-Tag" not in nginx
    assert "noindex" not in nginx
    assert "X-Robots-Tag" not in entry_images_nginx
    assert "proxy_pass http://127.0.0.1:18081;" in nginx
    assert "return 301 https://$host$request_uri;" in nginx
    assert "location /v1" not in nginx


def test_image_and_ui_contain_no_private_data_or_shared_key_configuration() -> None:
    dockerfile = _read("Dockerfile")
    html = _read("web/index.html")

    assert "config/rag/local-full.toml" in dockerfile
    assert "COPY data/" not in dockerfile
    assert "COPY artifacts/" not in dockerfile
    assert "PROVIDER_CREDENTIAL" not in dockerfile
    assert 'name="robots" content="index, follow"' in html


def test_runbook_contains_security_rotation_session_clear_and_saved_runtime_restore() -> None:
    runbook = _read("docs/deployment-linux.md")

    for expected in (
        "Basic Auth",
        "nginx -t",
        "127.0.0.1:18081",
        "空闲 30 分钟",
        "创建 8 小时",
        "轮换",
        "清空全部问答会话",
        "恢复上一版本",
        "capture/restore",
        '"profile":"local-full"',
        "ELDEN_RAG_PUBLIC_BASE_URL=https://rag.still-fantasy.com",
        "/datasets/{id}/entries/",
        "/robots.txt",
        "/llms.txt",
        "/sitemap*.xml",
        "ELDEN_RAG_FEEDBACK_HOST_PATH",
        "VISUAL-REHEARSAL.md",
    ):
        assert expected in runbook
