"""Private release snapshots for the existing Linux Compose deployment.

Uses Python 3.6+ (the deployment host's system Python). Never prints rendered
Compose configuration, environment values, or private data.
"""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


def command(*args):
    return subprocess.check_output(list(args), universal_newlines=True).strip()


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
    temporary.chmod(0o600)
    os.replace(str(temporary), str(path))


def escape_compose(value):
    # `compose config` has already expanded environment variables. Preserve
    # literal dollars when Compose later reads this frozen document.
    if isinstance(value, str):
        return value.replace("$", "$$")
    if isinstance(value, list):
        return [escape_compose(item) for item in value]
    if isinstance(value, dict):
        return {key: escape_compose(item) for key, item in value.items()}
    return value


def release_assets(container):
    """Bind an explicitly mounted multi-dataset bundle to its rollback record."""
    environment = dict(item.split("=", 1) for item in container["Config"].get("Env", []))
    manifest_target = environment.get("ELDEN_RAG_RELEASE_MANIFEST")
    if not manifest_target:
        return []
    target = Path(manifest_target)
    for mount in sorted(container["Mounts"], key=lambda item: len(item["Destination"]), reverse=True):
        destination = Path(mount["Destination"])
        if destination not in target.parents:
            continue
        if mount.get("RW", True):
            raise ValueError("Release assets must be mounted read-only")
        manifest = Path(mount["Source"]) / target.relative_to(destination)
        root = manifest.parent.resolve()
        content = json.loads(manifest.read_text())
        assets = [{"path": str(manifest), "sha256": digest(manifest)}]
        seen = set()
        for entry in content["files"]:
            relative = Path(entry["path"])
            path = root / relative
            if (relative.is_absolute() or ".." in relative.parts or str(relative) in seen
                    or root not in path.resolve().parents or path.is_symlink()):
                raise ValueError("Invalid release asset path")
            seen.add(str(relative))
            if digest(path) != entry["sha256"]:
                raise ValueError("Release asset integrity check failed")
            assets.append({"path": str(path), "sha256": entry["sha256"]})
        return assets
    raise ValueError("Release manifest must belong to an explicit read-only mount")


def freeze(snapshot, compose, container):
    """Freeze the image, runtime config and active data pointers as one unit."""
    if container.get("State", {}).get("Health", {}).get("Status") != "healthy":
        raise ValueError("Previous container must be healthy before deployment")
    project = container["Config"]["Labels"]["com.docker.compose.project"]
    if set(compose["services"]) != {"elden-rag"}:
        raise ValueError("Release snapshots require the single-service deployment")
    service = compose["services"]["elden-rag"]
    # Some Compose versions export this integer as a JSON string, then reject
    # their own exported form on input. Keep the frozen file directly usable.
    if "mem_swappiness" in service:
        service["mem_swappiness"] = int(service["mem_swappiness"])
        if not 0 <= service["mem_swappiness"] <= 100:
            raise ValueError("Invalid memory swappiness in resolved Compose")
    service.pop("build", None)
    service["image"] = container["Image"]
    service["command"] = container["Config"].get("Cmd")
    service["environment"] = dict(item.split("=", 1) for item in container["Config"].get("Env", []))
    mounts = {item["Destination"]: item for item in container["Mounts"]}
    pointer_targets = {"/app/artifacts/rag/current-manifest.json", "/app/artifacts/detail-v2/current-manifest.json"}
    volumes = [v for v in service.get("volumes", []) if v.get("target") not in pointer_targets]
    pointers = []
    config_hashes = {}
    extra = []
    required = {"/app/config/rag", "/app/artifacts/rag", "/app/artifacts/detail-v2"}
    for volume in volumes:
        target = volume.get("target")
        if target not in required:
            continue
        if volume.get("type") != "bind" or mounts[target]["Source"] != volume["source"]:
            raise ValueError("Runtime mounts differ from the resolved Compose configuration")
        source = Path(volume["source"])
        if target == "/app/config/rag":
            frozen_config = snapshot / "config"
            shutil.copytree(str(source), str(frozen_config))
            config_hashes = {
                str(p.relative_to(frozen_config)): digest(p)
                for p in frozen_config.rglob("*") if p.is_file()
            }
            volume["source"] = str(frozen_config)
        else:
            overlay = mounts.get(target + "/current-manifest.json")
            pointer = Path(overlay["Source"]) if overlay else source / "current-manifest.json"
            data = json.loads(pointer.read_text())
            database = (source / data["database_path"]).resolve()
            if source.resolve() not in database.parents or not database.is_file():
                raise ValueError("Active database is missing or outside its data root")
            frozen_pointer = snapshot / (target.rsplit("/", 1)[1] + "-current.json")
            shutil.copyfile(str(pointer), str(frozen_pointer))
            # The host snapshot directory is private, but the non-root app
            # must be able to read this file when mounted into its container.
            frozen_pointer.chmod(0o644)
            pointers.append({
                "target": target, "build_id": data["active_build_id"],
                "pointer_sha256": digest(frozen_pointer),
                "database": str(database), "database_sha256": data["database_sha256"],
            })
            extra.append({"type": "bind", "source": str(frozen_pointer),
                          "target": target + "/current-manifest.json", "read_only": True})
        required.remove(target)
    if required:
        raise ValueError("Missing required runtime mounts")
    service["volumes"] = volumes + extra
    # Reuse the existing network/project rather than create a second stack.
    compose["name"] = project
    identity = {"image": container["Image"], "config": config_hashes, "data": pointers}
    assets = release_assets(container)
    if assets:
        identity["release_assets"] = assets
    fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    record = {"project": project, "identity": identity, "fingerprint": fingerprint,
              "revision": container["Config"]["Labels"].get("org.opencontainers.image.revision", "unknown")}
    write_json(snapshot / "compose.json", escape_compose(compose))
    record["compose_sha256"] = digest(snapshot / "compose.json")
    write_json(snapshot / "release.json", record)
    return record


