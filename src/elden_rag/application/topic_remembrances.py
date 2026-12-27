"""Group local exchanges by canonical material and reward while retaining every offer."""
from __future__ import annotations

from collections import defaultdict
import re
from typing import Literal, get_args

from pydantic import Field, model_validator

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import ItemScope, _article_scope
from elden_rag.application.quest_rewards import _label as _short_label
from elden_rag.domain.acquisition import sanitize_acquisition_dict
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.topic_remembrances import Exchange, exchange_rows, remembrances_available


RewardType = Literal["weapon", "incantation", "sorcery", "ash_of_war", "talisman", "item"]
_TYPES = frozenset(get_args(RewardType))
_ID = re.compile(r"er:(weapon|accessory|goods|gem):[0-9]{1,10}")
_FAMILY = {
    "weapon": "weapon", "talisman": "accessory", "ash_of_war": "gem",
    "incantation": "goods", "sorcery": "goods", "item": "goods", "consumable": "goods",
}


class RemembranceRequirement(StrictModel):
    entity_id: str | None
    currency: Literal["runes"] | None
    quantity: int = Field(strict=True, gt=0, lt=2**53)

    @model_validator(mode="after")
    def one_cost(self) -> RemembranceRequirement:
        if (self.entity_id is None) == (self.currency is None):
            raise ValueError("expected one material or rune cost")
        return self


class RemembranceAcquisition(StrictModel):
    member_id: str
    acquisition_id: str
    requirements: tuple[RemembranceRequirement, ...] = Field(min_length=1)


class RemembranceReward(StrictModel):
    entity_id: str
    name: str = Field(min_length=1, max_length=384)
    name_en: str | None = Field(max_length=384)
    scope: ItemScope
    entity_type: RewardType
    acquisitions: tuple[RemembranceAcquisition, ...] = Field(min_length=1)


class RemembranceGroup(StrictModel):
    entity_id: str
    name: str = Field(min_length=1, max_length=384)
    name_en: str | None = Field(max_length=384)
    scope: ItemScope
    pending_custom_rewards: int = Field(ge=0)
    rewards: tuple[RemembranceReward, ...] = Field(min_length=1)


def _label(value: str | None) -> str | None:
    label = _short_label(value)
    return label if label and len(label.encode("utf-16-le")) <= 2 * 384 else None


def _article(catalog: CatalogService, member: str, kind: str) -> str | None:
    article = catalog.article_for_member(member)
    if (not article or catalog.article_types.get(article) != [kind]
            or not all((match := _ID.fullmatch(key)) and match[1] == _FAMILY.get(kind) for key in (article, member))
            or member not in catalog.member_ids.get(article, ()) or catalog.article_for_member(article) != article
            or not _label(catalog.article_names.get(article))):
        return None
    return article


def _header(catalog: CatalogService, article: str) -> dict:
    return dict(entity_id=article, name=_label(catalog.article_names[article]),
                name_en=_label(catalog.article_names_en.get(article)), scope=_article_scope(catalog, article))


def _offer(exchange: Exchange) -> RemembranceAcquisition | None:
    row = exchange.row
    projected = sanitize_acquisition_dict(row)
    if not projected or len(projected.get("requirements") or ()) != len(row["requirements"]):
        return None
    return RemembranceAcquisition(
        member_id=row["entity_id"], acquisition_id=row["acquisition_id"],
        requirements=tuple(RemembranceRequirement(
            entity_id=item.get("entity_id"), currency=item.get("currency"), quantity=item["quantity"],
        ) for item in projected["requirements"]),
    )


def read_remembrances(
    catalog: CatalogService, repository: DetailReadOnlyRepository,
) -> tuple[RemembranceGroup, ...]:
    if (catalog.repository is not repository or catalog.build_id != repository.build_id
            or not remembrances_available(repository)):
        return ()
    groups: dict[str, dict[str, list[RemembranceAcquisition]]] = defaultdict(lambda: defaultdict(list))
    pending = set()
    for exchange in exchange_rows(repository):
        if exchange.reward_type not in _TYPES:
            continue
        material = _article(catalog, exchange.material_id, "consumable")
        reward = _article(catalog, exchange.row["entity_id"], exchange.reward_type)
        # A second form under a material article does not prove that the
        # primary item can pay its cost. Keep the exact required item as owner.
        if material != exchange.material_id or not reward or not (offer := _offer(exchange)):
            continue
        groups[material][reward].append(offer)
        if (exchange.pending_members and reward == offer.member_id and exchange.reward_type == "sorcery"
                and _article_scope(catalog, material) == _article_scope(catalog, reward) == "dlc"
                and all(_article(catalog, key, kind) == key for key, kind in exchange.pending_members)):
            pending.add(material)
    result = []
    for material, rewards in groups.items():
        result.append(RemembranceGroup(
            **_header(catalog, material), pending_custom_rewards=int(material in pending),
            rewards=tuple(RemembranceReward(
                **_header(catalog, eid), entity_type=catalog.article_types[eid][0], acquisitions=tuple(offers),
            ) for eid, offers in rewards.items()),
        ))
    return tuple(sorted(result, key=lambda item: (item.scope, item.entity_id)))
