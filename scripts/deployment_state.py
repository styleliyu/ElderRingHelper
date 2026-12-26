"""Private release snapshots for the existing Linux Compose deployment.

Uses Python 3.6+ (the deployment host's system Python). Never prints rendered
Compose configuration, environment values, or private data.
"""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import time


def command(*args):
    return subprocess.check_output(list(args), stderr=subprocess.PIPE, universal_newlines=True).strip()


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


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


def verify_mounts(volumes, container, frozen=False):
    """Compare all bind sources and access modes, including nested mounts."""
    def indexed(rows):
        result = {}
        for target, source, writable in rows:
            if target in result or type(writable) is not bool:
                raise ValueError("Ambiguous runtime mount")
            result[target] = (source, writable)
        return result

    expected = indexed((v["target"], v["source"], not v.get("read_only", False))
                       for v in volumes if v["type"] == "bind")
    actual = indexed((m["Destination"], m["Source"], m.get("RW"))
                     for m in container["Mounts"] if m["Type"] == "bind")
    if frozen:
        actual = {escape_compose(target): (escape_compose(source), writable)
                  for target, (source, writable) in actual.items()}
    if actual != expected:
        raise ValueError("A private runtime mount changed")


def verify_host_config(service, container):
    """Keep host networking and the memory and swap limits of the selected service."""
    def size(value):
        match = re.fullmatch(r"(-?[0-9]+)([kmg]?)b?", str(value).lower())
        if not match:
            raise ValueError("Unrecognized resolved memory limit")
        return int(match.group(1)) * {"": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[match.group(2)]

    host = container.get("HostConfig", {})
    selected, active = service.get("network_mode"), host.get("NetworkMode")
    if selected != active and ({selected, active} & {"host", "none"}):
        raise ValueError("Runtime network mode changed")
    memory = size(service.get("mem_limit", 0))
    if memory != host.get("Memory", 0):
        raise ValueError("Runtime memory limit changed")
    # The Engine may report twice the memory limit when no swap limit was supplied.
    allowed = {size(service["memswap_limit"])} if "memswap_limit" in service else {0, 2 * memory}
    if host.get("MemorySwap", 0) not in allowed:
        raise ValueError("Runtime memory and swap limit changed")


def verify_selection(service, container):
    config = container["Config"]
    if escape_compose(config.get("Cmd")) != service["command"]:
        raise ValueError("Selected runtime command changed")
    environment = dict(item.split("=", 1) for item in config.get("Env", []))
    if escape_compose(environment) != service["environment"]:
        raise ValueError("Selected runtime environment changed")
    verify_mounts(service["volumes"], container, frozen=True)
    verify_host_config(service, container)


_UNPINNED = object()
_TOKEN_TABLE_BYTES = 196608000


def _is_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate release metadata key")
    return value


class _ReleaseFiles:
    """Resolve container paths through the innermost actual bind, never through a guessed host root."""

    def __init__(self, container):
        self.mounts = sorted(container["Mounts"], key=lambda item: len(item["Destination"]), reverse=True)
        self.checked = {}
        self.assets = []

    def file(self, target, expected=_UNPINNED, *, max_bytes=None, exact_bytes=None):
        target = PurePosixPath(target)
        if not target.is_absolute() or ".." in target.parts:
            raise ValueError("Invalid release asset path")
        for mount in self.mounts:
            destination = PurePosixPath(mount["Destination"])
            if target != destination and destination not in target.parents:
                continue
            if mount["Type"] != "bind" or mount["RW"]:
                raise ValueError("Release assets must be mounted read-only")
            source = Path(mount["Source"])
            path = source.joinpath(*target.relative_to(destination).parts)
            if path.is_symlink() or (path != source and source.resolve() not in path.resolve().parents):
                raise ValueError("Invalid release asset path")
            if ((max_bytes is not None and path.stat().st_size > max_bytes)
                    or (exact_bytes is not None and path.stat().st_size != exact_bytes)):
                raise ValueError("Invalid release asset size")
            if path not in self.checked:
                self.checked[path] = digest(path)
                # The config bind is copied into the snapshot and verified there.
                if str(destination) != "/app/config/rag":
                    self.assets.append({"path": str(path), "sha256": self.checked[path]})
            if expected is not _UNPINNED and self.checked[path] != expected:
                raise ValueError("Release asset integrity check failed")
            return path
        raise ValueError("Release assets require an explicit read-only mount")

    def metadata(self, target, expected=_UNPINNED):
        return json.loads(self.file(target, expected).read_text(encoding="utf-8"))

    def pinned_metadata(self, target, expected, limit):
        if not _is_digest(expected):
            raise ValueError("Invalid release metadata digest")
        path = self.file(target, expected, max_bytes=limit)
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        # Resolve dependent files only from the exact bytes bound by the pin.
        if len(data) > limit or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Release metadata integrity check failed")
        try:
            return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            raise ValueError("Invalid release metadata") from None

    def bundle(self, manifest):
        target = PurePosixPath(manifest)
        seen = set()
        for entry in self.metadata(target)["files"]:
            relative = PurePosixPath(entry["path"])
            if not relative.parts or relative.is_absolute() or ".." in relative.parts or relative in seen:
                raise ValueError("Invalid release asset path")
            seen.add(relative)
            self.file(target.parent / relative, entry["sha256"])


def _search_files(files, env):
    model = env.get("ELDEN_RAG_INTENT_MODEL")
    model_pin = env.get("ELDEN_RAG_INTENT_SHA256")
    manifest = env.get("ELDEN_RAG_SCALING_MANIFEST")
    scaling_pin = env.get("ELDEN_RAG_SCALING_SHA256")
    if bool(model) != bool(model_pin) or bool(manifest) != bool(scaling_pin):
        raise ValueError("Incomplete optional feature configuration")
    if model:
        if not _is_digest(model_pin):
            raise ValueError("Invalid intent model digest")
        files.file(model, model_pin, max_bytes=8 * 1024 * 1024)
    if manifest:
        target = PurePosixPath(manifest)
        bundle = files.pinned_metadata(target, scaling_pin, 64 * 1024)
        if (not isinstance(bundle, dict) or set(bundle) != {"format", "indexes"}
                or bundle["format"] != "weapon-scaling-indexes-v1"
                or not isinstance(bundle["indexes"], dict) or len(bundle["indexes"]) != 3
                or any(not _is_digest(key) or not _is_digest(value) for key, value in bundle["indexes"].items())):
            raise ValueError("Invalid three-library scaling manifest")
        for source, pin in sorted(bundle["indexes"].items()):
            files.file(target.parent / (source + ".sqlite3"), pin)


def _encoder_files(files, env, visual):
    encoder = PurePosixPath(env["ELDEN_RAG_VISUAL_ENCODER_ROOT"])
    graph_pin = visual["encoder_sha256"]
    layout_pin = env.get("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256")
    if layout_pin is not None:
        layout = files.pinned_metadata(encoder / "encoder-layout.json", layout_pin, 4096)
        digests = {"source_sha256", "tokenizer_sha256", "graph_sha256", "table_sha256"}
        if (not isinstance(layout, dict) or set(layout) != digests | {"schema"}
                or layout["schema"] != "m1-external-token-v1"
                or any(not _is_digest(layout[key]) for key in digests)
                or layout["source_sha256"] != graph_pin or layout["tokenizer_sha256"] != visual["tokenizer_sha256"]):
            raise ValueError("Invalid visual encoder layout")
        graph_pin = layout["graph_sha256"]
        files.file(encoder / "tokens.u8", layout["table_sha256"], exact_bytes=_TOKEN_TABLE_BYTES)
    files.file(encoder / "int8.onnx", graph_pin)
    files.file(encoder / "tokens.json", visual["tokenizer_sha256"])


def _visual_files(files, env, dataset, features):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", dataset):
        raise ValueError("Invalid visual dataset identifier")
    root = PurePosixPath(env["ELDEN_RAG_VISUAL_ROOT"]) / dataset
    visual = files.metadata(root / "visual-manifest.json")
    files.file(root / "entries.json", visual["entries_sha256"])
    files.file(root / "vectors.npy", visual["vectors_sha256"])
    if features.get("visual_search"):
        _encoder_files(files, env, visual)
    if features.get("similar_icons"):
        icons = PurePosixPath(env["ELDEN_RAG_ICON_ROOT"]) / dataset
        icon = files.metadata(icons / "icon-manifest.json")
        if icon["entries_sha256"] != visual["entries_sha256"]:
            raise ValueError("Icon and visual entry digests differ")
        files.file(icons / "vectors.npy", icon["vectors_sha256"])
        if features.get("icon_search"):
            gallery = PurePosixPath(env["ELDEN_RAG_ICON_GALLERY_ROOT"]) / dataset
            files.file(gallery / "gallery.npy", icon["gallery_sha256"])


def is_guide(dataset, publication, version, rag, detail):
    """Mirror the independent guide contract on the standalone Python 3.6 host."""
    if not dataset.endswith("-guide"):
        return False
    if (not isinstance(publication, dict) or len(dataset) > 48
            or not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*-guide", dataset)
            or not isinstance(version, str) or not version.strip()
            or publication.get("identity") != {"game": "eldenring", "dataset": dataset, "release": version}
            or publication.get("scope") != "excerpt" or publication.get("baseline") is not None
            or publication.get("languages") != ["zh-CN", "en"]
            or not isinstance(rag, str) or not re.fullmatch(r"p1-[a-f0-9]{16}", rag)
            or not isinstance(detail, str) or not re.fullmatch(r"p5-[a-f0-9]{16}", detail)):
        raise ValueError("Invalid independent guide publication")
    return True


def _guide_files(files, entry):
    """Bind a guide's optional card index and WebPs to the registered pair of builds."""
    key = entry["id"]
    manifest = entry.get("mod_items_manifest")
    root = entry.get("images_root")
    pin = entry.get("mod_items_sha256")
    if manifest is None and root is None and pin is None:
        return False
    if not isinstance(manifest, str) or not _is_digest(pin):
        raise ValueError("Missing guide card manifest or digest")
    cards = files.pinned_metadata(manifest, pin, 128 * 1024 * 1024)
    if (not isinstance(cards, dict) or cards.get("format") != "mod-items-v1" or cards.get("dataset") != key
            or cards.get("edition") != entry["version"] or not isinstance(cards.get("items"), dict)
            or any(cards.get(field) != entry[field] for field in ("rag_build_id", "detail_build_id"))):
        raise ValueError("Invalid guide card identity")
    images = cards.get("images_sha256")
    if root is None and images is None:
        return False
    if not isinstance(root, str) or not _is_digest(images):
        raise ValueError("Missing guide images or digest")
    data = files.pinned_metadata(PurePosixPath(root) / "manifest.json", images, 32 * 1024 * 1024)
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or data.get("rag_build_id") != entry["rag_build_id"]
            or data.get("detail_build_ids") != [entry["detail_build_id"]]
            or not re.fullmatch(r"ei-[a-f0-9]{16}", str(data.get("asset_version")))
            or not isinstance(data.get("entries"), dict) or not data["entries"]):
        raise ValueError("Invalid guide image manifest")
    version = data["asset_version"]
    for entity, variants in data["entries"].items():
        if (entity not in cards["items"] or not re.fullmatch(r"er:[a-z_]+:" + re.escape(key) + r"-[a-z0-9-]+", entity)
                or not isinstance(variants, dict)):
            raise ValueError("Invalid guide image owner")
        for role, folder in (("detail", "detail"), ("thumbnail", "thumb")):
            variant = variants.get(role)
            prefix = "/media/entry-images/" + version + "/" + folder + "/"
            if not isinstance(variant, dict) or not re.fullmatch(prefix + r"[0-9]+[.]webp", str(variant.get("url"))):
                raise ValueError("Invalid guide image location")
            files.file(PurePosixPath(root) / version / folder / variant["url"].split("/")[-1])
    return True


