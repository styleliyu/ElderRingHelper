"""Verify the player catalog against one already-running loopback service.

    uv run python scripts/verify_catalog_release.py --port 8765 --player-v5 --deep
    uv run python scripts/verify_catalog_release.py --port 8765 --deep --dataset reforged-guide
    uv run python scripts/verify_catalog_release.py --port 8765 --deep --extra-guide age-of-night-guide
    uv run python scripts/verify_catalog_release.py --port 8768 --current-atlas --deep

Use --player-v5 for the original seven with excerpt-only guides.
The default requires item cards for guides and checks all seven libraries and any additional registrations. Repeat
--extra-guide to require a new guide even if the registry omits it. Use --dataset
for a targeted check instead. Only deep checks of illustrated guides need Pillow
with WebP support. Reports omit names, queries, URLs and source text.
--current-atlas requires all ten exact inventories. It checks the running service,
not the private approvals checked separately by check_serving_tree --atlas-review.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Sequence
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import http.client
from io import BytesIO
from itertools import islice
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Callable, Iterator
from unicodedata import normalize
from urllib.parse import quote

from elden_rag.application.catalog_conditions import STAT_FIELDS
from elden_rag.application.guide_outfits import guide_outfits
from elden_rag.application.guide_smithing import smithing_guide
from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.domain.entry_images import EntryImage
from elden_rag.domain.guide import GuideIngredient, guide_id, guide_link_types, guide_recipe
from elden_rag.domain.mod_items import GuideOutfit, GuideSmithing, ModItem, ModItemPreview
from elden_rag.evaluation.atlas_release import CURRENT_ATLAS
from elden_rag.storage.guide_links import GuideLink


ROOT = Path(__file__).resolve().parents[1]
BASE = "eldenring"
MAPPED = ("convergence", "the-hollow-throne")
GUIDES = ("reforged-guide", "graceborne-guide", "clever-guide", "onimusha-guide")
EXPECTED = (BASE, *MAPPED, *GUIDES)
PLAYER_V5 = {
    "eldenring": ("1.17.1", 3961, 2996),
    "convergence": ("convergence-3.0.2.0/regulation-11711000", 5772, 4149),
    "the-hollow-throne": ("tht-1.17.1-2026.09.28/regulation-11711000", 4301, 3033),
    "reforged-guide": ("guide-2026-12-25.3", 71, 0),
    "graceborne-guide": ("alpha-guide-2026-12-25.2", 51, 0),
    "clever-guide": ("26.2-guide-2026-12-25.2", 62, 0),
    "onimusha-guide": ("10-guide-2026-12-25.2", 54, 0),
}
REGISTRY = "/v1/datasets?include_unavailable=true"
CATALOG = "/v1/catalog"
MERCHANT_STOCK = "/v1/catalog/merchant-stock"
SUMMARIES = "/v1/entries/summary"
SEARCH = "/v1/search?view=player"
PAGE = 100
KEY = re.compile(r"[a-z][a-z0-9-]{0,47}")
MEDIA = re.compile(r"/media/entry-images/(ei-[0-9a-f]{16})/(thumb|detail)/([0-9]{5})\.webp")
DETAIL = re.compile(r"/v1/entries/er%3A[a-z_]+%3A[a-z0-9-]+/detail")
CATEGORIES = {
    "classes": {"class"}, "weapons": {"weapon", "shield", "ammo"}, "armor": {"armor"},
    "talismans": {"talisman"}, "arts": {"ash_of_war", "skill"}, "spells": {"sorcery", "incantation"},
    "spirits": {"spirit_ash"}, "characters": {"character", "other_npc"},
    "creatures": {"creature", "boss"}, "locations": {"location"},
    "items": {"material", "consumable", "item"}, "mechanics": {"mechanic"},
}
GUIDE_ROLES = {
    "crafting_ingredient": ("craftable", "ingredient"),
    "recipe_unlock": ("needs_book", "recipe_book"),
    "fixed_skill": ("fixed_art", "bound_art"),
    "default_skill": ("default_art", "bound_art"),
    "compatible_ash": ("custom_art", "bound_art"),
}
CARD_TOPICS = frozenset({
    "shop_stock", "upgrade_attack", "controls", "forms", "combat_tips", "encounter_reference", "replacement_slot",
})
SMITHING_GUIDE = "er:mechanic:reforged-guide-armament-upgrading"
SMITHING_SELLER = "er:npc:reforged-guide-smithing-master-hewg"
OUTFIT_GUIDE = "onimusha-guide"
Record = dict[str, Any]
Read = Callable[[str, str, Record | None], Record | bytes]


class CheckFailed(Exception):
    """Only short, locally defined diagnostic codes are safe to publish."""


def require(ok: object, code: str) -> None:
    if not ok:
        raise CheckFailed(code)


def prefix(key: str) -> str:
    require(KEY.fullmatch(key), "invalid_dataset_id")
    return "" if key == BASE else f"/datasets/{key}"


def required_datasets(selected: Sequence[str], extra_guides: Sequence[str]) -> tuple[str, ...]:
    if selected:
        require(not extra_guides, "incompatible_selection")
        require(all(KEY.fullmatch(key) for key in selected), "invalid_dataset_id")
        return tuple(dict.fromkeys(selected))
    required = list(EXPECTED)
    for key in extra_guides:
        try:
            guide_id(key)
        except (ValueError, TypeError):
            raise CheckFailed("invalid_extra_guide") from None
        require(key not in required, "duplicate_extra_guide")
        required.append(key)
    return tuple(required)


class Loopback:
    """One direct HTTP/1.1 connection. No proxy, redirect handler or URL resolution."""

    def __init__(self, port: int, timeout: int):
        require(1 <= port <= 65535 and 1 <= timeout <= 300, "invalid_connection_options")
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        self.requests = 0

    def close(self) -> None:
        self.connection.close()

    def __call__(self, key: str, path: str, body: Record | None = None) -> Record | bytes:
        media = MEDIA.fullmatch(path)
        if body is None:
            require((path == REGISTRY and key == BASE)
                    or (path == MERCHANT_STOCK and key == "reforged-guide")
                    or DETAIL.fullmatch(path) or media, "invalid_get")
        else:
            require(path in (CATALOG, SUMMARIES, SEARCH), "invalid_post")
        target = prefix(key) + path
        headers = {"Accept-Encoding": "identity"}
        raw = None
        if body is not None:
            raw = json.dumps(body).encode("ascii")
            headers["Content-Type"] = "application/json"
        self.requests += 1
        try:
            self.connection.request("GET" if body is None else "POST", target, raw, headers)
            with self.connection.getresponse() as response:
                require(response.status == 200, f"http_{response.status}")
                require(response.getheader("Location") is None, "unexpected_redirect")
                require(response.getheader("X-Elden-Dataset") == key, "wrong_dataset_header")
                require(response.getheader("Content-Encoding", "identity") == "identity", "encoded_response")
                mime = "image/webp" if media else "application/json"
                require(response.headers.get_content_type() == mime, "wrong_content_type")
                limit = 16 * 1024 * 1024
                data = response.read(limit + 1)
                require(0 < len(data) <= limit, "invalid_response_size")
            if media:
                return data
            record = json.loads(data)
            require(isinstance(record, dict), "invalid_json_object")
            return record
        except (CheckFailed, OSError, http.client.HTTPException, ValueError, RecursionError):
            self.close()
            raise


def error_code(exc: Exception) -> str:
    if isinstance(exc, CheckFailed):
        return str(exc)
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return type(exc).__name__
    return "invalid_payload"


FAILURES = (CheckFailed, OSError, http.client.HTTPException, ValueError, TypeError, KeyError,
            IndexError, AttributeError, RecursionError)


def image_identity(key: str, raw: Record) -> str:
    """Resolve an approved local resource pair and return its asset version."""
    image = EntryImage.model_validate(raw)
    require(not key.endswith("-guide") or not image.alternatives, "unexpected_guide_variants")
    versions = set()
    for pair in (image, *image.alternatives):
        thumb, detail = pair.thumbnail, pair.detail
        owner = prefix(key)
        if key in MAPPED and detail.url.startswith("/media/"):
            owner = ""
        require(detail.url.startswith(owner + "/media/"), "wrong_image_owner")
        match = MEDIA.fullmatch(detail.url.removeprefix(owner))
        require(match and match[2] == "detail" and thumb.url == detail.url.replace("/detail/", "/thumb/"),
                "mismatched_image_pair")
        require(thumb.width <= detail.width and thumb.height <= detail.height, "oversized_thumbnail")
        versions.add(match[1])
    require(len(versions) == 1, "mixed_image_versions")
    return versions.pop()


def verify_webp(raw: bytes, resource: Record, limit: int) -> None:
    try:
        from PIL import Image
    except ImportError:
        raise CheckFailed("pillow_required_for_deep_images") from None
    try:
        with Image.open(BytesIO(raw), formats=["WEBP"]) as image:
            require(image.format == "WEBP" and not getattr(image, "is_animated", False), "not_still_webp")
            require(image.size == (resource["width"], resource["height"]) and max(image.size) <= limit,
                    "webp_dimensions")
            require("A" in image.getbands(), "webp_no_alpha")
            low, high = image.getchannel("A").getextrema()
            require(low == 0 and high > 0, "webp_transparency")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise CheckFailed("invalid_webp") from None


def normalized(name: str) -> str:
    return " ".join(normalize("NFKC", name).casefold().split())


def name_pair(row: Record) -> tuple[str, str | None]:
    return row["name"], row.get("name_en")


def identity(row: Record) -> tuple[str, str, str]:
    return row["entity_type"], row["name_zh"], row["name_en"]


def card_preview(dataset: str, card: ModItem, query: str = "") -> Record:
    return card.preview(query, source_version=mod_source_version(dataset, card)).model_dump(mode="json")


def smithing_signature(table: GuideSmithing) -> bytes:
    return sha256(table.model_dump_json().encode()).digest()


def outfit_evidence(eid: str, outfit: GuideOutfit, card: ModItem) -> None:
    """Each owner must quote its own slot and unit cost, and name the same three pieces."""
    owner = next((member for member in outfit.members if member.entity_id == eid), None)
    require(owner is not None, "wrong_owner")
    facts = {(f.label_zh, f.label_en, f.value_zh, f.value_en) for f in card.facts}
    slots = {"chest": "身体", "arms": "手部", "legs": "腿部"}
    require(("装备部位", "Slot", slots[owner.slot], owner.slot.title()) in facts, "wrong_slot")
    require(("同套部件", "Matching pieces", "、".join(m.name_zh for m in outfit.members),
             ", ".join(m.name_en for m in outfit.members)) in facts, "wrong_names")
    require(any(("单件售价", "Unit price", f"在圆桌厅堂的鬼武者商店购买，单件 {price} 卢恩。",
                 f"Buy at the Onimusha Shop at Roundtable Hold for {price} runes per piece.") in facts
                for price in (str(owner.unit_runes), f"{owner.unit_runes:,}")), "wrong_price")
    if outfit.starting_class_zh:
        require(("开局出身", "Starting class", outfit.starting_class_zh + "开局装备",
                 f"{outfit.starting_class_en} starting equipment") in facts, "wrong_starting_class")


def smithing_totals(table: GuideSmithing, card: ModItem) -> dict[str, int]:
    """Independently check both end-to-end material budgets before reporting prices."""
    require(table.guide_id == SMITHING_GUIDE and len(table.tiers) == 19, "wrong_table")
    totals: dict[str, int] = {}
    for track, prefix, limit, span in (("regular", "", 25, 3), ("somber", "somber-", 10, 1)):
        tiers = [t for t in table.tiers if t.track == track]
        require(len(tiers) == (limit - 1) // span + 1, "wrong_tier_count")
        total = 0
        for i, tier in enumerate(tiers, 1):
            final = i == len(tiers)
            stone = "ancient-dragon-smithing-stone" if final else f"smithing-stone-{i}"
            require(tier.entity_id == f"er:material:reforged-guide-{prefix}{stone}"
                    and tier.first_level == (i - 1) * span + 1 and tier.last_level == min(i * span, limit)
                    and tier.per_level == (1 if final else 3) and tier.requires_elden_beast == final, "wrong_tier")
            total += (tier.last_level - tier.first_level + 1) * tier.per_level * tier.unit_runes
        totals[track] = total
    facts = [f for f in card.facts if (f.label_zh, f.label_en) == ("满级材料预算", "Full purchase cost")]
    require(len(facts) == 1 and f"普通武器 +25 共需 {totals['regular']} 卢恩" in facts[0].value_zh
            and f"失色武器 +10 共需 {totals['somber']} 卢恩" in facts[0].value_zh
            and f"costs {totals['regular']} runes to reach regular +25" in facts[0].value_en
            and f"or {totals['somber']} for somber +10" in facts[0].value_en, "wrong_full_cost")
    return totals


def guide_alias_count(entry: Record) -> int:
    aliases = entry.get("aliases", [])
    require(isinstance(aliases, list) and len(aliases) <= 64, "invalid_aliases")
    seen = {normalized(entry["name_zh"]), normalized(entry["name_en"])}
    for alias in aliases:
        require(isinstance(alias, str) and re.fullmatch(r"[^\x00-\x1f\x7f]{1,200}", alias)
                and alias.strip() == alias, "invalid_alias")
        key = normalized(alias)
        require(key not in seen, "duplicate_alias")
        seen.add(key)
    return len(aliases)


def label(eid: str) -> str:
    if re.fullmatch(r"er:[a-z_]+:[a-zA-Z0-9:_-]{1,130}", eid):
        return eid
    return "id-" + sha256(eid.encode("utf-8", "replace")).hexdigest()[:16]


class GuideFields:
    """Reconstruct the advertised filter sets from the same detail pass as the link checks."""

    def __init__(self, dataset: str, collection: Record, meta: Record):
        self.dataset = dataset
        self.typed = ("with_stats" in collection or any(meta.get("numeric_fields", {}).values())
                      or any(meta.get("facets", {}).get(key) for key in ("armor_slots", "weapon_types")))
        self.numbers: dict[str, dict[str, float]] = {}
        self.weapons: dict[str, set[str]] = defaultdict(set)
        self.armor: dict[str, set[str]] = defaultdict(set)
        self.regions: dict[str, set[str]] = defaultdict(set)
        self.routes: dict[tuple[str, str], set[str]] = defaultdict(set)

    def collect(self, eid: str, card: ModItem | None, detail: Record) -> None:
        numbers = detail.get("mod_stats")
        routes = detail.get("mod_routes")
        if not card:
            require(not numbers and not routes, "fields_without_card")
            return
        if numbers is not None:
            require(isinstance(numbers, dict) and all(
                key in STAT_FIELDS and type(value) in (int, float) and math.isfinite(value) and value >= 0
                for key, value in numbers.items()
            ), "invalid_numeric_value")
        if self.typed or numbers:
            try:
                from elden_rag.application.mod_item_traits import mod_item_traits
            except ImportError:
                raise CheckFailed("missing_local_traits_module") from None

            traits = mod_item_traits(eid, card)
            require(traits.numbers == (numbers or {}), "numbers_disagree_with_bilingual_facts")
            if numbers:
                self.numbers[eid] = numbers
            if traits.weapon_type is not None:
                self.weapons[traits.weapon_type].add(eid)
            if traits.armor_slot is not None:
                self.armor[traits.armor_slot].add(eid)
        pairs = set()
        if routes is not None:
            require(isinstance(routes, list), "invalid_routes")
            for route in routes:
                region, method = route["region"], route["method"]
                require(isinstance(region, str) and 0 < len(region) <= 64 and region.strip() == region
                        and method in card.acquisition_types, "invalid_route")
                require((region, method) not in pairs, "duplicate_route")
                pairs.add((region, method))
        proofs = getattr(card, "acquisition_evidence", ())
        if proofs or pairs:
            from elden_rag.application.mod_item_regions import reviewed_region

            expected = {
                (region, proof.method) for proof in proofs
                if (region := reviewed_region(self.dataset, proof.method, proof.evidence_zh, proof.evidence_en))
            }
            require(pairs == expected, "routes_disagree_with_bilingual_evidence")
        for region, method in pairs:
            self.routes[region, method].add(eid)
            self.regions[region].add(eid)


class CatalogCheck:
    """Keep only one library in memory, then return its counts and bounded diagnostics."""

    def __init__(self, key: str, read: Read):
        self.key = key
        self.read = read
        self.guide = key.endswith("-guide")
        self.stats: Record = {"id": key, "pages": 0, "summaries": 0, "filters": 0}
        self.errors: Counter[str] = Counter()
        self.examples: dict[str, list[str]] = {}
        self.items: dict[str, Record] = {}
        self.cards: dict[str, ModItem] = {}
        self.shop_ids: set[str] = set()
        self.identities: dict[str, tuple[str, str, str]] = {}
        self.versions: set[str] = set()
        self.meta: Record = {}
        self.build = ""
        self.stage = "registration"
        self.current = ""

    def issue(self, code: str, eid: str = "") -> None:
        self.errors[code] += 1
        if eid and len(self.examples.setdefault(code, [])) < 3:
            self.examples[code].append(label(eid))

    @contextmanager
    def checking(self, stage: str, eid: str = "") -> Iterator[None]:
        self.stage, self.current = stage, eid
        try:
            yield
        except FAILURES as exc:
            self.issue(f"{stage}.{error_code(exc)}", eid)
            if isinstance(exc, (OSError, http.client.HTTPException)) or error_code(exc).startswith("http_5"):
                raise
        self.current = ""

    def run(self, registration: Record | None, deep: bool, *, player_v5: bool = False) -> Record:
        try:
            require(registration, "not_registered")
            require(registration["available"] is True, "unavailable")
            require(registration["api_prefix"] == prefix(self.key), "wrong_prefix")
            if self.guide:
                guide_id(self.key)
                require(registration.get("scope") == "excerpt" and registration.get("baseline") is None,
                        "not_independent_guide")
            release = registration["release"]
            require(release["dataset"] == self.key and release["game"] == BASE, "wrong_release_owner")
            edition = release["release"]
            version = registration.get("version")
            require(isinstance(edition, str) and edition and edition.strip() == edition
                    and (version == edition or (version is None and not self.guide)), "wrong_edition")
            if re.fullmatch(r"[A-Za-z0-9._/-]{1,96}", edition):
                self.stats["release"] = edition
            self.meta = registration["catalog_summary"]
            require(type(self.meta["total"]) is int and 0 < self.meta["total"] <= 1_000_000, "invalid_total")
            require(type(self.meta.get("illustrated")) is int, "missing_illustrated")
            self.stage = "catalog"
            self.inventory()
            collection = registration.get("mod_collection")
            if player_v5:
                require((edition, self.stats["total"], self.stats["illustrated"]) == PLAYER_V5[self.key],
                        "player_v5_inventory_changed")
                require(collection is None and not self.stats["cards"], "unexpected_item_collection")
            elif self.guide:
                for field in ("items", "illustrated", "with_facts"):
                    value = collection.get(field) if collection else None
                    if type(value) is not int or value != self.stats["cards" if field == "items" else field]:
                        self.issue("mod_collection." + field)
                if not self.stats["cards"]:
                    self.issue("mod_collection.no_cards")
            self.stage = "summary"
            self.summaries()
            self.filters()
            if deep:
                verified_links = []
                if self.guide:
                    self.stage = "detail"
                    verified_links = self.details({"with_acquisition": 0} if player_v5 else collection or {})
                self.search()
                if self.key == "reforged-guide" and self.shop_ids:
                    with self.checking("merchant_stock"):
                        self.check_merchant_stock(collection or {}, verified_links)
                elif collection and "shop_ingredients" in collection:
                    self.issue("merchant_stock.unexpected_ingredients")
                self.cards.clear()
                if self.guide:
                    self.images()
        except FAILURES as exc:
            code = f"{self.stage}.{error_code(exc)}"
            if code not in self.errors:
                self.issue(code, self.current)
        self.stats.update(passed=not self.errors, errors=dict(self.errors), examples=self.examples)
        return self.stats

    def pages(self, expected: int, **filters: Any) -> Iterator[Record]:
        for offset in range(0, max(expected, 1), PAGE):
            result = self.read(self.key, CATALOG, {"offset": offset, "limit": PAGE, **filters})
            if not self.build:
                self.build = result["build_id"]
                require(re.fullmatch(r"[A-Za-z0-9._-]{1,96}", self.build), "invalid_build_id")
                self.stats["build_id"] = self.build
            require(result["build_id"] == self.build, "changed_build")
            require((result["offset"], result["limit"]) == (offset, PAGE), "wrong_page")
            require(result["total"] == expected, "wrong_total")
            for field in ("category_counts", "type_counts", "illustrated"):
                require(result[field] == self.meta[field], "inconsistent_" + field)
            if not filters and offset == 0:
                require(result.get("numeric_fields", {}) == self.meta.get("numeric_fields", {}),
                        "inconsistent_numeric_fields")
                if self.key != OUTFIT_GUIDE:
                    require(all(facet["value"] != "armor_set" for record in (self.meta, result)
                                for facet in record.get("facets", {}).get("guide_roles", [])),
                            "unexpected_armor_set")
                if self.guide:
                    for facet in ("weapon_types", "armor_slots", "regions", "acquisition_types", "guide_roles"):
                        require(result.get("facets", {}).get(facet, []) == self.meta.get("facets", {}).get(facet, []),
                                "inconsistent_" + facet)
            rows = result["items"]
            require(isinstance(rows, list) and len(rows) == min(PAGE, expected - offset), "incomplete_page")
            require(all(row.get("guide_smithing") is None for row in rows), "unexpected_smithing")
            require(all("guide_outfit" not in row for row in rows), "unexpected_outfit")
            if not filters:
                self.stats["pages"] += 1
            yield from rows

    def inventory(self) -> None:
        categories = dict.fromkeys(CATEGORIES, 0)
        types: Counter[str] = Counter()
        unique_urls: set[str] = set()
        cards = illustrated = facts = 0
        for row in self.pages(self.meta["total"]):
            eid = row["id"]
            require(isinstance(eid, str) and 0 < len(eid) <= 256 and eid.strip() == eid, "invalid_id")
            self.current = eid
            require(eid not in self.items, "duplicate_id")
            kind = row["type"]
            kinds = set(row["types"])
            require(kind in kinds and len(kinds) == len(row["types"])
                    and all(re.fullmatch(r"[a-z_]{1,40}", item) for item in kinds), "invalid_types")
            types.update(kinds)
            for name, accepted in CATEGORIES.items():
                categories[name] += bool(kinds & accepted)
            zh, en = name_pair(row)
            require(isinstance(zh, str) and zh.strip() and (en is None or isinstance(en, str)), "invalid_name")
            if self.guide:
                require(en and en.strip(), "missing_english_name")
                require(re.fullmatch(rf"er:[a-z_]+:{re.escape(self.key)}-[a-z0-9]+(?:-[a-z0-9]+)*", eid),
                        "wrong_guide_id")
            preview = row.get("mod_item")
            if preview is not None:
                require(self.guide, "unexpected_mod_card")
                parsed = ModItemPreview.model_validate(preview)
                require(len(parsed.facts) <= 3, "unbounded_preview")
                cards += 1
                facts += bool(parsed.facts)
            image = row.get("image")
            if image is not None:
                self.versions.add(image_identity(self.key, image))
                url = image["detail"]["url"]
                if self.guide:
                    require(preview and url not in unique_urls, "unbound_or_shared_icon")
                unique_urls.add(url)
                illustrated += 1
            self.items[eid] = row
        self.current = ""
        categories["all"] = len(self.items)
        self.stats.update(total=len(self.items), illustrated=illustrated, unique_icons=len(unique_urls),
                          cards=cards, with_facts=facts, type_counts=dict(types), category_counts=categories)
        for field in ("total", "category_counts", "type_counts", "illustrated"):
            if self.meta[field] != self.stats[field]:
                self.issue("catalog.recomputed_" + field)
        if self.guide and len(self.versions) > 1:
            self.issue("catalog.mixed_icon_packs")

    def summaries(self) -> None:
        ids = list(self.items)
        for offset in range(0, len(ids), PAGE):
            batch = ids[offset:offset + PAGE]
            reply = self.read(self.key, SUMMARIES, {"entity_ids": batch})
            require(reply["dataset_id"] == self.key, "wrong_dataset")
            require(reply["build_id"] == self.build, "changed_build")
            require(reply["missing_ids"] == [] and len(reply["items"]) == len(batch), "incomplete_batch")
            pending = set(batch)
            for summary in reply["items"]:
                eid = summary["entity_id"]
                require(eid in pending, "unexpected_or_duplicate_id")
                self.current = eid
                pending.remove(eid)
                row = self.items[eid]
                require(summary.get("guide_smithing") is None, "unexpected_smithing")
                require("guide_outfit" not in summary, "unexpected_outfit")
                for field in ("image", "mod_item"):
                    if row.get(field) != summary.get(field):
                        self.issue("summary.wrong_" + field, eid)
                if self.guide:
                    kind, zh, en = identity(summary)
                    require(kind == eid.split(":")[1] and summary["subcategory"] == "mod_guide", "wrong_type")
                    require(zh and en and en == row["name_en"], "wrong_bilingual_identity")
                    if kind not in ("location", "mechanic"):
                        require(zh == row["name"], "wrong_name")
                    self.identities[eid] = (kind, zh, en)
                self.stats["summaries"] += 1
            self.current = ""

    def filtered(self, expected: set[str], *, sample: bool = False, **filters: Any) -> int:
        pending = expected.copy()
        if sample and len(expected) > PAGE:
            pending = set(islice((eid for eid in self.items if eid in expected), PAGE))
        checked = len(pending)
        rows = self.pages(len(expected), **filters)
        if sample:
            rows = islice(rows, PAGE)
        for row in rows:
            eid = row["id"]
            require(eid in pending, "unexpected_or_duplicate_id")
            pending.remove(eid)
            original = self.items[eid]
            require(all(row.get(k) == original.get(k) for k in ("name", "name_en", "types", "image", "mod_item")),
                    "changed_identity")
        require(not pending, "missing_ids")
        self.stats["filters"] += 1
        return checked

    def filters(self) -> None:
        pictured = {eid for eid, row in self.items.items() if row.get("image")}
        with self.checking("illustrated"):
            self.filtered(pictured, illustrated=True)
        names: dict[str, set[str]] = defaultdict(set)
        for eid, row in self.items.items():
            for name in name_pair(row):
                if name and len(name) <= 200:
                    names[normalized(name)].add(eid)
        if not names:
            self.issue("exact_names.no_eligible_names")
            return
        collision = max(names, key=lambda name: len(names[name]))
        english = next((row["name_en"] for eid, row in reversed(self.items.items())
                        if eid not in names[collision] and row.get("name_en") and len(row["name_en"]) <= 200),
                       collision)
        probes = list(dict.fromkeys([collision, english]))
        expected = set().union(*(names[normalized(name)] for name in probes))
        with self.checking("exact_names"):
            self.filtered(expected, exact_names=probes)
            self.stats["same_name_max"] = len(names[collision])
        with self.checking("exact_illustrated"):
            self.filtered(expected & pictured, illustrated=True, exact_names=probes)

    def samples(self, field: str, pattern: str) -> list[tuple[str, str]]:
        candidates = [(eid, row[field]) for eid, row in self.items.items()
                      if row.get(field) and len(row[field]) <= 200 and re.search(pattern, row[field])]
        frequencies = Counter(normalized(name) for _, name in candidates)
        result = []
        types = set()
        while candidates and len(result) < 3:
            def priority(pair: tuple[str, str]) -> tuple:
                eid, name = pair
                row = self.items[eid]
                return (frequencies[normalized(name)] > 1, row["type"] in types,
                        not row.get("mod_item"), not row.get("image"), eid)

            choice = min(candidates, key=priority)
            candidates.remove(choice)
            types.add(self.items[choice[0]]["type"])
            result.append(choice)
        return result

    def player_search(
        self, eid: str, query: str, *, filters: Record | None = None, allowed: set[str] | None = None,
    ) -> tuple[str, int]:
        body = {"query": query, "limit": 20, "limit_per_group": 20, "include_facets": False}
        if filters is not None:
            selection = dict(filters)
            body.update(entity_types=selection.pop("types", []), catalog_filters=selection,
                        automatic_conditions=False)
        reply = self.read(self.key, SEARCH, body)
        build = reply["build_id"]
        require(re.fullmatch(r"[a-zA-Z0-9._-]{1,96}", build), "invalid_build")
        require(self.stats.setdefault("search_build_id", build) == build, "changed_build")
        strong = [hit for group in reply["groups"] for hit in group["results"]]
        match = "miss"
        seen = set()
        for tier, hits in (("strong", strong), ("weak", reply["weak_results"])):
            for hit in hits:
                require(hit.get("guide_smithing") is None, "unexpected_smithing")
                require("guide_outfit" not in hit, "unexpected_outfit")
                resolved = hit.get("article_entity_id") or hit["entity_id"]
                if allowed is not None:
                    require(resolved in allowed and hit["entity_id"] in allowed, "out_of_scope_" + tier)
                if self.guide:
                    require(hit["entity_id"] == resolved, "wrong_guide_hit")
                if self.guide or resolved == eid:
                    require(resolved in self.items, "unexpected_id")
                    item = self.items[resolved]
                    require(hit.get("image") == item.get("image"), "wrong_image")
                    preview = item.get("mod_item")
                    if card := self.cards.get(resolved):
                        preview = card_preview(self.key, card, query)
                    require(hit.get("mod_item") == preview, "wrong_mod_item")
                if resolved == eid and match == "miss":
                    match = tier
                seen.add(resolved)
        if allowed is not None:
            require(len(strong) <= reply["total"] <= len(allowed), "invalid_scoped_total")
        return match, len(seen)

    def search(self) -> None:
        counts = {"strong": 0, "weak": 0, "miss": 0}
        probes = []
        self.stats.update(search=counts, search_probes=probes)
        for lang, field, pattern in (("zh", "name", r"[\u3400-\u9fff]"), ("en", "name_en", "[a-zA-Z]")):
            samples = self.samples(field, pattern)
            if not samples:
                self.issue(f"search.no_{lang}_samples")
            for eid, query in samples:
                with self.checking("search", eid):
                    match, _ = self.player_search(eid, query)
                    counts[match] += 1
                    probes.append({"id": label(eid), "language": lang, "match": match})
                    if match == "miss":
                        self.issue(f"search.{lang}_id_missing", eid)

    def details(self, collection: Record) -> list[GuideLink]:
        from elden_rag.domain.entry_detail import GuideLinkedEntry

        try:
            from elden_rag.application.guide_topics import guide_topics
        except ImportError:
            raise CheckFailed("missing_local_topics_module") from None

        outgoing: dict[tuple[str, str, str], bytes] = {}
        incoming: dict[tuple[str, str, str], bytes] = {}
        methods: dict[str, set[str]] = defaultdict(set)
        roles: dict[str, set[str]] = defaultdict(set)
        schedules: dict[str, bytes] = {}
        outfits: dict[str, GuideOutfit] = {}
        witnesses: dict[tuple[str, str, str], GuideLink] = {}
        fields = GuideFields(self.key, collection, self.meta)
        self.stats.update(details=0, aliases=0, with_acquisition=0, with_source_version=0, recipes=0)
        for eid, row in self.items.items():
            with self.checking("detail", eid):
                path = f"/v1/entries/{quote(eid, safe='')}/detail"
                result = self.read(self.key, path, None)
                require(result["status"] == "found" and result["profile"] == "local-full", "not_found")
                require(result["build_id"] == self.build, "changed_build")
                entry = result["entry"]
                require(entry["entity_id"] == eid and entry["subcategory"] == "mod_guide"
                        and identity(entry) == self.identities[eid], "wrong_identity")
                self.stats["aliases"] += guide_alias_count(entry)
                require(result.get("image") == row.get("image"), "wrong_image")
                card = ModItem.model_validate(result["mod_item"]) if result.get("mod_item") is not None else None
                preview = card_preview(self.key, card) if card else None
                require(preview == row.get("mod_item"), "wrong_preview")
                if card:
                    self.cards[eid] = card
                    self.stats["with_source_version"] += bool(preview.get("source_version"))
                    topics = guide_topics(self.key, eid, card)
                    require(topics <= CARD_TOPICS, "unknown_topic")
                    for topic in topics:
                        roles[topic].add(eid)
                    require(bool(card.image_url) == bool(row.get("image")), "wrong_image_attribution")
                    self.stats["with_acquisition"] += bool(card.acquisition_types)
                    for method in card.acquisition_types:
                        methods[method].add(eid)
                if result.get("guide_smithing") is not None:
                    with self.checking("smithing", eid):
                        require(self.key == "reforged-guide" and card is not None, "unexpected_smithing")
                        schedules[eid] = smithing_signature(GuideSmithing.model_validate(result["guide_smithing"]))
                if "guide_outfit" in result:
                    with self.checking("outfits", eid):
                        require(self.key == OUTFIT_GUIDE and card is not None and entry["entity_type"] == "armor",
                                "unexpected_outfit")
                        outfit = GuideOutfit.model_validate(result["guide_outfit"])
                        for member in outfit.members:
                            require(self.identities.get(member.entity_id) == ("armor", member.name_zh, member.name_en)
                                    and self.items[member.entity_id]["type"] == "armor", "wrong_identity")
                        outfit_evidence(eid, outfit, card)
                        outfits[eid] = outfit
                with self.checking("traits", eid):
                    fields.collect(eid, card, result)
                self.stage = "detail"
                ingredients = []
                quantities = {}
                for raw in result.get("guide_links", []):
                    link = GuideLinkedEntry.model_validate(raw)
                    other = link.entity_id
                    require(other != eid and self.identities.get(other) == identity(raw), "wrong_neighbor")
                    forward = link.direction == "outgoing"
                    source, target = (eid, other) if forward else (other, eid)
                    require(guide_link_types(link.kind, self.identities[source][0], self.identities[target][0]),
                            "wrong_link_type")
                    require(link.evidence_id in (source, target), "wrong_evidence_owner")
                    key = (source, target, link.kind)
                    edges = outgoing if forward else incoming
                    require(key not in edges, "duplicate_link")
                    proof = link.model_dump(exclude={"direction", "entity_id", "entity_type", "name_zh", "name_en"})
                    edges[key] = sha256(json.dumps(proof, sort_keys=True).encode()).digest()
                    own_type = entry["entity_type"]
                    if forward and (
                        (self.key == OUTFIT_GUIDE and link.kind == "related" and own_type == link.entity_type == "armor")
                        or (self.key == "reforged-guide" and (link.kind == "crafting_ingredient"
                            or (link.kind == "related" and "npc" in (own_type, link.entity_type))))
                    ):
                        witnesses[key] = GuideLink(
                            source_id=eid, target_id=other, kind=link.kind, evidence_id=link.evidence_id,
                            evidence_zh=link.evidence_zh, evidence_en=link.evidence_en,
                            qualifier_zh=link.qualifier_zh, qualifier_en=link.qualifier_en,
                            source_name_zh=entry["name_zh"], source_name_en=entry["name_en"], source_type=own_type,
                            target_name_zh=link.name_zh, target_name_en=link.name_en, target_type=link.entity_type,
                            recipe=link.recipe,
                        )
                    if forward and link.kind in GUIDE_ROLES:
                        a, b = GUIDE_ROLES[link.kind]
                        roles[a].add(source)
                        roles[b].add(target)
                    if forward and link.recipe:
                        ingredients.append(GuideIngredient(other, link.name_zh, link.name_en, link.evidence_zh,
                                                           link.evidence_en, link.qualifier_zh, link.qualifier_en))
                        quantities[other] = link.recipe
                if ingredients:
                    try:
                        expected = guide_recipe(entry["name_zh"], entry["name_en"], ingredients)
                    except ValueError:
                        raise CheckFailed("invalid_recipe") from None
                    require(expected == quantities, "wrong_quantities")
                    self.stats["recipes"] += 1
                self.stats["details"] += 1
        self.stats["links"] = dict(Counter(key[2] for key in outgoing))
        for key in outgoing.keys() | incoming.keys():
            if outgoing.get(key) != incoming.get(key):
                self.issue("detail.reverse_link_mismatch", key[0])
                witnesses.pop(key, None)
        if self.stats["with_acquisition"] != collection.get("with_acquisition"):
            self.issue("mod_collection.with_acquisition")
        if "with_source_version" in collection and collection["with_source_version"] != self.stats["with_source_version"]:
            self.issue("mod_collection.with_source_version")
        with self.checking("smithing"):
            self.check_smithing(schedules, roles)
        if self.key == OUTFIT_GUIDE:
            with self.checking("outfits"):
                self.check_outfits(outfits, list(witnesses.values()), roles)
        self.stats["guide_roles"] = {role: len(ids) for role, ids in sorted(roles.items())}
        self.shop_ids = roles.get("shop_stock", set())
        topic_ids = [roles[key] for key in roles.keys() & (CARD_TOPICS | {"smithing_budget", "armor_set"})]
        self.stats["topic_cards"] = len(set().union(*topic_ids))
        self.stats["topic_assignments"] = sum(map(len, topic_ids))
        for field, groups in (("guide_roles", roles), ("acquisition_types", methods),
                              ("weapon_types", fields.weapons), ("armor_slots", fields.armor),
                              ("regions", fields.regions)):
            with self.checking(field):
                options = self.meta.get("facets", {}).get(field, [])
                counts = {item["value"]: item["count"] for item in options}
                require(len(options) == len(groups) and all(type(c) is int for c in counts.values())
                        and counts == {k: len(v) for k, v in groups.items()},
                        "wrong_facet_counts")
            if field not in {"guide_roles", "acquisition_types"}:
                continue
            for value, ids in groups.items():
                with self.checking(field):
                    self.filtered(ids, **{field: [value]})
        self.check_traits(fields, collection, methods)
        return list(witnesses.values()) if self.key == "reforged-guide" else []

    def check_merchant_stock(self, collection: Record, links: list[GuideLink]) -> None:
        """The compact endpoint must project every reviewed NPC exactly once."""
        reply = self.read(self.key, MERCHANT_STOCK, None)
        required = {"dataset_id", "build_id", "shops"}
        require(isinstance(reply, dict) and required <= reply.keys() <= required | {"search_build_id", "ingredient_offers"},
                "invalid_response")
        require(reply["dataset_id"] == self.key, "wrong_dataset")
        require(self.build.startswith("p5-") and reply["build_id"] == self.build, "wrong_detail_build")
        if "search_build_id" in reply:
            search_build = reply["search_build_id"]
            require(isinstance(search_build, str) and search_build.startswith("p1-")
                    and search_build == self.stats.get("search_build_id"), "wrong_search_build")
        require(isinstance(reply["shops"], list), "invalid_shops")
        seen: set[str] = set()
        verified: set[str] = set()
        counts = {"shops": 0, "facts": 0, "sources": 0}
        self.stats["merchant_stock"] = counts
        for shop in reply["shops"]:
            require(isinstance(shop, dict) and shop.keys() == {"status", "entry", "mod_item"}
                    and shop["status"] == "found", "invalid_shop")
            entry = shop["entry"]
            require(isinstance(entry, dict) and entry.keys() == {"entity_id", "entity_type", "name_zh", "name_en"},
                    "invalid_entry")
            eid = entry["entity_id"]
            require(isinstance(eid, str) and eid.startswith("er:npc:reforged-guide-")
                    and eid in self.shop_ids, "unexpected_shop")
            require(eid not in seen, "duplicate_shop")
            seen.add(eid)
            with self.checking("merchant_stock", eid):
                require(entry["entity_type"] == "npc" and identity(entry) == self.identities[eid], "wrong_identity")
                expected = self.cards[eid].model_dump(mode="json", include={"facts", "sources"})
                item = shop["mod_item"]
                require(isinstance(item, dict) and item.keys() == expected.keys(), "invalid_card")
                require(item["facts"] == expected["facts"], "wrong_facts")
                require(item["sources"] == expected["sources"], "wrong_sources")
                verified.add(eid)
                counts["shops"] += 1
                counts["facts"] += len(item["facts"])
                counts["sources"] += len(item["sources"])
        for eid in sorted(self.shop_ids - seen):
            self.issue("merchant_stock.missing_shop", eid)
        if "shop_ingredients" in collection or "ingredient_offers" in reply:
            require("shop_ingredients" in collection and "ingredient_offers" in reply, "incomplete_ingredients")
            counts["ingredient_offers"] = self.check_ingredients(
                collection["shop_ingredients"], reply["ingredient_offers"], verified, links,
            )

    def check_ingredients(self, ids: object, offers: object, shops: set[str], links: list[GuideLink]) -> int:
        """Bind every quoted price to a card, a reciprocal recipe, a seller and the seller's stock evidence."""
        try:
            from elden_rag.application.merchant_ingredients import merchant_ingredients
        except ImportError:
            raise CheckFailed("missing_local_ingredients_module") from None

        require(isinstance(ids, list) and ids and all(isinstance(eid, str) for eid in ids)
                and len(set(ids)) == len(ids), "invalid_ingredient_ids")
        require(isinstance(offers, list) and offers and len(offers) == len(ids), "invalid_ingredient_offers")
        names = {eid: zh for eid, (_, zh, _) in self.identities.items()}
        english = {eid: en for eid, (_, _, en) in self.identities.items()}
        expected = merchant_ingredients(self.key, self.cards, names, english, links)
        require(ids == [row["entity_id"] for row in expected], "wrong_ingredient_ids")
        fields = {"entity_id", "name_zh", "name_en", "merchant_id", "version", "revision", "price", "limit"}
        for row, proof in zip(offers, expected, strict=True):
            require(isinstance(row, dict) and row.keys() == fields, "invalid_ingredient_offer")
            require(row["entity_id"] == proof["entity_id"] and row["name_zh"] == proof["name_zh"]
                    and row["name_en"] == proof["name_en"], "wrong_ingredient_identity")
            require(row["merchant_id"] == proof["merchant_id"] and row["merchant_id"] in shops,
                    "wrong_ingredient_merchant")
            require(row["version"] == proof["version"] and row["revision"] == proof["revision"],
                    "wrong_ingredient_edition")
            require(type(row["price"]) is int and row["price"] == proof["price"] > 0, "wrong_ingredient_price")
            require((row["limit"] is None or type(row["limit"]) is int and row["limit"] > 0)
                    and row["limit"] == proof["limit"],
                    "wrong_ingredient_limit")
        return len(expected)

    def check_smithing(self, schedules: dict[str, bytes], roles: dict[str, set[str]]) -> None:
        expected = smithing_guide(self.key, self.cards)
        owners: set[str] = set()
        if expected is not None:
            table = GuideSmithing.model_validate(expected)
            costs = smithing_totals(table, self.cards[SMITHING_GUIDE])
            signature = smithing_signature(table)
            owners = {SMITHING_GUIDE, SMITHING_SELLER, *(tier.entity_id for tier in table.tiers)}
            require(len(owners) == 21 and owners <= self.cards.keys(), "invalid_owners")
            roles["smithing_budget"].add(SMITHING_GUIDE)
            for eid in sorted(owners):
                if eid not in schedules:
                    self.issue("smithing.missing_table", eid)
                elif schedules[eid] != signature:
                    self.issue("smithing.wrong_table", eid)
            self.stats["smithing"] = {"cards": len(schedules), "tiers": len(table.tiers), "full_runes": costs}
        elif self.key == "reforged-guide" and SMITHING_GUIDE in self.items:
            self.issue("smithing.unverified_source", SMITHING_GUIDE)
        for eid in sorted(schedules.keys() - owners):
            self.issue("smithing.unexpected_table", eid)

    def check_outfits(self, outfits: dict[str, GuideOutfit], links: list[GuideLink], roles: dict[str, set[str]]) -> None:
        """Reconstruct eligibility from every armor card and its verified links, even if all tables are absent."""
        names = {eid: zh for eid, (kind, zh, _) in self.identities.items() if kind == "armor"}
        english = {eid: self.identities[eid][2] for eid in names}
        expected = guide_outfits(self.key, self.cards, names, english, links)
        if expected:
            roles["armor_set"].update(expected)
        for eid in sorted(expected.keys() - outfits.keys()):
            self.issue("outfits.missing_outfit", eid)
        for eid in sorted(outfits.keys() - expected.keys()):
            self.issue("outfits.unverified_source", eid)
        complete: dict[str, GuideOutfit] = {}
        for eid in sorted(outfits.keys() & expected.keys()):
            table = outfits[eid]
            if table != GuideOutfit.model_validate(expected[eid]):
                self.issue("outfits.wrong_outfit", eid)
            elif any(outfits.get(part.entity_id) != table for part in table.members):
                self.issue("outfits.inconsistent_members", eid)
            else:
                complete[table.members[0].entity_id] = table
        self.stats["outfits"] = {
            "sets": len(complete), "cards": sum(len(t.members) for t in complete.values()),
            "starting_sets": sum(t.starting_class_zh is not None for t in complete.values()),
            "full_runes": sum(part.unit_runes for t in complete.values() for part in t.members),
        }

    def check_traits(self, fields: GuideFields, collection: Record, methods: dict[str, set[str]]) -> None:
        self.stage = "traits"
        self.stats.update(
            with_stats=len(fields.numbers),
            with_weapon_type=sum(map(len, fields.weapons.values())),
            with_armor_slot=sum(map(len, fields.armor.values())),
            weapon_types={k: len(ids) for k, ids in fields.weapons.items()},
            armor_slots={k: len(ids) for k, ids in fields.armor.items()},
            with_routes=len(set().union(*fields.regions.values())),
            regions=len(fields.regions), route_pairs=len(fields.routes),
            routes=sum(map(len, fields.routes.values())),
        )
        if collection.get("with_stats", 0) != self.stats["with_stats"]:
            self.issue("mod_collection.with_stats")
        for key in ("with_routes", "with_regions"):
            if key in collection and collection[key] != self.stats["with_routes"]:
                self.issue("mod_collection." + key)
        by_kind = Counter(row["type"] for row in self.items.values())
        by_field: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
        observed: dict[str, set[str]] = defaultdict(set)
        for eid, numbers in fields.numbers.items():
            kind = self.items[eid]["type"]
            for field, value in numbers.items():
                by_field[kind, field][eid] = value
                observed[kind].add(field)
        declared = self.meta.get("numeric_fields", {})
        if (any(not isinstance(values, list) or len(set(values)) != len(values) for values in declared.values())
                or {k: set(v) for k, v in declared.items() if v} != observed):
            self.issue("traits.wrong_numeric_fields")
        coverage: Record = {}
        for (kind, field), values in sorted(by_field.items()):
            coverage.setdefault(kind, {})[field] = {
                "known": len(values), "missing": by_kind[kind] - len(values),
                "coverage_pct": round(100 * len(values) / by_kind[kind], 2),
                "zero": sum(v == 0 for v in values.values()), "min": min(values.values()), "max": max(values.values()),
            }
        self.stats["numeric_coverage"] = coverage

        # Each condition costs at most one catalog page. Prefer selective positives
        # and cases that would leak an ID if a missing fact became zero or two
        # unrelated acquisition routes were combined.
        probes: list[tuple[str, Record, set[str], str]] = []
        if by_field:
            (kind, field), values = max(by_field.items(), key=lambda pair: (
                len(set(pair[1].values())), len(pair[1]), pair[0],
            ))
            ordered = sorted(set(values.values()))
            boundary = ordered[-2] if len(ordered) > 1 else ordered[0]
            op = "gt" if len(ordered) > 1 else "eq"
            matches = {eid for eid, v in values.items() if v == ordered[-1]}
            condition = {"field": field, "operator": op, "value": boundary}
            probes.append(("numeric", {"types": [kind], "numeric_conditions": [condition]}, matches, min(matches)))

        if fields.routes:
            route = min(fields.routes, key=lambda pair: (len(fields.routes[pair]), pair))
            matched = fields.routes[route]
            probes.append(("route", {"regions": [route[0]], "acquisition_types": [route[1]]}, matched, min(matched)))
            rejected = set()
            negative = None
            for region, region_ids in sorted(fields.regions.items()):
                for method, method_ids in sorted(methods.items()):
                    real_ids = fields.routes.get((region, method), set())
                    extra = (region_ids & method_ids) - real_ids
                    if len(extra) > len(rejected):
                        rejected = extra
                        negative = ("route_exclusion", {"regions": [region], "acquisition_types": [method]},
                                    real_ids, min(extra))
            if negative:
                probes.append(negative)
                self.stats["cross_route_exclusions"] = len(rejected)

        for name, buckets in (("weapon_types", fields.weapons), ("armor_slots", fields.armor)):
            if buckets:
                code = min(buckets, key=lambda key: (len(buckets[key]), key))
                ids = buckets[code]
                types = sorted({self.items[eid]["type"] for eid in ids})
                probes.append((name, {"types": types, name: [code]}, ids, min(ids)))
        if by_field:
            (kind, field), values = max(by_field.items(), key=lambda pair: (
                by_kind[pair[0][0]] - len(pair[1]), pair[0],
            ))
            missing = {eid for eid, row in self.items.items() if row["type"] == kind and eid not in values}
            zeros = {eid for eid, v in values.items() if v == 0}
            condition = {"field": field, "operator": "eq", "value": 0}
            target = min(missing or zeros or values.keys())
            probes.append(("zero", {"types": [kind], "numeric_conditions": [condition]}, zeros, target))
        self.probe_filters(probes)

    def probe_filters(self, probes: list[tuple[str, Record, set[str], str]]) -> None:
        summaries = []
        self.stats["filter_probes"] = summaries
        scoped = {"strong": 0, "weak": 0, "miss": 0, "excluded": 0, "ids_checked": 0}
        self.stats["scoped_search"] = scoped
        pages = {}
        for index, (name, filters, expected, eid) in enumerate(probes):
            sample = {"probe": name, "expected": len(expected)}
            if "numeric_conditions" in filters:
                sample.update(kind=filters["types"][0], **filters["numeric_conditions"][0])
            summaries.append(sample)
            with self.checking("catalog." + name, eid):
                key = json.dumps(filters, sort_keys=True)
                if key not in pages:
                    pages[key] = self.filtered(expected, sample=True, **filters)
                sample["checked"] = pages[key]
            if index >= 4:
                continue
            with self.checking("search." + name, eid):
                sample["id"] = label(eid)
                query = self.items[eid]["name_en"] or self.items[eid]["name"]
                match, count = self.player_search(eid, query, filters=filters, allowed=expected)
                if eid not in expected:
                    match = "excluded"
                scoped[match] += 1
                scoped["ids_checked"] += count
                sample["search"] = match
                require(match != "miss", "expected_id_missing")

    def images(self) -> None:
        self.stats["webp_files"] = 0
        if not self.versions:
            return
        try:
            from PIL import features
        except ImportError:
            self.issue("images.pillow_required_for_deep_images")
            return
        if not features.check("webp"):
            self.issue("images.pillow_webp_support_required")
            return
        # Same order as the publisher. Bind both actual WebPs to their article ID.
        signature = sha256()
        for eid, row in sorted(self.items.items()):
            if not (image := row.get("image")):
                continue
            signature.update(eid.encode())
            for key, limit in (("detail", 1280), ("thumbnail", 320)):
                with self.checking("images", eid):
                    resource = image[key]
                    raw = self.read(self.key, resource["url"].removeprefix(prefix(self.key)), None)
                    signature.update(sha256(raw).digest())
                    verify_webp(raw, resource, limit)
                    self.stats["webp_files"] += 1
        if self.versions != {"ei-" + signature.hexdigest()[:16]}:
            self.issue("images.asset_signature_mismatch")


