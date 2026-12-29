import type { QuestStageData, QuestTransitionData } from "../api/types";

type Field = "title" | "next" | "hint" | "recap" | "warning";
export type QuestCue = readonly [length: number, fingerprint: bigint];
type Edit = readonly [fragment: QuestCue, wording: string];

// Match only the guide text already visible for this stage. The FNV-1a fingerprint
// over UTF-16 code units detects wording changes. It never grants access to a field.
export function questCue(text: string | null | undefined, [size, fingerprint]: QuestCue) {
  if (!text) return;
  for (let start = 0; start <= text.length - size; start++) {
    let hash = 0xcbf29ce484222325n;
    for (let i = start; i < start + size; i++) {
      hash = BigInt.asUintN(64, (hash ^ BigInt(text.charCodeAt(i))) * 0x100000001b3n);
    }
    if (hash === fingerprint) return text.slice(start, start + size);
  }
}

export function matchesQuestLine(text: string | null | undefined, cue: QuestCue) {
  return text?.length === cue[0] && questCue(text, cue) !== undefined;
}

function editGuide(text: string, cue: QuestCue, wording: string, once = false) {
  const fragment = questCue(text, cue);
  if (!fragment) return text;
  return once ? text.replace(fragment, wording) : text.replaceAll(fragment, wording);
}

const pate = "唤声泥颅“你长得很好看”";
const prayer: Edit = [[8, 0x00de19d71331aea1n], "动作「专注的祈祷」"];
const letter: Edit = [[7, 0x6da5364a8e5d96d1n], "「给贝纳尔的信」"];
const sword: Edit = [[5, 0xc4042ec3ef5a1939n], "「黑夜刀」"];
const irisChoice = "两种覆眼膜只能交出一种。交出后，约兰的故事就会结束。";
const draught: Edit = [[4, 0x3707cfeca2131febn], "琥珀色药水"];
const scorpion: Edit = [[6, 0xf319ee86f2adaf6an], "魔力对蝎"];
const dew: Edit = [[4, 0x3ddb9d26a466296an], "星星泪滴"];
const thiollier: Edit = [[3, 0xe3680780240ad063n], "休里耶"];
const syrup: Edit = [[4, 0xf98662b12c849df6n], "黑色浓浆"];
const concoction: Edit = [[7, 0x813dcb0234ccb8d3n], "休里耶的秘药"];
const trina: Edit = [[4, 0x0542a4a799fba341n], "圣女托莉娜"];
const smile: Edit = [[9, 0xf7076aa70d987cb7n], "「托莉娜的微笑」"];
const knight: Edit = [[4, 0xa9b8761c9b776be2n], "融泥骑士"];
const message: Edit = [[12, 0xc376c61ed6fc6affn], "向他转达圣女托莉娜的话"];

const seluvisGuides = new Set(["er:quest:seluvis", "er:quest:sellen", "er:quest:blaidd",
  "er:quest:ranni", "er:quest:dung-eater", "er:quest:nepheli"]);

export function questGuideName(id: string, text: string) {
  if (seluvisGuides.has(id)) return editGuide(text, [4, 0xabb8aea0c9b9c9can], "赛尔维斯");
  if (id === "er:quest:thiollier") return editGuide(text, [3, 0xe3680780240ad063n], "休里耶");
  return text;
}

