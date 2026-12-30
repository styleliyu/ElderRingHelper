"""Exact name and alias retrieval for short, identity-sensitive queries."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
import hashlib
from pathlib import Path
import re
from typing import Any
import unicodedata

from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.retrieval.base import (
    Candidate,
    SearchRequest,
    coerce_request,
    content_scope_allows,
    current_reader,
    current_record,
)
from elden_rag.retrieval.fuzzy import FuzzyAliasIndex, FuzzySearchConfig
from elden_rag.retrieval.name_terms import current_alias, title_matches
from elden_rag.retrieval.ranking import RankingConfig, load_ranking_config
from elden_rag.retrieval.readers import ExactReader


_ROOT = Path(__file__).resolve().parents[3]
_NAMED_RECORDS = {"item_description", "character_profile", "location", "other"}
_BASE_PLACE_LABEL = re.compile(
    r"(?:交界地|地下区域|宁姆格福|啜泣半岛|湖之利耶尼亚|亚坛高原|格密尔火山|盖利德|桂奥尔龙墓|巨人山顶|化圣雪原)"
    r"(?:·第[1-9][0-9]*处)?"
)
_DLC_PLACE_LABEL = re.compile(r"(?:幽影之地|墓地平原|幽影亚坛|谷底森林|青蓝海岸)(?:·第[1-9][0-9]*处)?")


def _local_place_record(row: Mapping[str, Any]) -> bool:
    return (
        row.get("availability", "available") == "available" and row.get("reviewed", True) is True
        and row.get("withdrawn", False) is False and row.get("revoked", False) is False
        and ("uses" not in row or isinstance(row["uses"], list) and "local" in row["uses"])
        and row.get("game_version") in (None, DETAIL_GAME_VERSION)
    )


def _local_place_build(repository: ExactReader) -> str | None:
    manifest = getattr(repository, "manifest", None)
    if (getattr(repository, "public_only", None) is not False or getattr(repository, "is_mod_guide", False)
            or getattr(repository, "_overlay_mode", False) or getattr(repository, "_closed", False)
            or not isinstance(manifest, Mapping) or manifest.get("overlay_base") is not None
            or manifest.get("profile", "local-full") != "local-full" or manifest.get("public_only")
            or manifest.get("dataset_id") not in (None, "eldenring") or not _local_place_record(manifest)):
        return None
    options = manifest.get("options", {})
    build = repository.build_id
    if (not isinstance(options, Mapping) or options.get("detail_game_version", DETAIL_GAME_VERSION) != DETAIL_GAME_VERSION
            or manifest.get("active_build_id") != build or manifest.get("build_id", build) != build):
        return None
    return build


def _original_place_title(
    repository: ExactReader, entity_id: str, entity: dict[str, Any], chunk: dict[str, Any],
) -> bool:
    """Only the member's complete PlaceName record can support a disambiguated name."""
    build = _local_place_build(repository)
    record = entity_id.removeprefix("er:place:")
    dlc = entity.get("is_dlc")
    if (not build or not re.fullmatch("[0-9]+", record) or entity_id != f"er:place:{record}"
            or entity.get("entity_id") != entity_id or entity.get("game_id") != f"Place:{record}"
            or entity.get("verification_status") != "verified_by_game_id" or dlc not in (0, 1)
            or entity.get("build_id") != build or chunk.get("build_id") != build
            or not _local_place_record(entity) or not _local_place_record(chunk)):
        return False
    title, _, suffix = entity["name_zh"].rpartition("（")
    label = suffix.removesuffix("）")
    region = _DLC_PLACE_LABEL if dlc else _BASE_PLACE_LABEL
    if (not title.strip() or not suffix.endswith("）") or title != chunk.get("title") or title != chunk.get("text")
            or not (region.fullmatch(label) or label == entity.get("name_en") and re.search("[A-Za-z]", label))):
        return False

    # The original base-game export lacks a DLC flag. Its document namespace,
    # source file and record must agree independently of any display suffix.
    document = f"zhocn-dlc:place:{record}" if dlc else f"zhocn:place:{record}"
    sources = chunk.get("sources")
    if (not isinstance(sources, list) or len(sources) != 1 or not isinstance(sources[0], Mapping)
            or chunk.get("is_dlc") not in ((1,) if dlc else (None, 0))
            or chunk.get("entity_ids") != [entity_id]
            or any(row.get(key) not in (None, entity_id) for row in (entity, chunk, sources[0])
                   for key in ("member_id", "entity_id", "owner_entity_id"))
            or chunk.get("document_ids") != [document]
            or chunk.get("document_spans") != [
                {"document_id": document, "document_sequence": 0, "start": 0, "end": len(title)}
            ]):
        return False
    source = sources[0]
    return (
        _local_place_record(source) and source.get("kind") in (None, "fact")
        and source.get("is_dlc") in (None, dlc) and source.get("build_id", build) == build
        and source.get("table") == "PlaceName.fmg" and source.get("record_ids") == [record]
        and source.get("dataset") == ("eldenring-local-game" if dlc else "elden-ring-msg")
        and source.get("file") == ("zhocn/item_dlc02.msgbnd.dcx" if dlc else "zhocn/item.msgbnd.dcx.json")
        and re.fullmatch("[0-9a-f]{64}" if dlc else "[0-9a-f]{40}", str(source.get("revision"))) is not None
        and chunk.get("content_type") == "location" and chunk.get("language") == "zh-CN"
        and chunk.get("evidence_type", "chunk") == "chunk" and chunk.get("evidence_kind") == "original_text"
        and chunk.get("evidence_strength") == "direct" and chunk.get("sequence_count") == 1
        and chunk.get("sequence_index") == 0 and chunk.get("publicly_releasable") == 0
        and chunk.get("content_hash") == "sha256:" + hashlib.sha256(title.encode()).hexdigest()
        and re.fullmatch("chunk:[0-9a-f]{32}", str(chunk.get("chunk_id"))) is not None
        and chunk.get("evidence_id") == "evidence:" + chunk["chunk_id"][6:]
    )


