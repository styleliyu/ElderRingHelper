"""Capture the git revision and local inputs for private performance reports."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_workspace_fingerprint() -> dict[str, Any]:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, text=True).strip()
    status_out = subprocess.check_output(
        ["git", "status", "--porcelain=v1", "-uall"],
        cwd=PROJECT_ROOT,
        text=True,
    )
    dirty_files: list[dict[str, Any]] = []
    for line in status_out.splitlines():
        if not line.strip():
            continue
        code = line[:2]
        rel = line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1]
        p = PROJECT_ROOT / rel
        entry: dict[str, Any] = {"status": code, "path": rel}
        if p.is_file():
            entry["bytes"] = p.stat().st_size
            entry["sha256"] = _sha256_file(p)
        else:
            entry["exists"] = p.exists()
        dirty_files.append(entry)
    dirty_files.sort(key=lambda x: x["path"])
    combined_sha = hashlib.sha256(
        json.dumps({"head": head, "dirty_files": dirty_files}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_head": head,
        "dirty_file_count": len(dirty_files),
        "workspace_fingerprint_sha256": combined_sha,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "dirty_files": dirty_files,
    }
