import pytest

from elden_rag.application.weapon_coatings import Coating, coating_for


@pytest.mark.parametrize(
    ("start", "amount", "seconds"),
    [(1400, 85, 60), (1500, 110, 11), (2001400, 120, 60), (2001500, 135, 25)],
)
def test_elemental_greases_add_one_flat_bonus(start, amount, seconds):
    for offset, field in enumerate(("fire", "lightning", "magic", "holy")):
        assert coating_for(f"er:goods:{start + 10 * offset}") == Coating(
            field=field, amount=amount, seconds=seconds
        )


def test_festive_grease_preserves_both_the_holy_bonus_and_the_rune_effect():
    item = coating_for("er:goods:2001600")
    assert item is not None
    assert (item.field, item.amount, item.seconds) == ("holy", 100, 60)
    assert item.effect and "卢恩" in item.effect


@pytest.mark.parametrize(
    ("number", "field", "base", "seconds"),
    [
        (1440, "bleed", 30, 60),
        (1450, "sleep", 33, 60),
        (1460, "poison", 63, 60),
        (1470, "frost", 63, 60),
        (1490, "scarlet_rot", 63, 60),
        (1540, "bleed", 38, 15),
        (1550, "sleep", 42, 15),
        (1560, "poison", 80, 15),
        (1590, "scarlet_rot", 80, 11),
        (2001450, "sleep", 28, 60),
        (2001550, "sleep", 37, 25),
    ],
)
def test_status_greases_use_child_buildup_and_parent_duration(number, field, base, seconds):
    item = coating_for(f"er:goods:{number}")
    assert item is not None
    assert (item.field, item.amount, item.seconds) == (field, base, seconds)
    assert ("永眠" in (item.effect or "")) == (number in (2001450, 2001550))


@pytest.mark.parametrize(
    ("number", "seconds", "keyword"),
    [
        (1480, 60, "龙"),
        (2001480, 60, "龙"),
        (4460, 90, "魔力"),
        (4490, 60, "冻伤"),
        (4660, 45, "隐藏"),
        (6250, 7, "黑焰"),
        (6320, 60, "出血"),
        (6770, 90, "死诞者"),
        (6960, 90, "雷"),
        (6970, 70, "降低雷减伤率"),
        (7230, 60, "中毒"),
    ],
)
def test_conditional_damage_and_spells_never_grant_a_flat_bonus(number, seconds, keyword):
    item = coating_for(f"er:goods:{number}")
    assert item is not None and item.seconds == seconds
    assert item.field is None and item.amount is None
    assert item.effect and keyword in item.effect


@pytest.mark.parametrize(
    "key",
    [
        "er:goods:1690",  # Shield Grease
        "er:goods:1570", "er:goods:3300",  # parameter rows absent from both catalogs
        "er:goods:53011", "er:goods:53042", "er:goods:53252",  # NPC spells
        "er:goods:1401", "er:goods:01400", "er:goods:1400 ", "1400", "",
        "er:weapon:1400", "other:goods:1400", "er:goods:1400:1.17.1",
    ],
)
def test_only_exact_reviewed_player_goods_are_accepted(key):
    assert coating_for(key) is None
