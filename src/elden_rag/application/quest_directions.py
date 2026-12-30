"""Short, player-facing directions for reviewed local quest items."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json

from elden_rag.application.quest_places import QuestDetailReader, quest_article
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.quest_rewards import RewardBinding


class QuestDirections(StrictModel):
    zh: str
    en: str


@dataclass(frozen=True, slots=True)
class _Review:
    actor: str
    items: tuple[str, ...]
    start: int
    digest: str
    zh: str
    en: str


# Each digest covers the visible instructions and warnings from start through the
# linked step. A changed route needs review before we can reuse the wording.
_REVIEWS = {
    "er:quest:alexander:stage:s8": _Review(
        "er:npc:122000", ("er:accessory:1231", "er:goods:8222"), 6,
        "7cc489379f4333383a782fa0c043c267b0162f9d695ef34e09dc7eef583a857f",
        "先去格密尔火山「沸滚河终点」附近的熔岩池与亚历山大交谈，否则他不会赴约。"
        "在逐渐崩毁的法姆·亚兹拉，穿过不死者广场左侧的拱门，到高塔后方找他。听完对话再接受决斗，获胜后立即拾取遗物。",
        "Speak to Alexander in the lava near Seethewater Terminus on Mt. Gelmir or he will not appear for the duel. In Crumbling Farum Azula, "
        "take the left arch at the undead plaza to find him behind the tower. Finish talking before the duel and collect his belongings when you win.",
    ),
    "er:quest:hyetta:stage:s13": _Review(
        "er:npc:131010", ("er:goods:3311", "er:weapon:34090000"), 10,
        "0f3712c4c4065feea5534a4fb33b26555614165a453ccf5a0ad72440a87fa1b8",
        "接受癫火会锁定「癫火之王」结局，除非之后用「米凯拉的针」净化。"
        "在王城地下的「癫火封印」卸下全部防具，开门接受三指的癫火。回去和海妲交谈到对话重复，拾取她留下的圣印记和五颗癫火石。",
        "Inheriting the Frenzied Flame locks in its ending unless you later use Miquella’s Needle. "
        "At the Frenzied Flame Proscription beneath Leyndell, remove all armor and open the door to the Three Fingers. "
        "After inheriting the flame, speak with Hyetta until she repeats herself and collect the seal and five stones.",
    ),
    "er:quest:boggart:stage:s2": _Review(
        "er:npc:133100", ("er:goods:830",), 1,
        "b3c5fdc22a4c3459b3c7b416c16079bb1e36cd41b4c99110cc166533671732ab",
        "在前往火山官邸之前，先向菈雅打听项链。去「煮虾哥的破屋」花 1,000 卢恩买回项链，之后就能向布莱格特买虾。",
        "Ask Rya about her necklace before visiting Volcano Manor. Buy it back from Boggart for 1,000 runes at "
        "Boilprawn Shack to unlock his prawn shop.",
    ),
    "er:quest:boggart:stage:s3": _Review(
        "er:npc:133100", ("er:goods:820",), 1,
        "654353ac8137b34a02d42b8ddb4c31d9219f23b51a4d77ef722f88ebdd7ec70a",
        "替菈雅买回项链后，先在「煮虾哥的破屋」向布莱格特买虾。等他搬到王城罗德尔的外护城河，"
        "就能在城墙壁垒附近向他买螃蟹。",
        "After buying back Rya’s necklace, buy a prawn from Boggart at Boilprawn Shack. "
        "Once he moves to Leyndell’s outer moat, visit him near the ramparts to buy crab.",
    ),
    "er:quest:boggart:stage:s6": _Review(
        "er:npc:133100", ("er:protector:891000", "er:weapon:21070000"), 3,
        "8e2c9474da19d764ccc2f19e05e574659e0b1f179037341fab9baaa19b17cbf1",
        "放出食粪者后，务必在击退入侵前赶到王城外护城河，听布莱格特说完警告。重新载入这片区域，"
        "回到蟹锅旁听他讲完遗言，再从遗体上拾取流氓铁面具和铁球拳套。",
        "After freeing the Dung Eater, hear Boggart’s warning at the outer moat before defeating the invader. "
        "Reload the area and hear Boggart’s last words by the cooking pot. Collect his mask and Iron Ball from his body.",
    ),
    "er:quest:latenna:stage:s2": _Review(
        "er:npc:122800", ("er:goods:204000",), 1,
        "850725366701c717dc9763ec03439f49dbf8f7ae4834d23b4f9d5c87af33c204",
        "先在白金村找阿尔巴斯取得「圣树秘密符节（右）」。穿过湖旁结晶洞窟，到「眠狼的破屋」向勒缇娜出示符节，"
        "答应带她前往圣树，即可获得她的骨灰。",
        "Get the right half of the Haligtree Secret Medallion from Albus in the Village of the Albinaurics. "
        "Go through Lakeside Crystal Cave to the Slumbering Wolf’s Shack. Show Latenna the medallion and agree to take her to the Haligtree.",
    ),
    "er:quest:latenna:stage:s4": _Review(
        "er:npc:122800", ("er:goods:10168",), 1,
        "74df28d919b9dcdbba55dca8bf8e68af6ad4a6aed9bd54c9f431eb534d34840b",
        "先在「眠狼的破屋」取得勒缇娜的骨灰，再去索尔城取左半符节。前往化圣雪原西北角的「离教废屋」，"
        "在巨大的白金之女面前召唤勒缇娜，完成她的心愿即可获得锻造石。",
        "Obtain Latenna’s ashes at the Slumbering Wolf’s Shack before taking the left medallion half at Castle Sol. "
        "At the Apostate Derelict in the northwest of the Consecrated Snowfield, summon Latenna in front of the giant Albinauric to receive the stone.",
    ),
}


def reviewed_directions(row: RewardBinding, read: QuestDetailReader, build: str) -> QuestDirections | None:
    review = _REVIEWS.get(row.stage.stage_id)
    if (not review or row.character_id != review.actor or row.reward.entity_id not in review.items
            or row.stage.script_verification_status == "conflicted"):
        return None
    quest = quest_article(read, build, review.actor)
    if not quest or quest.quest_id != row.quest.quest_id or quest.scope != row.quest.scope:
        return None
    steps = sorted((s for s in quest.stages if review.start <= s.display_order <= row.stage.display_order),
                   key=lambda s: s.display_order)
    if not steps or len(steps) != row.stage.display_order - review.start + 1:
        return None
    for number, stage in enumerate(steps, review.start):
        if (stage.display_order != number or stage.stage_id != f"{quest.quest_id}:stage:s{number}"
                or not stage.next_zh or stage.script_verification_status == "conflicted"):
            return None
        for path in ("next_zh", "warning_zh") if stage.warning_zh else ("next_zh",):
            fields = [field for field in stage.field_evidence if field.field_path == path]
            if (len(fields) != 1 or fields[0].level != "guide"
                    or {ref.source_id for ref in fields[0].source_refs} != {"questpath_lang_zh_cn"}):
                return None
    last = steps[-1]
    links = [r for r in last.rewards if r.reward_ref_id == row.reward.reward_ref_id]
    if (last.stage_id != row.stage.stage_id or len(links) != 1 or links[0].mapping_status != "mapped"
            or not links[0].entity or links[0].entity.role != "reward"
            or links[0].entity.entity_id != row.reward.entity_id or links[0].amount != row.reward.amount):
        return None
    text = json.dumps([(s.next_zh, s.warning_zh) for s in steps], ensure_ascii=False, separators=(",", ":"))
    if sha256(text.encode()).hexdigest() == review.digest:
        return QuestDirections(zh=review.zh, en=review.en)
    return None
