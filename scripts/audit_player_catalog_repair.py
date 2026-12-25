"""Full-catalog player-facing audit across all mounted datasets (before/after repair).

Enumerates every catalog page, deduplicates reachable detail entries (catalog primary
entries + same-name configs + weapon affinities + reinforcements + linked skills/drops/
remembrance rewards/mechanics), fetches detail JSON, checks SSR HTML (zh & en), and
produces grouped counts, reproducible IDs, novel-pattern samples, image coverage tables,
and mechanic/filter matrix results.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from html.parser import HTMLParser
import http.client
import json
from itertools import islice
from pathlib import Path
import re
import threading
import time
from typing import Any
from urllib.parse import quote, urlparse

from elden_rag.application.diff_presentation import SPECS_BY_CANONICAL
from elden_rag.interfaces.seo_urls import _dataset_label

_ACQ_REVIEW_TOKENS = ("核验", "核对", "发放", "行号", "槽位", "旗标", "Param", "unmapped", "待确认", "未确认")

# Known review/audit boilerplate patterns in acquisition / guidance / evidence
ACQ_AUDIT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("verified_award_root", re.compile(r"已核对发放根|发放根")),
    ("consecutive_reward_rows", re.compile(r"连续奖励行")),
    ("same_group_reward", re.compile(r"同组奖励记录")),
    ("unverified_audit_phrase", re.compile(r"尚未核验|未核验|未确认实际开放|未绑定商店|商店条目配置")),
    ("raw_param_or_flag", re.compile(r"\b(?:ItemLotParam|ShopLineupParam|EquipMtrlSetParam|NpcParam|SpEffectParam)\b|事件旗标\s*\d+|槽位\s*\d+|\bcost_type_\d+\b", re.IGNORECASE)),
    ("straight_line_distance_audit", re.compile(r"直线位置参考；")),
    ("dialogue_gift_audit", re.compile(r"对话赠送记录；|需触发首领奖励；|此商品存在解锁条件|此配方存在解锁条件|此配方未记录额外解锁旗标|需要解锁物品；其他制作条件")),
    ("raw_unmapped_token", re.compile(r"^(?:unmapped|unknown|尚未核验|未确认)$", re.IGNORECASE)),
)

# Known raw parameter / internal diff patterns in dataset_diff
DIFF_RAW_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("dynamic_template", re.compile(r"(?:<|&(?:lt|#0*60|#x0*3c);)\?", re.IGNORECASE)),
    ("atk_param_pc", re.compile(r"AtkParam_Pc#", re.IGNORECASE)),
    ("bullet_ref", re.compile(r"Bullet#", re.IGNORECASE)),
    ("sp_effect_param_ref", re.compile(r"SpEffectParam#", re.IGNORECASE)),
    ("behavior_param_ref", re.compile(r"BehaviorParam_PC#", re.IGNORECASE)),
    ("npc_param_ref", re.compile(r"NpcParam#", re.IGNORECASE)),
    ("other_param_row_ref", re.compile(r"(?:ReinforceParam|AttackElementCorrect|SwordArtsParam|WeaponEffect|Gem)#", re.IGNORECASE)),
    ("sp_effect_id_field", re.compile(r"\b(?:residentSpEffectId\d*|spEffectId\d*|spEffectBehaviorId\d*|spEffectMsgId\d*|behaviorVariationId|hitStopTime|GameClearSpEffectID)\b")),
    ("raw_internal_field_key", re.compile(r"\b(?:EquipParam\w+|SwordArtsParam|Magic|ReinforceParam\w+|AttackElementCorrectParam)\.[A-Za-z0-9_]+\b")),
    ("raw_param_sub_columns", re.compile(
        r"\b(?:atk(?:Enemy|Player)DmgCorrectRate|cycleOccurrenceSpEffectId|replaceSpEffectId|spCategory|"
        r"vfxId|hit\d+Radius|life(?=[A-Z0-9_]|\s*[:=：]\s*[-+]?\d)|shootAngle|maxAngle)\w*\b"
    )),
    ("raw_internal_diff_summary", re.compile(r"原版\s*\(\d+项不同\)|等\s*\d+\s*项|\d+\s*字段改动|附加效果引用\(|间接效果\(|专属武器(?:行为|攻击判定|弹体)|连带状态\+|链式效果")),
)

# Categories matching web/src/search/filters.ts
FRONTEND_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("all", ()),
    ("classes", ("class",)),
    ("weapons", ("weapon", "shield", "ammo")),
    ("armor", ("armor",)),
    ("talismans", ("talisman",)),
    ("arts", ("ash_of_war", "skill")),
    ("spells", ("sorcery", "incantation")),
    ("spirits", ("spirit_ash",)),
    ("characters", ("character", "other_npc")),
    ("creatures", ("creature", "boss")),
    ("locations", ("location",)),
    ("items", ("material", "consumable", "item")),
    ("mechanics", ("mechanic",)),
)

REGRESSION_SAMPLES: dict[str, tuple[str, ...]] = {
    "eldenring": ("er:weapon:7510000", "er:weapon:23030000", "er:weapon:61500000", "er:skill:1038", "er:skill:219"),
    "convergence": ("er:weapon:7510000", "er:skill:1038", "er:skill:219"),
    "the-hollow-throne": (
        "er:weapon:23030000",
        "er:weapon:61500000",
        "er:weapon:7510000",
        "er:weapon:43510000",
        "er:weapon:33280000",
        "er:accessory:8220",
        "er:goods:207000",
        "er:skill:1038",
        "er:skill:5510",
        "er:skill:219",
        "er:mechanic:tht-crucible-aspect",
    ),
}


class _VisibleTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._nav = 0
        self._in_main = False
        self._in_cell = False
        self.saw_main = False
        self.raw_column = False
        self.parts: list[str] = []
        self.content: list[str] = []
        self.main: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "head", "noscript"):
            self._skip += 1
        elif tag == "nav":
            self._nav += 1
        elif tag == "main":
            self._in_main = self.saw_main = True
        elif tag in ("td", "th"):
            self._in_cell = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head", "noscript") and self._skip > 0:
            self._skip -= 1
        elif tag == "nav" and self._nav:
            self._nav -= 1
        elif tag == "main":
            self._in_main = False
        elif tag in ("td", "th"):
            self._in_cell = False

    def handle_pi(self, data: str) -> None:
        # HTMLParser treats an unescaped game placeholder as a processing instruction.
        if not data.lower().startswith("xml "):
            self.handle_data("<?" + data + ">")

    def handle_data(self, data: str) -> None:
        if self._skip == 0:
            stripped = data.strip()
            if stripped:
                self.parts.append(stripped)
                if not self._nav:
                    self.content.append(stripped)
                    if self._in_main:
                        self.main.append(stripped)
                    if self._in_cell and stripped == "life":
                        self.raw_column = True

    def wrong_diff_label(self, dataset_id: str) -> bool:
        text = "\n".join(self.main if self.saw_main else self.content)
        if re.search(r"与(?!(?:游戏)?原版差异对照)[^\n]{1,56}差异对照|Diff vs\. (?!Base Game\b)", text):
            return True
        for caption, target in re.findall(
            r"^(字段|Field)\n(?:游戏原版|Base Game)\n([^\n]+)\n(?:变化|Delta)$", text, re.MULTILINE,
        ):
            if target != _dataset_label(dataset_id, "zh" if caption == "字段" else "en"):
                return True
        return False


def extract_visible_html_text(html_body: str) -> str:
    parser = _VisibleTextExtractor()
    parser.feed(html_body)
    return "\n".join(parser.parts)


class _HttpPool:
    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        parsed = urlparse(base_url)
        self.scheme = parsed.scheme or "http"
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or (443 if self.scheme == "https" else 80)
        self.timeout = timeout
        self._local = threading.local()

    def _conn(self) -> http.client.HTTPConnection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            cls = http.client.HTTPSConnection if self.scheme == "https" else http.client.HTTPConnection
            conn = cls(self.host, self.port, timeout=self.timeout)
            self._local.conn = conn
        return conn

    def _reset(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, bytes, str]:
        headers: dict[str, str] = {"Connection": "keep-alive"}
        body_bytes: bytes | None = None
        if json_body is not None:
            body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        for attempt in range(2):
            conn = self._conn()
            try:
                conn.request(method, path, body=body_bytes, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                ctype = resp.getheader("Content-Type") or ""
                return resp.status, data, ctype
            except Exception:
                self._reset()
                if attempt == 1:
                    raise
        raise RuntimeError("unreachable")

    def get_json(self, path: str) -> tuple[int, Any]:
        status, data, _ = self.request("GET", path)
        if status != 200:
            return status, data.decode("utf-8", errors="replace")[:300]
        return status, json.loads(data)

    def post_json(self, path: str, payload: dict[str, Any]) -> tuple[int, Any]:
        status, data, _ = self.request("POST", path, json_body=payload)
        if status != 200:
            return status, data.decode("utf-8", errors="replace")[:300]
        return status, json.loads(data)


def _iter_strings(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        if obj.strip():
            out.append(obj.strip())
    elif isinstance(obj, list):
        for x in obj:
            out.extend(_iter_strings(x))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in {"evidence_id", "local_param_row_id", "source_record_id", "source_flag_id", "source_refs", "entity_id", "recipe_id"}:
                continue
            out.extend(_iter_strings(v))
    return out


def _is_acq_record_effectively_empty(rec: dict[str, Any]) -> bool:
    has_place = any(isinstance(rec.get(k), str) and rec[k].strip() for k in ("region", "location", "region_zh", "location_zh"))
    has_actor = bool(rec.get("source_entity_id"))
    has_stage = bool(rec.get("earliest_stage"))
    req_strs = _iter_strings(rec.get("requirements"))
    pre_strs = _iter_strings(rec.get("prerequisites"))
    req_non_audit = [s for s in req_strs if not any(p.search(s) for _, p in ACQ_AUDIT_PATTERNS)]
    pre_non_audit = [s for s in pre_strs if not any(p.search(s) for _, p in ACQ_AUDIT_PATTERNS)]
    has_req_entity = any(isinstance(x, dict) and x.get("entity_id") for x in (rec.get("requirements") or []) if isinstance(rec.get("requirements"), list))
    has_pre_entity = any(isinstance(x, dict) and x.get("entity_id") for x in (rec.get("prerequisites") or []) if isinstance(rec.get("prerequisites"), list))
    if str(rec.get("acquisition_type") or "") == "crafting":
        return not (has_place or has_req_entity or req_non_audit or rec.get("source_refs"))
    return not (has_place or has_actor or has_stage or req_non_audit or pre_non_audit or has_req_entity or has_pre_entity)


def _fact_sources(refs: Any) -> set[str]:
    if not isinstance(refs, list) or not all(
        isinstance(ref, dict) and ref.get("kind") == "fact" and isinstance(ref.get("source_id"), str)
        for ref in refs
    ):
        return set()
    return {ref["source_id"] for ref in refs}


def _verified_uncertainty(section: dict[str, Any], record: dict[str, Any]) -> str | None:
    zh, en = record.get("location_zh"), record.get("location")
    if not isinstance(zh, str) or not isinstance(en, str) or not zh or not en:
        return None
    if any(pattern.search(zh) for _, pattern in ACQ_AUDIT_PATTERNS):
        return None
    sources = _fact_sources(record.get("source_refs"))
    region_sources = {"local_regulation", "er_archipelago_locations"}
    if (region_sources <= sources <= region_sources | {"p10_archipelago_vanilla_tables"}
            and record.get("acquisition_type") in {"pickup", "merchant", "boss_reward", "enemy_drop"}
            and en.endswith(" (region unconfirmed)") and zh.endswith("（区域待确认）")):
        place = zh.removesuffix("（区域待确认）").strip()
        if place and not any(token in place for token in _ACQ_REVIEW_TOKENS):
            return "region_unconfirmed"
    if (section.get("availability") != "partial" or record.get("acquisition_type") != "unknown"
            or not sources or sources != _fact_sources(section.get("source_refs"))
            or record.get("is_repeatable") is not None
            or any(record.get(k) for k in ("acquisition_id", "source_entity_id", "earliest_stage", "requirements", "prerequisites"))):
        return None
    event = re.fullmatch(r"场景事件奖励与「([^「」\n]+)」有关，触发条件未确认。", zh)
    if (sources == {"local_original_game_geography"} and event
            and not any(token in event[1] for token in _ACQ_REVIEW_TOKENS)
            and re.fullmatch(r"Event reward associated with [^\n]+\. Trigger conditions are unconfirmed\.", en)):
        return "event_location"
    if (sources == {"vanilla_verified_marker"}
            and zh == "本词条地图标出了拾取位置，触发条件未确认。"
            and en == "The entry map marks the pickup location. Trigger conditions are unconfirmed."):
        return "pickup_map"
    return None


def _affinity_members(dataset_id: str, build_id: str | None, payload: dict[str, Any]) -> set[str]:
    """Accept only a primary weapon's own, build-bound affinity list."""
    entry = payload.get("entry") or {}
    group = payload.get("weapon_affinities")
    owner = entry.get("entity_id")
    if (not isinstance(group, dict) or not build_id or payload.get("build_id") != build_id
            or payload.get("dataset_id", dataset_id) != dataset_id or payload.get("status") != "found"
            or not isinstance(owner, str) or not re.fullmatch(r"er:weapon:\d+", owner)
            or entry.get("entity_type") not in {"weapon", "shield", "ammo"}
            or entry.get("identity_primary") is not True or group.get("canonical_entity_id") != owner
            or entry.get("identity_id") != f"er:identity:entry:{dataset_id}:weapon:{owner.rsplit(':', 1)[1]}"):
        return set()
    rows = group.get("variants")
    if not isinstance(rows, list) or len(rows) < 2:
        return set()
    ids = [row.get("entity_id") for row in rows if isinstance(row, dict)]
    if (len(ids) != len(rows) or ids[0] != owner
            or not all(isinstance(eid, str) and re.fullmatch(r"er:weapon:\d+", eid) for eid in ids)
            or len(set(ids)) != len(ids)):
        return set()
    return set(ids[1:])


