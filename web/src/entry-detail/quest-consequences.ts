import type { QuestStageData, QuestTransitionData } from "../api/types";
import { element } from "../dom";
import { isEn } from "../i18n";
import { entryHash } from "../router";
import { questStageAnchor } from "./quest-text";
import { matchesQuestLine, questCue, questProse, type QuestCue } from "./quest-wording";

type Choice = [target: number | null, type: QuestTransitionData["transition_type"], action: string, effect?: string];
interface Fork {
  choices: Record<string, Choice>;
  requires: [stage: number, cue: QuestCue][];
  intro?: string;
  warning?: [original: QuestCue, keep: string];
  coveredWarning?: QuestCue;
}

// These guide notes belong to specific decisions, including choices that share a destination.
const forks: Record<string, Fork> = {
  "boc:6": {
    requires: [[6, [6, 0x1a45db97e80fb690n]], [6, [4, 0x611cdf9fdf505ef3n]], [6, [2, 0xf138290954c91145n]]],
    intro: "击败蕾娜菈后，到王城罗德尔的「东边城墙」赐福旁找柏克。他会问你是否应该重生。",
    warning: [[80, 0xca00fab464652237n], ""],
    choices: {
      t07: [99, "failure", "交出泪滴幼体", "柏克会重生为人类，下次载入区域时死去。"],
      t08: [null, "terminal", "在他身边用唤声泥颅“你长得很好看”", "柏克会活下来，可以在东边城墙找到他。"],
    },
  },
  "latenna:1": {
    requires: [[2, [6, 0x00a91988af818641n]], [2, [2, 0x0748480967171685n]]],
    choices: {
      t01: [2, "normal", "先向勒缇娜出示右半符节", "接受她的请求，她会以骨灰同行。"],
      t06: [99, "failure", "先拿左半符节", "会错过勒缇娜的请求。"],
    },
  },
  "millicent:6": {
    requires: [
      [7, [6, 0xff21d2dafcb3d637n]], [8, [6, 0xf10fb5486edd4608n]],
      [8, [4, 0xaaf305c7413ebddbn]], [8, [5, 0x16993571ade35596n]],
    ],
    coveredWarning: [39, 0xcc99baeee237530dn],
    choices: {
      t08: [7, "exclusive", "红符 · 背叛米莉森", "击败她可得米莉森的义手，支线到此结束。"],
      t09: [8, "exclusive", "金符 · 帮她对抗姐妹", "可得腐败翼剑徽章。与米莉森交谈并休息后取回纯净金针，击败玛莲妮亚后可换米凯拉的针。"],
    },
  },
  "patches:1": {
    requires: [
      [1, [4, 0x9e0049e750612dfdn]], [1, [2, 0x0146ce0961a7ecf6n]],
      [1, [4, 0xf5bcaad98f7713a4n]], [2, [2, 0x0f4ee30893ff12b1n]],
    ],
    warning: [[63, 0x8dcd01a43da55c05n], "帕奇投降后，如果你继续攻击，他会再次敌对。"],
    choices: {
      t01: [2, "normal", "停手，接受投降", "是否原谅他都能继续，稍后可以来买东西。"],
      t20: [99, "failure", "继续攻击并杀死帕奇", "本周目失去他的商店，仍可把铃珠交给孪生老妪。"],
    },
  },
  "patches:4": {
    requires: [[5, [3, 0xe7545e07b52752bbn]], [5, [4, 0x0cd9c8876f9b63c3n]], [6, [4, 0x555db04080be5fean]]],
    choices: {
      t16: [5, "optional", "在眺望岛问起菈雅", "选「说到……」，可以听帕奇谈起她的消息。"],
      t17: [6, "normal", "直接找帕奇交谈", "仍可听他介绍魔法学院的传送方法。"],
    },
  },
  "patches:6": {
    requires: [[7, [6, 0x330ae5d66a12d22an]], [7, [6, 0xf3152699f38f3d5an]]],
    choices: {
      t18: [7, "optional", "让掳人少女人偶抓住你", "会到火山官邸的拷问室，在赐福休息前无法传送。"],
      t19: [8, "normal", "不尝试传送", "仍可继续帕奇的支线。"],
    },
  },
  "patches:15": {
    requires: [[15, [4, 0x716dc5d8ffeaba1cn]], [16, [3, 0x59a878d2a7fbcc45n]], [16, [4, 0x44595dcc2bff3cb4n]]],
    warning: [[50, 0x05e73b309bfee132n], ""],
    choices: {
      t13: [16, "normal", "收下响板，别攻击他", "之后回蒙流洞窟，等他投降可学帕奇蹲。"],
      t21: [99, "failure", "在日荫城攻击帕奇", "他会一击毙命，掉落随身物品。支线结束，错过帕奇蹲。"],
    },
  },
  "rya:11": {
    requires: [[12, [4, 0x8e499f7a11f908fbn]], [12, [3, 0x94cb95d6e3e3a5aen]], [12, [4, 0xa1c0866ff706756an]]],
    choices: {
      t15: [12, "optional", "向塔妮丝询问菈雅的下落", "可取得遗忘秘药。塔妮丝离开后，去她的椅子上找。"],
      t16: [13, "normal", "直接去找菈雅", "未取得秘药时，无法选择遗忘结局。"],
    },
  },
  "rya:13": {
    requires: [
      [14, [4, 0x8e499f7a11f908fbn]], [15, [5, 0x9132997c3cd9a228n]],
      [16, [5, 0xb613fe8146a56225n]], [16, [6, 0xd48de8eacb10af7en]],
    ],
    coveredWarning: [44, 0xc33f7e4360923cbcn],
    choices: {
      t17: [99, "exclusive", "应她的请求动手", "菈雅会死去。"],
      t18: [14, "exclusive", "交出遗忘秘药", "她会睡去。之后可取狄迪卡之祸，拿不到信。"],
      t19: [15, "exclusive", "不动手，也不交药", "拉卡德死后再找她。等她自行离开，可取狄迪卡之祸和泽拉雅丝的信。"],
    },
  },
  "sellen:5": {
    requires: [
      [6, [4, 0x0e4ba052fb1b9c9cn]], [7, [2, 0x7921df0814ff4012n]],
      [7, [5, 0xea4c80893ae2be48n]], [7, [4, 0xacfc8561d52dd15en]],
    ],
    choices: {
      t09: [6, "exclusive", "协助杰廉", "击败瑟濂，她的支线在此结束。出门后记得找杰廉交谈。"],
      t10: [7, "exclusive", "协助瑟濂", "击败杰廉后，找瑟濂领取辉石克力士，还可购买碎片旋流。"],
    },
  },
  "seluvis:1": {
    requires: [
      [2, [5, 0xd47468fa809e9930n]], [2, [4, 0xc499c21132f075dbn]],
      [3, [9, 0x7f91f2d88f0d804dn]], [4, [2, 0x763774081212a515n]],
    ],
    choices: {
      t10: [2, "exclusive", "给涅斐丽喝", "要在交出风暴鹰古王前。她会成为傀儡，错过她的后续和史东薇尔的王座集会。"],
      t11: [3, "exclusive", "给食粪者喝", "他会成为傀儡，无法再获得忌讳诅咒的修复卢恩。"],
      t12: [4, "exclusive", "交给基甸销毁", "基甸会悄悄处理药水，赛尔维斯不会察觉。"],
    },
  },
  "seluvis:11": {
    requires: [[12, [2, 0xe143560946a19dc1n]], [12, [4, 0xd7f66db305187675n]], [12, [4, 0xd728da593035eb71n]]],
    choices: {
      t15: [12, "optional", "向菈妮献上琥珀色药水", "她会将你逐出。可去结缘教堂赎罪，赛尔维斯仍会死亡。"],
      t16: [null, "terminal", "保留药水", "可以照常推进菈妮的支线。"],
    },
  },
  "dragon-communion-priestess:2": {
    requires: [
      [3, [7, 0xd1feb2cc672072d9n]], [4, [4, 0x276aa58315aad233n]],
      [7, [3, 0xedb01385817c5d79n]], [7, [2, 0x119bc1096f71bd99n]],
    ],
    choices: {
      t08: [3, "optional", "先问贝勒与埃贡的往事", "埃贡的故事结束后就听不到了。"],
      t10: [4, "optional", "夜间交出休里耶的秘药", "须在贝勒死前。之后能学龙雷，会错过女巫心脏和花岩槌。"],
      t09: [6, "normal", "不交秘药，直接挑战贝勒", "击败贝勒后，回祭坛取女巫心脏和花岩槌。"],
    },
  },
  "dragon-communion-priestess:3": {
    requires: [[4, [4, 0x276aa58315aad233n]], [7, [3, 0xedb01385817c5d79n]], [9, [2, 0x0748480967171685n]]],
    choices: {
      t11: [4, "optional", "夜间交出休里耶的秘药", "之后有机会让她以骨灰同行，拿不到女巫心脏和花岩槌。"],
      t12: [6, "normal", "不交秘药，挑战贝勒", "贝勒死后无法再交药。回祭坛取女巫心脏和花岩槌。"],
    },
  },
  "dragon-communion-priestess:7": {
    requires: [
      [7, [2, 0x119bc1096f71bd99n]], [7, [3, 0xedb01385817c5d79n]],
      [8, [2, 0x1c4c47089fdc97acn]], [9, [8, 0x0cc333d67b3bb353n]],
    ],
    choices: {
      t13: [9, "exclusive", "从未交药", "她已离开，原地可取女巫心脏和花岩槌。"],
      t14: [8, "exclusive", "曾交药，向她坦白", "除了龙雷，再与她交谈并带她同行，可得古龙芙柔桑克斯的骨灰。"],
      t15: [9, "exclusive", "曾交药，不坦白", "只得到龙雷，不能带她同行。"],
    },
  },
  "hornsent:2": {
    requires: [[3, [2, 0x0373cb088a317ac6n]], [3, [4, 0x3dd8ccc613b246b8n]], [4, [8, 0x534ea8d881a07842n]]],
    choices: {
      t11: [3, "optional", "给角人送汤", "他只收一份，移到幽影亚坛后仍可以交。"],
      t12: [4, "normal", "直接前往幽影亚坛", "找角人交谈可拿到新的十字记号地图。"],
    },
  },
  "hornsent:8": {
    requires: [
      [8, [5, 0xcdf1ac5e30d280a6n]], [8, [2, 0xdc28730942696e4bn]],
      [8, [7, 0x3b58d49c34a37b35n]], [9, [7, 0x65076a33a5529606n]],
      [9, [5, 0x1ed1bd2e90289431n]],
    ],
    intro: "燃烧船只所在的城墙上，通往「保藏库（一楼）」的升降机前有两个召唤符。选金符帮助角人可得战灰「迅斩」和蕾妲的卢恩。",
    warning: [[74, 0x6508c6d6c77ef8adn],
      "第一次从「暗室」赐福进入梅瑟莫的战场时，两个召唤符都会消失。帮助角人可继续他的复仇。"],
    choices: {
      t13: [12, "exclusive", "红符 · 协助蕾妲", "角人死亡，留下法尔克斯和角人套装。回报蕾妲可得贯刺交错树。"],
      t14: [9, "exclusive", "帮助角人或忽略对决，之后召唤他", "在梅瑟莫战场内召唤即可，角人无需存活到最后。"],
      t15: [10, "exclusive", "保留角人，但不在梅瑟莫战召唤他", "会错过劳弗古遗迹的入侵。"],
    },
  },
  "hornsent:10": {
    requires: [[10, [3, 0x5ef9659630cce131n]], [11, [6, 0xdc2ee858f7a70d55n]], [11, [4, 0xe02671778f4bd3fen]]],
    choices: {
      t16: [11, "exclusive", "召唤过角人，再听完战后对话", "他会在劳弗入侵。击败他可得法尔克斯和角人套装。"],
      t17: [12, "exclusive", "未召唤角人", "跳过劳弗的入侵。"],
    },
  },
  "leda:2": {
    requires: [[3, [4, 0x5d1c8f8fce4232fen]], [3, [5, 0x383eeb0b0e1a18f9n]]],
    choices: {
      t12: [3, "optional", "先询问丹恩和角人", "分别见过他们后才能提问。"],
      t13: [4, "normal", "直接推进至魅惑解除", "大卢恩破碎后，这两段对话会消失。"],
    },
  },
  "leda:4": {
    requires: [[5, [5, 0x12e773d0538fe01cn]], [5, [4, 0xf72175c4e9626f66n]], [6, [5, 0x7022f1a943d03f9fn]]],
    choices: {
      t14: [5, "optional", "向蕾妲提起怀疑对象", "想提角人，须在首次进入梅瑟莫的战场前。无论如何回答，她都会选定角人。"],
      t15: [6, "normal", "略过这次问答", "角人去幽影城后，再与蕾妲交谈。"],
    },
  },
  "leda:7": {
    requires: [
      [7, [5, 0xb408647c92602111n]], [7, [4, 0xe02671778f4bd3fen]],
      [7, [2, 0xdc28730942696e4bn]], [8, [5, 0xcdf1ac5e30d280a6n]],
      [12, [4, 0x62faee82c58f72f8n]],
    ],
    intro: "在燃烧船只所在的城墙上，通往「保藏库（一楼）」赐福的升降机前有两个召唤符。",
    choices: {
      t16: [8, "exclusive", "红符 · 协助蕾妲", "击杀角人可得法尔克斯和角人套装。回到大道旁的十字记号，向蕾妲领取贯刺交错树。"],
      t17: [12, "exclusive", "金符 · 协助角人", "可得迅斩与蕾妲的卢恩，蕾妲会直接前往终战。"],
      t18: [8, "exclusive", "忽略这场对决", "击败梅瑟莫后再找蕾妲交谈。"],
    },
  },
  "leda:10": {
    requires: [
      [10, [6, 0xba7832012f84e966n]], [10, [4, 0xe813e634b08dcc57n]],
      [10, [6, 0x26cc75695bddc8b1n]], [11, [5, 0x9c4d51d418ea811cn]],
    ],
    intro: "回到「保藏库（一楼）」安帕赫原本站立的地方，地上有两个召唤符。",
    warning: [[21, 0x82156282c235d2b6n], ""],
    choices: {
      t19: [11, "exclusive", "红符 · 协助蕾妲", "安帕赫死亡，留下长弓与套装。回报蕾妲可得回击交错树。"],
      t20: [12, "exclusive", "金符 · 协助安帕赫", "可得安帕赫的长弓和蕾妲的卢恩。"],
      t21: [12, "exclusive", "忽略这场对决", "之后可在艾尼尔·伊利姆召唤安帕赫。"],
    },
  },
  "moore:2": {
    requires: [
      [3, [2, 0xc819fa09314b6790n]], [4, [4, 0xb4656593b00c6e03n]],
      [8, [2, 0x1552ff0899d1fdcfn]], [8, [4, 0x6dde7b1a3a8fc73dn]],
    ],
    choices: {
      t08: [3, "optional", "先取黑色浓浆", "穆尔和休里耶都还在最初的营地时才能取得。"],
      t09: [4, "normal", "先去救集物虫", "可取得集物虫群的制作笔记（4）。"],
      t12: [6, "normal", "略过浓浆和集物虫，继续推进"],
      t16: [8, "failure", "杀死两只友善的集物虫", "会引来穆尔入侵。若杀死穆尔，将错过尚未取得的浓浆和制作笔记。"],
    },
  },
  "moore:3": {
    requires: [[4, [12, 0x10d0567c5fde3246n]], [5, [12, 0x10cfbe7c5fda4cd5n]], [6, [5, 0x87d8dafb524fbc6dn]]],
    choices: {
      t10: [4, "optional", "救助发抖的集物虫", "可取集物虫群的制作笔记（4），再找穆尔领取第 7 册。"],
      t11: [6, "normal", "先推进到魅惑解除"],
    },
  },
  "moore:7": {
    requires: [[7, [4, 0x3fa3ffd9cdb3d5a3n]], [7, [4, 0x7169c556e1783785n]], [7, [4, 0x6638d9fa500290a6n]]],
    intro: "",
    choices: {
      t13: [9, "exclusive", "忘掉吧", "穆尔会加入蕾妲一方，在终战与你为敌。"],
      t14: [9, "exclusive", "永远保持悲伤", "穆尔会离开营地，在圣战教堂附近死去。"],
      t15: [7, "optional", "我不知道", "穆尔留在原地，之后还可以再回答。"],
    },
  },
  "queelign:3": {
    requires: [[4, [6, 0x31b2a43e0bd74d84n]], [5, [5, 0x0ba323f4dcac1e4dn]]],
    coveredWarning: [47, 0x73b2ca9ef3381e13n],
    choices: {
      t05: [4, "exclusive", "交出赐福覆眼膜", "可得火焰骑士昆兰的骨灰。"],
      t06: [5, "exclusive", "交出黑暗覆眼膜", "可得昆兰的大剑。"],
    },
  },
  "ymir-jolan:8": {
    requires: [[9, [5, 0xb9ed26c22c54de9an]], [10, [5, 0xe6536aaf9b143b95n]], [10, [3, 0xc876cdc435959d10n]]],
    choices: {
      t11: [9, "exclusive", "交出赐福覆眼膜", "可得约兰的骨灰。之后调查安娜的傀儡，可合成约兰与安娜。"],
      t12: [10, "exclusive", "交出黑暗覆眼膜", "可得黑夜刀，无法让约兰与安娜重聚。"],
    },
  },
};