def release_assets(container, selected=None):
    """Freeze registry and enabled feature inputs without copying model or database files."""
    env = dict(item.split("=", 1) for item in container["Config"].get("Env", []))
    files = _ReleaseFiles(container)
    if env.get("ELDEN_RAG_RELEASE_MANIFEST"):
        files.bundle(env["ELDEN_RAG_RELEASE_MANIFEST"])
    datasets = {"eldenring"}
    guides = set()
    illustrated = set()
    if env.get("ELDEN_RAG_DATASETS_CONFIG"):
        registry = files.metadata(env["ELDEN_RAG_DATASETS_CONFIG"])
        for entry in registry["datasets"]:
            key = entry.get("id")
            if not isinstance(key, str) or key in datasets:
                raise ValueError("Invalid or duplicate dataset identifier")
            datasets.add(key)
            if is_guide(key, entry.get("publication"), entry.get("version"),
                        entry.get("rag_build_id"), entry.get("detail_build_id")):
                if (registry.get("schema_version") != 2 or entry.get("require_hybrid", True) is not True
                        or entry.get("image_mapping_manifest") is not None
                        or "overlay_base" in entry or entry.get("overlay") or entry.get("overlay_isolated")
                        or entry.get("isolate_overlay_failure") or entry.get("baseline") is not None):
                    raise ValueError("Expected an independent guide")
                if _guide_files(files, entry):
                    illustrated.add(key)
                guides.add(key)
    requested = {
        "visual_search": bool(env.get("ELDEN_RAG_VISUAL_ENCODER_ROOT")),
        "similar_icons": bool(env.get("ELDEN_RAG_ICON_ROOT")),
        "icon_search": bool(env.get("ELDEN_RAG_ICON_GALLERY_ROOT")),
        "dataset_comparison": bool(env.get("ELDEN_RAG_COMPARISON_ROOT")),
    }
    if (bool(env.get("ELDEN_RAG_VISUAL_ROOT")) != (requested["visual_search"] or requested["similar_icons"])
            or ("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256" in env and not requested["visual_search"])
            or (requested["icon_search"] and not requested["similar_icons"])
            or bool(env.get("ELDEN_RAG_COMPARISON_SHA256")) != requested["dataset_comparison"]):
        raise ValueError("Incomplete optional feature configuration")
    if selected is None:
        selected = {key: requested for key in datasets - guides}
        for key in illustrated:
            selected[key] = {**requested, "dataset_comparison": False}
    if any(any(caps.get(name) for caps in selected.values()) != enabled for name, enabled in requested.items()):
        raise ValueError("Mounted capabilities differ from the selected feature configuration")
    for key, caps in sorted(selected.items()):
        if key.endswith("-guide") and (key not in guides or caps.get("dataset_comparison")
                                      or (key not in illustrated and any(caps.get(name) for name in requested))):
            raise ValueError("Invalid independent guide capabilities")
        if caps.get("icon_search") and not caps.get("similar_icons"):
            raise ValueError("Upload requires the matching icon index")
        if caps.get("visual_search") or caps.get("similar_icons"):
            if key not in datasets:
                raise ValueError("Unregistered visual dataset")
            _visual_files(files, env, key, caps)
    if requested["dataset_comparison"]:
        root = PurePosixPath(env["ELDEN_RAG_COMPARISON_ROOT"])
        metadata = files.metadata(root / "manifest.json", env["ELDEN_RAG_COMPARISON_SHA256"])
        files.file(root / "comparisons.sqlite3", metadata["database_sha256"])
    _search_files(files, env)
    return files.assets


