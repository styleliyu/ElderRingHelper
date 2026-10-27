import json
import hashlib
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.config import FeedbackConfig, ConfigurationError, load_config
from elden_rag.interfaces.feedback import create_feedback_router
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.cli import main
from elden_rag.storage.feedback_repository import FeedbackRepository, FeedbackError


HEADERS = {"Origin": "http://testserver", "Idempotency-Key": "a" * 24}
BODY = {"schema_version": 1, "entity_id": "er:goods:150", "build_id": "b", "content": "修正", "reference_urls": []}


def client_for(tmp_path, *, enabled=True, proxies=(), validate=None):
    repo = FeedbackRepository(tmp_path / "inbox")
    app = FastAPI()
    app.include_router(create_feedback_router(FeedbackConfig(enabled=enabled, allowed_origins=("http://testserver",),
                                                            trusted_proxies=proxies), repo, validate or (lambda _: "local-full")))
    return TestClient(app), repo


def test_anonymous_submit_replay_conflict_no_read_and_no_body_in_logs(tmp_path, caplog):
    client, repo = client_for(tmp_path)
    body = {**BODY, "content": "<script>alert(1)</script>'; DROP TABLE feedback;--", "reference_urls": ["https://example.invalid/never-fetched"]}
    first = client.post("/v1/entry-feedback", json=body, headers=HEADERS)
    assert first.status_code == 201
    assert first.headers["cache-control"] == "no-store"
    assert set(first.json()) == {"receipt_id", "status"}
    assert client.post("/v1/entry-feedback", json=body, headers=HEADERS).json() == first.json()
    assert client.post("/v1/entry-feedback", json={**body, "content": "different"}, headers=HEADERS).status_code == 409
    assert client.get("/v1/entry-feedback").status_code == 405
    assert json.loads(repo.rows()[0]["payload"])["content"] == body["content"]
    assert body["content"] not in caplog.text


@pytest.mark.parametrize("headers", [{}, {"Origin": "null"}, {"Origin": "https://evil.invalid"},
                                     {"Origin": "http://testserver", "Referer": "https://evil.invalid"},
                                     {"Origin": "http://testserver", "Sec-Fetch-Site": "cross-site"},
                                     {"Origin": "http://testserver/path"}, {"Origin": "http://testserver?x=1"}])
def test_cross_origin_rejected_before_storage(tmp_path, headers):
    client, repo = client_for(tmp_path)
    result = client.post("/v1/entry-feedback", json=BODY, headers={"Idempotency-Key": "a" * 24, **headers})
    assert result.status_code == 403
    assert not repo.path.exists()


def test_referer_fallback_and_untrusted_forwarding_cannot_bypass_quota(tmp_path):
    client, repo = client_for(tmp_path)
    for number in range(5):
        result = client.post("/v1/entry-feedback", json=BODY, headers={"Referer": "http://testserver/ui/", "Idempotency-Key": str(number) * 24,
                                                                    "X-Forwarded-For": f"203.0.113.{number}"})
        assert result.status_code == 201
    assert client.post("/v1/entry-feedback", json=BODY, headers={**HEADERS, "X-Forwarded-For": "203.0.113.99"}).status_code == 429
    assert len(repo.rows()) == 5


def test_trusted_proxy_uses_first_untrusted_hop_from_right(tmp_path):
    client, repo = client_for(tmp_path, proxies=("127.0.0.1/32",))
    client = TestClient(client.app, client=("127.0.0.1", 1234))
    for number in range(5):
        assert client.post("/v1/entry-feedback", json=BODY, headers={**HEADERS, "Idempotency-Key": str(number) * 24,
                           "X-Forwarded-For": f"203.0.113.{number}, 198.51.100.1"}).status_code == 201
    assert client.post("/v1/entry-feedback", json=BODY, headers={**HEADERS, "X-Forwarded-For": "spoof, 198.51.100.1"}).status_code == 429
    assert client.post("/v1/entry-feedback", json=BODY, headers={**HEADERS, "X-Forwarded-For": "198.51.100.2"}).status_code == 201


