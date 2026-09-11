from __future__ import annotations

import gzip
import hashlib
import html
import json
import os
import random
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser


BLOCK_MARKERS = (
    "restricted access",
    "请求已被站点的安全策略拦截",
    "edgeone",
    "captcha",
)
HARD_STOP_CODES = {403, 429, 567}


class CrawlerError(RuntimeError):
    """A recoverable crawler/configuration error."""


class RiskStop(CrawlerError):
    """A response that requires all network activity to stop."""


class RunLimitReached(CrawlerError):
    """The configured per-run request budget was consumed normally."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
    ) as handle:
        handle.write(payload)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_config(path: Path) -> dict[str, Any]:
    config = load_json(path, None)
    if not isinstance(config, dict):
        raise CrawlerError(f"配置不是 JSON 对象：{path}")
    required = ("source", "request_policy", "scope")
    missing = [key for key in required if key not in config]
    if missing:
        raise CrawlerError(f"配置缺少字段：{', '.join(missing)}")
    validate_api_url(config["source"]["api_url"])
    if int(config["request_policy"]["batch_size"]) not in range(1, 11):
        raise CrawlerError("batch_size 必须在 1 到 10 之间")
    if int(config["request_policy"].get("link_page_size", 20)) not in range(1, 101):
        raise CrawlerError("link_page_size 必须在 1 到 100 之间")
    if float(config["request_policy"]["delay_seconds"]) < 1.0:
        raise CrawlerError("delay_seconds 不得低于 1 秒")
    return config


def validate_api_url(url: str) -> None:
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "wiki.biligame.com"
        or parsed.path != "/eldenring/api.php"
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        raise CrawlerError(f"拒绝访问非白名单 API：{url}")


def response_has_block_marker(payload: bytes) -> bool:
    preview = payload[:200_000].decode("utf-8", errors="ignore").lower()
    return any(marker in preview for marker in BLOCK_MARKERS)


def _template_to_text(match: re.Match[str]) -> str:
    body = match.group(1)
    parts = body.split("|")[1:]
    values: list[str] = []
    for part in parts:
        value = part.split("=", 1)[-1].strip()
        lowered = value.lower()
        if not value or lowered.startswith(("http://", "https://")):
            continue
        if re.search(r"\.(?:png|jpe?g|gif|webp|svg)(?:\||$)", lowered):
            continue
        values.append(value)
    return " ".join(values)


def clean_wikitext(source: str) -> str:
    """Create searchable text while intentionally dropping media resources."""
    text = source.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(
        r"<(gallery|imagemap|timeline)\b[^>]*>.*?</\1\s*>",
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"<ref\b[^>/]*>.*?</ref\s*>", "", text, flags=re.I | re.S)
    text = re.sub(r"<ref\b[^>]*/\s*>", "", text, flags=re.I)
    text = re.sub(
        r"\[\[(?:文件|File|图像|Image):.*?\]\]",
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(
        r"\[\[(?:分类|Category):[^\]]+\]\]", "", text, flags=re.IGNORECASE
    )

    internal_link = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")
    text = internal_link.sub(lambda match: (match.group(2) or match.group(1)).strip(), text)
    text = re.sub(r"\[(?:https?://\S+)(?:\s+([^\]]+))?\]", lambda m: m.group(1) or "", text)

    for _ in range(12):
        reduced = re.sub(r"\{\{([^{}]*)\}\}", _template_to_text, text)
        if reduced == text:
            break
        text = reduced

    output_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line in {"{|", "|}", "|-"}:
            output_lines.append("")
            continue
        line = re.sub(r"^\{\|.*$", "", line)
        line = re.sub(r"^\|-.*$", "", line)
        line = re.sub(r"^[!|]+", "", line)
        line = line.replace("!!", " | ").replace("||", " | ")
        line = re.sub(r"^={1,6}\s*(.*?)\s*={1,6}$", r"\1", line)
        line = re.sub(r"^[*#;:]+\s*", "", line)
        line = re.sub(r"<br\s*/?>", "\n", line, flags=re.I)
        line = re.sub(r"<[^>]+>", "", line)
        line = re.sub(r"'{2,5}", "", line)
        line = re.sub(r"__\w+__", "", line)
        line = html.unescape(line)
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            output_lines.append(line)

    cleaned = "\n".join(output_lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def title_is_allowed(title: str, config: dict[str, Any]) -> bool:
    if title in set(config.get("excluded_titles", [])):
        return False
    return not any(title.startswith(prefix) for prefix in config.get("excluded_prefixes", []))


def content_filename(page_id: int | None, title: str) -> str:
    if page_id is not None:
        return f"{page_id}.json"
    digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:20]
    return f"title-{digest}.json"


@dataclass
class RequestPolicy:
    delay_seconds: float
    jitter_seconds: float
    timeout_seconds: int
    max_requests_per_run: int
    max_response_bytes: int


class ApiClient:
    def __init__(self, config: dict[str, Any]) -> None:
        source = config["source"]
        policy = config["request_policy"]
        self.api_url = source["api_url"]
        self.robots_url = source["robots_url"]
        self.user_agent = source["user_agent"]
        validate_api_url(self.api_url)
        self.policy = RequestPolicy(
            delay_seconds=float(policy["delay_seconds"]),
            jitter_seconds=float(policy["jitter_seconds"]),
            timeout_seconds=int(policy["timeout_seconds"]),
            max_requests_per_run=int(policy["max_requests_per_run"]),
            max_response_bytes=int(policy["max_response_bytes"]),
        )
        self.request_count = 0
        self._last_request_started = 0.0

    def _wait(self) -> None:
        target = self.policy.delay_seconds + random.uniform(0, self.policy.jitter_seconds)
        elapsed = time.monotonic() - self._last_request_started
        if self._last_request_started and elapsed < target:
            time.sleep(target - elapsed)

    def _request_bytes(self, url: str) -> bytes:
        if self.request_count >= self.policy.max_requests_per_run:
            raise RunLimitReached("达到本次运行请求上限，已保存断点")
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "wiki.biligame.com":
            raise CrawlerError(f"拒绝访问非白名单地址：{url}")
        self._wait()
        request = Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json,text/plain;q=0.9,*/*;q=0.1",
                "Accept-Encoding": "gzip",
            },
            method="GET",
        )
        self._last_request_started = time.monotonic()
        self.request_count += 1
        try:
            with urlopen(request, timeout=self.policy.timeout_seconds) as response:
                raw = response.read(self.policy.max_response_bytes + 1)
                if len(raw) > self.policy.max_response_bytes:
                    raise RiskStop("响应超过安全大小上限")
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
        except HTTPError as error:
            body = error.read(200_000)
            if error.code in HARD_STOP_CODES or response_has_block_marker(body):
                raise RiskStop(f"站点返回风险状态 HTTP {error.code}") from error
            raise CrawlerError(f"HTTP {error.code}: {error.reason}") from error
        except URLError as error:
            raise CrawlerError(f"网络错误：{error.reason}") from error
        if response_has_block_marker(raw):
            raise RiskStop("响应包含安全拦截或验证码页面")
        return raw

    def get_json(self, params: dict[str, Any]) -> dict[str, Any]:
        merged = {
            "format": "json",
            "formatversion": 2,
            "maxlag": 5,
            **params,
        }
        url = f"{self.api_url}?{urlencode(merged, doseq=True)}"
        if len(url) > 1800:
            raise CrawlerError("API URL 过长，请减小批量大小")
        raw = self._request_bytes(url)
        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise RiskStop("API 未返回有效 JSON，可能触发了防护") from error
        if "error" in result:
            code = str(result["error"].get("code", "unknown"))
            if code in {"maxlag", "readonly", "ratelimited"}:
                raise RiskStop(f"MediaWiki 要求停止：{code}")
            raise CrawlerError(f"MediaWiki API 错误：{code}")
        return result

    def get_text(self, url: str) -> str:
        return self._request_bytes(url).decode("utf-8", errors="replace")


class CrawlStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.manifest_path = root / "manifest.json"
        self.state_path = root / "state.json"
        self.raw_dir = root / "raw"
        self.cleaned_dir = root / "cleaned"
        self.policy_dir = root / "policy"

    def manifest(self) -> dict[str, Any]:
        return load_json(
            self.manifest_path,
            {
                "schema_version": 1,
                "source": "https://wiki.biligame.com/eldenring/",
                "generated_at": utc_now(),
                "pages": {},
            },
        )

    def state(self) -> dict[str, Any]:
        return load_json(
            self.state_path,
            {
                "schema_version": 1,
                "stopped": False,
                "stop_reason": None,
                "updated_at": utc_now(),
                "discovery": {},
                "requests_total": 0,
            },
        )

    def save_manifest(self, manifest: dict[str, Any]) -> None:
        manifest["generated_at"] = utc_now()
        atomic_write_json(self.manifest_path, manifest)

    def save_state(self, state: dict[str, Any]) -> None:
        state["updated_at"] = utc_now()
        atomic_write_json(self.state_path, state)

    def mark_risk_stop(self, reason: str, request_count: int) -> None:
        state = self.state()
        state["stopped"] = True
        state["stop_reason"] = reason
        state["last_run_requests"] = request_count
        state["requests_total"] = int(state.get("requests_total", 0)) + request_count
        self.save_state(state)

    def record_run_requests(self, request_count: int) -> None:
        state = self.state()
        state["last_run_requests"] = request_count
        state["requests_total"] = int(state.get("requests_total", 0)) + request_count
        self.save_state(state)

    def ensure_not_stopped(self) -> None:
        state = self.state()
        if state.get("stopped"):
            raise RiskStop(
                "采集状态已锁定："
                + str(state.get("stop_reason") or "未知原因")
                + "。确认站点恢复后使用 clear-stop 显式解除。"
            )


def ensure_robots_allowed(client: ApiClient, store: CrawlStore) -> None:
    cache_path = store.policy_dir / "robots.json"
    cache = load_json(cache_path, {})
    text = cache.get("content")
    fetched_at = cache.get("fetched_at")
    fresh = False
    if text and fetched_at:
        try:
            timestamp = datetime.fromisoformat(fetched_at)
            fresh = datetime.now(timezone.utc) - timestamp < timedelta(hours=24)
        except ValueError:
            fresh = False
    if not fresh:
        text = client.get_text(client.robots_url)
        atomic_write_json(cache_path, {"fetched_at": utc_now(), "content": text})
    parser = RobotFileParser()
    parser.set_url(client.robots_url)
    parser.parse(str(text).splitlines())
    probe_url = client.api_url + "?action=query"
    if not parser.can_fetch(client.user_agent, probe_url):
        raise RiskStop("robots.txt 不允许当前采集器访问 API")


def _add_manifest_page(
    manifest: dict[str, Any], title: str, section: str, discovered_from: str
) -> None:
    pages = manifest["pages"]
    record = pages.setdefault(
        title,
        {
            "title": title,
            "sections": [],
            "discovered_from": [],
            "status": "pending",
        },
    )
    if section not in record["sections"]:
        record["sections"].append(section)
        record["sections"].sort()
    if discovered_from not in record["discovered_from"]:
        record["discovered_from"].append(discovered_from)
        record["discovered_from"].sort()


def discover(config: dict[str, Any], store: CrawlStore, client: ApiClient) -> None:
    store.ensure_not_stopped()
    ensure_robots_allowed(client, store)
    manifest = store.manifest()
    state = store.state()
    discovery_state = state.setdefault("discovery", {})
    link_page_size = int(config["request_policy"].get("link_page_size", 20))

    for section, titles in config.get("fixed_pages", {}).items():
        for title in titles:
            if title_is_allowed(title, config):
                _add_manifest_page(manifest, title, section, "fixed_pages")
    store.save_manifest(manifest)

    for section, roots in config["scope"].items():
        for root in roots:
            root_state = discovery_state.setdefault(
                root, {"section": section, "done": False, "continue": {}}
            )
            if root_state.get("done"):
                continue
            if title_is_allowed(root, config):
                _add_manifest_page(manifest, root, section, root)
            while True:
                params: dict[str, Any] = {
                    "action": "query",
                    "prop": "links",
                    "plnamespace": 0,
                    "pllimit": link_page_size,
                    "redirects": 1,
                    "titles": root,
                }
                params.update(root_state.get("continue") or {})
                result = client.get_json(params)
                for page in result.get("query", {}).get("pages", []):
                    for link in page.get("links", []):
                        title = str(link["title"])
                        if title_is_allowed(title, config):
                            _add_manifest_page(manifest, title, section, root)
                continuation = result.get("continue")
                root_state["continue"] = continuation or {}
                store.save_manifest(manifest)
                store.save_state(state)
                if not continuation:
                    root_state["done"] = True
                    store.save_state(state)
                    break

def _chunks(values: list[str], size: int) -> Iterable[list[str]]:
    for index in range(0, len(values), size):
        yield values[index : index + size]


def _resolve_aliases(requested: list[str], result: dict[str, Any]) -> dict[str, list[str]]:
    target_for = {title: title for title in requested}
    query = result.get("query", {})
    for item in query.get("normalized", []):
        old, new = str(item["from"]), str(item["to"])
        for original, target in list(target_for.items()):
            if target == old:
                target_for[original] = new
    for item in query.get("redirects", []):
        old, new = str(item["from"]), str(item["to"])
        for original, target in list(target_for.items()):
            if target == old:
                target_for[original] = new
    originals_by_target: dict[str, list[str]] = {}
    for original, target in target_for.items():
        originals_by_target.setdefault(target, []).append(original)
    return originals_by_target


def crawl(config: dict[str, Any], store: CrawlStore, client: ApiClient) -> None:
    store.ensure_not_stopped()
    ensure_robots_allowed(client, store)
    manifest = store.manifest()
    pending = sorted(
        title
        for title, record in manifest["pages"].items()
        if record.get("status") in {"pending", "error"}
        and title_is_allowed(title, config)
    )
    batch_size = int(config["request_policy"]["batch_size"])
    base_page_url = config["source"]["base_page_url"]

    for batch in _chunks(pending, batch_size):
        result = client.get_json(
            {
                "action": "query",
                "prop": "info|revisions",
                "inprop": "url",
                "rvprop": "ids|timestamp|content",
                "rvslots": "main",
                "redirects": 1,
                "titles": "|".join(batch),
            }
        )
        originals_by_target = _resolve_aliases(batch, result)
        returned_titles: set[str] = set()
        for page in result.get("query", {}).get("pages", []):
            title = str(page.get("title", ""))
            returned_titles.add(title)
            originals = originals_by_target.get(title, [title])
            records = [manifest["pages"].get(name, {}) for name in originals]
            if page.get("missing"):
                for name in originals:
                    manifest["pages"][name]["status"] = "missing"
                continue
            revisions = page.get("revisions") or []
            if not revisions:
                for name in originals:
                    manifest["pages"][name]["status"] = "error"
                    manifest["pages"][name]["error"] = "页面没有可读取的修订"
                continue
            revision = revisions[0]
            source = str(revision.get("slots", {}).get("main", {}).get("content", ""))
            sections = sorted(
                {
                    section
                    for record in records
                    for section in record.get("sections", [])
                }
            )
            page_id = int(page["pageid"])
            filename = content_filename(page_id, title)
            source_url = str(page.get("fullurl") or (base_page_url + title))
            raw_record = {
                "schema_version": 1,
                "title": title,
                "page_id": page_id,
                "revision_id": revision.get("revid"),
                "parent_revision_id": revision.get("parentid"),
                "revision_timestamp": revision.get("timestamp"),
                "fetched_at": utc_now(),
                "source_url": source_url,
                "sections": sections,
                "wikitext": source,
            }
            cleaned_record = {
                key: value for key, value in raw_record.items() if key != "wikitext"
            }
            cleaned_record["text"] = clean_wikitext(source)
            atomic_write_json(store.raw_dir / filename, raw_record)
            atomic_write_json(store.cleaned_dir / filename, cleaned_record)
            for name in originals:
                record = manifest["pages"][name]
                record.update(
                    {
                        "status": "fetched",
                        "resolved_title": title,
                        "page_id": page_id,
                        "revision_id": revision.get("revid"),
                        "revision_timestamp": revision.get("timestamp"),
                        "raw_file": f"raw/{filename}",
                        "cleaned_file": f"cleaned/{filename}",
                        "source_bytes": len(source.encode("utf-8")),
                        "cleaned_bytes": len(cleaned_record["text"].encode("utf-8")),
                    }
                )
                record.pop("error", None)
        for target, originals in originals_by_target.items():
            if target not in returned_titles:
                for name in originals:
                    manifest["pages"][name]["status"] = "error"
                    manifest["pages"][name]["error"] = "API 未返回页面"
        store.save_manifest(manifest)

def status_report(store: CrawlStore) -> dict[str, Any]:
    manifest = store.manifest()
    state = store.state()
    counts: dict[str, int] = {}
    source_bytes = 0
    cleaned_bytes = 0
    sections: dict[str, set[str]] = {}
    for title, record in manifest["pages"].items():
        status = str(record.get("status", "unknown"))
        counts[status] = counts.get(status, 0) + 1
        source_bytes += int(record.get("source_bytes", 0))
        cleaned_bytes += int(record.get("cleaned_bytes", 0))
        for section in record.get("sections", []):
            sections.setdefault(section, set()).add(title)
    return {
        "stopped": bool(state.get("stopped")),
        "stop_reason": state.get("stop_reason"),
        "requests_total": int(state.get("requests_total", 0)),
        "pages_total": len(manifest["pages"]),
        "status_counts": dict(sorted(counts.items())),
        "section_counts": {key: len(value) for key, value in sorted(sections.items())},
        "source_bytes": source_bytes,
        "cleaned_bytes": cleaned_bytes,
    }
