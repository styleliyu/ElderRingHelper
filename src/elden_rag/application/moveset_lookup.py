"""Look up directly documented moves and default inputs in a bilingual moveset guide."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re
from unicodedata import normalize

from elden_rag.domain.mod_items import ModItem, ModItemFact


def _text(value: str | None) -> str:
    text = normalize("NFKC", value or "").casefold().replace("’", "'")
    return " ".join(re.sub("[-‐‑–—]", " ", text).split())


def _term(zh: str, en: str) -> str:
    return rf"(?:{zh}|(?<![a-z0-9])(?:{en})(?![a-z0-9]))"


# Both the question and the evidence use these atoms. A specific key on one
# platform is never inferred from a different platform's on a weapon card.
_TERMS = {
    "left_click": ("(?:鼠标)?左键", r"(?:left (?:mouse )?(?:button|click)|lmb)"),
    "right_click": ("(?:鼠标)?右键", r"(?:right (?:mouse )?(?:button|click)|rmb)"),
    "key": ("△|▲|×|✕|○|◯|空格键?", r"[lr][12bt]|shift(?! (?:forms?|grips?))|space(?:bar)?|triangle|circle|"
            r"cross(?! slash)|(?:left|right) (?:bumper|trigger)|e|y|f|b|(?<=/ )a(?= /)|a(?= *键| button)|(?<=button )a"),
    "pc": ("键盘(?:和?鼠标)?|键鼠|鼠标", r"keyboard(?: and mouse)?|mouse|kbm|(?:kb?|m)[+&/](?:m|kb?)|pc"),
    "xbox": ("微软手柄", r"xbox(?: one| series [xs])?"),
    "ps": ("索尼手柄", r"playstation(?: [45])?|ps[45]?|dualsense|dualshock"),
    "pad": ("手柄|手把", "controller|gamepad"),
    "defaults": ("默认", "defaults?"),
    "inputs": ("按键|快捷键|键位|操作|输入|怎么按|按什么|按哪个|按哪|按法|哪个键|什么键|哪个按钮",
               "buttons?|keys?|keybinds?|controls?|inputs?|bindings?|mapping|shortcuts?"),
    "pair": ("双持|左右手配对|配对攻击", r"power ?stanc(?:e|ing)|dual wield(?:ing)?|paired attack"),
    "one": ("单手|单持|单握", r"one hand(?:ed|ing)?|1h"),
    "two": ("双手(?:共持|握持)?|双握|两手", r"two hand(?:ed|ing|s)?|both hands|2h"),
    "left": ("左手|副手", "left(?: hand| handed)?|off ?hand"),
    "right": ("右手|主手", "right(?: hand| handed)?|main hand"),
    "back": ("切(?:换)?回|回到|变回|恢复|换回|转回|回归|退回", r"(?:get|go|turn) back|back|return(?:s|ing)?|resume|revert"),
    "switch": ("变形|换形|切换|变身|换握法?|切到|转成|变成|转入|切成|切至|切为|切|换",
               r"switch(?:es|ing)?|swap(?:ping)?|transfor(?:m(?:s|ing)?|mation)|toggle|chang(?:e|es|ing)|shift"),
    "grip": ("握法|形态|形制|模式", "grips?|forms?|modes?"),
    "chain": ("连段|连招|连击|派生|追击", r"combos?|sequence|chains?|follow ups?|followups?"),
    "step": ("后撤步|后跳|后撤", r"back ?steps?|backstepping"),
    "roll": ("翻滚", r"roll(?:s|ing)?"),
    "run": ("冲刺|跑动|跑攻", r"sprint(?:s|ing)?|run(?:s|ning)?"),
    "jump": ("跳跃|跳起|起跳|跳劈|跳", r"jump(?:s|ing)?"),
    "land": ("落地", "land(?:s|ing)?"),
    "air": ("空中", "midair|mid air|airborne|in the air"),
    "dodge": ("闪避|躲避", r"dodg(?:e|es|ing)|evad(?:e|ing)"),
    "charge": ("蓄力|蓄", r"charg(?:e|ed|ing)|windup|wind up"),
    "hold": ("按住|长按", "hold(?:s|ing)?|held"),
    "tap": ("点按|点放|短按|轻按", "tap(?:s|ping)?"),
    "release": ("松开|放开", "releas(?:e|es|ing)|let go"),
    "light": ("轻(?:击|攻(?:击)?)|普通攻击", "lights?|normal attack"),
    "heavy": ("重(?:击|攻(?:击)?)?|强攻击", "heavy|heavies|strong attack"),
    "skill": ("战技", "skill"),
    "counter": ("防御反击|格挡反击|防反", "guard counters?"),
    "guard": ("防御|格挡|挡住", "guard(?:ing)?|block(?:ing)?"),
    "parry": ("弹反", "parr(?:y|ies|ying)"),
    "draw": ("拔(?:出)?[剑刀]|召(?:出)?剑|出鞘", "draw(?:s|ing)?|unsheath(?:e|es|ing)"),
    "cast": ("施法|法术|施放魔法|释放魔法", "cast(?:s|ing)?|spells?|spellcasting"),
    "frost": ("冰霜|寒霜|冰|霜", "frost|icy|ice"),
    "shuriken": ("手里剑|掷镖|飞镖", "shurikens?"),
    "gold": ("黄金|金色", "golden"),
    "naginata": ("薙刀", "naginata"),
    "sword": ("特?大?[剑刀]", r"(?:great ?|colossal )?(?:swords?|blades?)|katana"),
    "berserk": ("狂战", "berserk(?:er)?"),
    "fire": ("御火(?:体术)?", "firebending"),
    "shot": ("射完?箭|发箭|射击|箭", "shoot(?:s|ing)?|shots?|arrows?"),
    "lunge": ("前冲|突进", "lung(?:e|es|ing)"),
    "throw": ("投掷|扔|投出", "throw(?:ing|s)?"),
    "straight": ("直线", "straight"),
    "sweep": ("环身|绕身", "sweeping|around"),
    "blink": ("闪现|前闪", "blink(?:s|ing)?"),
    "smoke": ("烟雾弹", "smoke bombs?"),
    "iai": ("居合", "iai"),
    "fast": ("快速|迅速", "quick(?:ly)?|fast"),
}
_ATOM = re.compile("|".join(f"(?P<{name}>{_term(*terms)})" for name, terms in _TERMS.items()))
_KEY = {
    "△": "triangle", "▲": "triangle", "○": "circle", "◯": "circle", "×": "cross", "✕": "cross",
    "空格": "space", "空格键": "space", "spacebar": "space", "left bumper": "lb",
    "right bumper": "rb", "left trigger": "lt", "right trigger": "rt",
}
_FILLER = re.compile(_term(
    r"武器版?|招式|整包|默认|按下|如何|怎么|怎样|使用|用什么|是什么|对应|什么|哪个|哪些|怎么做|的时候|"
    r"攻击|动作|出招|触发|发动|操作|可以|才能|需要|请问|之后|然后|再按|组合|方式|方法|普通|"
    r"兵器|[的上中下吗呢呀吧了在时接后再先按用要与和及或到从为键加有出是可把拿握持以让来转能]",
    r"how|can|do|does|i|you|my|what|which|is|are|the|a|an|on|in|of|with|for|from|to|into|out|and|or|"
    r"then|that|after|during|while|before|using|use|press(?:ing)?|hit|attacks?|moves?|moveset|weapon|"
    r"equivalents?|corresponds?|combination|clever(?:'s)?|modpack|mod|please|it|s|standard|followed by",
))
_BAD = re.compile(_term(
    r"关键道具|任务|剧情|支线|商人|购买|获取|哪里|掉落|强化|属性|伤害|消耗|兼容|旧版|改键|"
    r"不是|不能|没法|无法|不支持|不再|不会|无需|不需要|不要|取消",
    r"key item|quest|buy|where|damage|cost|upgrade|remapped|not|never|no|cannot|without|[a-z]+n't",
))
_OTHER_INTENT = re.compile(_term(
    r"道具|交付|交给|给谁|奖励|兑换|出售|哪买|获得|拿到|去哪|怎么拿|宝箱|开箱",
    r"item|inventory|questline|obtain|acquire|purchase|sell|find|drop|reward|trade|turn in|unlock|chest",
))
_FORMAT = frozenset({"pc", "pad", "ps", "xbox", "inputs", "defaults"})
_GAMEPAD = frozenset({"l1", "l2", "r1", "r2", "lt", "lb", "rt", "rb", "y", "b", "a", "triangle", "circle", "cross"})
_KEYS = _GAMEPAD | {"left_click", "right_click", "shift", "space", "e", "f"}


def _atoms(text: str) -> tuple[str, ...]:
    return tuple(_KEY.get(m[0], m[0]) if m.lastgroup == "key" else m.lastgroup or ""
                 for m in _ATOM.finditer(text))


def _keys(atoms: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(t for t in atoms if t in _KEYS)


# The default mapping is recognized by its paired headings and the ordered
# inputs in both readings. Even for a sequence, the result is one original fact.
_BINDINGS = {
    ("轻击", "Light attack"): ("light", ("r1", "rb", "left_click")),
    ("重击与蓄力", "Heavy and charged attack"): ("heavy", ("r2", "rt", "shift", "left_click")),
    ("战技", "Skill"): ("skill", ("l2", "lt", "shift", "right_click")),
    ("防御或左手", "Guard or left hand"): ("guard", ("l1", "lb", "right_click")),
    ("跳跃攻击", "Jump attack"): ("jump", ("cross", "a", "f")),
    ("后撤步、翻滚与冲刺", "Backstep, roll and sprint"): ("move", ("circle", "b", "space")),
    ("右手切换", "Right-hand toggle"): ("right", ("triangle", "r1", "y", "rb", "e", "left_click")),
    ("左手切换", "Left-hand toggle"): ("left", ("triangle", "l1", "y", "lb", "e", "right_click")),
    ("左右手配对", "Powerstance"): ("pair", ("l1", "lb", "right_click")),
    ("普通防御反击", "Standard guard counter"): ("counter", ("r2", "rt", "shift", "left_click")),
}
_CHORDS = {
    ("triangle", "r1"): "right", ("y", "rb"): "right", ("e", "left_click"): "right",
    ("triangle", "l1"): "left", ("y", "lb"): "left", ("e", "right_click"): "left",
    ("shift", "left_click"): "heavy", ("shift", "right_click"): "skill",
}
_SINGLE = {key: action for action, keys in _BINDINGS.values() if action not in {"right", "left", "pair", "counter"}
           for key in keys if key not in {"shift", "left_click", "right_click"}}
_SINGLE.update({"left_click": "light", "right_click": "guard", "step": "move", "roll": "move", "run": "move",
                "dodge": "move", "charge": "heavy"})
_ACTIONS = frozenset(action for action, _ in _BINDINGS.values())
_TIMING = frozenset({"hold", "tap", "release"})


def _binding_requests(atoms: tuple[str, ...]) -> tuple[str, ...]:
    terms = [a for a in atoms if a not in _FORMAT and a not in _TIMING]
    result = []
    while terms:
        chord = _CHORDS.get(tuple(terms[:2]))
        if chord:
            result.append(chord)
            del terms[:2]
            continue
        term = terms.pop(0)
        if term in {"left", "right"} and not set(atoms) & {"one", "two", "grip", "switch", "back"}:
            return ()
        if term in {"one", "two", "grip", "switch", "back"}:
            if not (set(atoms) & {"left", "right"}):
                return ()
            continue
        action = _SINGLE.get(term, term)
        if action not in _ACTIONS:
            return ()
        result.append(action)
    if len(set(result) & {"left", "right", "pair"}) > 1:
        return ()
    return tuple(dict.fromkeys(result))


def _binding_timing(atoms: tuple[str, ...], action: str, fact: ModItemFact) -> bool:
    timing = _TIMING.intersection(atoms)
    if not timing:
        return True
    terms = tuple(a for a in atoms if a not in _FORMAT)
    zh, en = _atoms(_text(fact.value_zh)), _atoms(_text(fact.value_en))
    if action in {"left", "right"}:
        if terms[:2] not in {("hold", "triangle"), ("hold", "y")}:
            return False
        if "tap" in timing and ("tap" not in en or terms[2:3] != ("tap",)):
            return False
        return "hold" in zh and "hold" in en and "release" not in timing
    if not timing <= set(zh).intersection(en):
        return False
    if action == "heavy":
        return "tap" not in timing
    if action == "move":
        # A single fact distinguishes tapping to dodge from holding to sprint.
        if "run" in atoms:
            return timing == {"hold"} and not {"dodge", "roll", "step"}.intersection(atoms)
        return timing == {"tap"} and bool({"dodge", "roll", "step"}.intersection(atoms))
    return False


def _bindings(item: ModItem) -> dict[str, ModItemFact]:
    valid = {}
    zh = Counter(f.label_zh for f in item.facts)
    en = Counter(f.label_en for f in item.facts)
    for fact in item.facts:
        label = fact.label_zh, fact.label_en
        if label not in _BINDINGS or zh[label[0]] != 1 or en[label[1]] != 1:
            continue
        action, keys = _BINDINGS[label]
        values = _text(fact.value_zh), _text(fact.value_en)
        if action == "counter" and not all("guard" in _atoms(value) for value in values):
            continue
        if all(_keys(_atoms(value)) == keys and not _BAD.search(value) for value in values):
            valid[action] = fact
    return valid


# Only paired, operational headings are eligible. Summary, historical changes,
# inventory and related-item prose cannot confer an input on an equipment card.
_HEADINGS = {
    ("切换方式", "Switch"): "switch", ("切换形态", "Transformation"): "switch",
    ("掷镖后换刀", "From shuriken to sword"): "switch", ("快速拔剑", "Quick draw"): "draw",
    ("单手", "One hand"): "one", ("双手共持", "Two hands"): "two",
    ("单手与双手", "One or two hands"): "grip", ("如何拿出双剑", "Drawing both swords"): "grip",
    ("连段", "Combo"): "chain", ("冲刺连段", "Running chain"): "chain",
    ("冰剑连段", "Frost sword chain"): "chain", ("连段引爆", "Combo trigger"): "chain",
    ("轻击转蓄重", "Light into charged heavy"): "chain", ("追击", "Follow-up"): "chain",
    ("操作顺序", "Sequence"): "chain", ("快速转居合", "Quick iai entry"): "iai",
    ("操作", "Input"): "inputs", ("关键操作", "Key input"): "inputs",
    ("手柄输入", "Controller sequence"): "pad", ("默认按键", "Default controls"): "defaults",
    ("直线投掷", "Straight throw"): "throw", ("环身投掷", "Sweeping throw"): "throw",
    ("点按重击", "Tap heavy"): "tap", ("按住重击", "Hold heavy"): "hold",
    ("闪避节奏", "Blink timing"): "blink", ("蓄重变招", "Heavy feint"): "heavy",
    ("佯攻", "Feint"): "charge", ("烟雾弹", "Smoke bomb"): "smoke",
}
_FORM_WORDS = {"cast", "frost", "sword", "shuriken", "naginata", "gold", "berserk", "fire"}
_HEADING_VERSION = re.compile(r"(默认按键|Xbox)·单体 (v\d+(?:\.\d+)+)")


def _heading(fact: ModItemFact) -> str | None:
    if version := _HEADING_VERSION.fullmatch(fact.label_zh):
        name = "Xbox" if version[1] == "Xbox" else "Default controls"
        if fact.label_en == f"{name} · standalone {version[2]}":
            return "xbox" if name == "Xbox" else "defaults"
    return _HEADINGS.get((fact.label_zh, fact.label_en))


@dataclass(frozen=True, slots=True)
class _Move:
    fact: ModItemFact
    role: str
    tags: frozenset[str]
    zh: tuple[str, ...]
    en: tuple[str, ...]
    branches: tuple[frozenset[str], ...]


def _branches(text: str) -> tuple[frozenset[str], ...]:
    """Keep the chosen grip and its action together when the text describes both."""
    parts = re.split(r"(?<=[。.!])\s*", text)
    if not all(any(grip in _atoms(p) for p in parts) for grip in ("one", "two")):
        return ()
    if len([part for part in parts if part]) == 1:
        parts = text.split(",")
    return tuple(frozenset(_atoms(part)) for part in parts)


def _moves(card: ModItem) -> tuple[_Move, ...]:
    forms = set()
    for f in card.facts:
        if (f.label_zh, f.label_en) == ("招式类型", "Moveset"):
            forms.update(_FORM_WORDS.intersection(_atoms(_text(f.value_zh)), _atoms(_text(f.value_en))))
    rows = []
    for fact in card.facts:
        role = _heading(fact)
        zh, en = _text(fact.value_zh), _text(fact.value_en)
        if not role or _BAD.search(zh) or _BAD.search(en):
            continue
        a, b = _atoms(zh), _atoms(en)
        tags = set(a).intersection(b)
        if (not tags - _FORMAT or set(_keys(a)) != set(_keys(b))
                or ({"light", "heavy"}.issubset(set(a) | set(b)) and not tags & {"light", "heavy"})):
            continue
        tags.update(set(_atoms(_text(fact.label_zh))).intersection(_atoms(_text(fact.label_en))))
        tags.add(role)
        if "switch" in a + b and "grip" in a + b and any(
            action in {"left", "right"} and set(chord) <= tags for chord, action in _CHORDS.items()
        ):
            tags.add("switch")
        if "back" in tags:
            tags.add("switch")
        if "switch" in tags:
            tags.update(forms)
        if tags & {"shift", "left_click", "right_click", "space", "f"}:
            tags.add("pc")
        if tags & {"lt", "lb", "rt", "rb", "y"}:
            tags.add("xbox")
        if tags & {"l1", "l2", "r1", "r2", "triangle", "circle", "cross"}:
            tags.add("ps")
        if tags & _GAMEPAD:
            tags.add("pad")
        branches = _branches(zh) + _branches(en) if {"one", "two"} <= tags else ()
        rows.append(_Move(fact, role, frozenset(tags), a, b, branches))
    return tuple(rows)


def _ordered(request: tuple[str, ...], evidence: tuple[str, ...]) -> bool:
    keys = _keys(request)
    if keys:
        # Adjacent alternatives such as L2 / LT and R1 / RB spell the same
        # sequence twice. Do not turn "R1 or R2" into an R1-then-R2 chain.
        if len(keys) > 2 or set(keys) in ({"r1", "r2"}, {"rb", "rt"}):
            return False
        source = iter(evidence)
        if not all(k in source for k in keys):
            return False
    for i, atom in enumerate(request[:-1]):
        if atom in {"hold", "tap", "release"} and request[i + 1] in _KEYS:
            if not any(evidence[j:j + 2] == request[i:i + 2] for j in range(len(evidence))):
                return False
    return True


def _select(moves: tuple[_Move, ...], atoms: tuple[str, ...]) -> ModItemFact | None:
    wanted = set(atoms)
    if "grip" in wanted and wanted & {"switch", "back", "one", "two", "cast"}:
        wanted.discard("grip")
    if "inputs" in wanted and len(wanted) > 1:
        wanted.discard("inputs")
    if not wanted or wanted <= _FORM_WORDS | {"hold", "tap", "release", "fast"}:
        return None
    branch = wanted & {"one", "two", "back", "draw", "charge", "dodge", "jump", "run", "light", "heavy", "cast"}
    if "back" in branch:
        branch.discard("cast")
    grip = branch & {"one", "two"}
    candidates = []
    for row in moves:
        available = set(row.tags)
        if row.role in {"defaults", "xbox", "pad"}:
            available.update({"defaults", "inputs"})
        if not wanted <= available:
            continue
        if len(grip) == 1 and any(
            grip <= part and not branch <= part for part in row.branches
        ):
            continue
        if not _ordered(atoms, row.zh) or not _ordered(atoms, row.en):
            continue
        preferred = ({"switch"} if "back" in wanted else set()) | wanted
        direct = row.role in preferred
        if row.role == "draw" and wanted.isdisjoint({"fast", "run", "jump"}):
            direct = False
        if row.role == "switch" and "draw" in wanted:
            direct = True
        rank = (direct, row.role not in {"defaults", "xbox", "pad"}, row.fact.label_en == "Combo")
        candidates.append((rank, row.fact))
    if not candidates:
        return None
    best = max(rank for rank, _ in candidates)
    found = [fact for rank, fact in candidates if rank == best]
    return found[0] if len(found) == 1 else None


def _name_pattern(names: Iterable[str]) -> re.Pattern[str]:
    def literal(name: str) -> str:
        left = r"(?<![a-z0-9])" if name[0].isascii() and name[0].isalnum() else ""
        right = r"(?![a-z0-9])" if name[-1].isascii() and name[-1].isalnum() else ""
        return left + re.escape(name) + right
    return re.compile("|".join(literal(key) for key in sorted(names, key=lambda k: (-len(k), k))) or r"(?!)")


class MovesetLookup:
    """Read-only lookup. A failed named match never falls back to generic controls."""

    def __init__(
        self, dataset: str, items: Mapping[str, ModItem], names: Mapping[str, str],
        english: Mapping[str, str | None], aliases: Mapping[str, Iterable[str]],
    ) -> None:
        self._moves: dict[str, tuple[_Move, ...]] = {}
        self._tables: dict[str, dict[str, ModItemFact]] = {}
        self._inventory: set[str] = set()
        if dataset != "clever-guide":
            return
        local = re.compile(rf"er:([a-z_]+):{re.escape(dataset)}-[a-z0-9]+(?:-[a-z0-9]+)*")
        namesakes: dict[str, set[str]] = defaultdict(set)
        for eid, name in names.items():
            identity = local.fullmatch(eid)
            if not identity:
                continue
            kind = identity[1]
            zh, en = _text(name), _text(english.get(eid))
            card = items.get(eid)
            if kind == "mechanic":
                if card and zh and en and (table := _bindings(card)):
                    self._tables[eid] = table
                continue
            if kind in {"item", "consumable", "material"}:
                self._inventory.add(eid)
            extra = aliases.get(eid, ())
            if isinstance(extra, str):
                extra = (extra,)
            for token in (zh, en, *extra):
                if key := _text(token):
                    namesakes[key].add(eid)
            if kind in {"weapon", "shield"} and "·" in zh:
                namesakes[zh.partition("·")[0].strip()].add(eid)
            if kind in {"weapon", "shield", "skill", "ash_of_war"} and card and zh and en:
                self._moves[eid] = _moves(card)
        self._owners = namesakes
        self._name = _name_pattern(namesakes)

    def match(self, query: str) -> tuple[str, ModItemFact] | None:
        if not self._moves and not self._tables:
            return None
        text = _text(query)
        if not text or _BAD.search(text) or _OTHER_INTENT.search(text):
            return None
        owner = None
        shared = False
        for name in self._name.finditer(text):
            # A key item may share the weapon's menu name. Do not use missing
            # facts to disambiguate two weapons or skip an explicit second name.
            ids = self._owners[name[0]]
            possible = ids - self._inventory
            if len(possible) != 1 or (owner is not None and owner not in possible):
                return None
            owner = next(iter(possible))
            shared |= len(ids) > 1
        rest = self._name.sub(" ", text)
        atoms = _atoms(rest)
        # Unconsumed subjects, effects, upgrades and qualifiers are not a
        # request for a generic button, even if the string also contains L2.
        if not atoms or re.search(r"[a-z0-9\u3400-\u9fff<>=≤≥%]", _FILLER.sub(" ", _ATOM.sub(" ", rest))):
            return None
        if owner:
            if shared and set(atoms) <= {"pc", "xbox", "ps", "pad", "skill", "grip"}:
                return None
            move = _select(self._moves.get(owner, ()), atoms)
            return (owner, move) if move else None
        if _FORMAT.isdisjoint(atoms) and atoms not in _CHORDS:
            return None
        actions = _binding_requests(atoms)
        if not actions or (_TIMING.intersection(atoms) and len(actions) != 1):
            return None
        matches = [(eid, table[actions[0]]) for eid, table in self._tables.items()
                   if all(a in table for a in actions) and _binding_timing(atoms, actions[0], table[actions[0]])]
        return matches[0] if len(matches) == 1 else None