@pytest.mark.parametrize("patch", [{"content": ""}, {"content": " "}, {"content": "中" * 4001}, {"content": 123},
                                   {"reference_urls": ["https://example.invalid/"] * 4},
                                   {"reference_urls": ["https://example.invalid/" + "x" * 2048]},
                                   {"reference_urls": ["javascript:alert(1)"]}, {"email": "someone@example.invalid"},
                                   {"schema_version": "1"}, {"content": "\ud800"}, {"build_id": "\ud800"}])
def test_input_boundaries_do_not_echo_user_text_or_create_storage(tmp_path, patch):
    client, repo = client_for(tmp_path)
    raw = json.dumps({**BODY, **patch}, ensure_ascii=False).encode("utf-8", errors="backslashreplace")
    response = client.post("/v1/entry-feedback", content=raw, headers={**HEADERS, "Content-Type": "application/json"})
    assert response.status_code == 422
    assert not repo.path.exists()
    assert "someone@example.invalid" not in response.text


def test_body_limit_stream_unicode_limit_and_invalid_key(tmp_path):
    client, repo = client_for(tmp_path)
    assert client.post("/v1/entry-feedback", content=b" " * 16385, headers={**HEADERS, "Content-Type": "application/json"}).status_code == 413
    assert client.post("/v1/entry-feedback", json=BODY, headers={**HEADERS, "Idempotency-Key": "bad"}).status_code == 422
    # Send literal UTF-8, not JSON's optional escaped encoding, within the byte cap.
    response = client.post("/v1/entry-feedback", content=json.dumps({**BODY, "content": "😀" * 4000}, ensure_ascii=False).encode(),
                           headers={**HEADERS, "Content-Type": "application/json"})
    assert response.status_code == 201


def test_disabled_never_creates_inbox_and_retains_existing(tmp_path):
    client, repo = client_for(tmp_path, enabled=False)
    assert client.post("/v1/entry-feedback", json=BODY, headers=HEADERS).status_code == 404
    assert not repo.path.exists()


@pytest.mark.parametrize("public", [True, False])
def test_full_app_current_detail_build_public_profile_and_fact_readonly(tmp_path, public):
    from elden_rag.application import KnowledgeFacade, SearchService
    from elden_rag.config import Profile
    from elden_rag.storage import CraftingSQLiteBuilder, DetailReadOnlyRepository
    build = CraftingSQLiteBuilder(output_root=tmp_path / "detail").build()
    repository = DetailReadOnlyRepository.open_current(build.current_manifest_path.parent, public_only=public)
    profile = Profile.LOCAL_FULL if public else Profile.LOCAL_FULL
    facade = KnowledgeFacade(SearchService(repository, profile=profile))
    fact_hash = hashlib.sha256(repository.database_path.read_bytes()).hexdigest()
    config = FeedbackConfig(enabled=True, directory=tmp_path / "inbox", allowed_origins=("http://testserver",))
    try:
        app = create_app(facade=facade, detail_enabled=True, mcp_enabled=False, feedback_config=config)
        with TestClient(app) as client:
            assert client.get("/v1/diagnostics").json()["capabilities"]["entry_feedback"] is True
            detail = client.get("/v1/entries/er:goods:150/detail").json()
            assert client.post("/v1/entry-feedback", json={**BODY, "build_id": "stale"}, headers=HEADERS).status_code == 409
            assert not (tmp_path / "inbox").exists()
            result = client.post("/v1/entry-feedback", json={**BODY, "build_id": detail["build_id"]}, headers=HEADERS)
            assert result.status_code == 201
            assert FeedbackRepository(tmp_path / "inbox").rows()[0]["profile"] == profile.value
            assert client.post("/v1/entry-feedback", json={**BODY, "entity_id": "missing"}, headers={**HEADERS, "Idempotency-Key": "b" * 24}).status_code in {404, 422}
            assert client.get("/v1/entries/er:goods:150/detail").json() == detail
        disabled = create_app(facade=facade, detail_enabled=True, mcp_enabled=False,
                              feedback_config=FeedbackConfig(directory=tmp_path / "inbox"))
        with TestClient(disabled) as client:
            assert client.get("/v1/diagnostics").json()["capabilities"]["entry_feedback"] is False
            assert client.post("/v1/entry-feedback", json=BODY, headers=HEADERS).status_code == 404
        assert len(FeedbackRepository(tmp_path / "inbox").rows()) == 1
        row = FeedbackRepository(tmp_path / "inbox").rows()[0]
        FeedbackRepository(tmp_path / "inbox").review(row["receipt_id"], "accepted")
        assert hashlib.sha256(repository.database_path.read_bytes()).hexdigest() == fact_hash
        with pytest.raises(ValueError, match="private directory"):
            create_app(facade=facade, feedback_config=FeedbackConfig(enabled=True, directory=Path("web/public/inbox"), allowed_origins=("http://testserver",)))
        with pytest.raises(ValueError, match="private directory"):
            create_app(facade=facade, feedback_config=FeedbackConfig(enabled=True, directory=repository.database_path.parent,
                                                                   allowed_origins=("http://testserver",)))
    finally:
        repository.close()