def _owned_passage(chunk: dict[str, Any], description: str, text: str) -> bool:
    """Some upgrade records repeat the complete base description under their own title."""
    if description and text.partition("\n")[2].strip() == description:
        return True
    return (
        chunk.get("content_type") == "character_profile"
        and len(chunk["entity_ids"]) == 1
        and any(isinstance(source, dict) and source.get("table") == "biography"
                for source in chunk.get("sources") or ())
    )


class ExactRetriever:
    """Match names and aliases, with an independently bounded typo fallback."""

    channel = "exact"

    _WEIGHT_BY_ALIAS_TYPE = {
        "name_zh": "exact_name_zh",
        "name_en": "exact_name_en",
        "alias": "exact_alias",
        "shared_alias": "exact_shared_alias",
        "form_alias": "exact_form_alias",
        "evidence_alias": "exact_evidence_alias",
        "entity_anchor": "exact_alias",
        "form_anchor": "exact_form_alias",
    }

    def __init__(
        self,
        repository: ExactReader,
        *,
        ranking_config: RankingConfig | None = None,
        ranking_config_path: Path | str | None = None,
        fuzzy_config: FuzzySearchConfig | None = None,
        fuzzy_config_path: Path | str | None = None,
        evidence_limit: int = 5,
    ) -> None:
        if evidence_limit < 0 or evidence_limit > 10000:
            raise ValueError("evidence_limit must be between 0 and 10000")
        self.repository = repository
        self.ranking = ranking_config or load_ranking_config(
            ranking_config_path or _ROOT / "config" / "rag" / "ranking.toml"
        )
        self.fuzzy_config = fuzzy_config or FuzzySearchConfig.from_toml(
            fuzzy_config_path or _ROOT / "config" / "rag" / "fuzzy.toml"
        )
        self._fuzzy_index: FuzzyAliasIndex | None = None
        self._fuzzy_diagnostics: dict[str, Any] = self._empty_fuzzy_diagnostics()
        self.evidence_limit = evidence_limit

    @property
    def fuzzy_diagnostics(self) -> dict[str, Any]:
        return dict(self._fuzzy_diagnostics)

    @staticmethod
    def _empty_fuzzy_diagnostics() -> dict[str, Any]:
        return {
            "candidate_count": 0,
            "candidate_truncated": False,
            "result_count": 0,
        }

    def retrieve(self, request: SearchRequest | str, **kwargs: Any) -> tuple[Candidate, ...]:
        # P2.2 may provide an entity boundary discovered inside a long query.
        # These are deliberately separate from SearchRequest so the public
        # request contract remains unchanged.
        anchor_entity_ids = tuple(
            dict.fromkeys(str(value) for value in kwargs.pop("anchor_entity_ids", ()) if str(value))
        )
        anchor_kind = str(kwargs.pop("anchor_kind", "entity"))
        anchor_reason = str(kwargs.pop("anchor_reason", "explicit mention anchor"))
        allow_fuzzy = kwargs.pop("allow_fuzzy", True)
        if type(allow_fuzzy) is not bool:
            raise TypeError("allow_fuzzy must be boolean")
        request = coerce_request(request, **kwargs)
        allowed = request.allowed_entity_ids
        if allowed is not None:
            anchor_entity_ids = tuple(entity_id for entity_id in anchor_entity_ids if entity_id in allowed)
        scope_kwargs = {"allowed_entity_ids": allowed} if allowed is not None else {}
        self._fuzzy_diagnostics = self._empty_fuzzy_diagnostics()
        if (allowed is not None and not allowed) or not current_reader(self.repository):
            return ()
        aliases = list(
            self.repository.find_alias_matches(
                request.normalized_query, limit=10000,
                entity_types=request.entity_types, content_scope=request.content_scope,
                **scope_kwargs,
            )
        )
        name_finder = getattr(self.repository, "find_name_contains", None)
        if callable(name_finder):
            aliases.extend(name_finder(
                request.normalized_query, limit=10000,
                entity_types=request.entity_types, content_scope=request.content_scope,
                **scope_kwargs,
            ))
        aliases = [
            match for match in aliases
            if allowed is None or match["entity_id"] in allowed
            if current_alias(self.repository, match)
            if (not request.entity_types or match["entity"].get("entity_type") in request.entity_types)
            and content_scope_allows(match["entity"].get("is_dlc"), request.content_scope)
        ]
        has_exact_match = any(str(match.get("match_kind", "exact")) == "exact" for match in aliases)
        fragments = []
        if (not has_exact_match and not anchor_entity_ids and callable(name_finder)
                and not getattr(self.repository, "is_mod_guide", False) and " " in request.normalized_query):
            fragments = title_matches(request, name_finder, tuple(request.normalized_query.split()), repository=self.repository)
            aliases.extend(fragments)
        if allow_fuzzy and not fragments and not anchor_entity_ids and not has_exact_match and self.fuzzy_config.enabled:
            if self._fuzzy_index is None:
                self._fuzzy_index = FuzzyAliasIndex(self.repository, self.fuzzy_config)
            aliases.extend(self._fuzzy_index.find(request))
            self._fuzzy_diagnostics = dict(self._fuzzy_index.last_diagnostics)
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        seen_matches: set[tuple[str, str, str]] = set()
        for match in aliases:
            key = (
                str(match["entity_id"]),
                str(match["alias_type"]),
                self._normalise_name(str(match["alias"])),
            )
            if key in seen_matches:
                continue
            seen_matches.add(key)
            grouped[match["entity_id"]].append(match)

        if anchor_entity_ids:
            # Resolve metadata by stable ID only.  The resolver has already
            # decided that the mention is explicit; this path must not turn a
            # long sentence into a broad substring search.
            for entity_id in anchor_entity_ids:
                if allowed is not None and entity_id not in allowed:
                    continue
                entity = self.repository.get_entity(entity_id)
                if not current_record(self.repository, entity, entity_id):
                    continue
                if request.entity_types and entity.get("entity_type") not in request.entity_types:
                    continue
                if not content_scope_allows(entity.get("is_dlc"), request.content_scope):
                    continue
                grouped[entity_id].append(
                    {
                        "entity_id": entity_id,
                        "alias": str(entity.get("name_zh") or entity.get("name_en") or entity_id),
                        "alias_type": f"{anchor_kind}_anchor",
                        "entity": entity,
                        "match_kind": "exact",
                    }
                )

        # Rank the cheap match metadata first.  Partial-name searches can
        # legitimately match hundreds of entities (especially one CJK
        # character such as ``龙``); hydrating evidence before applying the
        # request limit turns that into an N+1 query storm.
        ranked_groups: list[tuple[float, str, list[dict[str, Any]]]] = []
        for entity_id, matches in grouped.items():
            matches.sort(
                key=lambda item: (
                    self._match_kind_order(item.get("match_kind", "exact")),
                    -self.ranking.weight(self._WEIGHT_BY_ALIAS_TYPE.get(item["alias_type"], "exact_alias")),
                    item["alias_type"],
                    item["alias"],
                )
            )
            score = max(self._match_score(match) for match in matches)
            ranked_groups.append((score, entity_id, matches))

        ranked_groups.sort(key=lambda item: (-item[0], item[1]))
        selected_groups = ranked_groups[: request.limit]
        chunks_by_entity: dict[str, tuple[dict[str, Any], ...]] | None = None
        batch_chunks = getattr(self.repository, "chunks_for_entities", None)
        if self.evidence_limit and callable(batch_chunks) and selected_groups:
            chunks_by_entity = batch_chunks(
                (entity_id for _, entity_id, _ in selected_groups),
                limit=max(self.evidence_limit, 200),
            )
        candidates: list[Candidate] = []
        for score, entity_id, matches in selected_groups:
            best = matches[0]
            entity = best["entity"]
            fields = tuple(dict.fromkeys(match["alias_type"] for match in matches))
            evidence_ids = self._evidence_ids(
                entity_id,
                entity,
                allow_local_descriptions=request.allow_local_descriptions,
                chunks=(
                    chunks_by_entity.get(entity_id, ())
                    if chunks_by_entity is not None
                    else None
                ),
            )
            # Recheck after evidence reads, only for groups in the result window.
            if not all(current_alias(self.repository, match) for match in matches):
                continue
            matched_values = tuple(dict.fromkeys(str(match["alias"]) for match in matches))
            reasons = tuple(
                self._match_reason(match) for match in matches
            )
            candidates.append(
                Candidate(
                    entity_id=entity_id,
                    channel=self.channel,
                    matched_fields=fields,
                    raw_score=score,
                    evidence_ids=evidence_ids,
                    build_id=self.repository.build_id,
                    reasons=reasons,
                    diagnostics={
                        "query": request.normalized_query,
                        **({"matched_terms": best["name_terms"], "all_terms": True}
                           if "name_terms" in best else {}),
                        "matched_values": matched_values,
                        "alias_types": fields,
                        "primary_alias_type": str(best["alias_type"]),
                        "name_match_kinds": tuple(
                            dict.fromkeys(str(match.get("match_kind", "exact")) for match in matches)
                        ),
                        "primary_name_match_kind": str(
                            best.get("match_kind", "exact")
                        ),
                        "entity_type": entity["entity_type"],
                        "name_zh": entity.get("name_zh"),
                        "name_en": entity.get("name_en"),
                        "game_id": entity.get("game_id"),
                        "identity_id": entity.get("identity_id"),
                        "form_id": entity.get("form_id"),
                        "identity_primary": entity.get("identity_primary"),
                        "is_dlc": bool(entity["is_dlc"]),
                        "ranking_config_version": self.ranking.config_version,
                        "ranking_config_sha256": self.ranking.sha256,
                        "evidence_count": len(evidence_ids),
                        "admission_reason": (
                            anchor_reason if anchor_entity_ids else
                            "all query terms in one formal name" if "name_terms" in best else "explicit exact alias"
                        ),
                        "explicit_anchor": bool(anchor_entity_ids),
                        "hit_channel": (
                            "fuzzy"
                            if str(best.get("match_kind", "exact")) == "fuzzy"
                            else "exact"
                        ),
                        "fuzzy_config_version": self.fuzzy_config.config_version,
                        "fuzzy_config_sha256": self.fuzzy_config.sha256,
                        "edit_distance": best.get("edit_distance"),
                        "similarity": best.get("similarity"),
                        "fuzzy_candidate_count": best.get("fuzzy_candidate_count", 0),
                        "fuzzy_candidate_truncated": bool(
                            best.get("fuzzy_candidate_truncated", False)
                        ),
                        "admission_class": (
                            "competitive"
                            if str(best.get("match_kind", "exact")) == "fuzzy"
                            else "hard_anchor"
                        ),
                    },
                )
            )
        return tuple(candidates) if current_reader(self.repository) else ()

    def _evidence_ids(
        self,
        entity_id: str,
        entity: dict[str, Any],
        *,
        chunks: tuple[dict[str, Any], ...] | None = None,
        allow_local_descriptions: bool = True,
    ) -> tuple[str, ...]:
        if self.evidence_limit == 0:
            return ()
        if chunks is None:
            chunks = self.repository.chunks_for_entity(
                entity_id,
                limit=max(self.evidence_limit, 200),
            )
        name_zh = self._normalise_name(str(entity.get("name_zh") or ""))
        name_en = self._normalise_name(str(entity.get("name_en") or ""))
        names = tuple(value for value in (name_zh, name_en) if value)
        description = str(entity.get("description") or "").strip()
        ranked: list[tuple[int, dict[str, Any]]] = []
        public_summaries: list[dict[str, Any]] = []
        public_only = bool(getattr(self.repository, "public_only", False))
        has_text = False
        for chunk in chunks:
            if not chunk.get("evidence_id") or not current_record(self.repository, chunk, entity_id):
                continue
            owners = chunk.get("entity_ids")
            if owners is not None and (not isinstance(owners, (list, tuple)) or entity_id not in owners):
                continue
            text = str(chunk.get("text") or "")
            if text:
                has_text = True
            first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
            first_key = self._normalise_name(first_line)
            if first_key and name_zh and first_key == name_zh:
                rank = 0
            elif first_key and name_en and first_key == name_en:
                rank = 1
            elif first_key and name_zh and (
                first_key.startswith(name_zh) or first_key.endswith(name_zh)
            ):
                rank = 2
            elif first_key and name_en and (
                first_key.startswith(name_en) or first_key.endswith(name_en)
            ):
                rank = 3
            else:
                rank = 4
            if public_only:
                title = self._normalise_name(str(chunk.get("title") or ""))
                if (chunk.get("publicly_releasable") != 1 or not chunk.get("evidence_id")
                        or title not in names or title not in first_key or not owners):
                    continue
                if rank == 4:
                    public_summaries.append(chunk)
            elif (rank == 4 and allow_local_descriptions and description and text.strip() == description
                  and isinstance(owners, (tuple, list)) and tuple(owners) == (entity_id,)
                  and self._normalise_name(str(chunk.get("title") or "")) in names
                  and any(source.get("source_id") for source in chunk.get("sources") or ())
                  and (chunk.get("content_type") == "item_description"
                       or chunk.get("content_type") == "character_profile"
                       and entity.get("entity_type") in ("character", "npc", "boss")
                       and any(source.get("table") == "biography" for source in chunk["sources"]))):
                # Some records keep the heading only in the title column.
                # A linked mention or a sibling's similar body is insufficient.
                rank = 3
            elif rank < 4 and chunk.get("content_type") in _NAMED_RECORDS:
                # A prefix or suffix is also how another article mentions this one.
                title = self._normalise_name(str(chunk.get("title") or ""))
                if title and title not in names and not (owners and _owned_passage(chunk, description, text)):
                    continue
            ranked.append((rank, chunk))
        direct = [
            chunk
            for rank, chunk in sorted(
                ranked,
                key=lambda value: (
                    value[0],
                    str(value[1].get("evidence_id") or value[1].get("chunk_id") or ""),
                ),
            )
            if rank < 4
        ]
        selected = direct or sorted(public_summaries, key=lambda row: str(row["evidence_id"]))
        if (not public_only and not selected and entity.get("entity_type") == "location"
                and entity.get("subcategory") == "place_name" and isinstance(entity.get("name_zh"), str)
                and "（" in entity["name_zh"]):
            if allow_local_descriptions and len(chunks) == 1 and _original_place_title(
                self.repository, entity_id, entity, chunks[0],
            ):
                return (chunks[0]["evidence_id"],)
            return ()
        if not public_only and not selected and not (has_text and names):
            selected = [row for _, row in ranked]
        return tuple(
            str(chunk["evidence_id"])
            for chunk in selected[: self.evidence_limit]
            if chunk.get("evidence_id")
        )

    @staticmethod
    def _normalise_name(value: str) -> str:
        return "".join(unicodedata.normalize("NFKC", value).casefold().split())

    @staticmethod
    def _match_kind_order(value: Any) -> int:
        return {"exact": 0, "prefix": 1, "contains": 2, "fuzzy": 3}.get(str(value), 4)

    def _match_score(self, match: dict[str, Any]) -> float:
        if str(match.get("match_kind", "exact")) == "fuzzy":
            weight = "fuzzy_name" if match.get("alias_type") in {"name_zh", "name_en"} else "fuzzy_alias"
            return self.ranking.weight(weight) * float(match.get("similarity", 0.0))
        base = self.ranking.weight(
            self._WEIGHT_BY_ALIAS_TYPE.get(match["alias_type"], "exact_alias")
        )
        factor = {"exact": 1.0, "prefix": 0.85, "contains": 0.75}.get(
            str(match.get("match_kind", "exact")),
            0.7,
        )
        return base * factor

    @staticmethod
    def _match_reason(match: dict[str, Any]) -> str:
        kind = str(match.get("match_kind", "exact"))
        if "name_terms" in match:
            return f"名称包含全部关键词 {match['alias_type']}: {match['alias']}"
        if kind == "fuzzy":
            return (
                f"容错命中 {match['alias_type']}: {match['alias']} "
                f"(编辑距离 {match.get('edit_distance', '?')})"
            )
        label = {"exact": "精确命中", "prefix": "名称前缀命中", "contains": "名称包含命中"}.get(
            kind,
            "名称命中",
        )
        return f"{label} {match['alias_type']}: {match['alias']}"


__all__ = ["ExactRetriever"]