def _audit_detail_payload(
    dataset_id: str,
    entity_id: str,
    payload: dict[str, Any],
    *,
    affinity_owners: set[str] | frozenset[str] = frozenset(),
    build_id: str | None = None,
) -> dict[str, Any]:
    entry = payload.get("entry") or {}
    etype = str(entry.get("entity_type") or "unknown")
    dkind = str(entry.get("detail_kind") or etype)
    sections = payload.get("sections") or []

    findings: list[dict[str, Any]] = []
    if not entry or not sections:
        findings.append({"section": "entry", "reason": "empty_content", "sample": entity_id})
    affinity_members = _affinity_members(dataset_id, build_id, payload)
    owner = entry.get("entity_id")
    redirected = entity_id in affinity_members and affinity_owners == {owner}
    if owner != entity_id and not redirected:
        findings.append({"section": "entry", "reason": "wrong_identity", "sample": entity_id})
    if ((build_id and payload.get("build_id") != build_id) or payload.get("dataset_id", dataset_id) != dataset_id):
        findings.append({"section": "entry", "reason": "wrong_binding", "sample": entity_id})
    linked_ids: set[str] = set()
    unknown_diff_fields: list[str] = []
    unknown_diff_labels: list[str] = []
    novel_acq_phrases: list[str] = []
    verified_uncertainties: Counter[str] = Counter()
    diff_row_count = 0
    has_image = bool(payload.get("image"))

    # Collect directly reachable linked entities from payload
    for cfg in payload.get("same_name_configurations") or []:
        if isinstance(cfg, dict) and cfg.get("entity_id"):
            linked_ids.add(str(cfg["entity_id"]))
    for v in (payload.get("weapon_affinities") or {}).get("variants") or []:
        if isinstance(v, dict) and v.get("entity_id"):
            linked_ids.add(str(v["entity_id"]))
    for v in (payload.get("reinforcement") or {}).get("variants") or []:
        if isinstance(v, dict) and v.get("entity_id"):
            linked_ids.add(str(v["entity_id"]))
    for r in payload.get("remembrance_rewards") or []:
        if isinstance(r, dict) and r.get("entity_id"):
            linked_ids.add(str(r["entity_id"]))

    for sec in sections:
        if not isinstance(sec, dict):
            continue
        skind = str(sec.get("kind") or "unknown")
        avail = str(sec.get("availability") or "")
        data = sec.get("data")
        if not isinstance(data, dict) or avail not in {"available", "partial"}:
            continue

        if skind == "acquisition":
            recs = data.get("records") or []
            if isinstance(recs, list) and recs:
                all_empty = True
                seen_reasons: set[str] = set()
                for rec in recs:
                    if not isinstance(rec, dict):
                        continue
                    if not _is_acq_record_effectively_empty(rec):
                        all_empty = False
                    hint = _verified_uncertainty(sec, rec)
                    if hint:
                        verified_uncertainties[hint] += 1
                    texts_to_check: list[str] = []
                    for fk in ("region", "location", "region_zh", "location_zh", "notes"):
                        if hint and fk == "location_zh":
                            continue
                        val = rec.get(fk)
                        if isinstance(val, str) and val.strip():
                            texts_to_check.append(val.strip())
                    texts_to_check.extend(_iter_strings(rec.get("prerequisites")))
                    texts_to_check.extend(_iter_strings(rec.get("requirements")))
                    for txt in texts_to_check:
                        matched = False
                        for reason, pat in ACQ_AUDIT_PATTERNS:
                            if pat.search(txt):
                                matched = True
                                if reason not in seen_reasons:
                                    seen_reasons.add(reason)
                                    findings.append({
                                        "section": "acquisition",
                                        "reason": f"acq_audit:{reason}",
                                        "sample": txt[:140],
                                    })
                        if not matched and any(tok in txt for tok in _ACQ_REVIEW_TOKENS):
                            novel_acq_phrases.append(txt[:140])
                            if "novel_audit_phrase" not in seen_reasons:
                                seen_reasons.add("novel_audit_phrase")
                                findings.append({
                                    "section": "acquisition",
                                    "reason": "acq_audit:novel_audit_phrase",
                                    "sample": txt[:140],
                                })
                if all_empty:
                    findings.append({
                        "section": "acquisition",
                        "reason": "acq_empty_or_unactionable_card",
                        "sample": f"records={len(recs)}",
                    })

        elif skind == "dataset_diff":
            diff_items = data.get("diff_items") or []
            if isinstance(diff_items, list):
                diff_row_count = len(diff_items)
                if diff_row_count >= 50:
                    findings.append({
                        "section": "dataset_diff",
                        "reason": "diff_long_table_50plus",
                        "sample": f"rows={diff_row_count}",
                    })
                elif diff_row_count >= 30:
                    findings.append({
                        "section": "dataset_diff",
                        "reason": "diff_long_table_30_49",
                        "sample": f"rows={diff_row_count}",
                    })
                seen_diff_reasons: set[str] = set()
                seen_field_pairs: Counter[str] = Counter()
                for item in diff_items:
                    if not isinstance(item, dict):
                        continue
                    fkey = str(item.get("field") or "")
                    flabel = str(item.get("label") or "")
                    vval = item.get("vanilla_value")
                    mval = item.get("mod_value")
                    delta = str(item.get("delta") or "")
                    identity = fkey
                    if fkey == "passive_effect" and all(v is None or isinstance(v, str) for v in (vval, mval)):
                        identity += "|" + json.dumps([vval, mval], ensure_ascii=False)
                    seen_field_pairs[identity] += 1
                    combined = f"{fkey} | {flabel} | {vval} | {mval} | {delta} | {item.get('unit')}"
                    for reason, pat in DIFF_RAW_PATTERNS:
                        if pat.search(combined) or (reason == "raw_param_sub_columns" and fkey == "life"):
                            if reason not in seen_diff_reasons:
                                seen_diff_reasons.add(reason)
                                findings.append({
                                    "section": "dataset_diff",
                                    "reason": f"diff_raw:{reason}",
                                    "sample": combined[:160],
                                })
                    # Detect sentinel values exposed verbatim (-1 in non-text fields like spEffectMsgId)
                    if (vval == -1 or mval == -1) and "spEffect" in fkey:
                        if "sentinel_minus_one" not in seen_diff_reasons:
                            seen_diff_reasons.add("sentinel_minus_one")
                            findings.append({
                                "section": "dataset_diff",
                                "reason": "diff_sentinel:minus_one",
                                "sample": f"{fkey}: {vval} -> {mval}",
                            })
                    # Track unknown / unmapped technical keys
                    spec = SPECS_BY_CANONICAL.get(fkey)
                    if not spec:
                        unknown_diff_fields.append(fkey or "<missing>")
                    if (not flabel or (spec and flabel not in {spec.label_zh, spec.label_en})
                            or re.search(r"[A-Za-z_]{4,}[#.(]", flabel)):
                        unknown_diff_labels.append(flabel[:80] or "<missing>")
                dups = [k for k, c in seen_field_pairs.items() if c > 1]
                if dups:
                    findings.append({
                        "section": "dataset_diff",
                        "reason": "diff_duplicate_rows",
                        "sample": dups[0][:120],
                    })
            note = data.get("coverage_note")
            if isinstance(note, str) and any(p.search(note) for _, p in DIFF_RAW_PATTERNS):
                findings.append({
                    "section": "dataset_diff",
                    "reason": "diff_raw:coverage_note_tech",
                    "sample": note[:140],
                })

        elif skind == "evidence":
            items = data.get("items") or []
            if isinstance(items, list):
                seen_ev: set[str] = set()
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    for fk in ("title", "source_summary", "context_excerpt", "text"):
                        txt = item.get(fk)
                        if not isinstance(txt, str) or not txt.strip():
                            continue
                        for reason in ("verified_award_root", "consecutive_reward_rows", "same_group_reward"):
                            pat = dict(ACQ_AUDIT_PATTERNS)[reason]
                            if pat.search(txt) and reason not in seen_ev:
                                seen_ev.add(reason)
                                findings.append({
                                    "section": "evidence",
                                    "reason": f"evidence_audit:{reason}",
                                    "sample": txt[:140],
                                })

        elif skind == "skill":
            for rec in data.get("records") or []:
                if isinstance(rec, dict):
                    if rec.get("entity_id"):
                        linked_ids.add(str(rec["entity_id"]))
                    for w in rec.get("linked_weapons") or []:
                        if isinstance(w, dict) and w.get("entity_id"):
                            linked_ids.add(str(w["entity_id"]))

        elif skind == "drops":
            for ent in data.get("entities") or []:
                if isinstance(ent, dict) and ent.get("entity_id"):
                    linked_ids.add(str(ent["entity_id"]))

        elif skind == "mechanic":
            for ent in data.get("related_entities") or []:
                if isinstance(ent, dict) and ent.get("entity_id"):
                    linked_ids.add(str(ent["entity_id"]))

    return {
        "entity_id": entity_id,
        "entity_type": etype,
        "detail_kind": dkind,
        "has_image": has_image,
        "diff_row_count": diff_row_count,
        "findings": findings,
        "linked_ids": linked_ids,
        "affinity_members": affinity_members if owner == entity_id else set(),
        "affinity_owner": owner if redirected else None,
        "verified_uncertainties": dict(verified_uncertainties),
        "unknown_diff_fields": unknown_diff_fields,
        "unknown_diff_labels": unknown_diff_labels,
        "novel_acq_phrases": novel_acq_phrases,
    }


