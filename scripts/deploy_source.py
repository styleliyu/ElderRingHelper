"""Deploy a source-only image while preserving the live private runtime (Python 3.6+)."""
import argparse
import datetime
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

import deployment_state as state


BASE = "http://127.0.0.1:18081"
_MEDIA_FEATURES = ("visual_search", "similar_icons", "icon_search")
_NAME_ONLY_GUIDES = {
    "age-of-night-guide": "1.5.0-guide-2026-12-26.4",
    "erte-guide": "erte-notes-2026-12-26.4",
    "golden-age-guide": "guide-2026-12-26.3",
}


class _ActivationFailure(RuntimeError):
    reasons = {
        "startup_exit": "New application exited during startup",
        "homepage_timeout": "New application did not serve its homepage within 180 seconds",
        "healthcheck_failed": "New application failed its Docker healthcheck",
        "healthcheck_timeout": "Docker healthcheck timeout",
    }

    def __init__(self, code):
        super().__init__(self.reasons[code])
        self.code = code


def request(path, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.loads(response.read().decode("utf-8"))


def _guide_policies(rows):
    """A text-only release must identify every mounted guide and no other dataset."""
    if not any("media_policy" in row for row in rows):
        return {}
    policies, seen = {}, set()
    for row in rows:
        dataset = row["id"]
        if not isinstance(dataset, str) or dataset in seen or type(row.get("available")) is not bool:
            raise ValueError("Invalid dataset in public guide listing")
        seen.add(dataset)
        guide = dataset.endswith("-guide")
        capabilities = row.get("capabilities") or {}
        sources = capabilities.get("indexed_icon_sources", [])
        if (not isinstance(sources, list) or (guide and "indexed_icon_sources" in capabilities)
                or any(not isinstance(key, str) or key.endswith("-guide") for key in sources)):
            raise ValueError("Public index advertises guide images")
        if not guide:
            if "media_policy" in row:
                raise ValueError("Unexpected guide media policy: " + dataset)
            continue
        if any(key in capabilities for key in _MEDIA_FEATURES):
            raise ValueError("Public guide advertises media: " + dataset)
        for field in ("catalog_summary", "mod_collection"):
            if field in row:
                count = row[field].get("illustrated", 0)
                if type(count) is not int or count != 0:
                    raise ValueError("Public guide advertises illustrations: " + dataset)
        if row["available"] is False and "media_policy" not in row:
            continue
        policy = row.get("media_policy")
        mounted = policy.get("mounted") if isinstance(policy, dict) else None
        if (not row["available"] or not isinstance(mounted, dict)
                or set(policy) != {"mode", "mounted"} or policy["mode"] != "guide_text_only_v1"
                or set(mounted) != set(_MEDIA_FEATURES) or any(type(v) is not bool for v in mounted.values())
                or (mounted["icon_search"] and not mounted["similar_icons"])):
            raise ValueError("Invalid public guide media policy: " + dataset)
        policies[dataset] = policy
    return policies


def _restricted_guides(rows):
    result = set()
    for row in rows:
        caps = row.get("capabilities") or {}
        if "catalog_names_only" not in caps:
            continue
        name = row["id"]
        if (name not in _NAME_ONLY_GUIDES or row.get("version") != _NAME_ONLY_GUIDES[name]
                or caps["catalog_names_only"] is not True or caps.get("hybrid") is not False
                or "media_policy" not in row or "mod_collection" in row):
            raise ValueError("Invalid names-only guide policy")
        result.add(name)
    return result


def runtime_contract():
    """Read only runtime identity, selected features and data bindings."""
    datasets = request("/v1/datasets")
    policies = _guide_policies(datasets["datasets"])
    restricted = _restricted_guides(datasets["datasets"])
    if policies:
        full = request("/v1/datasets?include_unavailable=true")["datasets"]
        if _guide_policies(full) != policies or _restricted_guides(full) != restricted:
            raise ValueError("Guide policies disagree between dataset listings")
    available = [item for item in datasets["datasets"] if item["available"]]
    if not any(item["id"] == "eldenring" for item in available):
        raise ValueError("The default dataset is unavailable")
    result = {}
    for item in sorted(available, key=lambda entry: entry["id"]):
        dataset = item["id"]
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", dataset) or dataset in result:
            raise ValueError("Invalid or duplicate dataset identifier")
        prefix = "" if dataset == "eldenring" else "/datasets/" + dataset
        health = request(prefix + "/v1/health")
        diagnostics = request(prefix + "/v1/diagnostics")
        if health["status"] != "ready" or health["profile"] != "local-full" or health.get("degraded_reason"):
            raise ValueError("Dataset is not ready without degradation: " + dataset)
        detail = diagnostics.get("detail") or {}
        if detail.get("status", "ready") != "ready" or not detail.get("build_id") or not health.get("build_id"):
            raise ValueError("Dataset has no ready RAG and detail binding")
        capabilities = item.get("capabilities") or {}
        features = {key: capabilities.get(key, False) for key in _MEDIA_FEATURES + ("dataset_comparison",)}
        if dataset in policies:
            # The snapshot and asset verifier need the actual mounts, including hidden indexes.
            features.update(policies[dataset]["mounted"])
        answering_ui = (diagnostics.get("answering") or {}).get("ui_enabled", False)
        if any(type(value) is not bool for value in [answering_ui, *features.values()]):
            raise ValueError("Invalid dataset feature status")
        publication = {key: item.get(key) for key in ("version", "release", "baseline", "scope")}
        if state.is_guide(dataset, dict(item, identity=item.get("release")), item.get("version"),
                          health["build_id"], detail["build_id"]):
            if (item.get("api_prefix") != prefix or features["dataset_comparison"]
                    or (features["icon_search"] and not features["similar_icons"])
                    or not all(capabilities.get(k) is True for k in ("detail", "catalog"))
                    or (health["retrieval_profile"] != "hybrid" if dataset in restricted
                        else capabilities.get("hybrid") is not True)):
                raise ValueError("Invalid independent guide capabilities")
            publication["languages"] = item["languages"]
        result[dataset] = {
            "rag": health["build_id"], "detail": detail["build_id"],
            "retrieval": health["retrieval_profile"], "backend": health.get("backend"),
            "answering": health.get("answering_status"), "capabilities": diagnostics["capabilities"],
            "answering_ui": answering_ui, "features": features,
            "publication": publication,
        }
        if dataset in policies:
            result[dataset]["media_policy"] = policies[dataset]
        if dataset in restricted:
            result[dataset]["catalog_names_only"] = True
        if "mcp_http_policy" in diagnostics:
            policy = diagnostics["mcp_http_policy"]
            caps = diagnostics["capabilities"]
            if (policy != "public_split_mounted_v1" or detail.get("status") != "ready"
                    or caps.get("detail") is not True or caps.get("mcp_enabled") is not True
                    or caps.get("mcp_http") is not False):
                raise ValueError("Invalid public MCP HTTP policy")
            result[dataset]["mcp_http_policy"] = policy
    return result


def _check_transition(before, after):
    # Accept the initial public projection only. No later loss of policy or mount is allowed.
    comparable = {key: dict(binding) for key, binding in after.items()}
    for key, binding in comparable.items():
        # Legacy diagnostics reported the mount. Only its first public restriction
        # can be compared with the old value. Keep the request permission thereafter.
        previous = before.get(key, {})
        if (binding.get("mcp_http_policy") == "public_split_mounted_v1"
                and "mcp_http_policy" not in previous
                and previous.get("capabilities", {}).get("mcp_http") is True
                and binding["capabilities"].get("mcp_http") is False):
            binding.pop("mcp_http_policy")
            binding["capabilities"] = dict(binding["capabilities"], mcp_http=True)
        if key in _NAME_ONLY_GUIDES and "media_policy" in binding:
            if binding.get("catalog_names_only") is not True:
                raise ValueError("Restricted guide lost its names-only policy: " + key)
            if "catalog_names_only" not in before.get(key, {}):
                binding.pop("catalog_names_only")
        elif "catalog_names_only" in binding:
            raise ValueError("Unexpected names-only policy: " + key)
        if key.endswith("-guide") and "media_policy" not in before.get(key, {}):
            binding.pop("media_policy", None)
    if comparable != before:
        raise ValueError("Source deployment changed the selected datasets or runtime capabilities")


def current_container(prefix):
    cid = state.command(*(prefix + ["ps", "-q", "elden-rag"]))
    if not cid or "\n" in cid:
        raise ValueError("Expected exactly one running application container")
    return json.loads(state.command("docker", "inspect", cid))[0]


def compose_for_image(snapshot, image):
    # capture() already froze the actual command, all environment variables,
    # read-only private mounts, writable inboxes, config and data pointers.
    compose = json.loads((snapshot / "compose.json").read_text(encoding="utf-8"))
    compose["services"]["elden-rag"]["image"] = image
    return compose


def runtime_signature(image):
    code = (
        "import importlib.metadata as m,json,sys; "
        "print(json.dumps({'python':sys.version,'packages':"
        "{d.metadata['Name']:d.version for d in m.distributions()}},sort_keys=True))"
    )
    return json.loads(state.command("docker", "run", "--rm", "--network", "none", "--entrypoint", "python", image, "-c", code))


def source_layer(root, artifact_image, runtime_image, revision):
    """Keep the accepted OS/Python runtime; take only source and Web assets."""
    if runtime_signature(artifact_image) != runtime_signature(runtime_image):
        raise ValueError("Runtime dependencies changed; a separate runtime upgrade is required")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    context = Path(tempfile.mkdtemp(prefix="source-layer-" + revision[:12] + "-", dir=str(root)))
    copy_artifact_sources(artifact_image, context)
    return build_source_layer(context, runtime_image, revision)


def copy_artifact_sources(artifact_image, context):
    source = state.command("docker", "create", artifact_image)
    try:
        state.command("docker", "cp", source + ":/app/src", str(context / "src"))
        state.command("docker", "cp", source + ":/app/web/dist", str(context / "dist"))
    finally:
        state.command("docker", "rm", source)


def pack_source_bundle(artifact_image, revision, destination):
    with tempfile.TemporaryDirectory(prefix="elder-rag-source-") as directory:
        context = Path(directory)
        copy_artifact_sources(artifact_image, context)
        manifest = {"revision": revision, "runtime": runtime_signature(artifact_image)}
        (context / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        with tarfile.open(str(destination), "w:gz") as archive:
            for name in ("manifest.json", "src", "dist"):
                archive.add(str(context / name), arcname=name)


def source_bundle_layer(root, bundle, runtime_image, revision):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="source-bundle-") as directory:
        staging = Path(directory)
        with tarfile.open(str(bundle), "r:gz") as archive:
            members = archive.getmembers()
            names = set()
            for member in members:
                relative = PurePosixPath(member.name)
                if (
                    not relative.parts or relative.is_absolute() or ".." in relative.parts
                    or "\\" in member.name or ":" in member.name or relative in names
                    or relative.parts[0] not in ("manifest.json", "src", "dist")
                    or (relative.parts[0] == "manifest.json" and (len(relative.parts) != 1 or not member.isfile()))
                    or not (member.isfile() or member.isdir())
                ):
                    raise ValueError("Unexpected path or file type in source bundle")
                names.add(relative)
            manifest_stream = archive.extractfile("manifest.json")
            with manifest_stream:
                manifest = json.load(manifest_stream)
            if manifest["revision"] != revision:
                raise ValueError("Source bundle revision differs from the requested source commit")
            if manifest["runtime"] != runtime_signature(runtime_image):
                raise ValueError("Runtime dependencies changed; a separate runtime upgrade is required")
            for member in members:
                destination = staging.joinpath(*PurePosixPath(member.name).parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                if member.isdir():
                    destination.mkdir(exist_ok=True)
                else:
                    with archive.extractfile(member) as source, destination.open("xb") as target:
                        shutil.copyfileobj(source, target)
        context = Path(tempfile.mkdtemp(prefix="source-layer-" + revision[:12] + "-", dir=str(root)))
        for name in ("src", "dist"):
            shutil.move(str(staging / name), str(context / name))
    return build_source_layer(context, runtime_image, revision)


def build_source_layer(context, runtime_image, revision):
    if not (context / "src/elden_rag/interfaces/cli.py").is_file() or not (context / "dist/index.html").is_file():
        raise ValueError("Source image does not contain the application and built Web assets")
    base = "elden-rag:runtime-" + runtime_image.split(":")[-1][:12]
    state.command("docker", "image", "tag", runtime_image, base)
    dockerfile = (
        "FROM " + base + "\nUSER root\nRUN rm -rf /app/src /app/web/dist\n"
        "COPY --chown=app:app src/ /app/src/\nCOPY --chown=app:app dist/ /app/web/dist/\n"
        "USER app\nLABEL org.opencontainers.image.revision=" + revision + "\n"
    )
    (context / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    tag = "elden-rag:source-layer-" + revision
    with (context / "build.log").open("wb") as log:
        result = subprocess.call(["docker", "build", "--network", "none", "-t", tag, str(context)], stdout=log, stderr=subprocess.STDOUT)
    if result:
        raise RuntimeError("Source-layer build failed; see " + str(context / "build.log"))
    return json.loads(state.command("docker", "image", "inspect", tag))[0]["Id"]


def _check_listener(container, service):
    command = container["Config"]["Cmd"]
    if (not isinstance(command, list) or state.escape_compose(command) != service["command"]
            or any(arg.split("=", 1)[0] == "--workers" for arg in command)):
        raise ValueError("Runtime command changed or uses multiple workers")
    ports = {key: values for key, values in (container["NetworkSettings"]["Ports"] or {}).items() if values}
    host = container.get("HostConfig", {}).get("NetworkMode") == "host"
    if host != (service.get("network_mode") == "host"):
        raise ValueError("Unexpected network mode")
    if not host:
        if ports != {"8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "18081"}]}:
            raise ValueError("Application must remain loopback-only")
        return
    if (ports or container["Config"].get("Entrypoint")
            or command[:4] != ["python", "-m", "elden_rag.interfaces.cli", "serve"]):
        raise ValueError("Cannot verify host network listener")
    for name, expected in (("--host", "127.0.0.1"), ("--port", "18081")):
        values = []
        for index, arg in enumerate(command):
            if arg == name:
                values.append(command[index + 1] if index + 1 < len(command) else None)
            elif arg.startswith(name + "="):
                values.append(arg.split("=", 1)[1])
        if values != [expected]:
            raise ValueError("Application must remain loopback-only")


def check_runtime(container, compose, image, revision):
    service = compose["services"]["elden-rag"]
    if container["Image"] != image or container["Config"]["Labels"].get("org.opencontainers.image.revision") != revision:
        raise ValueError("Running image does not match the requested source revision")
    _check_listener(container, service)
    state.verify_selection(service, container)


def _docker_timestamp(stamp):
    # Docker uses RFC3339 nanoseconds. Python 3.6 accepts microseconds and ±HHMM.
    stamp = re.sub(r"(\.\d{6})\d+", r"\1", stamp)
    stamp = re.sub(r"(\+|-)(\d\d):(\d\d)$", r"\1\2\3", stamp.replace("Z", "+0000"))
    pattern = "%Y-%m-%dT%H:%M:%S.%f%z" if "." in stamp else "%Y-%m-%dT%H:%M:%S%z"
    return datetime.datetime.strptime(stamp, pattern).timestamp()


def wait_for_ui(prefix, started):
    deadline = time.monotonic() + 180
    container = current_container(prefix)
    if container["State"]["Status"] in ("exited", "dead"):
        raise _ActivationFailure("startup_exit")
    # Repeated Docker CLI launches compete with cold model/index reads on
    # the small host. Keep the container identity and poll the actual HTTP
    # endpoint; inspect process state only periodically while it is starting.
    next_state_check = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(BASE + "/ui/", timeout=1) as response:
                if response.status == 200:
                    first_ui = time.time()
                    process_started = _docker_timestamp(container["State"]["StartedAt"])
                    return {"compose_up_to_ui_ms": round((time.monotonic() - started) * 1000, 1),
                            "container_started_to_ui_ms": round((first_ui - process_started) * 1000, 1)}
        except (OSError, urllib.error.URLError):
            pass
        if time.monotonic() >= next_state_check:
            container = json.loads(state.command("docker", "inspect", container["Id"]))[0]
            if container["State"]["Status"] in ("exited", "dead"):
                raise _ActivationFailure("startup_exit")
            next_state_check = time.monotonic() + 10
        time.sleep(1)
    raise _ActivationFailure("homepage_timeout")


def _last_probe_end(health):
    log = health.get("Log")
    if not isinstance(log, list) or not log or not isinstance(log[-1], dict):
        return None
    try:
        return _docker_timestamp(log[-1].get("End", ""))
    except (TypeError, ValueError, OverflowError):
        return None


def _wait_for_health(prefix, ready_at):
    deadline = time.monotonic() + 100
    waiting_for_probe = False
    while time.monotonic() < deadline:
        container = current_container(prefix)
        if container["State"].get("Status") in ("exited", "dead", "restarting"):
            raise _ActivationFailure("startup_exit")
        health = container["State"].get("Health", {})
        if health.get("Status") == "healthy":
            if waiting_for_probe:
                end = _last_probe_end(health)
                if end is None or end < ready_at:
                    raise _ActivationFailure("healthcheck_failed")
            return container
        if health.get("Status") == "unhealthy":
            # A cold-start failure may remain visible until Docker's next scheduled probe.
            end = _last_probe_end(health)
            if end is None or end >= ready_at:
                raise _ActivationFailure("healthcheck_failed")
            waiting_for_probe = True
        time.sleep(1)
    raise _ActivationFailure("healthcheck_timeout")


def _guide_image(dataset, image):
    if image is None:
        return None
    if not isinstance(image, dict) or image.get("alternatives"):
        raise ValueError("Invalid guide image")
    identity = None
    for name, directory in (("thumbnail", "thumb"), ("detail", "detail")):
        variant = image.get(name)
        if (not isinstance(variant, dict) or any(type(variant.get(k)) is not int or variant[k] <= 0
                                                 for k in ("width", "height"))):
            raise ValueError("Invalid guide image dimensions")
        prefix = "/datasets/" + re.escape(dataset) + "/media/entry-images/"
        match = re.fullmatch(prefix + r"(ei-[a-f0-9]{16})/" + directory + r"/([0-9]+)[.]webp",
                             str(variant.get("url")))
        if not match or (identity is not None and identity != match.groups()):
            raise ValueError("Invalid guide image pair")
        identity = match.groups()
    return image


def _check_text_only(value):
    # Check the whole page, including secondary hits, weak results and filtered siblings.
    if isinstance(value, dict):
        if value.get("image") is not None or value.get("image_url") is not None:
            raise ValueError("Public guide returned an image")
        for child in value.values():
            _check_text_only(child)
    elif isinstance(value, list):
        for child in value:
            _check_text_only(child)


def _guide_sample(dataset, binding, catalog, expected=None):
    """Bind a probe to one actual guide entry without recording its content."""
    items, total = catalog.get("items"), catalog.get("total")
    if (catalog.get("dataset_id", dataset) != dataset or catalog.get("build_id") != binding["detail"]
            or type(total) is not int or total < 1 or catalog.get("mod_diff_applicable")
            or not isinstance(items, list) or not all(isinstance(item, dict) for item in items)):
        raise ValueError("Invalid guide catalog: " + dataset)
    if "media_policy" in binding:
        _check_text_only(catalog)
        if type(catalog.get("illustrated", 0)) is not int or catalog.get("illustrated", 0) != 0:
            raise ValueError("Public guide catalog claims illustrations: " + dataset)
    if expected is not None:
        items = [item for item in items if item.get("id") == expected]
    if len(items) != 1:
        raise ValueError("Missing or ambiguous guide catalog entry: " + dataset)
    item = items[0]
    entity = item.get("id")
    match = isinstance(entity, str) and re.fullmatch(
        r"er:([a-z_]+):" + re.escape(dataset) + r"-([a-z0-9]+(?:-[a-z0-9]+)*)", entity)
    if (not match or len(match.group(2)) > 80
            or item.get("type") != ("other_npc" if match.group(1) == "npc" else match.group(1))
            or any(not isinstance(item.get(k), str) or not item[k].strip() for k in ("name", "name_en"))):
        raise ValueError("Invalid guide catalog entry: " + dataset)
    return total, entity, match.group(1), item["name"], item["name_en"], _guide_image(dataset, item.get("image"))


def _guide_requests(dataset, binding, previous, probe):
    sample = _guide_sample(dataset, binding, probe("catalog", "/v1/catalog", {"limit": 1}))
    if sample[0] != previous[0]:
        raise ValueError("Source deployment changed the guide total: " + dataset)
    if sample[1] != previous[1]:
        # A source-only upgrade may change the default sort. Recheck the reference row by name.
        filtered = probe("catalog-name", "/v1/catalog", {"query": previous[3], "limit": 5})
        sample = _guide_sample(dataset, binding, filtered, expected=previous[1])
    if sample[1:5] != previous[1:5] or ("media_policy" not in binding and sample[5] != previous[5]):
        raise ValueError("Source deployment changed the guide catalog: " + dataset)
    _, entity, kind, zh, en, image = sample
    search = probe("name", "/v1/search", {"query": zh, "limit_per_group": 5})
    if "media_policy" in binding:
        _check_text_only(search)
    ordered = search.get("ordered_result_ids")
    if (search.get("dataset_id", dataset) != dataset or search.get("build_id") != binding["rag"]
            or search.get("degraded_reason") or search.get("status") not in ("ok", "ambiguous")
            or not isinstance(ordered, list) or entity not in ordered[:3]
            or not any(hit.get("entity_id") == entity and hit.get("entity_type") == kind
                       and hit.get("image") == image
                       and ("media_policy" not in binding or (hit.get("display_name") == zh and hit.get("name_en") == en))
                       for group in search.get("groups", []) for hit in group.get("results", []))):
        raise ValueError("First guide search failed or degraded: " + dataset)
    detail = probe("detail", "/v1/entries/" + entity + "/detail", None)
    return _guide_content(dataset, binding, sample, detail)


def _guide_sources(section, public):
    sources = {}
    for ref in section.get("source_refs") or []:
        if not isinstance(ref, dict):
            raise ValueError("Invalid guide source")
        url, revision = ref.get("url"), ref.get("revision")
        valid_revision = isinstance(revision, str) and revision.strip()
        if (not isinstance(url, str) or not re.fullmatch(r"https://[^/\s?#]+(?:[/?#]\S*)?", url)
                or "revision" not in ref or not (valid_revision or public and revision is None)):
            raise ValueError("Invalid guide source or revision")
        sources.setdefault(url, set()).add(revision)
    if not sources or (public and any(len(values) != 1 for values in sources.values())):
        raise ValueError("Missing or ambiguous guide sources")
    return sources


def _guide_source_text(text, layout):
    """Restore the importer's field terminators only at verified UTF-16 row ends."""
    if not isinstance(layout, dict) or set(layout) != {"intro_end", "note_ends", "rows"}:
        raise ValueError("Invalid guide layout")
    raw = text.encode("utf-16-le")
    end = layout["intro_end"]
    if (type(end) is not int or not 0 < end <= len(raw) // 2
            or not isinstance(layout["note_ends"], list) or not isinstance(layout["rows"], list)):
        raise ValueError("Invalid guide introduction")
    def space(offset):
        return raw[2 * offset:2 * offset + 2] == b" \x00"
    for note in layout["note_ends"]:
        if type(note) is not int or not end + 1 < note <= len(raw) // 2 or not space(end):
            raise ValueError("Invalid guide paragraph")
        end = note
    parts = [raw[:2 * end]]
    for row in layout["rows"]:
        if not isinstance(row, list) or len(row) != 3 or any(type(i) is not int for i in row):
            raise ValueError("Invalid guide field offsets")
        start, split, stop = row
        if (start != end + 1 or not start < split < stop - 1 or stop > len(raw) // 2
                or not space(end) or not space(split)):
            raise ValueError("Invalid guide field")
        parts.append(raw[2 * end:2 * stop] + b".\x00")
        end = stop
    if end * 2 != len(raw):
        raise ValueError("Incomplete guide text")
    return b"".join(parts).decode("utf-16-le")


def _guide_content(dataset, binding, sample, detail):
    """Compare the same article in memory only. Do not put text or URLs in release reports."""
    _, entity, kind, zh, en, image = sample
    public = "media_policy" in binding
    if public:
        _check_text_only(detail)
    entry = detail.get("entry") or {}
    sections = {row["kind"]: row for row in detail.get("sections") or []}
    if (detail.get("dataset_id", dataset) != dataset or detail.get("build_id") != binding["detail"]
            or detail.get("image") != image or entry.get("subcategory") != "mod_guide"
            or entry.get("entity_id") != entity or entry.get("entity_type") != kind
            or entry.get("name_zh") != zh or entry.get("name_en") != en
            or "dataset_diff" in sections):
        raise ValueError("Invalid guide detail: " + dataset)
    overview = sections.get("overview") or {}
    if binding.get("catalog_names_only") is True:
        if (dataset not in _NAME_ONLY_GUIDES or not public or image is not None
                or entry.get("description") is not None or entry.get("aliases")
                or detail.get("guide_links") or detail.get("mod_item") or detail.get("guide_layout")
                or len(detail.get("sections") or []) != 1
                or overview.get("availability") != "restricted_by_profile" or overview.get("data") is not None
                or overview.get("source_refs") or overview.get("reason")
                or any(value for key, value in (detail.get("links") or {}).items() if key != "self")):
            raise ValueError("Names-only guide disclosed restricted content: " + dataset)
        return None
    if not isinstance(entry.get("description"), str) or not entry["description"].strip():
        raise ValueError("Missing guide description: " + dataset)
    sources = _guide_sources(overview, public)
    evidence = sections.get("evidence") or {}
    items = (evidence.get("data") or {}).get("items") or []
    english = [item for item in items if item.get("language") == "en" and item.get("owner_entity_id") == entity]
    if len(english) != 1 or not isinstance(english[0].get("text"), str) or not english[0]["text"].strip():
        raise ValueError("Missing guide source or translation: " + dataset)
    description = entry["description"].strip()
    translation = english[0]["text"].strip()
    for section in (evidence, english[0]):
        if (public or "source_refs" in section) and sources != _guide_sources(section, public):
            raise ValueError("Inconsistent bilingual guide sources: " + dataset)
    if public and (len(items) != 1 or len(sections) != len(detail["sections"])
                   or (overview.get("data") or {}).get("description") != description):
        raise ValueError("Inconsistent public guide text: " + dataset)
    if not public:
        # Legacy chunks may include the entry title before the translated overview.
        head, _, body = translation.partition("\n\n")
        if body.strip() and head.strip().casefold() == en.strip().casefold():
            translation = body.strip()
    if "guide_layout" in detail:
        layout = detail["guide_layout"]
        if not isinstance(layout, dict) or set(layout) != {"zh", "en"}:
            raise ValueError("Missing bilingual guide layout")
        description = _guide_source_text(description, layout["zh"])
        translation = _guide_source_text(translation, layout["en"])
    if dataset == "clever-guide":
        # Mirror guide_display_text for the renamed label. Preserve all values.
        description = re.sub(r" 同版参数表 (?=\d+(?:\.\d+)+ · 仅限(?:能力需求与)?重量\.(?: |$))", " 核对范围 ", description)
        translation = re.sub(
            r" Same-release parameters (?=\d+(?:\.\d+)+ · (?:Weight|Requirements and weight) only\.(?: |$))",
            " Checked fields ", translation,
        )
    return description, translation, sources


def _check_guide_content(previous, current, public):
    description, translation, sources = previous
    if public:
        # The reader cites a URL only once and omits the revision for a multi-revision page.
        sources = {url: refs if len(refs) == 1 else {None} for url, refs in sources.items()}
    if (description, translation, sources) != current:
        raise ValueError("Source deployment changed guide content or citations")


def first_requests(datasets, guide_samples=None, guide_content=None):
    guide_samples = guide_samples or {}
    if {key for key in datasets if key.endswith("-guide")} != set(guide_samples):
        raise ValueError("Missing or unexpected guide samples")
    result = []
    restricted = any(row.get("catalog_names_only") is True for row in datasets.values())
    for dataset in sorted(datasets):
        prefix = "" if dataset == "eldenring" else "/datasets/" + dataset

        def probe(name, path, body):
            start = time.monotonic()
            value = request(prefix + path, body)
            result.append({"dataset": dataset, "kind": name, "ms": round((time.monotonic() - start) * 1000, 1)})
            return value

        if dataset in guide_samples:
            current = _guide_requests(dataset, datasets[dataset], guide_samples[dataset], probe)
            if datasets[dataset].get("catalog_names_only"):
                if current is not None:
                    raise ValueError("Unexpected guide content: " + dataset)
            elif guide_content is not None:
                _check_guide_content(guide_content[dataset], current, "media_policy" in datasets[dataset])
            continue
        for name, path, body in (
            ("catalog", "/v1/catalog", {"limit": 5}),
            ("name", "/v1/search", {"query": "石剑钥匙", "limit_per_group": 5}),
            ("description", "/v1/search", {"query": "给半神的衣装重新裁剪用的金色针", "limit_per_group": 5}),
        ):
            value = probe(name, path, body)
            if not path.endswith("search"):
                continue
            if value.get("degraded_reason"):
                raise ValueError("First search failed or degraded: " + dataset + "/" + name)
            if restricted and name == "description":
                if (value.get("build_id") != datasets[dataset]["rag"] or value.get("status") != "no_results"
                        or value.get("total") != 0 or value.get("ordered_result_ids") != []
                        or value.get("groups") != [] or value.get("weak_results") != [] or value.get("next_cursor")):
                    raise ValueError("Restricted body search did not stay empty: " + dataset)
            elif not value["ordered_result_ids"] or (restricted and (
                    value.get("build_id") != datasets[dataset]["rag"] or value.get("status") not in ("ok", "ambiguous")
                    or "er:goods:8000" not in value["ordered_result_ids"][:3]
                    or not any(hit.get("entity_id") == "er:goods:8000"
                               for group in value.get("groups", []) for hit in group.get("results", [])))):
                raise ValueError("First search failed or degraded: " + dataset + "/" + name)
    return result


def _selected_environment(env_file, compose_file):
    original = env_file.read_text(encoding="utf-8")
    updated, count = re.subn(r"(?m)^COMPOSE_FILE=.*$", lambda _: "COMPOSE_FILE=" + str(compose_file), original)
    if count != 1:
        raise ValueError("Expected one explicit COMPOSE_FILE in the private deployment .env")
    return updated


def select_compose(env_file, compose_file):
    updated = _selected_environment(env_file, compose_file)
    temporary = env_file.with_suffix(".deploy-tmp")
    temporary.write_text(updated, encoding="utf-8")
    temporary.chmod(0o600)
    os.replace(str(temporary), str(env_file))


def activate(root, workdir, image, revision, source_artifact=None, runtime_base=None):
    os.chdir(str(workdir))
    before = runtime_contract()
    guide_samples = {
        name: _guide_sample(name, binding, request("/datasets/" + name + "/v1/catalog", {"limit": 1}))
        for name, binding in before.items() if name.endswith("-guide")
    }
    guide_content = {
        name: _guide_content(name, before[name], sample,
                             request("/datasets/" + name + "/v1/entries/" + sample[1] + "/detail"))
        for name, sample in guide_samples.items()
    }
    previous = state.capture(root, "elden-rag", {key: entry.get("features", {}) for key, entry in before.items()})
    state.validate_snapshot(previous)
    candidate = Path(tempfile.mkdtemp(prefix="source-" + revision[:12] + "-", dir=str(root)))
    for name in ("deploy_source.py", "deployment_state.py"):
        shutil.copyfile(str(Path(__file__).with_name(name)), str(candidate / name))
    compose = compose_for_image(previous, image)
    compose_file = candidate / "compose.json"
    _selected_environment(workdir / ".env", compose_file)
    _check_listener(current_container(["docker", "compose"]), compose["services"]["elden-rag"])
    state.write_json(compose_file, compose)
    prefix = ["docker", "compose", "-p", compose["name"], "-f", str(compose_file)]
    state.command(*(prefix + ["config", "--quiet"]))
    state.write_json(candidate / "rollback-point.json", {"snapshot": str(previous)})
    switched = False
    try:
        switched = True  # Even an interrupted Compose up may replace the service.
        started = time.monotonic()
        state.command(*(prefix + ["up", "-d", "--no-build", "--remove-orphans"]))
        startup = wait_for_ui(prefix, started)
        ready_at = time.time()
        after = runtime_contract()
        _check_transition(before, after)
        timings = first_requests(after, guide_samples, guide_content)
        container = _wait_for_health(prefix, ready_at)
        check_runtime(container, compose, image, revision)
        select_compose(workdir / ".env", compose_file)
        state.accept(root, previous, revision, "elden-rag",
                     {key: entry.get("features", {}) for key, entry in after.items()})
        report = {"status": "published", "revision": revision, "image": image, "rollback": str(previous),
                  "compose": str(compose_file), "datasets": after, "startup": startup, "first_requests": timings,
                  "source_artifact": source_artifact, "runtime_base": runtime_base}
        state.write_json(candidate / "result.json", report)
        return report
    except BaseException:
        if switched:
            state.restore(previous)
            # Keep subsequent `docker compose` calls on the restored combination.
            select_compose(workdir / ".env", previous / "compose.json")
            state.write_json(candidate / "result.json", {"status": "restored", "snapshot": str(previous)})
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--image-archive", type=Path)
    choice.add_argument("--image")
    choice.add_argument("--source-bundle", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--root", type=Path, default=Path("/opt/elder-rag-private/releases"))
    parser.add_argument("--workdir", type=Path, default=Path("/opt/elder-rag"))
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        parser.error("revision must be the full source commit SHA")
    os.umask(0o077)
    image = args.image
    if args.image_archive:
        image = "elden-rag:source-" + args.revision
        state.command("docker", "load", "--input", str(args.image_archive))
    artifact = None
    if image:
        metadata = json.loads(state.command("docker", "image", "inspect", image))[0]
        if metadata["Config"].get("Labels", {}).get("org.opencontainers.image.revision") != args.revision:
            raise ValueError("Image revision differs from the requested source commit")
        artifact = metadata["Id"]
    root, workdir = args.root.resolve(), args.workdir.resolve()
    bundle = args.source_bundle.resolve() if args.source_bundle else None
    os.chdir(str(workdir))
    current = current_container(["docker", "compose"])
    if current["State"].get("Health", {}).get("Status") != "healthy":
        raise ValueError("The accepted runtime must be healthy before a source release")
    if bundle:
        image = source_bundle_layer(root, bundle, current["Image"], args.revision)
    else:
        image = source_layer(root, artifact, current["Image"], args.revision)
    report = activate(root, workdir, image, args.revision, source_artifact=artifact, runtime_base=current["Image"])
    print(json.dumps({key: report[key] for key in ("status", "revision", "startup")}))


def run():
    try:
        main()
    except Exception as exc:
        # CI output is public. Paths, arguments and Compose diagnostics stay private.
        if type(exc) is _ActivationFailure:
            code = exc.code
        elif isinstance(exc, RuntimeError):
            code = "RuntimeError"
        else:
            code = type(exc).__name__
        raise SystemExit("Source deployment failed ({}). Verify the private deployment state.".format(code)) from None


if __name__ == "__main__":
    run()