// Apply corrections only to matching guide fragments. Dialogue and linked names stay verbatim.
const edits: Record<string, Partial<Record<Field, Edit[]>>> = {
  "er:quest:ranni:stage:s99": {
    next: [[[11, 0x74060e255c1d5cc9n], "把赛尔维斯调制的「琥珀色药水」交给她"]],
  },
  "er:quest:seluvis:stage:s1": { warning: [dew] },
  "er:quest:seluvis:stage:s10": { title: [scorpion], next: [scorpion], recap: [scorpion] },
  "er:quest:seluvis:stage:s11": { title: [draught], next: [draught], recap: [draught] },
  "er:quest:seluvis:stage:s12": { warning: [dew] },
  "er:quest:tanith:stage:s3": {
    title: [[[6, 0xfeca592ea9da8888n], "“黄昏将尽”莱利"]],
    next: [[[7, 0x10ef0751675ee954n], "“黄昏将尽”莱利"]],
  },
  "er:quest:tanith:stage:s4": {
    title: [[[9, 0x92ebd33d791dc19an], "第三份委托：尤诺·霍斯劳"]],
    next: [[[12, 0x2f8186f4c11573a9n], "“血言骑士”尤诺·霍斯劳"]],
  },
  "er:quest:latenna:stage:s1": { next: [[[10, 0xa6973e67670f4d24n], "击打岩台上"]] },
  "er:quest:millicent:stage:s7": { next: [[[17, 0x143c9da94e45383en], "护符是你的奖赏。"]] },
  "er:quest:varre:stage:s1": { next: [[[13, 0xad987ae76731be7an], "交谈，直到对话重复"]] },
  "er:quest:jar-bairn:stage:s2": { title: [[[5, 0xbb2bd35581457039n], "偷猎者的消息"]] },
  "er:quest:alexander:stage:s3": {
    warning: [[[24, 0x5b059974ed75d21fn], "记得在击败「碎星」拉塔恩前和他交谈。"]],
  },
  "er:quest:fia:stage:s2": {
    warning: [[[12, 0x77c4bf0997d07942n], "交出短刀将决定 D 的命运。想拿「黑刀烙印线索」，建议先趁菲雅还在圆桌厅堂时找她交谈。她离开后能否补拿还不确定。"]],
  },
  "er:quest:fia:stage:s3": {
    warning: [[[28, 0xf4a75066ad2d9896n], ""]],
    next: [[[28, 0x0d2e138fdf5a8075n], "拾取「D的孪生铠甲」，在诺克隆恩继续他兄弟的支线时需要用到。"]],
  },
  "er:quest:fia:stage:s4": {
    next: [[[14, 0x45fd1b9642facf12n], "如果菲雅还在圆桌厅堂，先与魔法师罗杰尔交谈"],
      [[12, 0x4ffa71dcc616f05fn], "找菲雅"]],
  },
  "er:quest:gurranq:stage:s5": {
    warning: [[[22, 0x5f5055c7a91e2bfan], "如果他仍然敌对，先离开并重新载入区域。"]],
  },
  "er:quest:corhyn:stage:s10": {
    warning: [[[42, 0xd016c799e56504den], "如果金面具没有出现，先回看第 8 步的雕像谜题。"]],
  },
  "er:quest:igon:stage:s3": {
    warning: [[[41, 0x6d6dfa2fd3cb3ce6n], "埃贡的任务结束后，就听不到女祭司讲述她的过去了。"]],
  },
  "er:quest:igon:stage:s5": {
    warning: [[[32, 0xbc170777cb810553n], "在战场外看不到召唤符。"]],
  },
  "er:quest:rogier:stage:s9": { title: [[[7, 0x6f43836a6dce77b6n], "加入菈妮麾下"]] },
  "er:quest:diallos:stage:s5": {
    next: [[[12, 0xb42c2b8b3d9963cen], "多次回到官邸找狄亚罗斯"]],
    warning: [[[19, 0xb6234a5cf1aefdc9n], "就会错过这段对话"]],
  },
  "er:quest:hyetta:stage:s99": {
    warning: [[[19, 0xea59524ba49f4fa3n], "如果你在伊蕾娜遇害的剧情发生前亲手杀死她"]],
  },
  "er:quest:yura:stage:s2": {
    next: [[[7, 0x486deffa9f64d44fn], "至少攻击"]],
    warning: [[[27, 0xf02a8acce550e40en], "跳过这一步，只会少了尤拉在飞龙战中的帮助"]],
  },
  "er:quest:dung-eater:stage:s7": {
    next: [[[8, 0x645cdf97de7630a5n], "在你获得卢恩的地方"]],
  },
  "er:quest:boc:stage:s4": {
    next: [[[17, 0xe43df2f52571097fn], ""]],
  },
  "er:quest:boc:stage:s5": {
    next: [[[20, 0x10bd3056eec4063an], "找到柏克后，把「黄金缝衣针」交给他"]],
  },
  "er:quest:boc:stage:s6": {
    next: [[[11, 0x5b1feabdbf2a69a1n], pate]],
    warning: [[[10, 0x8bb6699109264e73n], pate]],
  },
  "er:quest:gowry:stage:s7": {
    title: [[[5, 0x0ed49c55f499698en], "专注的祈祷"]],
    next: [[[6, 0x66d4aa64c20884d8n], "祷告「虫丝」"], prayer],
    recap: [prayer],
  },
  "er:quest:bernahl:stage:s4": {
    next: [
      [[22, 0x0dc9d93ddddb54f6n], "从贝纳尔手中接过「给贝纳尔的信」。信上指定的猎杀目标是圆桌厅堂的两名褪色者，"],
      [[25, 0x994c2a93eaba4c1dn], "「白狼战鬼」巴格莱姆和「离群魔法师」维赫勒"],
    ],
    recap: [letter],
  },
  "er:quest:ymir-jolan:stage:s9": {
    warning: [[[60, 0x1d45033d9211dd0en], irisChoice]],
  },
  "er:quest:ymir-jolan:stage:s10": {
    next: [sword],
    warning: [[[66, 0xbcc790a3a719d003n], irisChoice]],
  },
  "er:quest:moore:stage:s3": {
    title: [thiollier], next: [thiollier, syrup], recap: [thiollier, syrup], warning: [thiollier, syrup],
  },
  "er:quest:moore:stage:s7": { warning: [syrup] },
  "er:quest:moore:stage:s8": { warning: [syrup] },
  "er:quest:leda:stage:s5": { next: [thiollier] },
  "er:quest:dragon-communion-priestess:stage:s4": {
    next: [concoction], recap: [concoction],
    warning: [concoction, syrup, thiollier, [[4, 0x3e2fab5dd0206973n], "交出浓浆"], [[5, 0x5ec10305bc44c247n], "喝下秘药"]],
  },
  "er:quest:dragon-communion-priestess:stage:s7": {
    next: [concoction, [[6, 0xc34724e25117d9ebn], "女巫心脏"]],
  },
  "er:quest:thiollier:stage:s1": { next: [thiollier], recap: [thiollier] },
  "er:quest:thiollier:stage:s2": {
    next: [[[17, 0x2f493afc244175c0n], "再把它交给休里耶"], thiollier, syrup],
    recap: [thiollier, syrup],
  },
  "er:quest:thiollier:stage:s3": {
    next: [concoction, thiollier, [[10, 0x9b795e7f4c9366f1n], "向他打听黑色浓浆的事"]],
    hint: [thiollier], recap: [concoction, thiollier, [[6, 0x4bbd246cb80d7dc4n], "为了感谢你送来浓浆"]],
    warning: [concoction, thiollier, syrup],
  },
  "er:quest:thiollier:stage:s4": {
    next: [thiollier, trina], hint: [thiollier],
    recap: [thiollier, [[9, 0xf75274442e851facn], "开始对圣女托莉娜念念不忘"]],
  },
  "er:quest:thiollier:stage:s5": { next: [knight, trina], recap: [trina] },
  "er:quest:thiollier:stage:s6": {
    next: [thiollier, [[14, 0x55b4b441a996dc40n], "告诉他圣女托莉娜在哪里"]],
    hint: [thiollier, trina], recap: [thiollier, trina],
  },
  "er:quest:thiollier:stage:s7": { next: [thiollier, trina, knight], hint: [thiollier], recap: [thiollier, trina] },
  "er:quest:thiollier:stage:s8": {
    next: [trina, [[13, 0x3fd808f735604aabn], "连续四次后"]],
    warning: [[[23, 0xd6c979e542cb9e6en], "每次吸取花蜜都会立刻死亡。"]],
    hint: [trina], recap: [trina],
  },
  "er:quest:thiollier:stage:s9": { next: [trina], hint: [trina], recap: [trina], warning: [thiollier, trina] },
  "er:quest:thiollier:stage:s10": { next: [thiollier, message], hint: [thiollier], recap: [thiollier, trina] },
  "er:quest:thiollier:stage:s11": {
    next: [[[16, 0x1d846ec65495e327n], "再试一次，向他转达圣女托莉娜的话"]],
    hint: [thiollier], recap: [thiollier],
  },
  "er:quest:thiollier:stage:s12": {
    next: [smile, thiollier, trina], hint: [thiollier], recap: [smile, thiollier], warning: [trina],
  },
  "er:quest:thiollier:stage:s13": { next: [message, thiollier, trina], hint: [thiollier], recap: [thiollier, trina] },
  "er:quest:thiollier:stage:s14": { next: [thiollier, trina], hint: [thiollier], recap: [thiollier, trina] },
  "er:quest:thiollier:stage:s15": {
    next: [thiollier, [[5, 0xf3156e1ab4237e27n], "休里耶的暗针、面具"]], hint: [thiollier], recap: [thiollier, trina],
  },
  "er:quest:thiollier:stage:s99": { title: [thiollier], next: [thiollier, trina], recap: [thiollier] },
};