const mapping = "sha256:dc8d81a3cf5f52521406df60fd5373735a9740e06219124685456be47b026dd5";
const guide = "8d48f8d8c7f7d392ed186848e65ee5e7165ee266";

function hasCue(stage: QuestStageData | undefined, cue: QuestCue) {
  if (!stage || stage.script_verification_status === "conflicted") return false;
  return (["next_zh", "warning_zh"] as const).some(field => questCue(stage[field], cue)
    && stage.field_evidence.some(item => item.field_path === field && item.level === "guide"
      && item.source_refs?.some(ref => ref.kind === "fact" && ref.source_id === "questpath_lang_zh_cn"
        && ref.revision === guide)));
}

function reviewed(edge: QuestTransitionData) {
  if (edge.condition_ids.length || (edge.transition_type === "exclusive" && !edge.branch_group)
    || (edge.transition_type !== "normal" && !edge.label_zh?.trim())) return false;
  const keys = ["from_stage_id", "transition_type"];
  if (edge.to_stage_id) keys.push("to_stage_id");
  if (edge.branch_group) keys.push("branch_group");
  if (edge.label_zh) keys.push("label_zh");
  return keys.every(key => edge.field_evidence.some(item => item.field_path === key
    && item.level === "reviewed_derivation" && item.source_refs?.some(ref =>
      ref.kind === "fact" && ref.source_id === "p9_full_mapping" && ref.revision === mapping)));
}

