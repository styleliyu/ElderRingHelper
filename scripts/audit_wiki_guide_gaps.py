"""Rehearse the bilingual guide article checks offline, without granting publication.

    uv run --offline --no-sync python scripts/audit_wiki_guide_gaps.py --registry REGISTRY --run review-01

The new artifacts/rag/wiki-guide-gaps/RUN contains summary.json, queue.jsonl
(one row per rejected entry) and withdrawal.jsonl (all source revisions).
Exit 0 means the audit completed. This is not a release check or an approval.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import re
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_chapters import _public_revision, public_use_restricted
from elden_rag.evaluation.atlas_release import CURRENT_ATLAS, read_object, regular
from elden_rag.evaluation.player_coverage import require_ignored, write_new
from elden_rag.evaluation.public_discovery import Edition, LANGUAGES, PublicPageError
from elden_rag.evaluation.public_html import check_article
from elden_rag.evaluation.public_pages import _LABELS
from elden_rag.evaluation.wiki_evidence import revision, token
from elden_rag.evaluation.wiki_inventory import ROOT, Selection, _image_store, selections, verified_guide_cards
from elden_rag.ingest.mod_guide import Guide, GuideEntry, load_guide
from elden_rag.interfaces.entry_access import bind_guide_reading
from elden_rag.interfaces.public_detail import public_detail
from elden_rag.interfaces.seo_pages import _render_entry_html
from elden_rag.interfaces.seo_urls import PublicCatalog, _public_guide_label, _public_release, listed_article
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository


_BASE = "https://wiki.invalid"
_REPAIRS = {
    "source_restricted": "来源限定用途，正文及关联引文保持不公开。先独立核实相应语言和版次的展示权限，"
                         "修复引文不能解除使用限制。仅本机关联的证据不足以判定公开影响。",
    "multiple_revisions": "逐项对照原定位及两语事实。仅在同一获准修订确实覆盖全部事实后重编，"
                          "否则按证据拆分或撤回相关事实。不得任选首版、最新版或拼接版号。",
    "revision_not_displayable": "保留私有原版次，向供稿人核对可展示的等价修订标识和授权。"
                                "不能删字符、截断或用图鉴版本代替来源修订。无法核实则撤回相关事实。",
    "check_projection": "检查同版概述和英文所属证据、可见性、引用及结构化数据，缺证据保持拒绝。",
    "recheck": "在独立新包重建并复核双语正文、详情、来源及关联引用，重跑严格逐页检查。"
               "另行人工审核发布用途、署名和权限。评估包不得直接发布。",
}


def _eid(dataset: str, row: GuideEntry) -> str:
    return f"er:{row.kind}:{dataset}-{row.slug}"


def _editions(selected: list[Selection], labels: dict[str, str]) -> tuple[list[Edition], dict[str, Guide]]:
    editions, guides = [], {}
    for sel in selected:
        name = sel.name
        release, total, _ = CURRENT_ATLAS[name]
        probe = None
        if name.endswith("-guide"):
            guide = load_guide(regular(sel.root.parent / "source", directory=True))
            spec = guide.manifest
            if (spec.dataset != name or spec.edition != release or labels[name] != spec.label
                    or spec.release.model_dump() != sel.publication.model_dump(exclude={"rag_sha256", "detail_sha256"})
                    or len(guide.rows) != total):
                raise ValueError("guide_manifest_mismatch")
            guides[name] = guide
            names = spec.label, spec.label_en
            probe = _eid(name, guide.rows[0])
        else:
            names = _LABELS[name]
        editions.append(Edition(name, release, names, total, sel.detail, probe))
    return editions, guides


def _check_layer(sel: Selection, guide: Guide, repo: ReadOnlyRepository, layer: str) -> None:
    record, = repo._ro_conn().execute("SELECT manifest_json FROM main.build_manifest")
    manifest = json.loads(record[0])
    bindings = manifest["bindings"]
    if (repo.public_only or not repo.is_mod_guide or repo.guide_dataset_id != sel.name
            or repo.verified_database_identity is None or repo.build_id != getattr(sel, layer)
            or repo.manifest["database_sha256"] != getattr(sel.publication, layer + "_sha256")
            or manifest["release_version"] != sel.publication.identity.release
            or bindings["transfer_sha256"] != guide.digest
            or bindings.get("links_sha256") != guide.manifest.links_sha256):
        raise ValueError("guide_build_mismatch")


def _check_pages(edition: Edition, editions: list[Edition], state: SimpleNamespace,
                 raw: dict, projected: dict | None) -> dict[str, str]:
    if projected is None:
        return dict.fromkeys(LANGUAGES, "withheld")
    failures = {}
    for en in (False, True):
        page = _render_entry_html(
            detail_dict=raw, catalogs=state.public_catalogs, dataset_id=edition.key,
            base_url=_BASE, lang="en" if en else "zh", app=SimpleNamespace(state=state),
        ).encode()

        def read(path: str, body: dict | None = None) -> bytes:
            if body is not None or path != edition.page(raw["entry"]["entity_id"], en):
                raise RuntimeError("unexpected_page_request")
            return page

        try:
            check_article(read, _BASE, editions, edition, projected, en)
        except PublicPageError as exc:
            code = str(exc).removeprefix(edition.key + "/")
            if not re.fullmatch("[a-z_]{1,64}", code):
                raise ValueError("unknown_page_error") from None
            failures[LANGUAGES[en]] = code
        except (KeyError, TypeError, AttributeError, ValueError, IndexError):
            # A restricted projection may omit the overview or English evidence.
            failures[LANGUAGES[en]] = "malformed_public_response"
    return failures


def _sources(row: GuideEntry) -> list[dict]:
    by_url: dict[str, set[str]] = defaultdict(set)
    for source in row.sources:
        by_url[source.url].add(source.revision)
    groups = []
    for url, versions in by_url.items():
        origin = token("guide_text", url)
        keys = sorted(token(origin, revision(value)) for value in versions)
        group = dict(origin_key=origin, source_keys=keys)
        if len(versions) > 1:
            group["issue"] = "multiple_revisions"
        elif _public_revision(versions) is None:
            group["issue"] = "revision_not_displayable"
        groups.append(group)
    return sorted(groups, key=lambda group: group["origin_key"])


def _restricted_languages(overview: dict, raw: dict) -> list[str]:
    # English body selection also requires the shared overview and its citations.
    if any(public_use_restricted(ref) for ref in overview["source_refs"]):
        return list(LANGUAGES)
    for section in raw["sections"]:
        if section["kind"] != "evidence":
            continue
        if any(public_use_restricted(ref) for ref in section["source_refs"]):
            return ["en"]
    return []


def _check_withheld(projected: dict | None, failures: dict, restricted: list[str]) -> None:
    if not restricted:
        return
    visible = projected or {}
    hidden = {"evidence" if lang == "en" else "overview" for lang in restricted}
    if (not set(restricted).issubset(failures) or visible.get("guide_links")
            or ("zh-CN" in restricted and visible.get("entry", {}).get("description"))
            or any(part.get("data") and part["kind"] in hidden for part in visible.get("sections", ()))):
        raise ValueError("restricted_guide_exposed")


def _review(edition: Edition, editions: list[Edition], state: SimpleNamespace,
            guide: Guide, binding: dict) -> tuple[list[dict], list[dict]]:
    rows = {_eid(edition.key, row): row for row in guide.rows}
    catalog = state.catalog_service
    if (not catalog.prepared or catalog.build_id != edition.detail_build
            or rows.keys() != catalog.article_names.keys() or len(rows) != edition.total):
        raise ValueError("guide_catalog_mismatch")
    queue = []
    origins: dict[str, str] = {}
    direct: dict[str, set[str]] = defaultdict(set)
    flagged: dict[str, set[str]] = defaultdict(set)
    witnesses: dict[str, set[str]] = defaultdict(set)
    local_witnesses: dict[str, set[str]] = defaultdict(set)
    owner = dict(dataset=edition.key, release=edition.release)
    for eid, row in sorted(rows.items()):
        detail = state.knowledge_facade.get_entry_detail(eid)
        raw = detail.model_dump(mode="json")
        entry = raw["entry"]
        overview, = [part for part in raw["sections"] if part["kind"] == "overview"]
        refs = Counter((ref["url"], ref["revision"]) for ref in overview["source_refs"])
        if (raw["build_id"] != edition.detail_build or entry["entity_id"] != eid
                or entry["subcategory"] != "mod_guide" or listed_article(catalog, eid) != eid
                or (entry["name_zh"], entry["name_en"]) != (row.zh, row.en)
                or (catalog.article_names[eid], catalog.article_names_en[eid]) != (row.zh, row.en)
                or any(ref.get("license") != guide.manifest.license for ref in overview["source_refs"])
                or refs != Counter((s.url, s.revision) for s in row.sources)):
            raise ValueError("guide_entry_mismatch")
        restricted = _restricted_languages(overview, raw)
        public = public_detail(state, eid, detail)
        projected = public.model_dump(mode="json") if public else None
        failures = _check_pages(edition, editions, state, raw, projected)
        _check_withheld(projected, failures, restricted)
        # Keep private witness IDs out of the simulated public withdrawal graph.
        for detail_view, graph in ((raw, local_witnesses), (projected or {}, witnesses)):
            for link in detail_view.get("guide_links", ()):
                witness = link["evidence_id"]
                if witness not in rows:
                    raise ValueError("unbound_guide_witness")
                if witness != eid:
                    graph[witness].add(eid)
        problems = []
        for group in _sources(row):
            if "issue" in group:
                problems.append(group)
            for key in group["source_keys"]:
                origins[key] = group["origin_key"]
                direct[key].add(eid)
                if failures and "issue" in group:
                    flagged[key].add(eid)
        if failures:
            issues = {group["issue"] for group in problems}
            if restricted:
                issues.add("source_restricted")
            for lang, code in failures.items():
                if code == "guide_reference" and problems:
                    continue
                if lang in restricted and code in {"guide_body", "guide_translation", "withheld", "malformed_public_response"}:
                    continue
                issues.add("check_projection")
            proof = json.dumps([binding, row.model_dump(), failures, restricted], sort_keys=True,
                               separators=(",", ":"), ensure_ascii=False).encode()
            queue.append(dict(**owner, entity_id=eid, failures=failures, issues=sorted(issues),
                              restricted_languages=restricted, source_groups=problems,
                              evidence_sha256=sha256(proof).hexdigest()))
    for record in queue:
        eid = record["entity_id"]
        if record["restricted_languages"] and witnesses.get(eid):
            raise ValueError("restricted_guide_exposed")
        record["local_link_review_article_ids"] = sorted(local_witnesses[eid]) if record["restricted_languages"] else []
    withdrawal = [
        dict(**owner, origin_key=origins[key], source_key=key, article_ids=sorted(ids),
             issue_article_ids=sorted(flagged.get(key, ())),
             link_review_article_ids=sorted({host for eid in ids for host in witnesses.get(eid, ())} - ids))
        for key, ids in sorted(direct.items())
    ]
    return queue, withdrawal


def _counts(total: int, queue: list[dict], withdrawal: list[dict]) -> dict:
    pages = total * len(LANGUAGES)
    codes = Counter(code for row in queue for code in row["failures"].values())
    flagged = [row for row in withdrawal if row["issue_article_ids"]]
    impacted = {(row["dataset"], eid) for row in flagged for eid in row["article_ids"]}
    linked = {(row["dataset"], eid) for row in flagged for eid in row["link_review_article_ids"]}
    rejected = {(row["dataset"], row["entity_id"]) for row in queue}
    restricted = [row for row in queue if row["restricted_languages"]]
    local = {(row["dataset"], eid) for row in restricted for eid in row["local_link_review_article_ids"]}
    return dict(
        articles=total, pages=pages, passed_pages=pages - codes.total(), rejected_pages=codes.total(),
        rejected_articles=len(queue), failure_codes=dict(codes),
        rejected_by_language={lang: sum(lang in row["failures"] for row in queue) for lang in LANGUAGES},
        restricted_articles=len(restricted), restricted_pages=sum(len(row["restricted_languages"]) for row in restricted),
        restricted_by_language={lang: sum(lang in row["restricted_languages"] for row in restricted) for lang in LANGUAGES},
        revision_issue_articles=sum(bool(row["source_groups"]) for row in queue),
        restricted_revision_articles=sum(bool(row["source_groups"]) for row in restricted),
        local_link_review_articles=len(local),
        issue_articles=dict(Counter(issue for row in queue for issue in row["issues"])),
        issue_combinations=dict(Counter("+".join(row["issues"]) for row in queue)),
        source_revisions=len(withdrawal), flagged_source_revisions=len(flagged),
        article_source_pairs=sum(len(row["article_ids"]) for row in withdrawal),
        withdrawal_articles=len(impacted), withdrawal_passed_articles=len(impacted - rejected),
        additional_link_review_articles=len(linked - impacted),
    )


def _guide(sel: Selection, guide: Guide, edition: Edition, editions: list[Edition]) -> tuple[dict, list, list]:
    with ReadOnlyRepository.open_current(sel.root / "rag") as rag, (
        DetailReadOnlyRepository.open_current(sel.root / "detail")
    ) as detail, closing(CatalogService(detail, use_prepared=True)) as catalog, (
        SearchService(detail, defer_retrieval=True)
    ) as service:
        _check_layer(sel, guide, rag, "rag")
        _check_layer(sel, guide, detail, "detail")
        if detail.manifest["rag_baseline"] != dict(build_id=sel.rag, database_sha256=sel.publication.rag_sha256):
            raise ValueError("wrong_guide_baseline")
        service.serving_dataset_id = sel.name
        catalogs = tuple(PublicCatalog(
            item.key, _public_release(item.release), "excerpt" if item.guide_entry else None,
            label_zh=_public_guide_label(item.labels[0]) if item.guide_entry else None,
            label_en=_public_guide_label(item.labels[1]) if item.guide_entry else None,
            entry_visible=(lambda eid: listed_article(catalog, eid) is not None) if item == edition else None,
        ) for item in editions)
        items, declaration = verified_guide_cards(sel, detail, _image_store(sel, None), catalog.article_names)
        if declaration["manifest_sha256"] != guide.digest:
            raise ValueError("guide_source_changed")
        state = SimpleNamespace(dataset_id=sel.name, catalog_service=catalog, mod_items=items,
                                search_service=SimpleNamespace(repository=rag), detail_projection_service=service,
                                knowledge_facade=KnowledgeFacade(service), public_catalogs=catalogs)
        bind_guide_reading(SimpleNamespace(state=state), sel.items_sha)
        binding = dict(release=edition.release, purpose=guide.manifest.purpose, transfer_sha256=guide.digest,
                       rag_build_id=sel.rag, detail_build_id=sel.detail, rag_sha256=sel.publication.rag_sha256,
                       detail_sha256=sel.publication.detail_sha256, mod_items_sha256=sel.items_sha)
        queue, withdrawal = _review(edition, editions, state, guide, binding)
    return binding | _counts(edition.total, queue, withdrawal), queue, withdrawal


def audit(registry: Path) -> tuple[dict, list, list]:
    registry = regular(registry.absolute())
    digest = sha256(registry.read_bytes()).hexdigest()
    before = read_object(registry)
    selected = selections(registry)
    editions, guides = _editions(selected, {row["id"]: row["label"] for row in before["datasets"]})
    datasets, queue, withdrawal = {}, [], []
    for sel, edition in zip(selected, editions, strict=True):
        if sel.name in guides:
            result, rows, impact = _guide(sel, guides[sel.name], edition, editions)
            datasets[sel.name] = result
            queue.extend(rows)
            withdrawal.extend(impact)
    if selections(registry) != selected:
        raise ValueError("snapshot_changed")
    for sel in selected:
        if sel.name in guides:
            current = load_guide(regular(sel.root.parent / "source", directory=True))
            cards = regular(sel.root.parent / "mod-items.json")
            if current.digest != guides[sel.name].digest or sha256(cards.read_bytes()).hexdigest() != sel.items_sha:
                raise ValueError("guide_source_changed")
    if sha256(regular(registry).read_bytes()).hexdigest() != digest:
        raise ValueError("registry_changed")
    summary = dict(
        format="wiki-guide-gaps-v1", scope="local_offline_article_projection", authorization="not_assessed",
        catalog_version="player-v5", registry_sha256=digest, datasets=datasets, repair_actions=_REPAIRS,
        totals=_counts(sum(item["articles"] for item in datasets.values()), queue, withdrawal),
        definitions={
            "pages": "每主条按 zh-CN、en 各检查一次。每页只记首个严格检查错误，未投影的页也计为拒绝。",
            "issues": "修订问题按主条内完整网址分组。来源用途受限与修订问题独立计数，组合计数互斥。",
            "restricted": "按公开读取的同一来源规则识别用途限制，保留严格检查原首错。受限语言页均计为拒绝。",
            "source_key": "与 B01 guide_text 一致，按库、版次、source_key 连接。origin_key 可查同网址其他修订。",
            "withdrawal": "逐修订列出全部直接引用主条。汇总仅模拟撤回问题来源组的所有修订，库内主条去重。",
            "link_review": "另列公开投影以该主条为证据的其他页面，仅供复查，不推断具体引用句依赖某个来源。",
            "local_link_review": "受限主条仅按本机证据另列关联主条，按库去重。证据不足以判定公开影响，不计入公开关联复查。",
            "limits": "只检查双语图鉴详情与 HTML 投影。未验上线服务、缓存、搜索、图片、再分发或授权。",
        },
    )
    return summary, queue, withdrawal


def write_report(registry: Path, run: str) -> dict:
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", run) or PureWindowsPath(run).is_reserved():
        raise ValueError("invalid_run")
    base = ROOT / "artifacts/rag/wiki-guide-gaps"
    target = base / run
    if base.resolve() != base or target.exists() or target.is_symlink() or registry.absolute().is_relative_to(base):
        raise ValueError("unsafe_output")
    require_ignored(target, ROOT)
    summary, queue, withdrawal = audit(registry)
    if base.resolve() != base or target.exists() or target.is_symlink():
        raise ValueError("output_changed")
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base, prefix=".guide-") as staging:
        folder = Path(staging) / "report"
        folder.mkdir()
        write_new(folder / "summary.json", summary)
        for name, rows in (("queue", queue), ("withdrawal", withdrawal)):
            with (folder / f"{name}.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
                for row in rows:
                    stream.write(json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
        if sha256(regular(registry.absolute()).read_bytes()).hexdigest() != summary["registry_sha256"]:
            raise ValueError("registry_changed")
        folder.rename(target)
    return summary["totals"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--run", required=True, help="New private report folder name")
    args = parser.parse_args(argv)
    try:
        totals = write_report(args.registry, args.run)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, sqlite3.Error) as exc:
        print(json.dumps({"error": "guide_audit_incomplete", "reason": type(exc).__name__}))
        return 1
    print(json.dumps({"run": args.run, "totals": totals, "authorization": "not_assessed"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