def freeze(snapshot, compose, container, selected=None):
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
    verify_mounts(service.get("volumes", []), container)
    verify_host_config(service, container)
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
    runtime = {key: service.get(key) for key in (
        "command", "environment", "network_mode", "ports", "mem_limit", "memswap_limit", "mem_swappiness",
    )}
    runtime["binds"] = sorted((v["target"], v["source"], v.get("read_only", False)) for v in volumes
                              if v["type"] == "bind" and v["target"] != "/app/config/rag")
    identity = {"image": container["Image"], "config": config_hashes, "data": pointers,
                "runtime_sha256": fingerprint(runtime)}
    assets = release_assets(container, selected)
    if assets:
        identity["release_assets"] = assets
    record = {"project": project, "identity": identity, "fingerprint": fingerprint(identity),
              "revision": container["Config"]["Labels"].get("org.opencontainers.image.revision", "unknown")}
    write_json(snapshot / "compose.json", escape_compose(compose))
    record["compose_sha256"] = digest(snapshot / "compose.json")
    write_json(snapshot / "release.json", record)
    return record


def capture(root, image_repository="elden-rag", selected=None):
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
    record = freeze(snapshot, compose, container, selected)
    # Keep the image reachable even when the mutable application tag moves.
    command("docker", "image", "tag", record["identity"]["image"], image_repository + ":" + snapshot.name)
    return snapshot


def validate_snapshot(snapshot):
    record = json.loads((snapshot / "release.json").read_text())
    if fingerprint(record["identity"]) != record["fingerprint"]:
        raise ValueError("Rollback identity integrity check failed")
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
    service = json.loads((snapshot / "compose.json").read_text())["services"]["elden-rag"]
    prefix = ["docker", "compose", "-p", record["project"], "-f", str(snapshot / "compose.json")]
    command(*(prefix + ["up", "-d", "--no-build", "--remove-orphans"]))
    for _ in range(70):
        cid = command(*(prefix + ["ps", "-q", "elden-rag"]))
        if cid:
            state = json.loads(command("docker", "inspect", cid))[0]
            if state["State"].get("Health", {}).get("Status") == "healthy":
                if state["Image"] != record["identity"]["image"]:
                    raise ValueError("Rollback started an unexpected image")
                verify_selection(service, state)
                write_json(snapshot.parent / "current-release.json", {"snapshot": str(snapshot), **record})
                return
        time.sleep(3)
    raise RuntimeError("Rollback did not become healthy")


def accept(root, previous, revision, image_repository="elden-rag", selected=None):
    current = capture(root, image_repository) if selected is None else capture(root, image_repository, selected)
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
