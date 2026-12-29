"""Manually reviewed item spans in the QuestPath guide, never awards or script bindings.

Each block pins SHA-256(zh + NUL + en), UTF-8, and half-open Unicode code point
ranges within those two fields. Keep both translations together when reviewing
an alias. Ambiguous needles and dolls have no selected member.
"""
from typing import Literal, NamedTuple


Interaction = Literal["give", "receive", "purchase", "mention"]


class Anchor(NamedTuple):
    member: str
    interaction: Interaction
    start_zh: int
    end_zh: int
    start_en: int
    end_en: int


class Block(NamedTuple):
    digest: str
    anchors: tuple[Anchor, ...]


REVIEWED: dict[str, dict[str, Block]] = {
    "er:quest:gurranq:stage:s1": {
        "next": Block("a4a771b8542b9e9ae192326b5b49edfd5ecd26f7206204b51cccc5f0055eef93", (
            Anchor("er:goods:2090", "give", 7, 9, 15, 24),
            Anchor("er:weapon:34040000", "receive", 24, 29, 79, 92),
            Anchor("er:goods:8979", "receive", 32, 37, 101, 110),
        )),
        "recap": Block("cf33951b0b9142c449bef33c2b7772686cb421cbdb2f75e06fb5775f116cab46", (
            Anchor("er:goods:2090", "give", 6, 8, 28, 37),
            Anchor("er:weapon:34040000", "receive", 20, 25, 55, 68),
            Anchor("er:goods:8979", "receive", 28, 33, 77, 86),
        )),
    },
    "er:quest:gurranq:stage:s2": {
        "next": Block("28108ccdb6ed9464cfc6844a659925865919aa891f50ed0e4dbf01f5d6c30510", (
            Anchor("er:goods:2090", "give", 10, 12, 23, 32),
            Anchor("er:goods:6800", "receive", 21, 26, 53, 66),
        )),
        "recap": Block("29ed4188559b8249cad40f6ddbc280fc0961dfc55c71e4401b36251dba401819", (
            Anchor("er:goods:2090", "give", 6, 8, 26, 35),
            Anchor("er:goods:6800", "receive", 22, 27, 52, 65),
        )),
    },
    "er:quest:gurranq:stage:s3": {
        "next": Block("34621759d9e8c229ca791c35b44f4f2d28d4af4a705513ab32a1644918552821", (
            Anchor("er:goods:2090", "give", 10, 12, 22, 31),
            Anchor("er:goods:6840", "receive", 21, 26, 52, 68),
        )),
        "recap": Block("59d605d43fa9061bb23f92260aecde3f5d714994012adff3f7855bd466a30aa5", (
            Anchor("er:goods:2090", "give", 6, 8, 25, 34),
            Anchor("er:goods:6840", "receive", 22, 27, 51, 67),
        )),
    },
    "er:quest:gurranq:stage:s4": {
        "next": Block("c6a4e454d58d6b57dfd0618d3c9482a8d0faadced0aafd6e2069db3466e7dee0", (
            Anchor("er:goods:2090", "give", 10, 12, 23, 32),
            Anchor("er:gem:65200", "receive", 19, 26, 48, 72),
        )),
        "recap": Block("91e6d7ef9b9fe25ed7976527bdcbed12dc408a307f9c238c291448922d591e94", (
            Anchor("er:goods:2090", "give", 6, 8, 26, 35),
            Anchor("er:gem:65200", "receive", 20, 27, 53, 77),
        )),
        "warning": Block("4923eb5e0903ff8b0b71c946ad31bc12cf481892852cbf3a2a2364cad34679d3", (
            Anchor("er:goods:2090", "mention", 6, 8, 46, 55),
        )),
    },
    "er:quest:gurranq:stage:s5": {
        "next": Block("fff1541067b12bfbac4910867c96a6d37c81200d6d093702037492d8b37d3ef1", (
            Anchor("er:goods:2090", "mention", 55, 57, 143, 152),
        )),
    },
    "er:quest:gurranq:stage:s6": {
        "next": Block("91c5e0c3defb8ad6219b45be86ca89a297ae2aaa5bc13f0c88f3e348cf454fdd", (
            Anchor("er:goods:2090", "give", 17, 19, 43, 52),
            Anchor("er:goods:6820", "receive", 28, 32, 73, 83),
        )),
        "recap": Block("2bbc74652e315df6a20c08d9260a7a22ecb8a2493f9e05d217493c3a4094905a", (
            Anchor("er:goods:2090", "give", 6, 8, 25, 34),
            Anchor("er:goods:6820", "receive", 22, 26, 51, 61),
        )),
    },
    "er:quest:gurranq:stage:s7": {
        "next": Block("dd62a2fe548b5ebfb0798d963858fd91893f8c09f2d79c5cf586230313355c4a", (
            Anchor("er:goods:2090", "give", 10, 12, 22, 31),
            Anchor("er:goods:6810", "receive", 21, 27, 52, 68),
        )),
        "recap": Block("e379c775daafdd970c3307ee89d4fda3663549ecbcfb0c007703098a8921122c", (
            Anchor("er:goods:2090", "give", 6, 8, 25, 34),
            Anchor("er:goods:6810", "receive", 22, 28, 51, 67),
        )),
    },
    "er:quest:gurranq:stage:s8": {
        "next": Block("c8fdf7d11d581a6db950f154eeb29de536906b37abb35002a20e9d1784f0b70c", (
            Anchor("er:goods:2090", "give", 10, 12, 24, 33),
            Anchor("er:weapon:12150000", "receive", 18, 22, 59, 80),
        )),
        "recap": Block("4e020ed7525d460d850dced88cfc2a4d45d23c00bc16fe3ca9a3f0f34fb76273", (
            Anchor("er:goods:2090", "give", 6, 8, 27, 36),
            Anchor("er:weapon:12150000", "receive", 20, 24, 54, 75),
        )),
    },
    "er:quest:gurranq:stage:s9": {
        "next": Block("185efa8c4f19b92f138d21444c9e14cf492ee950f8a3be0af2dba35fefd0d169", (
            Anchor("er:goods:2090", "give", 10, 12, 24, 33),
            Anchor("er:goods:6830", "receive", 21, 29, 50, 70),
        )),
        "recap": Block("6131d74e7a0b5ff818d9719efcb1332132ddeab698ccb3c98777cd38004f22d8", (
            Anchor("er:goods:2090", "give", 6, 8, 27, 36),
            Anchor("er:goods:6830", "receive", 22, 30, 49, 69),
        )),
    },
    "er:quest:gurranq:stage:s10": {
        "next": Block("163032ba66429ca2025c97a71d33d0d20cefb648ec717187341ed873b9994333", (
            Anchor("er:goods:2090", "give", 16, 18, 33, 42),
            Anchor("er:goods:10140", "receive", 37, 43, 97, 126),
        )),
        "recap": Block("339790e4394a60773ef79a342af165f29325bb7fc9008db91e8809fe6f2be00e", (
            Anchor("er:goods:2090", "give", 6, 8, 15, 24),
            Anchor("er:goods:10140", "receive", 32, 38, 83, 112),
        )),
    },
    "er:quest:gurranq:stage:s99": {
        "recap": Block("f80fa06a5bda563147afae4a58e7be0d453347a16a961ee353331de512eaf65e", (
            Anchor("er:goods:2090", "mention", 36, 38, 101, 110),
            Anchor("er:goods:10140", "receive", 20, 26, 57, 86),
        )),
    },
    "er:quest:millicent:stage:s1": {
        "next": Block("5d3c89cea2a9cf5d8686ecd13f5fa0331e6788c46ddb995f4c58cd6442ac7ce6", (
            Anchor("er:accessory:1070", "receive", 45, 52, 134, 160),
        )),
    },
    "er:quest:millicent:stage:s3": {
        "next": Block("4001dbd1b4308e7c73f97774a7d8facea79885c12f4cad6e0db6a80429c7a75c", (
            Anchor("er:goods:8977", "give", 16, 22, 13, 34),
        )),
    },
    "er:quest:millicent:stage:s5": {
        "next": Block("9338a428dd1bd31b2b713cb6ad09ac1b0eb5f66660385608ea2ffcf24c1ac161", (
            Anchor("er:goods:8175", "mention", 39, 48, 129, 172),
        )),
    },
    "er:quest:millicent:stage:s7": {
        "next": Block("aaca61a9768b82acf54f6b70d6241727d4527bd39ade7b5eee175d2b3d896ff1", (
            Anchor("er:accessory:1250", "receive", 46, 52, 137, 160),
        )),
    },
    "er:quest:millicent:stage:s8": {
        "next": Block("22ef993be6a3d959fc74de6a12a758809fd5bdf1f7aa47543ff82a291620394a", (
            Anchor("er:accessory:2081", "receive", 25, 31, 80, 108),
            Anchor("er:goods:2190", "receive", 88, 93, 280, 297),
            Anchor("er:goods:10168", "receive", 98, 106, 304, 340),
        )),
    },
    "er:quest:ranni:stage:s5": {
        "next": Block("1575c9886bc378c87978f633df58472b8133b1d2b45ea0b96933cd45a1367ee8", (
            Anchor("er:goods:8143", "receive", 55, 63, 166, 188),
        )),
        "warning": Block("bcdf2247096ea1ba1371770e346f60726e28802d7e3851d61dad4f722f16f4d6", (
            Anchor("er:goods:2130", "mention", 40, 44, 108, 121),
        )),
    },
    "er:quest:ranni:stage:s6": {
        "next": Block("358b42d0a4074f7b3b1bdaa2a4b15af709e74855fedf0d1b3a027f573f74130e", (
            Anchor("er:goods:8143", "mention", 2, 10, 5, 27),
        )),
    },
    "er:quest:ranni:stage:s10": {
        "next": Block("316c3553c262bc22d3ea272fcbbf3708e2fd11b5d55ac3763871da5849531e60", (
            Anchor("er:goods:8159", "mention", 39, 44, 159, 177),
        )),
        "recap": Block("8d2066023059727f7f36a92002e3901fb16ce31b668de6e82d9bb8fbac517394", (
            Anchor("er:goods:8159", "mention", 10, 15, 14, 32),
        )),
    },
    "er:quest:ranni:stage:s11": {
        "next": Block("021d9e6585c95ded9a21ed335c0c028520cd329a5e2e02672bcbde2b2aec68d4", (
            Anchor("er:goods:8159", "give", 2, 7, 15, 33),
            Anchor("er:goods:8111", "receive", 18, 24, 50, 72),
        )),
        "recap": Block("946dddba705d3fcd4d3e412c35bad6183c43f87b8a91694f8df49fe1ba0882b1", (
            Anchor("er:goods:8159", "give", 3, 8, 19, 37),
            Anchor("er:goods:8111", "receive", 19, 25, 55, 77),
        )),
        "warning": Block("cdcfc4e254daa95477e1bcae4a1c9b81f2960f39536e0f1d2a1c3efb9fb04dfe", (
            Anchor("er:goods:8159", "give", 2, 7, 17, 35),
            Anchor("er:accessory:2000", "mention", 43, 47, 136, 156),
            Anchor("er:goods:8166", "mention", 78, 83, 271, 284),
        )),
    },
    "er:quest:ranni:stage:s12": {
        "next": Block("b385433c399b982d608ccda532a103b914cf08a06a99a031f0fc675e8eac1be7", (
            Anchor("er:goods:8111", "mention", 2, 8, 10, 32),
            Anchor("er:goods:8191", "receive", 56, 60, 173, 191),
        )),
        "recap": Block("0806acfddd5cd4b9ba36eef7f244702847f1a2330e6d3893db413afb2bac5b72", (
            Anchor("er:goods:8191", "receive", 5, 9, 17, 35),
        )),
    },
    "er:quest:ranni:stage:s15": {
        "next": Block("081d22fa976b0330043794c74898ef582c288cf4da876632d8372b68e2de14e0", (
            Anchor("er:goods:8199", "receive", 34, 42, 123, 143),
            Anchor("er:goods:8121", "receive", 71, 75, 228, 242),
        )),
        "recap": Block("002e173b34c3208f56bfcf61f3cd024b950c163177251eff6124b513b09bb33f", (
            Anchor("er:goods:8121", "receive", 5, 9, 14, 28),
        )),
    },
    "er:quest:ranni:stage:s16": {
        "next": Block("c666166df344b9a5a5c818827b1e376c05655b1c47b1f23f901e84993df27908", (
            Anchor("er:goods:8121", "mention", 70, 74, 264, 278),
            Anchor("er:weapon:3090000", "receive", 93, 97, 345, 365),
        )),
        "warning": Block("39964d37d2b6505e5b255270eb232a2b00ed79df3a50ecff25224cb7d03cb9e1", (
            Anchor("er:goods:2190", "mention", 19, 24, 84, 101),
        )),
    },
    "er:quest:ranni:stage:s99": {
        "next": Block("cf8745715426a20d42c8576ff76a48e3c96a66f2a2fa44e26934e87bbcb9d2dc", (
            Anchor("er:goods:2130", "mention", 33, 37, 97, 110),
        )),
    },
    "er:quest:rya:stage:s1": {
        "warning": Block("9c23dc5576cecaa0b55f24e16dc8bc29241817a1b159337edd0fe227672e8d17", (
            Anchor("er:goods:830", "mention", 53, 57, 188, 200),
            Anchor("er:goods:820", "mention", 58, 62, 205, 216),
        )),
    },
    "er:quest:rya:stage:s2": {
        "next": Block("bc05648d510e26f832f0d26b969e998e7757a0133fabd0013d3a73b70b431dbf", (
            Anchor("er:goods:8136", "purchase", 36, 41, 65, 79),
            Anchor("er:goods:8137", "receive", 53, 61, 176, 200),
        )),
        "recap": Block("84a271c8ade6141b4eaa24b88e68b8a2b4e8439e1763477f4f62826bab068b05", (
            Anchor("er:goods:8137", "receive", 9, 17, 54, 78),
        )),
    },
    "er:quest:rya:stage:s11": {
        "next": Block("6d1d7f189c7d0d00573c8e554b0a634818f889f1849a37a159b3e80a5e5f422d", (
            Anchor("er:goods:8129", "give", 16, 20, 62, 78),
        )),
        "recap": Block("396163a15332b5546623a9c4b63dbe92f791997caecd31680129f47cbaeebd96", (
            Anchor("er:goods:8129", "give", 3, 7, 17, 33),
        )),
    },
    "er:quest:rya:stage:s12": {
        "next": Block("040f875f0de7d7e68cd7ac52f85b0ee1f2266dfe9d1ad154c78e92dce5dd7d84", (
            Anchor("er:goods:8128", "receive", 30, 34, 81, 103),
        )),
        "recap": Block("46cfe1df5cda9c7648bfc11ace18954f5bdbf15c08a381808fe4f037acd33242", (
            Anchor("er:goods:8128", "receive", 5, 9, 20, 42),
        )),
    },
    "er:quest:rya:stage:s14": {
        "next": Block("42ec7f1a2d1427b71c013c1fe7cedaf19b0a2e1d5e2a382d2c9ec78901844d4e", (
            Anchor("er:goods:8128", "give", 2, 6, 17, 39),
        )),
        "recap": Block("de5d4be28428694aa910e2e4ec106f5c00cf136cd3b87aa73d0c703e88ef3471", (
            Anchor("er:goods:8128", "give", 3, 7, 21, 43),
        )),
    },
    "er:quest:rya:stage:s16": {
        "next": Block("f45fd73a141c04903b68a06349afb461833b64fa9b7660b711896144924d312a", (
            Anchor("er:accessory:6060", "mention", 29, 34, 64, 78),
            Anchor("er:goods:8221", "mention", 59, 65, 117, 132),
        )),
        "recap": Block("7da21ca75d31d53e479f779c5e5bd9372a4ad9e664bee53bb84f4bf17b6dfb80", (
            Anchor("er:accessory:6060", "mention", 13, 18, 26, 40),
        )),
    },
}
