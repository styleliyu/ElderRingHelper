"""Match a named feature and its precise position against official bilingual place titles."""
from __future__ import annotations

from dataclasses import dataclass
import re

from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.route_frames import ACQUISITION, off_topic


_DIRECTION = r"[东西][南北]|[南北][东西]|[东南西北]"
_COMPASS = {"north": "北", "south": "南", "east": "东", "west": "西",
            "northeast": "东北", "northwest": "西北", "southeast": "东南", "southwest": "西南"}
_WATER = {"湖": "lake", "河": "river", "沼泽": "swamp"}
_ZH_WRAPPER = re.compile(
    r"(?:在(?:地图上|资料中|图鉴中))?(?:对应)?的?(?:地点(?:记录)?|地名|位置|区域|地带|区域名称|名称)?"
    r"(?:是?(?:位于|在)(?:哪(?:里|儿|一?处)?|何处|什么地方|哪个位置)"
    r"|是?(?:哪(?:一)?[处带个里儿]|何处|什么地方)|是什么|叫什么(?:名字)?|叫啥)?$"
)
_EN_WHERE = re.compile(r"^(?:where (?:on the map )?is|where['’]s|where can i find|what is the location of) ")
_ZH_POSITION = re.compile(
    rf"(?P<feature>.+?)(?P<link>的)?(?:"
    rf"(?P<direction>{_DIRECTION})(?P<side>侧|边|面|端|方)?(?:的)?(?P<bank>水岸|水边|湖岸|河岸|岸边|岸)?"
    r"|(?P<edge>岸边|水岸|水边|湖岸|湖边|河岸|河边|岸)"
    r"|(?P<depth>(?:内部的?)?最?深处|内部)|(?P<flow>上游|下游))"
)
_EN_POSITION = re.compile(
    r"(?:(?:(?P<direction>(?:north|south)(?:east|west)?|east|west)(?:ern)? )?"
    r"(?:(?P<water>lake|river|swamp) )?(?P<edge>shore|bank) of "
    r"|(?P<depth>inner (?:area|region|part) of|depths of) "
    r"|(?P<flow>upstream|downstream) (?:of|on|along) )(?:the )?(?P<feature>.+)"
)
_TITLE = re.compile(
    rf"(?P<stem>.+?)\((?:(?P<direction>{_DIRECTION})岸|(?P<position>岸边|湖边|深处|上游|下游))\)"
    rf"|(?P<river>.+河)(?P<flow>上游|下游)|(?P<water>.+(?:湖|沼泽|河))(?P<side>{_DIRECTION})方"
)
_SPATIAL_NAME = re.compile(
    rf".+(?:湖|河|沼泽|湖沼)的?(?:{_DIRECTION})(?:岸|边|侧|方|面|端)"
    r"(?:的[\u3400-\u9fff]{1,12}|[\u3400-\u9fff]{1,16}的(?:地点|地方|区域|地名))"
    r"(?:叫什么(?:名字)?|是哪(?:一)?[个座处里]|是什么)"
)
_UNRESOLVED_SIDE = re.compile(
    rf".+(?:湖沼|沼泽|沼地|湿地|湖泊|河流|水域|湖|河)的?"
    rf"(?:{_DIRECTION})(?:[侧边面端方部]?(?:或|和|还是)?(?:{_DIRECTION})两?)?[侧边面端方部]"
)
_EN_WATER_SIDE = re.compile(
    r"(?:(?:north|south)(?:east|west)?|east|west)(?:ern)? (?:side|end|edge|part) of (?:the |a )?"
    r"[a-z' -]+ (?:swamp|lake|river|marsh|wetland)(?: in [a-z' -]+)?"
)
_ZH_WATER = re.compile(
    r"(?P<region>[\u3400-\u9fff·“”]{0,32}?)(?P<scarlet>猩红)?腐败的?(?P<water>湖沼|沼泽|湖|河)"
)
_EN_WATER = re.compile(r"(?P<scarlet>scarlet )?rot (?P<water>swamp|lake|river)(?: in (?P<region>[a-z' -]+))?")
_FLOW = r"(?:flows|seeps|oozes|bubbles|pours|springs|rises|emerges|emanates|spills)(?: up| out)? from"
_CONTINUATION = re.compile(r"(?!this |there |thus )[a-z]{2,}s(?: [a-z'-]+)*")
_UNCERTAIN = re.compile(
    r"\b(?:not|never|no|without|neither|nor|free of|doesn't|isn't|cannot|once|formerly|"
    r"if|perhaps|might|may|would|could|rumou?r(?:ed)?|supposedly|allegedly|but|instead|"
    r"false|untrue|lie|myth|mistaken|wrong|disputed|denied|doubtful|uncertain)\b"
)