interface VisibleStage {
  data: QuestStageData;
  article: HTMLElement;
  sources: { size: number };
}

// Keep the original link and its return anchor in the sentence about speaking to Millicent.
function moveMillicentLink(note: Element, list: Element) {
  const link = note.querySelector(":scope > a.questline-link");
  const effect = list.querySelector('[data-quest-transition="er:quest-transition:millicent.t09"] > .quest-consequence');
  const name = link?.textContent;
  if (!link || note.childElementCount !== 1 || link.getAttribute("href") !== entryHash("er:npc:134800")
    || name !== "米莉森" || !effect || effect.childElementCount) return false;
  const text = effect.textContent ?? "";
  const start = text.indexOf(name);
  if (start < 0 || start !== text.lastIndexOf(name)) return false;
  effect.replaceChildren(text.slice(0, start), link, text.slice(start + name.length));
  return true;
}

function removeCoveredWarnings(
  list: HTMLElement, stage: QuestStageData, stages: ReadonlyMap<string, VisibleStage>, expected: QuestCue,
) {
  const notes = [list.parentElement?.querySelector(":scope > .quest-step__warning")];
  for (const edge of stage.transitions) {
    const target = edge.to_stage_id && stages.get(edge.to_stage_id);
    if (target && target.sources.size === 1) {
      notes.push(target.article.querySelector(".quest-step__content > .quest-step__warning"));
    }
  }
  for (const note of notes) {
    if (!note || !matchesQuestLine(note.textContent, expected)) continue;
    if (!note.childElementCount || moveMillicentLink(note, list)) note.remove();
  }
}