def _audit_ssr_pages(
    pool: _HttpPool,
    dataset_id: str,
    sample_ids: list[str],
) -> dict[str, Any]:
    results: dict[str, Any] = {"checked": 0, "failed": [], "hits": []}
    for eid in sample_ids:
        for lang in ("zh", "en"):
            encoded = quote(eid, safe="")
            base = f"/entries/{encoded}" if dataset_id == "eldenring" else f"/datasets/{dataset_id}/entries/{encoded}"
            path = f"{base}?lang=en" if lang == "en" else base
            results["checked"] += 1
            try:
                status, body, _ = pool.request("GET", path)
            except Exception as exc:
                results["failed"].append({"entity_id": eid, "lang": lang, "error": str(exc)})
                continue
            if status != 200:
                results["failed"].append({"entity_id": eid, "lang": lang, "status": status})
                continue
            parser = _VisibleTextExtractor()
            parser.feed(body.decode("utf-8", errors="replace"))
            parser.close()
            visible = "\n".join(parser.parts)
            page_hits: list[str] = []
            for reason, pat in (*ACQ_AUDIT_PATTERNS, *DIFF_RAW_PATTERNS):
                if pat.search(visible):
                    page_hits.append(reason)
            if parser.raw_column and "raw_param_sub_columns" not in page_hits:
                page_hits.append("raw_param_sub_columns")
            if parser.wrong_diff_label(dataset_id):
                page_hits.append("ssr_wrong_mod_label")
            if page_hits:
                results["hits"].append({
                    "entity_id": eid,
                    "lang": lang,
                    "path": path,
                    "reasons": sorted(set(page_hits)),
                })
    return results