def _english_feature(feature: str) -> str:
    reordered = re.fullmatch(r"(lake|river|swamp) (?:of )?(.+)", feature)
    return f"{reordered[2]} {reordered[1]}" if reordered else feature


@dataclass(frozen=True, slots=True)
class WaterCondition:
    water: str
    region: str
    scarlet: bool
    phrase: str

    @property
    def search_terms(self) -> str:
        return f'"rot" AND "{_WATER[self.water]}"'

    def names_match(self, feature: str, shore_stem: str) -> bool:
        name = _english_feature(normalize_query(feature))
        return name == shore_stem and name.endswith(" " + _WATER[self.water])

    def names_another_place(self, zh: str, en: str) -> bool:
        return self.phrase == zh or self.phrase == _english_feature(en)

    def supports(self, text: str, official_name: str) -> bool | None:
        """Require a direct assertion about the full name. A contrary statement vetoes a match."""
        name = normalize_query(official_name).replace("’", "'")
        place = r"(?:the )?" + re.escape(name)
        substance = r"scarlet rot" if self.scarlet else r"(?:scarlet )?rot"
        subject = r"(?:the )?" + substance
        relation = re.compile(
            rf"{subject} (?:{_FLOW}|fills|permeates|taints) {place}"
            rf"|{place} is (?:filled with|permeated by|tainted by) {substance}"
        )
        found = None
        for sentence in re.split(r"[.!]", text):
            sentence = normalize_query(sentence).replace("’", "'")
            if name not in sentence or not re.search(r"\brot\b", sentence):
                continue
            if _UNCERTAIN.search(sentence) or "?" in sentence:
                return False
            statement, conjunction, rest = sentence.partition(", and ")
            if relation.fullmatch(statement) and (not conjunction or _CONTINUATION.fullmatch(rest)):
                found = True
        return found