export function describeQuestChoices(article: HTMLElement, stage: QuestStageData, stages: ReadonlyMap<string, VisibleStage>) {
  if (isEn() || stage.transitions.length < 2 || stage.script_verification_status === "conflicted") return;
  const match = /^er:quest:([a-z-]+):stage:s(\d+)$/.exec(stage.stage_id);
  if (!match) return;
  const fork = forks[match[1] + ":" + match[2]];
  if (!fork || Object.keys(fork.choices).length !== stage.transitions.length) return;
  const stageId = (number: number) => "er:quest:" + match[1] + ":stage:s" + number;
  if (!fork.requires.every(([number, cue]) => hasCue(stages.get(stageId(number))?.data, cue))) return;
  const list = article.querySelector<HTMLElement>(".quest-branches > .questline-list");
  if (!list) return;
  const items = [...list.querySelectorAll<HTMLElement>(":scope > .quest-branch")];
  if (items.length !== stage.transitions.length) return;
  const pending: { item: HTMLElement; title: Text; action: string; effect?: string }[] = [];
  for (const [key, [number, type, action, effect]] of Object.entries(fork.choices)) {
    const id = "er:quest-transition:" + match[1] + "." + key;
    const edge = stage.transitions.find(t => t.transition_id === id);
    const item = items.find(li => li.dataset.questTransition === id);
    if (!edge || edge.from_stage_id !== stage.stage_id || edge.transition_type !== type || !reviewed(edge)
      || !item || item.dataset.kind !== type) return;
    const target = number === null ? null : stageId(number);
    if ((edge.to_stage_id ?? null) !== target) return;
    const link = item.querySelector<HTMLElement>(":scope > a[data-quest-anchor]");
    if (target) {
      const next = stages.get(target)?.data;
      if (!next || next.script_verification_status === "conflicted"
        || (target !== stage.stage_id && link?.dataset.questAnchor !== questStageAnchor(target))) return;
    }
    const title = (link ?? item.querySelector(":scope > span:not(.quest-branch__kind)"))?.firstChild;
    if (!(title instanceof Text)) return;
    pending.push({ item, title, action, effect });
  }
  list.classList.add("quest-decisions");
  const exclusive = list.classList.contains("questline-list--exclusive");
  const count = items.length === 2 ? "二选一" : "三选一";
  list.setAttribute("aria-label", "攻略参考" + (exclusive ? " · " + count : ""));
  for (const { item, title, action, effect } of pending) {
    title.data = action;
    if (effect) item.append(element("small", "quest-consequence", effect));
    const kind = item.querySelector(".quest-branch__kind");
    if (exclusive && kind) kind.textContent = count;
  }
  if (exclusive && fork.coveredWarning) removeCoveredWarnings(list, stage, stages, fork.coveredWarning);
  const warning = fork.warning && matchesQuestLine(stage.warning_zh, fork.warning[0]) ? fork.warning[1] : undefined;
  for (const [field, compact] of [["next", fork.intro], ["warning", warning]] as const) {
    if (compact === undefined) continue;
    const block = article.querySelector(".quest-step__content > .quest-step__" + field);
    const original = field === "next" ? stage.next_zh : stage.warning_zh;
    if (!original || !block || block.childElementCount || block.textContent !== questProse(stage, field, original)) continue;
    if (compact) block.textContent = compact;
    else block.remove();
  }
}
