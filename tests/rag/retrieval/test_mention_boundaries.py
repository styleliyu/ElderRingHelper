"""Short English game names require real word boundaries in a sentence."""
from __future__ import annotations

import pytest

from elden_rag.retrieval.mention import MentionResolver


@pytest.fixture()
def resolver():
    return MentionResolver(entities={
        "arms": {"entity_id": "arms", "name_en": "Arms"},
        "spear": {"entity_id": "spear", "name_en": "Ice Spear"},
        "heir": {"entity_id": "heir", "name_en": "Heir"},
        "star": {"entity_id": "star", "name_zh": "碎星者"},
    })


@pytest.mark.parametrize("text", ["Which polearms can I use?", "Their best sword", "heirloom", "Ice Spearhead"])
def test_resolver_avoids_embedding_aliases_inside_longer_words(resolver, text):
    assert not resolver.resolve(text).mentions


@pytest.mark.parametrize("text, key", [
    ("Their Heir appears", "heir"),
    ("Ice Spear's FP cost?", "spear"),
    ("试试IceSpear的战技", "spear"),
    ("Ice Spear+12", "spear"),
    ("问下碎星者怎么打", "star"),
])
def test_resolver_retains_word_and_script_boundaries(resolver, text, key):
    result = resolver.resolve(text)
    assert len(result.mentions) == 1
    mention = result.mentions[0]
    assert mention.entity_ids == (key,)
    assert result.query[mention.start:mention.end] == mention.text