_DetailResult = tuple[str, int, Any]


def _fetch_details(
    fetch: Callable[[str], _DetailResult], ids: Iterable[str], workers: int,
) -> Iterator[_DetailResult]:
    """Bound in-flight JSON payloads even when a dataset has thousands of variants."""
    remaining = iter(ids)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        pending = {executor.submit(fetch, eid) for eid in islice(remaining, workers * 2)}
        while pending:
            ready, pending = wait(pending, return_when=FIRST_COMPLETED)
            while ready:
                eid = next(remaining, None)
                if eid is not None:
                    pending.add(executor.submit(fetch, eid))
                yield ready.pop().result()


def _audit_dataset(
    pool: _HttpPool,
    ds: dict[str, Any],
    *,
    workers: int,
    max_linked_extra: int,
    guide: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ds_id = str(ds["id"])
    prefix = str(ds.get("api_prefix") or "")
    t0 = time.perf_counter()

    # 1. Full catalog pagination
    all_items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    failed_pages: list[dict[str, Any]] = []
    build_id = None
    expected_total = None
    offset = 0
    limit = 100
    while True:
        status, resp = pool.post_json(f"{prefix}/v1/catalog", {"offset": offset, "limit": limit})
        if status != 200 or not isinstance(resp, dict):
            failed_pages.append({"offset": offset, "status": status, "error": str(resp)[:200]})
            break
        if build_id is None:
            build_id = resp.get("build_id")
            expected_total = int(resp.get("total", 0))
        items = resp.get("items") or []
        if not items:
            break
        for it in items:
            iid = str(it.get("id") or "")
            if iid in seen_ids:
                duplicate_ids.append(iid)
            else:
                seen_ids.add(iid)
                all_items.append(it)
        offset += limit
        if len(items) < limit or (expected_total is not None and offset >= expected_total):
            break

    # Image coverage by primary type (matching doc section 3 methodology)
    type_totals: Counter[str] = Counter()
    type_with_img: Counter[str] = Counter()
    sample_image_urls: list[tuple[str, str, str]] = []
    for it in all_items:
        t = str(it.get("type") or "unknown")
        type_totals[t] += 1
        img = it.get("image")
        if img:
            type_with_img[t] += 1
            if len(sample_image_urls) < 30:
                thumb = (img.get("thumbnail") or {}).get("url")
                det = (img.get("detail") or {}).get("url")
                if thumb and det:
                    sample_image_urls.append((str(it["id"]), str(thumb), str(det)))

    image_table = {
        t: {"with_image": type_with_img[t], "total": type_totals[t]}
        for t in sorted(type_totals)
    }

    # 2. Category & filter switching matrix
    category_matrix: dict[str, dict[str, Any]] = {}
    for cat_id, types in FRONTEND_CATEGORIES:
        row: dict[str, Any] = {}
        for key, extra in (
            ("all", {}),
            ("base", {"scope": "base"}),
            ("dlc", {"scope": "dlc"}),
            *(
                (
                    ("changed", {"mod_diff": "changed"}),
                    ("added", {"mod_diff": "added"}),
                    ("modified", {"mod_diff": "modified"}),
                    ("unchanged", {"mod_diff": "unchanged"}),
                    ("partial", {"mod_diff": "partial"}),
                )
                if ds_id != "eldenring" and not guide
                else ()
            ),
        ):
            body: dict[str, Any] = {"limit": 1, "offset": 0, **extra}
            if types:
                body["types"] = list(types)
            st, r = pool.post_json(f"{prefix}/v1/catalog", body)
            row[key] = int(r.get("total", -1)) if (st == 200 and isinstance(r, dict)) else f"ERR:{st}"
        category_matrix[cat_id] = row

    # Search reachability probe for key terms & mechanic queries
    search_probes = (guide["query"],) if guide else ("百相化身", "万能商人", "装备重量", "镰型刀", "火花调香瓶", "众使者的扇形笛子", "命定之死")
    search_extra_ids: set[str] = set()
    search_summary: dict[str, Any] = {}
    for q in search_probes:
        st, r = pool.post_json(f"{prefix}/v1/search", {"query": q, "limit": 10})
        if st == 200 and isinstance(r, dict):
            hits = [item.get("entity_id") for grp in r.get("groups") or [] for item in grp.get("results") or []]
            search_extra_ids.update(str(x) for x in hits if x)
            search_summary[q] = {"total": r.get("total", 0), "top3": hits[:3]}
        else:
            search_summary[q] = {"error": st}

    # 3. Full detail scan across all primary entities + discovered linked entities (deduplicated)
    primary_ids = sorted(seen_ids)
    affinity_owners: dict[str, set[str]] = defaultdict(set)
    verified_redirects: dict[str, str] = {}
    uncertainty_counts: Counter[str] = Counter()
    uncertainty_ids: dict[str, set[str]] = defaultdict(set)

    by_section_reason: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    by_type_reason: dict[str, Counter[str]] = defaultdict(Counter)
    sample_snippets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unknown_diff_fields_counter: Counter[str] = Counter()
    unknown_diff_labels_counter: Counter[str] = Counter()
    novel_acq_counter: Counter[str] = Counter()
    failed_details: list[dict[str, Any]] = []
    skipped_details: list[str] = []
    regression_details: dict[str, Any] = {}
    discovered_links: set[str] = set()
    audited_ids: set[str] = set()
    diff_entity_stats: Counter[str] = Counter()

    def _fetch_one(eid: str) -> tuple[str, int, Any]:
        encoded = quote(eid, safe="")
        try:
            st, data = pool.get_json(f"{prefix}/v1/entries/{encoded}/detail")
            return eid, st, data
        except Exception as exc:
            return eid, -1, str(exc)

    def _process_batch(ids: list[str]) -> None:
        for eid, st, data in _fetch_details(_fetch_one, ids, workers):
            audited_ids.add(eid)
            if st != 200 or not isinstance(data, dict):
                failed_details.append({"entity_id": eid, "status": st, "error": str(data)[:160]})
                continue
            res = _audit_detail_payload(
                ds_id, eid, data, affinity_owners=affinity_owners.get(eid, frozenset()), build_id=build_id,
            )
            if eid in seen_ids:
                for member in res["affinity_members"] - seen_ids:
                    affinity_owners[member].add(eid)
            if res["affinity_owner"]:
                verified_redirects[eid] = res["affinity_owner"]
            uncertainty_counts.update(res["verified_uncertainties"])
            for reason in res["verified_uncertainties"]:
                uncertainty_ids[reason].add(eid)
            discovered_links.update(res["linked_ids"])
            if res["diff_row_count"] > 0:
                diff_entity_stats["entities_with_diff_rows"] += 1
                if res["diff_row_count"] >= 50:
                    diff_entity_stats["entities_with_50plus_diff_rows"] += 1
                elif res["diff_row_count"] >= 30:
                    diff_entity_stats["entities_with_30_49_diff_rows"] += 1
            for f in res["findings"]:
                sec = f["section"]
                reason = f["reason"]
                by_section_reason[sec][reason].append(eid)
                by_type_reason[res["entity_type"]][reason] += 1
                if len(sample_snippets[reason]) < 8:
                    sample_snippets[reason].append({"entity_id": eid, "type": res["entity_type"], "sample": f["sample"]})
            for fk in res["unknown_diff_fields"]:
                unknown_diff_fields_counter[fk] += 1
            for fl in res["unknown_diff_labels"]:
                unknown_diff_labels_counter[fl] += 1
            for ph in res["novel_acq_phrases"]:
                novel_acq_counter[ph] += 1
            if eid in REGRESSION_SAMPLES.get(ds_id, ()):
                regression_details[eid] = {
                    "entity_type": res["entity_type"],
                    "has_image": res["has_image"],
                    "diff_row_count": res["diff_row_count"],
                    "finding_reasons": sorted({f["reason"] for f in res["findings"]}),
                }

    # Finish collecting all primary declarations before checking any variant redirect.
    _process_batch(primary_ids)
    if search_extra_ids - seen_ids:
        _process_batch(sorted(search_extra_ids - seen_ids))

    extra_links = sorted(discovered_links - audited_ids)
    if max_linked_extra >= 0 and len(extra_links) > max_linked_extra:
        skipped_details.extend(extra_links[max_linked_extra:])
        extra_links = extra_links[:max_linked_extra]
    if extra_links:
        _process_batch(extra_links)

    # 4. SSR spot-check: regression samples + up to 2 samples per hit reason + normal controls
    ssr_ids: list[str] = [guide["entity_id"]] if guide else list(REGRESSION_SAMPLES.get(ds_id, ()))
    for reason_map in by_section_reason.values():
        for eids in reason_map.values():
            for eid in sorted(set(eids))[:2]:
                if eid not in ssr_ids:
                    ssr_ids.append(eid)
    # Add normal controls from catalog
    for it in all_items[:5]:
        if it["id"] not in ssr_ids:
            ssr_ids.append(str(it["id"]))
    ssr_report = _audit_ssr_pages(pool, ds_id, ssr_ids[:60])

    # 5. Image HTTP 200 & decode spot-check
    image_checks = {"checked": 0, "ok": 0, "failed": []}
    for eid, thumb_url, det_url in sample_image_urls[:15]:
        for kind, url in (("thumb", thumb_url), ("detail", det_url)):
            image_checks["checked"] += 1
            try:
                st, raw, ctype = pool.request("GET", url)
                if st == 200 and len(raw) > 100 and (raw[:4] == b"RIFF" or "image" in ctype):
                    image_checks["ok"] += 1
                else:
                    image_checks["failed"].append({"entity_id": eid, "kind": kind, "url": url, "status": st, "bytes": len(raw)})
            except Exception as exc:
                image_checks["failed"].append({"entity_id": eid, "kind": kind, "url": url, "error": str(exc)})

    grouped_counts = {
        sec: {
            reason: {
                "entity_count": len(set(eids)),
                "sample_ids": sorted(set(eids))[:10],
            }
            for reason, eids in sorted(rmap.items())
        }
        for sec, rmap in sorted(by_section_reason.items())
    }

    return {
        "dataset_id": ds_id,
        "api_prefix": prefix,
        "build_id": build_id,
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "catalog": {
            "expected_total": expected_total,
            "fetched_unique": len(seen_ids),
            "missing_count": (expected_total - len(seen_ids)) if expected_total is not None else None,
            "duplicate_count": len(duplicate_ids),
            "ids": sorted(seen_ids),
            "duplicate_ids": duplicate_ids,
            "failed_pages": failed_pages,
        },
        "detail_scan": {
            "ids": sorted(audited_ids),
            "primary_count": len(primary_ids),
            "extra_linked_scanned": len(extra_links),
            "total_unique_scanned": len(audited_ids),
            "failed_count": len(failed_details),
            "failed_samples": failed_details[:20],
            "skipped_count": len(skipped_details),
            "skipped_ids": skipped_details,
            "verified_affinity_redirects": dict(sorted(verified_redirects.items())),
            "diff_entity_stats": dict(diff_entity_stats),
        },
        "image_coverage_by_type": image_table,
        "image_http_spot_check": image_checks,
        "category_filter_matrix": category_matrix,
        "search_probes": search_summary,
        "findings_by_section_and_reason": grouped_counts,
        "findings_by_entity_type": {t: dict(sorted(c.items())) for t, c in sorted(by_type_reason.items())},
        "sample_snippets": dict(sample_snippets),
        "unknown_diff_fields_top40": unknown_diff_fields_counter.most_common(40),
        "unknown_diff_labels_top40": unknown_diff_labels_counter.most_common(40),
        "novel_acq_phrases_top30": novel_acq_counter.most_common(30),
        "verified_acquisition_uncertainties": {
            kind: {"record_count": count, "entity_count": len(uncertainty_ids[kind]),
                   "sample_ids": sorted(uncertainty_ids[kind])[:10]}
            for kind, count in sorted(uncertainty_counts.items())
        },
        "regression_samples": regression_details,
        "ssr_audit": ssr_report,
    }


def main() -> int:
    from elden_rag.evaluation.catalog_release import available_versions, violations

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18946")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--max-linked-extra", type=int, default=2000)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--guide-pin", type=Path, action="append", default=[])
    parser.add_argument("--max-skipped", type=int, default=0)
    parser.add_argument("--catalog-version", choices=available_versions(), default="player-v3")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    if args.max_skipped < 0 or args.max_linked_extra < 0:
        parser.error("limits must be non-negative")

    guides = {}
    if args.guide_pin:
        from elden_rag.evaluation.guide_release import guide_expectations

        guides = guide_expectations(tuple(args.guide_pin))
    pool = _HttpPool(args.base_url)
    st, ds_payload = pool.get_json("/v1/datasets")
    if st != 200 or not isinstance(ds_payload, dict):
        raise SystemExit(f"Failed to query /v1/datasets: status={st} body={ds_payload}")

    datasets = ds_payload.get("datasets") or []
    report: dict[str, Any] = {
        "schema_version": 2,
        "rules": "player-v3.2",
        "catalog_version": args.catalog_version,
        "dataset_count": len(datasets),
        "ssr_languages": ["zh", "en"],
        "max_linked_extra": args.max_linked_extra,
        "max_skipped": args.max_skipped,
        "base_url": args.base_url,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "datasets": {},
    }
    for ds in datasets:
        ds_id = str(ds["id"])
        print(f"[audit] scanning dataset={ds_id} prefix={ds.get('api_prefix')!r} ...", flush=True)
        ds_report = _audit_dataset(
            pool,
            ds,
            workers=args.workers,
            max_linked_extra=args.max_linked_extra,
            **({"guide": guides[ds_id]} if ds_id in guides else {}),
        )
        report["datasets"][ds_id] = ds_report
        print(
            f"[audit] done {ds_id} in {ds_report['elapsed_seconds']}s: "
            f"catalog={ds_report['catalog']['fetched_unique']}/{ds_report['catalog']['expected_total']} "
            f"scanned={ds_report['detail_scan']['total_unique_scanned']} "
            f"failed={ds_report['detail_scan']['failed_count']} "
            f"ssr_hits={len(ds_report['ssr_audit']['hits'])}",
            flush=True,
        )

    report["violations"] = violations(
        report, args.max_skipped, catalog_version=args.catalog_version, guide_pins=tuple(args.guide_pin)
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[audit] saved report to {args.output.as_posix()}", flush=True)
    return 1 if args.strict and report["violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
