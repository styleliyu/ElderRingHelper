from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "github_p0_sources.json"
OUTPUT = ROOT / "data" / "sources" / "github-p0"
USER_AGENT = "elderring-local-rag-source-fetch/1.0"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def main() -> int:
    config = load_json(CONFIG)
    previous_manifest_path = OUTPUT / "manifest.json"
    previous_sources = {}
    if previous_manifest_path.exists():
        previous_manifest = load_json(previous_manifest_path)
        previous_sources = {
            source["source_id"]: source for source in previous_manifest.get("sources", [])
        }
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "captured_at": config["captured_at"],
        "sources": [],
    }
    for source_id, source in sorted(config["sources"].items()):
        repository = source["repository"]
        revision = source["revision"]
        source_dir = OUTPUT / source_id
        previous_source = previous_sources.get(source_id, {})
        previous_files = {
            file["path"]: file for file in previous_source.get("files", [])
        }
        files = []
        for relative_path in source["files"]:
            url = (
                f"https://raw.githubusercontent.com/{repository}/"
                f"{revision}/{relative_path}"
            )
            destination = source_dir / relative_path
            previous_file = previous_files.get(relative_path, {})
            can_reuse = (
                destination.exists()
                and previous_source.get("revision") == revision
                and previous_file.get("sha256")
                == sha256_bytes(destination.read_bytes())
            )
            content = destination.read_bytes() if can_reuse else download(url)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not can_reuse:
                destination.write_bytes(content)
            files.append(
                {
                    "path": relative_path,
                    "url": url,
                    "bytes": len(content),
                    "sha256": sha256_bytes(content),
                }
            )
        manifest["sources"].append(
            {
                "source_id": source_id,
                "repository": repository,
                "repository_url": f"https://github.com/{repository}",
                "revision": revision,
                "license": source["license"],
                "role": source["role"],
                "usage_restrictions": source["usage_restrictions"],
                "files": files,
            }
        )
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "sources": len(manifest["sources"]),
        "files": sum(len(source["files"]) for source in manifest["sources"]),
        "bytes": sum(
            file["bytes"]
            for source in manifest["sources"]
            for file in source["files"]
        ),
        "manifest": str(OUTPUT / "manifest.json"),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