@pytest.mark.parametrize('forced_receipt', ['a' * 32, '-' + 'a' * 31, '--' + 'a' * 30])
def test_offline_cli_metadata_export_review_and_backup_restore(tmp_path, capsys, monkeypatch, forced_receipt):
    monkeypatch.setattr('elden_rag.storage.feedback_repository.secrets.token_urlsafe', lambda size: forced_receipt)
    client, repo = client_for(tmp_path)
    receipt = client.post("/v1/entry-feedback", json=BODY, headers=HEADERS).json()["receipt_id"]
    prefix = ["feedback", "--directory", str(repo.directory)]
    assert main(prefix + ["list"]) == 0
    assert "修正" not in capsys.readouterr().out
    assert main(prefix + ["review", receipt, "accepted"]) == 0
    export = tmp_path / "export.jsonl"
    assert main(prefix + ["export", "--output", str(export)]) == 0
    assert json.loads(export.read_text(encoding="utf-8"))["status"] == "accepted"
    assert main(prefix + ["export", "--output", str(export)]) == 2
    backup = tmp_path / "backup.sqlite3"
    assert main(prefix + ["backup", "--output", str(backup)]) == 0
    assert main(["feedback", "--directory", str(tmp_path / "restore"), "restore", "--source", str(backup)]) == 0
    assert main(prefix + ["prune", "--confirm"]) == 0
    assert len(repo.rows()) == 1


def test_config_defaults_and_rejects_unknown_or_missing_origin(tmp_path):
    source = Path("tests/fixtures/runtime.toml").read_text(encoding="utf-8")
    path = tmp_path / "config.toml"
    path.write_text(source, encoding="utf-8")
    assert load_config(path).feedback.enabled is False
    for table in ('[feedback]\nenabled = true\n', '[feedback]\nunknown = 1\n', '[feedback]\ntrusted_proxies = ["*"]\n'):
        path.write_text(source + "\n" + table, encoding="utf-8")
        with pytest.raises(ConfigurationError):
            load_config(path)


def test_saved_receipt_replay_does_not_require_the_old_build_to_remain_active(tmp_path):
    repo = FeedbackRepository(tmp_path / "inbox")
    validated = []

    def validate(payload):
        validated.append(payload)
        if len(validated) > 1:
            raise FeedbackError(409, "feedback_build_changed")
        return "local-full"

    app = FastAPI()
    app.include_router(create_feedback_router(FeedbackConfig(enabled=True, allowed_origins=("http://testserver",)),
                       repo, validate, current_profile=lambda: "local-full"))
    with TestClient(app) as client:
        first = client.post("/v1/entry-feedback", json=BODY, headers=HEADERS)
        replay = client.post("/v1/entry-feedback", json=BODY, headers=HEADERS)
        assert first.status_code == 201 and replay.status_code == 200
        assert first.json() == replay.json()
        assert len(validated) == 1