export function questProse(stage: Pick<QuestStageData, "stage_id">, field: Field, text: string): string {
  if (stage.stage_id.endsWith(":stage:s99") && (field === "next" || field === "recap")) {
    text = text.replace(/^任务(?:完成|结束)[；。](?=.{1,10}已死)/u, "");
  }
  if (stage.stage_id === "er:quest:rogier:stage:s10") {
    if (field === "next" && questCue(text, [15, 0xdf46b76c37b6d9e9n])) {
      return "趁罗杰尔还醒着，回到圆桌厅堂和他交谈，直到对话重复。他去世后，可以在他的椅子上拾取「魔法剑士套装」和一封信。";
    }
    if (field === "warning" && questCue(text, [17, 0x6953eba6a95754b8n])) {
      return "随着菲雅和菈妮的故事推进，罗杰尔会逐渐陷入沉睡。他的去世是这条支线的正常结局。";
    }
  }
  for (const [fragment, wording] of edits[stage.stage_id]?.[field] ?? []) text = editGuide(text, fragment, wording);
  return questGuideName(stage.stage_id.split(":stage:")[0]!, text);
}

export function questFragmentFormat(stage: QuestStageData, field: Field) {
  switch (stage.stage_id) {
    case "er:quest:latenna:stage:s1":
    case "er:quest:millicent:stage:s7":
    case "er:quest:dragon-communion-priestess:stage:s4":
    case "er:quest:dragon-communion-priestess:stage:s7":
      return (part: string) => questProse(stage, field, part);
    default:
      return undefined;
  }
}

export function questRouteLabel(transition: QuestTransitionData, text: string): string {
  if (transition.from_stage_id === "er:quest:seluvis:stage:s11") {
    const label = editGuide(text, [4, 0x370d85eca21cd42dn], "琥珀色药水", true);
    return editGuide(label, [4, 0xcd14cdebadb60fb2n], "保留药水", true);
  }
  if (transition.from_stage_id === "er:quest:latenna:stage:s1" && transition.transition_type === "failure"
      && matchesQuestLine(text, [12, 0x2cca943f218a0ec8n])) return "先拿左半符节会错过勒缇娜的请求";
  if (transition.from_stage_id === "er:quest:boc:stage:s6" && transition.transition_id === "er:quest-transition:boc.t08"
      && matchesQuestLine(text, [15, 0x80f92eed8025fda1n])) return `使用${pate}，柏克活下来`;
  if (transition.from_stage_id === "er:quest:dragon-communion-priestess:stage:s3"
      && transition.transition_id === "er:quest-transition:dragon-communion-priestess.t11"
      && matchesQuestLine(text, [9, 0xa43ca8ce5414eb7dn])) return "夜间交出休里耶的秘药";
  return questGuideName(transition.from_stage_id.split(":stage:")[0]!, text);
}