def verify(read: Read, selected: list[str], deep: bool, *, extra_guides: Sequence[str] = (),
           player_v5: bool = False, current_atlas: bool = False) -> Record:
    report: Record = {"schema_version": 1, "deep": deep, "passed": False, "datasets": [],
                      "scope": "selected" if selected else "release"}
    try:
        required = required_datasets(selected, extra_guides)
        if current_atlas:
            require(deep and not (selected or extra_guides or player_v5), "atlas_requires_full_deep_check")
            report["scope"] = "current-atlas"
            required = tuple(CURRENT_ATLAS)
        report["required_datasets"] = list(required)
        registry = read(BASE, REGISTRY, None)
        require(registry["default"] == BASE, "wrong_default")
        rows = registry["datasets"]
        mounted = {row["id"]: row for row in rows}
        require(len(rows) == len(mounted), "duplicate_registration")
        require(all(KEY.fullmatch(key) for key in mounted), "invalid_registration_id")
        if current_atlas:
            require(mounted.keys() == CURRENT_ATLAS.keys(), "wrong_atlas_registry")
            for key, (version, total, illustrated) in CURRENT_ATLAS.items():
                entry = mounted[key]
                summary = entry["catalog_summary"]
                require((entry["release"]["release"], summary["total"], summary["illustrated"])
                        == (version, total, illustrated), "atlas_inventory_changed")
                if key.endswith("-guide"):
                    require(entry.get("mod_collection", {}).get("items") == total, "incomplete_atlas_collection")
        if player_v5:
            report["scope"] = "player-v5"
            require(not selected and not extra_guides and mounted.keys() == PLAYER_V5.keys(), "wrong_player_v5_registry")
        targets = required if selected else dict.fromkeys([*required, *mounted])
        for key in targets:
            result = CatalogCheck(key, read).run(mounted.get(key), deep, player_v5=player_v5)
            report["datasets"].append(result)
            status = "PASS" if result["passed"] else "FAIL"
            outfits = f"outfits={result['outfits']} " if "outfits" in result else ""
            print(f"{status} {key} items={result.get('total', 0)} images={result.get('illustrated', 0)} "
                  f"cards={result.get('cards', 0)} summaries={result['summaries']} "
                  f"{outfits}search={result.get('search', 'off')} errors={result['errors']}", file=sys.stderr, flush=True)
        report["passed"] = all(row["passed"] for row in report["datasets"])
    except FAILURES as exc:
        report["error"] = "registry." + error_code(exc)
    return report