@dataclass(frozen=True, slots=True)
class PlaceDescription:
    feature: str
    position: str
    direction: str = ""
    water: str = ""
    english: bool = False
    named_water: bool = False

    def water_condition(self) -> WaterCondition | None:
        if self.position != "岸" or not self.direction or self.named_water:
            return None
        match = (_EN_WATER if self.english else _ZH_WATER).fullmatch(self.feature)
        if not match:
            return None
        water = match["water"]
        region = match["region"] or ""
        if self.english:
            water = next(zh for zh, en in _WATER.items() if en == water)
            phrase = self.feature.partition(" in ")[0]
        else:
            if region == "的":
                return None
            region = region.removesuffix("的")
            phrase = self.feature.removeprefix(region).removeprefix("的")
            if water == "湖沼":
                water = "沼泽"
        if self.water and self.water != water:
            return None
        return WaterCondition(water, region, bool(match["scarlet"]), phrase)

    @classmethod
    def parse(cls, text: str) -> PlaceDescription | None:
        text = normalize_query(text).rstrip("?。! .")
        if not re.search(r"岸|水边|湖边|河边|深处|内部|[上下]游|[东南西北]两?[侧边面端方部]"
                         r"|\b(?:shore|bank|depths|inner|upstream|downstream|side|end|edge|part)\b", text):
            return None
        if ACQUISITION.search(text) or off_topic(text) or re.search(r"取得|位于.+(?:岸|深处|[上下]游)$", text):
            return None
        if re.search(r"[\u3400-\u9fff]", text):
            text = re.sub(r"^(?:请问,?|我想找|哪(?:一)?处地点在)", "", text.replace(" ", ""))
            body = _ZH_WRAPPER.sub("", text)
            if "位置在" in body:
                return None
            if body.endswith(("赐福", "(赐福)")) and _ZH_POSITION.fullmatch(
                re.sub(r"(?:对应)?的?(?:赐福|\(赐福\))$", "", body)
            ):
                return cls(text, "")
            m = _ZH_POSITION.fullmatch(body)
            if not m:
                return cls(text, "") if _SPATIAL_NAME.fullmatch(text) or _UNRESOLVED_SIDE.fullmatch(body) else None
            feature = m["feature"]
            if m["depth"] or m["flow"]:
                return cls(feature, m["flow"] or ("内部" if m["depth"] == "内部" else "深处"))
            bank = m["bank"] or m["edge"]
            if not bank:
                if not m["side"] or not feature.endswith(tuple(_WATER)):
                    return cls(text, "") if _UNRESOLVED_SIDE.fullmatch(body) else None
                return cls(feature, "方", m["direction"])
            water = bank[0] if bank[0] in _WATER else ""
            if water and not m["direction"] and not m["link"]:
                feature += water
            return cls(feature, "岸", m["direction"] or "", water)
        if where := _EN_WHERE.match(text):
            text = re.sub(r" (?:located|situated)(?: on the map)?$| on the map$", "", text[where.end():])
        negated = text.startswith("not ")
        text = re.sub(
            r"^(?:what is (?:the name of )?|which (?:location|place|site|area) is (?:on|in|at) )?(?:the )?",
            "", text.removeprefix("not "),
        )
        m = _EN_POSITION.fullmatch(re.sub(r" (?:called|named)(?: on the map)?$", "", text))
        if not m:
            return cls(text, "") if _EN_WATER_SIDE.fullmatch(text) else None
        if negated:
            return cls(text, "")
        position = {"upstream": "上游", "downstream": "下游"}.get(m["flow"], "深处" if m["depth"] else "岸")
        water = next((zh for zh, en in _WATER.items() if en == m["water"]), "")
        feature = _english_feature(m["feature"])
        return cls(feature, position, _COMPASS.get(m["direction"], ""), water, True, feature != m["feature"])

    def title_stem(self, zh: str, en: str) -> str | None:
        """Return the complete feature only when the requested position is part of this title."""
        m = _TITLE.fullmatch(normalize_query(zh))
        if not m or (m["direction"] or m["side"] or "") != self.direction:
            return None
        stem = m["stem"] or m["river"] or m["water"]
        pos = m["position"] or m["flow"] or ("方" if m["side"] else "岸")
        if pos in {"岸边", "湖边"}:
            pos = "岸"
        en = normalize_query(en)
        if self.position == "内部":
            if pos != "深处" or not en.startswith("inner "):
                return None
        elif pos != self.position:
            return None
        if self.water and not stem.endswith(self.water):
            return None
        if not self.english:
            return stem
        if pos == "岸":
            en_side = next((k for k, v in _COMPASS.items() if v == self.direction), "")
            side = rf"{en_side}(?:ern)? " if en_side else ""
            title = re.fullmatch(side + r"(.+) (?:shore|bank)", en)
        elif pos == "深处":
            title = re.fullmatch(r"inner (.+)|(.+) depths", en)
        else:
            title = re.fullmatch(r"(.+) " + ("upstream" if pos == "上游" else "downstream"), en)
        if not title:
            return None
        name = _english_feature(title[1] or title[2])
        if pos == "深处" and any(stem.endswith(zh) and self.feature == f"{name} {word}"
                               for zh, word in _WATER.items()):
            return self.feature
        return name

    def possible_region(self, stem: str) -> str:
        if self.english:
            return ""
        for terrain in _WATER:
            if stem.endswith(terrain) and self.feature.endswith(terrain):
                return self.feature.removesuffix(terrain).removesuffix("的")
        return ""