def capture(root, image_repository="elden-rag"):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    container_id = command("docker", "compose", "ps", "-q", "elden-rag")
    if not container_id or "\n" in container_id:
        raise ValueError("Exactly one previous container is required")
    container = json.loads(command("docker", "inspect", container_id))[0]
    labels = container["Config"]["Labels"]
    prefix = ["docker", "compose", "-p", labels["com.docker.compose.project"]]
    for filename in labels["com.docker.compose.project.config_files"].split(","):
        prefix.extend(["-f", filename])
    compose = json.loads(command(*(prefix + ["config", "--format", "json"])))
    snapshot = Path(tempfile.mkdtemp(prefix="release-", dir=str(root)))
    record = freeze(snapshot, compose, container)
    # Keep the image reachable even when the mutable application tag moves.
    command("docker", "image", "tag", record["identity"]["image"], image_repository + ":" + snapshot.name)
    return snapshot


def validate_snapshot(snapshot):
    record = json.loads((snapshot / "release.json").read_text())
    if digest(snapshot / "compose.json") != record["compose_sha256"]:
        raise ValueError("Rollback Compose integrity check failed")
    for relative, expected in record["identity"]["config"].items():
        if digest(snapshot / "config" / relative) != expected:
            raise ValueError("Rollback configuration integrity check failed")
    for data in record["identity"]["data"]:
        name = data["target"].rsplit("/", 1)[1] + "-current.json"
        if digest(snapshot / name) != data["pointer_sha256"] or digest(data["database"]) != data["database_sha256"]:
            raise ValueError("Rollback data integrity check failed")
    for asset in record["identity"].get("release_assets", []):
        if digest(asset["path"]) != asset["sha256"]:
            raise ValueError("Rollback release asset integrity check failed")
    return record


def restore(snapshot):
    record = validate_snapshot(snapshot)
    prefix = ["docker", "compose", "-p", record["project"], "-f", str(snapshot / "compose.json")]
    command(*(prefix + ["up", "-d", "--no-build", "--remove-orphans"]))
    for _ in range(40):
        cid = command(*(prefix + ["ps", "-q", "elden-rag"]))
        if cid:
            state = json.loads(command("docker", "inspect", cid))[0]
            if state["State"].get("Health", {}).get("Status") == "healthy":
                if state["Image"] != record["identity"]["image"]:
                    raise ValueError("Rollback started an unexpected image")
                write_json(snapshot.parent / "current-release.json", {"snapshot": str(snapshot), **record})
                return
        time.sleep(3)
    raise RuntimeError("Rollback did not become healthy")


def accept(root, previous, revision, image_repository="elden-rag"):
    current = capture(root, image_repository)
    record = json.loads((current / "release.json").read_text())
    if record["revision"] != revision:
        raise ValueError("Running image revision does not match the requested commit")
    old = json.loads((previous / "release.json").read_text())
    # A repeated deployment must not erase the last distinct accepted release.
    if old["fingerprint"] != record["fingerprint"]:
        write_json(root / "rollback-release.json", {"snapshot": str(previous), **old})
    if old["identity"]["image"] != record["identity"]["image"]:
        command("docker", "image", "tag", old["identity"]["image"], image_repository + ":rollback")
    write_json(root / "current-release.json", {"snapshot": str(current), **record})


def carry_quest_gate(snapshot, config):
    """Preserve the explicitly selected runtime gate across source deployments."""
    previous = (snapshot / "config/local-full.toml").read_text(encoding="utf-8")
    match = re.search(r"(?m)^quest_enabled = (true|false)$", previous)
    if match is None:
        return  # Legacy releases did not have this switch; keep the safe default.
    current = config.read_text(encoding="utf-8")
    updated, count = re.subn(r"(?m)^quest_enabled = (true|false)$", match.group(0), current)
    if count != 1:
        raise ValueError("Cannot preserve quest gate: missing or duplicate configuration")
    config.write_text(updated, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "restore", "accept", "carry-quest-gate"))
    parser.add_argument("--config", type=Path, default=Path("config/rag/local-full.toml"))
    parser.add_argument("--root", type=Path, default=Path("/opt/elder-rag-private/releases"))
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--image-repository", default="elden-rag")
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == "carry-quest-gate":
        carry_quest_gate(args.snapshot, args.config)
    elif args.action == "capture":
        print(capture(args.root, args.image_repository))
    elif args.action == "restore":
        restore(args.snapshot)
    else:
        accept(args.root, args.snapshot, args.revision, args.image_repository)


if __name__ == "__main__":
    main()
