"""A Mod item may only decorate its own local, attributed release."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pytest

from elden_rag.domain.mod_items import ModItem
from elden_rag.storage.mod_items import read_mod_items


pytestmark = pytest.mark.synthetic_contract
EID = "er:weapon:east-guide-mace"
SOURCE = dict(url="https://docs.example.org/chest", revision="v2", locator="Test tower")


def _card(**changes) -> dict:
    return {
        "summary_zh": "宝箱中的锤。", "summary_en": "A mace in a chest.", "facts": [],
        "sources": [SOURCE], **changes,
    }


def _read(path: Path, raw: bytes, **changes):
    path.write_bytes(raw)
    return read_mod_items(path, **{
        "digest": sha256(raw).hexdigest(), "dataset": "east-guide", "edition": "r2",
        "rag_build": "p1-east", "detail_build": "p5-east", "article_ids": {EID}, "images": None,
        **changes,
    })


def _manifest(**changes) -> bytes:
    return json.dumps({
        "format": "mod-items-v1", "dataset": "east-guide", "edition": "r2",
        "rag_build_id": "p1-east", "detail_build_id": "p5-east", "items": {EID: _card()},
        "images_sha256": None, **changes,
    }).encode()


@pytest.mark.parametrize("changes", [
    {"dataset": "other-guide"}, {"edition": "r1"}, {"rag_build": "p1-other"},
    {"detail_build": "p5-other"}, {"digest": "0" * 64}, {"article_ids": set()},
])
def test_registration_requires_all_release_and_article_bindings(tmp_path, changes):
    with pytest.raises(ValueError):
        _read(tmp_path / "items.json", _manifest(), **changes)


@pytest.mark.parametrize("eid", [
    "er:weapon:west-guide-mace", "er:weapon:east-guide-", "er:weapon:east-guide--mace",
    "er:unknown:east-guide-mace", "er:weapon:east-guide-mace:alias", "east-guide-mace",
])
def test_article_membership_does_not_replace_ownership_checks(tmp_path, eid):
    with pytest.raises(ValueError, match="unbound"):
        _read(tmp_path / "items.json", _manifest(items={eid: _card()}), article_ids={eid})


@pytest.mark.parametrize("changes", [
    {"summary_en": "  "}, {"summary_zh": "\n内容"}, {"image_url": ""},
    {"image_url": "file:///C:/private/image.png"}, {"image_url": "https://i.ytimg.com/vi/id/0.jpg"},
    {"image_url": "https://www.youtube.com/watch?v=reference"},
    {"sources": [dict(SOURCE, url="https://docs.example.org/?token=private")]},
    {"sources": [SOURCE, SOURCE]}, {"sources": []}, {"image": "local/path.webp"},
    {"acquisition_types": ["chest", "chest"]}, {"acquisition_types": ["guessed"]},
])
def test_reject_ambiguous_unattributed_or_private_card_data(changes):
    with pytest.raises(ValueError):
        ModItem.model_validate(_card(**changes))


def test_public_video_can_be_cited_without_becoming_an_item_icon():
    source = dict(SOURCE, url="https://www.youtube.com/watch?v=reference")
    card = ModItem.model_validate(_card(sources=[source], acquisition_types=["chest"]))
    assert card.image_url is None and card.sources[0].url == source["url"]
    assert set(card.preview().model_dump()) == {"summary_zh", "summary_en", "facts"}


def test_missing_declared_art_and_ambiguous_json_are_rejected(tmp_path):
    path = tmp_path / "items.json"
    with pytest.raises(ValueError, match="missing declared mod images"):
        _read(path, _manifest(images_sha256="1" * 64))
    with pytest.raises(ValueError, match="missing declared mod images"):
        _read(path, _manifest(items={EID: _card(image_url="https://docs.example.org/wiki/File:Mace.png")}))
    ambiguous = _manifest().replace(b'"edition":', b'"edition": "r1", "edition":')
    with pytest.raises(ValueError, match="duplicate"):
        _read(path, ambiguous)
