import io
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import quest_release


@pytest.mark.parametrize("name,kind", [("../escape", tarfile.REGTYPE),
                                     ("knowledge.sqlite3", tarfile.SYMTYPE)])
def test_package_rejects_traversal_and_links_without_touching_pointer(tmp_path, name, kind):
    archive = tmp_path / "unsafe.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for filename in (*quest_release.FILES, "package.json"):
            entry = tarfile.TarInfo(name if filename == "knowledge.sqlite3" else filename)
            entry.type = kind if filename == "knowledge.sqlite3" else tarfile.REGTYPE
            entry.linkname = "/etc/passwd" if entry.issym() else ""
            tar.addfile(entry, io.BytesIO(b""))
    root = tmp_path / "detail"
    root.mkdir()
    pointer = root / "current-manifest.json"
    pointer.write_text("unchanged", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe or unexpected"):
        quest_release.stage(archive, quest_release.file_hash(archive), tmp_path / "rag", root)
    assert pointer.read_text(encoding="utf-8") == "unchanged"
    assert not (tmp_path / "escape").exists()


def test_archive_hash_mismatch_fails_before_extraction(tmp_path):
    archive = tmp_path / "bad.tar.gz"
    archive.write_bytes(b"not a tar archive")
    with pytest.raises(ValueError, match="Archive SHA256 mismatch"):
        quest_release.stage(archive, "0" * 64, tmp_path, tmp_path)


def test_activation_failure_restores_host_pointer_gate_and_runtime(tmp_path, monkeypatch):
    import json
    deploy = tmp_path / "deploy"
    config = deploy / "config/rag/local-full.toml"
    config.parent.mkdir(parents=True)
    # Deployment inputs come from git archive on Linux (LF, regardless of test host).
    config.write_bytes(b"[search]\nquest_enabled = false\n")
    detail = tmp_path / "detail"
    detail.mkdir()
    pointer = detail / "current-manifest.json"
    pointer.write_text('{"active_build_id":"old"}\n', encoding="utf-8")
    original_config, original_pointer = config.read_bytes(), pointer.read_bytes()
    snapshot = tmp_path / "snapshot"
    restored = []
    manifest = {k: {} for k in ("options", "rag_baseline")}
    manifest.update({k: "fixture" for k in ("database_path", "quality_report_path", "database_sha256",
                                           "manifest_sha256", "quality_report_sha256")})
    manifest.update(schema_version=2, build_id="p5-" + "1" * 16)
    manifest["options"]["quest_overlay"] = {"rag_database_sha256": "rag", "detail_database_sha256": "detail"}
    monkeypatch.setattr(quest_release, "current_build", lambda p: p)
    monkeypatch.setattr(quest_release, "validate_candidate", lambda *a: manifest)
    monkeypatch.setattr(quest_release.deployment_state, "capture", lambda *a: snapshot)
    monkeypatch.setattr(quest_release.deployment_state, "validate_snapshot", lambda *a: {
        "identity": {"data": [{"target": "/app/artifacts/rag", "database_sha256": "rag"},
                               {"target": "/app/artifacts/detail-v2", "database_sha256": "detail"}]}})
    monkeypatch.setattr(quest_release.deployment_state, "command", lambda *a:
                        json.dumps([{"State": {"Health": {"Status": "healthy"}}}]) if "inspect" in a else "container")
    monkeypatch.setattr(quest_release.deployment_state, "restore", restored.append)
    def failed_smoke():
        assert "quest_enabled = true" in config.read_text(encoding="utf-8")
        assert json.loads(pointer.read_text(encoding="utf-8"))["active_build_id"] == manifest["build_id"]
        raise ValueError("representative journey failed")
    monkeypatch.setattr(quest_release, "smoke", failed_smoke)
    monkeypatch.chdir(tmp_path)  # Restore the caller's working directory after activate().
    with pytest.raises(ValueError, match="representative journey failed"):
        quest_release.activate(tmp_path / "candidate", tmp_path / "rag", detail, deploy)
    assert restored == [snapshot]
    assert config.read_bytes() == original_config
    assert pointer.read_bytes() == original_pointer


def test_private_overlay_preserves_baseline_and_is_immutable(tmp_path):
    # Full private acceptance runs locally; CI cannot contain game databases.
    from build_quest_overlay import build_overlay
    root = Path(__file__).resolve().parents[1]
    rag = root / "artifacts/rag/p1-d0902c127b0685ea"
    detail = root / "artifacts/detail-v2/p5-d07d5aa6eb0b1b07"
    quest = root / "artifacts/rag/p9-r4-reviewed"
    if not all(p.is_dir() for p in (rag, detail, quest)):
        pytest.skip("private baseline and reviewed projection required")
    candidate = build_overlay(rag, detail, quest, tmp_path)
    before = quest_release.file_hash(candidate / "knowledge.sqlite3")
    assert build_overlay(rag, detail, quest, tmp_path) == candidate
    assert quest_release.file_hash(candidate / "knowledge.sqlite3") == before
    assert not (tmp_path / "current-manifest.json").exists()
    manifest = quest_release.validate_candidate(candidate, rag, detail)
    assert manifest["counts"]["quest_stages"] == 404
    quality = candidate / "reports/data-quality.json"
    quality.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="quality hash mismatch"):
        quest_release.validate_candidate(candidate, rag, detail)
