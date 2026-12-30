"""Admit and bind acquisition evidence to results from the selected repository."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
import re
import sqlite3
from typing import Any

from elden_rag.domain.acquisition import disputed_acquisition_field, sanitize_public_location
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse
from elden_rag.retrieval.base import SearchRequest, content_scope_allows, current_reader, current_record, normalize_query
from elden_rag.retrieval.description_target import obtain_subject
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.retrieval.query import description_text
from elden_rag.retrieval.route_frames import METHODS, off_topic, unsupported_prerequisite
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.map_routes import acquisition_evidence
from elden_rag.storage.repository import active_manifest


def _has_shop_slot(menu: dict[str, Any], offers: Sequence[dict[str, Any]]) -> bool:
    slot, member = menu.get("local_param_row_id"), menu["entity_id"]
    if not slot or not menu["acquisition_id"].endswith(f":{slot}:{member}"):
        return False
    return any(
        row.get("acquisition_id") == f"p10-shop:{slot}:{member}" and row.get("build_id") == menu["build_id"]
        and row.get("acquisition_type") == "merchant" and row.get("entity_id") == member
        and row.get("local_param_row_id") == slot and acquisition_evidence(row)
        for row in offers
    )


@dataclass(frozen=True, slots=True)
class RouteMatches:
    by_owner: dict[str, tuple[str, ...]]
    all_acquisitions: set[str]
    evidence_rows_by_id: dict[str, Mapping[str, Any]]

    @classmethod
    def find(cls, query: RouteQuery, request: SearchRequest, structured: StructuredRetriever) -> RouteMatches:
        owners: dict[str, tuple[str, ...]] = {}
        all_ids: set[str] = set()
        evidence: dict[str, Mapping[str, Any]] = {}
        repo = structured.repository
        if repo.public_only:
            return cls(owners, all_ids, evidence)
        masked_menus = frozenset()
        if query.methods == {"merchant"} and not (
            query.regions or query.location or query.additional_location or query.price or query.prerequisite
        ):
            plan = getattr(repo, "acquisition_repairs", None)
            if plan:
                masked_menus = plan.withheld_merchant_places
        candidates = structured.matching_acquisition_ids(request, query.metadata_matches)
        ids = sorted(candidates)
        for start in range(0, len(ids), 256):
            batch = ids[start:start + 256]
            records = repo.acquisitions_for_entities(batch)
            for eid in batch:
                accepted = {}
                offers = records.get(eid, ())
                for row in offers:
                    aid = row["acquisition_id"]
                    all_ids.add(aid)
                    if aid not in candidates[eid] or row.get("entity_id") != eid or row.get("build_id") != repo.build_id:
                        continue
                    if query.matches(row):
                        accepted[aid] = row
                    elif (aid in masked_menus and row.get("acquisition_type") == "merchant" and acquisition_evidence(row)
                          and _has_shop_slot(row, offers)):
                        # A matching shop slot can attest the method alone after a disputed place is removed.
                        accepted[aid] = row
                if accepted:
                    owners[eid] = tuple(sorted(accepted))
                    for aid in owners[eid][:3]:
                        evidence[aid] = {**accepted[aid], "evidence_type": "acquisition"}
        return cls(owners, all_ids, evidence)

    def bind(
        self, candidates: Sequence[FusedCandidate], *, allow_routes: bool,
        qualified: Mapping[str, Mapping[str, Any]] | None = None, minimum: int = 1,
    ) -> tuple[FusedCandidate, ...]:
        bound = []
        for candidate in candidates:
            if candidate.entity_id not in self.by_owner:
                continue
            allowed = self.by_owner[candidate.entity_id][:max(3, minimum)] if allow_routes else ()
            other = tuple(eid for eid in candidate.evidence_ids if eid not in self.all_acquisitions
                          and (qualified is None or qualified.get(eid, {}).get("evidence_type") != "acquisition"))
            if qualified is not None:
                allowed = tuple(aid for aid in allowed if aid in candidate.evidence_ids
                                and qualified.get(aid, {}).get("entity_id") == candidate.entity_id)
                if (allow_routes and not allowed) or len(allowed) + len(other) < minimum:
                    continue
            bound.append(replace(candidate, evidence_ids=(*allowed, *other)))
        return tuple(bound)


DESCRIPTION_ACQUISITION_FIELD = "acquisition.description"
_TALISMAN = re.compile(r"(?P<upgrade>(?:升级|强化)版?)?(?:护符|饰品)$")
_DESIGN_NOUN = r"(?:(?![的与或])[\u3400-\u9fff])+"
_DEPICTION = re.compile(
    r"(?:[\u3400-\u9fff]+(?:、[\u3400-\u9fff]+)*──\n)?"
    rf"(?P<verb>参考|以)(?:用于{_DESIGN_NOUN}(?:中|时)的)?(?P<first>{_DESIGN_NOUN})"
    rf"(?P<form>(?:与(?P<second>{_DESIGN_NOUN}))?的(?:形象|模样|形状))?制成的护符"
)
_SHAPE_NOUN = re.compile(
    r"(?P<anatomy>[单双两三四五六七八九十][头首翼角足臂尾眼])?"
    r"(?P<colour>[红橙黄绿青蓝紫白黑金银灰]色?)?(?P<outline>[弯直尖钩])?"
    r"(?P<subject>[\u3400-\u9fff]+)"
)
_EXCLUDED = re.compile(
    r"不|未|别|非|没有|无法|无需|排除|以外|之外|除外|或者|还是|质变|配装|材料|掉落|购买|暂时|短时间|一阵子|一段时间"
)
_MEMBER_FIELDS = (
    "entity_id", "game_id", "entity_type", "name_zh", "name_en", "description", "verification_status", "is_dlc",
)
_ROUTE_FIELDS = ("acquisition_id", "acquisition_type", "region", "location")
_DescriptionProjector = Callable[[ResultView, Mapping[str, Any], Mapping[str, Any]], ResultView | None]


def _available(row: Mapping[str, Any]) -> bool:
    return bool(
        row.get("availability", "available") == "available" and row.get("reviewed", True) is True
        and row.get("withdrawn", False) is False and row.get("revoked", False) is False
        and ("uses" not in row or isinstance(row["uses"], list) and "local" in row["uses"])
    )


def _paired(repository: Any, detail: Any, response: SearchResponse) -> bool:
    return _paired_build(repository, detail, response.build_id, response.request, response.query_plan)


def _paired_build(
    repository: Any, detail: Any, build: str, request: Mapping[str, Any], plan: Mapping[str, Any],
) -> bool:
    rag, mounted = getattr(repository, "manifest", {}), getattr(detail, "manifest", {})
    baseline, options = mounted.get("rag_baseline"), mounted.get("options")
    return bool(
        isinstance(baseline, Mapping) and isinstance(options, Mapping)
        and options.get("detail_game_version") == DETAIL_GAME_VERSION
        and baseline.get("build_id") == build == repository.build_id
        and baseline.get("database_sha256") and baseline["database_sha256"] == rag.get("database_sha256")
        and ("manifest_sha256" not in baseline or baseline["manifest_sha256"] == rag.get("manifest_sha256"))
        and all(m.get("overlay_base") is None and not m.get("public_only")
                and m.get("profile", "local-full") == "local-full" for m in (rag, mounted))
        and all(scope.get("dataset_id") in (None, "eldenring") for scope in
                (rag, mounted, request, plan, plan.get("diagnostics") or {}))
        and all(callable(getattr(repo, "acquisitions_for_entities", None)) for repo in (repository, detail))
    )


def _effect(text: str) -> str:
    if _EXCLUDED.search(text):
        return ""
    text = normalize_query(text).removeprefix("想让").removeprefix("能")
    text = re.sub(r"^在(?=.+时)", "", text).replace("时,能", "时").replace("时能", "时")
    # Some retrieval rewrites discard magnitude. Keep it outside the rewritten action.
    text = "".join(description_text(part) for part in re.split(r"(更?大幅|小幅)", text))
    text = re.sub(r"生命值?", "血量", text).replace("的上限", "上限")
    return re.sub("增加|抬高", "提升", text)


def _depicts_shape(depiction: str, requested: str) -> bool:
    design = _DEPICTION.fullmatch(depiction)
    if not design or (design["verb"] == "以" and not design["form"]):
        return False
    # Only the coordinated nouns describe the design. A single character must be a complete noun.
    nouns = (design["first"], design["second"])
    if requested in nouns:
        return True
    if len(requested) == 1:
        return False
    wanted = _SHAPE_NOUN.fullmatch(re.sub(r"(?<=[爪锤钩瓶叶])子$", "", requested))
    if not wanted:
        return False
    components = {key: value for key, value in wanted.groupdict().items() if value}
    for noun in nouns:
        shown = _SHAPE_NOUN.fullmatch(noun) if noun else None
        if shown and all(shown[key] == value for key, value in components.items()):
            return True
    return False


@dataclass(frozen=True, slots=True)
class DescriptionAcquisition:
    """A complete effect and appearance paired with one explicit acquisition question."""

    effect: str
    feature: str
    upgrade: bool

    @classmethod
    def parse(cls, response: SearchResponse, request: SearchRequest) -> DescriptionAcquisition | None:
        plan, conditions, original = response.query_plan, response.query_conditions, response.request
        # Destination projection can reconstruct the wording without the manual filters.
        if (original.get("query") != request.query or original.get("filters") or original.get("ignored_conditions")
                or original.get("require_all_terms") or original.get("automatic_conditions", True) is not True
                or original.get("stat_context", "any") != "any"
                or (original.get("entity_types") and "talisman" not in original["entity_types"])):
            return None
        if response.status != "ok":
            return None
        return cls.from_plan(request, plan, conditions)

    @classmethod
    def from_plan(
        cls, request: SearchRequest, plan: Mapping[str, Any], conditions: Mapping[str, Any],
    ) -> DescriptionAcquisition | None:
        if (plan.get("intent") not in ("entity_detail", "acquisition")
                or plan.get("entity_anchor_ids") or plan.get("identity_anchor_ids") or plan.get("mention_matches")
                or not conditions.get("description")
                or any(v for k, v in conditions.items() if k not in ("description", "entity_types", "applied"))
                or not request.automatic_conditions or request.ignored_conditions or request.filters.values()
                or request.numeric_conditions or request.condition_branches or request.manual_weapon_types
                or request.manual_armor_slots or request.catalog_regions or request.catalog_acquisition_types
                or request.require_all_terms or request.stat_context != "any" or request.semantic_queries):
            return None
        types = tuple(conditions.get("entity_types") or ())
        applied = tuple(item.get("id") for item in conditions.get("applied") or ())
        if (types, applied) not in (((), ()), (("talisman",), ("type",))):
            return None
        query = request.query.replace(" ", "").removeprefix("请问").rstrip("?。")
        if _EXCLUDED.search(query) or off_topic(query) or unsupported_prerequisite(query):
            return None
        subject = obtain_subject(query)
        target = _TALISMAN.search(subject)
        if not target:
            return None
        clues = subject[:target.start()].removesuffix("的").replace(",", "的")
        action, _, feature = clues.rpartition("的")
        if not action or not feature or not re.fullmatch(r"[\u3400-\u9fff]+", clues):
            return None
        effect = _effect(action)
        if not re.fullmatch(r"(?:[\u3400-\u9fff]+时)?(?:更?大幅|小幅)?(?:提升|强化|降低|减少|恢复).+", effect):
            return None
        return cls(effect, feature, bool(target["upgrade"]))

    def matches(self, name: str, description: str) -> bool:
        if self.upgrade and not re.search(r"\+[1-9]\d*$", normalize_query(name)):
            return False
        summary, _, body = description.partition("\n\n")
        actual = _effect(summary.rstrip("。"))
        if self.effect != actual and self.effect != re.sub(r"更?大幅|小幅", "", actual):
            return False
        # Only the opening depiction can establish appearance. Later lore often describes another object.
        depiction = body.partition("。")[0]
        if _EXCLUDED.search(depiction):
            return False
        shape = re.fullmatch(r"(.+?)(?:外形|形状|造型|形)", self.feature)
        if shape:
            return _depicts_shape(depiction, shape[1])
        return bool(re.fullmatch(r"(?:镶有|镶嵌着?|刻有|绘有|饰有)" + re.escape(self.feature)
                                 + r"的(?:护符|链坠)", depiction.replace("\n", "")))


def _own_description(
    row: ResultView, entity: Mapping[str, Any], evidence: Mapping[str, Mapping[str, Any]], build: str,
) -> bool:
    preview = row.preview
    if not preview or preview.kind != "description":
        return False
    member = re.fullmatch(r"er:accessory:([0-9]+)", row.entity_id)
    if not member or entity.get("game_id") != f"Accessory:{member[1]}":
        return False
    for hit in row.evidence:
        raw = evidence.get(hit.evidence_id, {})
        if (hit.evidence_id not in preview.evidence_ids or hit.entity_id != row.entity_id
                or hit.evidence_type != "chunk" or hit.evidence_kind != "original_text" or hit.strength != "direct"
                or not _available(raw) or raw.get("build_id") != build or raw.get("content_type") != "item_description"
                or raw.get("evidence_type") != "chunk" or not hit.chunk_id or raw.get("chunk_id") != hit.chunk_id
                or raw.get("evidence_kind") != hit.evidence_kind or raw.get("evidence_strength") != hit.strength
                or raw.get("entity_id") not in (None, row.entity_id) or raw.get("member_id") not in (None, row.entity_id)
                or raw.get("game_version") not in (None, DETAIL_GAME_VERSION)
                or raw.get("is_dlc") not in (None, entity.get("is_dlc"))
                or raw.get("evidence_id") != hit.evidence_id or raw.get("text") != hit.text
                or raw.get("title") != entity["name_zh"] or row.entity_id not in (raw.get("entity_ids") or ())
                or entity["description"] not in (hit.text or "")):
            continue
        if hit.source_refs and hit.source_refs == raw.get("sources") and all(
            _available(ref) and ref.get("kind") in (None, "fact") and ref in row.source_refs
            and ref.get("dataset") in ("elden-ring-msg", "eldenring-local-game")
            and ref.get("game_version") in (None, DETAIL_GAME_VERSION)
            and re.fullmatch(r"[0-9a-f]{40}|(?:sha256:)?[0-9a-f]{64}", str(ref.get("revision") or ""))
            and ref.get("record_ids") == [member[1]] and "AccessoryInfo.fmg" in str(ref.get("table") or "").split("+")
            for ref in hit.source_refs
        ):
            return True
    return False


def _verified_routes(
    rows: Sequence[dict[str, Any]], entity: Mapping[str, Any], build: str,
) -> dict[str, dict[str, Any]]:
    """Only unconditional, product-labelled locations with both item and place provenance."""
    owner = entity["entity_id"]
    verified = {}
    for raw in rows:
        aid = raw.get("acquisition_id")
        origin, lot = raw.get("source_record_id"), raw.get("local_param_row_id")
        if (raw.get("build_id") != build or raw.get("entity_id") != owner
                or raw.get("member_id", owner) != owner or raw.get("source_entity_id")
                or raw.get("requirements") or raw.get("prerequisites") or raw.get("earliest_stage")
                or not _available(raw)
                or raw.get("verification_status") != "verified_item_id_with_derived_region"
                or raw.get("acquisition_type") not in METHODS or not acquisition_evidence(raw)
                or disputed_acquisition_field(raw)
                or not all(isinstance(key, str) and key.isdigit() for key in (origin, lot))
                or aid != f"er-ap:{origin}:{lot}:{owner}"):
            continue
        refs = {ref["source_id"]: ref.get("revision") for ref in raw["source_refs"]}
        if (len(raw["source_refs"]) != 2
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(refs.get("local_regulation")))
                or not re.fullmatch(r"[0-9a-f]{40}", str(refs.get("er_archipelago_locations")))):
            continue
        region, location = sanitize_public_location(raw.get("region")), sanitize_public_location(raw.get("location"))
        prefix = f"{region} :: {entity['name_en']} - "
        if (region and region == raw["region"] and location and location == raw["location"]
                and location.startswith(prefix) and sanitize_public_location(location[len(prefix):])):
            if aid in verified:
                return {}
            verified[aid] = raw
    return verified


def _acquisition_hydration(response: SearchResponse) -> Mapping[str, Any]:
    """Only the default acquisition contract can have filtered away a matching item description."""
    if response.retrieval_profile != "hybrid" or response.query_plan.get("intent") != "acquisition":
        return {}
    hydration = (response.query_plan.get("diagnostics") or {}).get("evidence_hydration") or {}
    if not isinstance(hydration, Mapping) or not isinstance(hydration.get("evidence_by_entity"), Mapping):
        return {}
    if hydration.get("contract") != {
        "intent": "acquisition", "evidence_types": ["acquisition"], "minimum_evidence_count": 1,
        "source_required": True, "relationship_mode": "none", "required_relationship_ids": [],
    }:
        return {}
    return hydration


@dataclass
class PairedRouteReader:
    """Request-local batch reader for a descriptive acquisition query.

    An obsolete lookup can identify a key to check, never supply its value.
    Only the current independent item and route tables can attest that key.
    """

    repository: Any
    detail: Any
    request: SearchRequest
    plan: Mapping[str, Any]
    description: DescriptionAcquisition
    route_only: set[str] = field(default_factory=set, init=False)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.repository, name)

    def get_evidence_many(self, ids: Sequence[str]) -> Mapping[str, Mapping[str, Any]]:
        rows = self.repository.get_evidence_many(ids)
        if not isinstance(rows, Mapping):
            return rows
        replacements = self.refresh(ids, rows)
        return {**rows, **replacements} if replacements else rows

    def _current(self, build: str, edition: str) -> bool:
        return bool(
            build and edition and self.detail.build_id == edition and self.repository is not self.detail
            and all(current_reader(reader) and getattr(reader, "public_only", None) is False
                    and not getattr(reader, "is_mod_guide", False) and not getattr(reader, "_overlay_mode", False)
                    and active_manifest(reader.manifest, reader.build_id)
                    for reader in (self.repository, self.detail))
            and _paired_build(self.repository, self.detail, build, {}, self.plan)
        )

    def refresh(
        self, ids: Sequence[str], rows: Mapping[str, Mapping[str, Any]], *, retained: SearchResponse | None = None,
    ) -> dict[str, Mapping[str, Any]]:
        build = self.repository.build_id
        stale = {}
        for key in ids:
            if not key.startswith("er-ap:"):
                continue
            raw = rows.get(key)
            if (not isinstance(raw, Mapping) or raw.get("evidence_type") != "acquisition"
                    or not isinstance(raw.get("build_id"), str) or not raw["build_id"] or raw["build_id"] == build
                    or raw.get("acquisition_id") != key or raw.get("evidence_id", key) != key
                    or not _available(raw) or not acquisition_evidence(raw)
                    or any(raw.get(part) for part in ("payload", "source_ref", "sources"))):
                continue
            owner = raw.get("entity_id")
            if (not isinstance(owner, str) or key.split(":", 3)[-1] != owner
                    or self.request.allowed_entity_ids is not None and owner not in self.request.allowed_entity_ids
                    or any(raw.get(k, owner) != owner for k in ("member_id", "owner_entity_id"))
                    or not all(current_record(self.repository, ref, owner) for ref in raw["source_refs"])):
                continue
            stale[owner] = key
        if not stale:
            return {}
        if retained is not None:
            admitted = _acquisition_hydration(retained).get("evidence_by_entity", {})
            stale = {eid: key for eid, key in stale.items() if admitted.get(eid) == [key]}
        try:
            edition = getattr(self.detail, "build_id", None)
            if not stale or not self._current(build, edition):
                return {}
            owners = list(stale)
            entities = self.repository.get_entities_many(owners)
            displayed = self.detail.get_entities_many(owners)
            search = self.repository.acquisitions_for_entities(owners)
            detail = self.detail.acquisitions_for_entities(owners)
            result = {}
            for eid, key in stale.items():
                entity, other = entities.get(eid), displayed.get(eid)
                if (not current_record(self.repository, entity, eid) or not current_record(self.detail, other, eid)
                        or entity.get("entity_id") != eid or entity.get("build_id") != build
                        or other.get("build_id") != edition or entity.get("entity_type") != "talisman"
                        or entity.get("verification_status") != "verified_by_game_id"
                        or not all(entity.get(k) for k in ("game_id", "name_zh", "name_en", "description"))
                        or any(entity.get(k) != other.get(k) for k in _MEMBER_FIELDS)
                        or not content_scope_allows(entity.get("is_dlc"), self.request.content_scope)
                        or not self.description.matches(entity["name_zh"], entity["description"])):
                    continue
                left, right = search.get(eid, ()), detail.get(eid, ())
                if len(left) != 1 or len(right) != 1:
                    continue
                first = _verified_routes(left, entity, build)
                second = _verified_routes(right, other, edition)
                if first.keys() != {key} or second.keys() != {key}:
                    continue
                route, mounted = first[key], second[key]
                fields = (*_ROUTE_FIELDS, "source_refs")
                if (all(current_record(reader, row, eid) and row.get("evidence_id", key) == key
                        and row.get("evidence_type", "acquisition") == "acquisition"
                        and all(part not in row or current_record(reader, row[part], eid)
                                for part in ("payload", "source_ref"))
                        for reader, row in ((self.repository, route), (self.detail, mounted)))
                        and all(route[k] == mounted[k] for k in fields)):
                    result[key] = {**{k: route[k] for k in fields}, "entity_id": eid, "build_id": build,
                                   "evidence_type": "acquisition", "publicly_releasable": False, "_route_only": True}
            if not self._current(build, edition):
                return {}
            self.route_only.update(result)
            return result
        except (RepositoryVersionError, OSError, sqlite3.Error, AttributeError, KeyError, TypeError, ValueError):
            return {}


def _own_hydrated_route(
    row: ResultView, entity: Mapping[str, Any], evidence: Mapping[str, Mapping[str, Any]],
    hydration: Mapping[str, Any],
) -> bool:
    if (not hydration or row.preview is not None or len(row.evidence) != 1
            or not {"text", "semantic"}.intersection(row.matched_fields)
            or any(field.startswith("acquisition") for field in row.matched_fields)):
        return False
    hit = row.evidence[0]
    aid = hit.evidence_id
    raw = evidence.get(aid)
    if (not raw or raw.get("_route_only") or aid in hydration.get("route_only_ids", ())
            or raw.get("evidence_type") != "acquisition" or hit.entity_id != row.entity_id
            or hit.evidence_type != "acquisition" or hit.chunk_id or hit.text
            or hydration["evidence_by_entity"].get(row.entity_id) != [aid]
            or aid not in _verified_routes([dict(raw)], entity, entity["build_id"])):
        return False
    return (hit.structured_fact == {key: raw[key] for key in _ROUTE_FIELDS}
            and hit.source_refs == raw["source_refs"] and all(ref in row.source_refs for ref in hit.source_refs))


def _original_descriptions(
    pending: Mapping[str, ResultView], entities: Mapping[str, Mapping[str, Any]], repository: Any,
    hydration: Mapping[str, Any], hydrated_rows: Mapping[str, Mapping[str, Any]] | None,
    project: _DescriptionProjector,
) -> dict[str, ResultView]:
    # Retained pages keep the original hydration IDs but never the text. Only
    # re-read visible owners and accept the same IDs that were read at ranking.
    loaded = frozenset(hydration.get("evidence_row_ids") or ())
    if not loaded:
        return {}
    if hydrated_rows is None:
        read = getattr(repository, "chunks_for_evidence", None)
        if not callable(read):
            return {}
        grouped = read(list(pending), content_types=frozenset({"item_description"}))
    else:
        grouped = defaultdict(list)
        for key, raw in hydrated_rows.items():
            if (key != raw.get("evidence_id") or raw.get("evidence_type") != "chunk"
                    or raw.get("content_type") != "item_description"):
                continue
            for eid in raw.get("entity_ids") or ():
                if eid in pending:
                    grouped[eid].append(raw)
    restored = {}
    for eid, row in pending.items():
        if row.evidence[0].evidence_id not in loaded:
            continue
        entity = entities[eid]
        for raw in grouped.get(eid, ()):
            key = raw.get("evidence_id")
            if (not isinstance(key, str) or not key or key not in loaded or key == row.evidence[0].evidence_id
                    or raw.get("evidence_type", "chunk") != "chunk" or raw.get("content_type") != "item_description"
                    or raw.get("text") != f"{entity['name_zh']}\n\n{entity['description']}"):
                continue
            chunk = {**raw, "evidence_type": "chunk", "publicly_releasable": False}
            staged = project(row, entity, chunk)
            if staged is not None and _own_description(staged, entity, {key: chunk}, repository.build_id):
                restored[eid] = staged
                break
    return restored


def attach_description_acquisition(
    response: SearchResponse, request: SearchRequest, repository: Any, detail: Any,
    entities: Mapping[str, Mapping[str, Any]], evidence: Mapping[str, Mapping[str, Any]], *,
    dataset: str | None, display_entities: Mapping[str, Mapping[str, Any]] | None = None,
    project_description: _DescriptionProjector | None = None,
    hydrated_rows: Mapping[str, Mapping[str, Any]] | None = None,
) -> None:
    """Supplement strong page results only after ranking and only with a paired local edition."""
    if (not request.allow_local_descriptions or repository is detail or dataset not in (None, "eldenring")
            or any(getattr(repo, "public_only", None) is not False or getattr(repo, "is_mod_guide", False)
                   or getattr(repo, "_overlay_mode", False) for repo in (repository, detail))):
        return
    description = DescriptionAcquisition.parse(response, request)
    if description is None or not _paired(repository, detail, response):
        return
    hydration = _acquisition_hydration(response)
    selected, pending = {}, {}
    for group in response.groups:
        for row in group.results:
            eid = row.entity_id
            entity = entities.get(eid)
            if (not entity or not _available(entity) or entity.get("entity_id") != eid
                    or entity.get("build_id") != response.build_id
                    or entity.get("verification_status") != "verified_by_game_id"
                    or entity.get("entity_type") != "talisman" or row.entity_type != "talisman"
                    or (row.variants and not any(v.get("entity_id") == eid for v in row.variants))
                    or (request.entity_types and row.entity_type not in request.entity_types)
                    or (request.allowed_entity_ids is not None and eid not in request.allowed_entity_ids)
                    or not content_scope_allows(entity.get("is_dlc"), request.content_scope)
                    or row.matching_configurations or "fuzzy" in row.hit_channels or "numeric_conditions" in row.matched_fields
                    or not {"bm25", "vector"}.intersection(row.channels)
                    or not entity.get("name_zh") or not entity.get("name_en") or not entity.get("description")
                    or not description.matches(entity["name_zh"], entity["description"])):
                continue
            if any(e.evidence_type == "acquisition" for e in row.evidence):
                if project_description and _own_hydrated_route(row, entity, evidence, hydration):
                    pending[eid] = row
            elif _own_description(row, entity, evidence, response.build_id):
                selected[eid] = row
    restored = {}
    try:
        if pending and project_description:
            restored = _original_descriptions(pending, entities, repository, hydration, hydrated_rows, project_description)
            selected.update((eid, pending[eid]) for eid in restored)
        if not selected:
            return
        if display_entities is None:
            display_entities = detail.get_entities_many(selected)
        eligible = [
            eid for eid in selected if (display := display_entities.get(eid)) and _available(display)
            and display.get("build_id") == detail.build_id
            and all(display.get(key) == entities[eid].get(key) for key in _MEMBER_FIELDS)
        ]
        if not eligible:
            return
        search_rows = repository.acquisitions_for_entities(eligible)
        detail_rows = detail.acquisitions_for_entities(eligible)
    except (RepositoryVersionError, OSError, sqlite3.Error):
        return
    for eid in eligible:
        paths = _verified_routes(search_rows.get(eid, ()), entities[eid], response.build_id)
        mounted = _verified_routes(detail_rows.get(eid, ()), entities[eid], detail.build_id)
        for aid, record in paths.items():
            if aid not in mounted or any(record[k] != mounted[aid][k] for k in (*_ROUTE_FIELDS, "source_refs")):
                continue
            row = selected[eid]
            fact = {key: record[key] for key in _ROUTE_FIELDS}
            if eid in restored:
                route = row.evidence[0]
                if route.structured_fact != fact or route.source_refs != record["source_refs"]:
                    continue
                addition = restored[eid].evidence[0]
                row.preview = restored[eid].preview
            else:
                addition = EvidenceView(
                    evidence_id=aid, entity_id=eid, evidence_type="acquisition", publicly_releasable=False,
                    structured_fact=fact, source_refs=record["source_refs"],
                )
            row.evidence.append(addition)
            row.matched_fields.append(DESCRIPTION_ACQUISITION_FIELD)
            for ref in addition.source_refs:
                if ref not in row.source_refs:
                    row.source_refs.append(ref)
            break