def report_path(path: Path | None, stamp: str) -> Path:
    base = ROOT / "artifacts" / "rag"
    target = ROOT / path if path else base / f"catalog-verification-{stamp}.json"
    require(target.is_relative_to(base) and ".." not in target.parts and target.suffix.lower() == ".json"
            and target.resolve() == target, "report_must_be_json_under_artifacts_rag")
    require(not target.exists(), "report_already_exists")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True, help="HTTP port on 127.0.0.1")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--player-v5", action="store_true", help="Pin the original seven libraries and text guides")
    scope.add_argument("--current-atlas", action="store_true", help="Require the current ten inventories and --deep")
    scope.add_argument("--dataset", action="append", default=[], help="Check only selected libraries, repeatable")
    scope.add_argument("--extra-guide", action="append", default=[], metavar="ID",
                       help="Require an additional independent -guide in the full release check, repeatable")
    parser.add_argument("--deep", action="store_true", help="Probe bilingual search, guide details and WebPs")
    parser.add_argument("--report", type=Path, help="New JSON file below the project's artifacts/rag directory")
    parser.add_argument("--timeout", type=int, default=30, help="Timeout per request in seconds (1 to 300)")
    args = parser.parse_args(argv)
    if args.current_atlas and not args.deep:
        parser.error("--current-atlas requires --deep")
    if not 1 <= args.port <= 65535 or not 1 <= args.timeout <= 300:
        parser.error("Expected --port 1 to 65535 and --timeout 1 to 300")
    try:
        required_datasets(args.dataset, args.extra_guide)
    except CheckFailed as exc:
        if str(exc) == "duplicate_extra_guide":
            parser.error("--extra-guide must be distinct from the original seven and other requested guides")
        if args.extra_guide:
            parser.error("--extra-guide requires a complete lowercase ID such as age-of-night-guide")
        parser.error("Invalid --dataset ID")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    try:
        path = report_path(args.report, stamp)
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(Loopback(args.port, args.timeout)) as client:
            report = verify(client, args.dataset, args.deep, extra_guides=args.extra_guide,
                            player_v5=args.player_v5, current_atlas=args.current_atlas)
            report.update(port=args.port, started_utc=stamp, requests=client.requests)
        with path.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
        print(f"Report saved at {path.relative_to(ROOT).as_posix()}", file=sys.stderr)
    except (CheckFailed, OSError, ValueError) as exc:
        print(json.dumps({"passed": False, "error": "report." + error_code(exc)}))
        return 2
    print(json.dumps(report, separators=(",", ":")))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
