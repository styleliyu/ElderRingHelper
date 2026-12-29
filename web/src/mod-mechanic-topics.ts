type Title = { id: string; name: string };
export type MechanicTopic = { label: string; titles: RegExp[]; condition?: RegExp; labels?: string[] };

// The patterns order titles inside one library. Conditions come from that entry's visible facts.
const topics = new Map<string, MechanicTopic[]>([
  ["convergence", [
    { label: "职业与开局", titles: [/职业/, /开局|初始解锁/] },
    { label: "装备与附魔", titles: [/防具.*附魔/, /附魔.*分类|弓箭.*补正/, /武器.*强化|触媒/] },
    { label: "法术与召唤", titles: [/法术.*解锁/, /召唤|骨灰/, /法术触媒|法术附魔/] },
    { label: "精炼、锻造与复制", titles: [/精炼|遗物.*制作/, /锻造石/, /武器复制/] },
    { label: "流派与异常", titles: [/流派.*状态/, /异常状态|毒腐|永眠/] },
    { label: "主线与探索", titles: [/钥石|主线进度/, /新进入路线/, /传送门/, /区域地图进度|石剑钥匙/] },
    { label: "坐骑、训练与幻化", titles: [/坐骑|训练大厅|幻化|染色/] },
    { label: "大卢恩与庇佑", titles: [/大卢恩|庇佑/] },
  ]],
  ["the-hollow-throne", [
    { label: "弹刀、仿身与化身", titles: [/弹刀|防御/, /仿身/, /化身/] },
    { label: "首领与连战", titles: [/连战|再战/, /首领.*机制|血条/, /难度|周目/] },
    { label: "武器与套装", titles: [/武器.*词条/, /套装联动/, /武器.*强化|附魔/, /武器.*补正/] },
    { label: "赐福互动", titles: [/赐福.*商人/, /赐福.*剧情|支线.*赐福/] },
    { label: "异常与抗性", titles: [/异常|圣抗/] },
    { label: "周目与联机", titles: [/周目|在线规则/] },
  ]],
  ["reforged-guide", [
    { label: "格挡与闪避", titles: [/格挡/, /下蹲.*闪避/, /滑铲|完美动作/], condition: /时机|反击窗口|衔接|负重/ },
    { label: "命运与成长", titles: [/命运系统/, /主命运|副命运/, /等级.*成长/], condition: /限制|副槽|等级上限|成长/ },
    { label: "施法与回蓝", titles: [/法术.*记忆/, /施法速度/, /回蓝|触媒|FP/], condition: /消耗|退还|返还|触媒|回复量/ },
    { label: "武器质变", titles: [/武器质变/, /质变$/], condition: /砥石|质变|补正/ },
    { label: "燃火词缀", titles: [/燃火词缀/], condition: /星级规则|词缀质变|补正/ },
    { label: "武器与战灰", titles: [/战灰/, /左手武器|远程武器/, /武器强化|武器攻击|武器型/] },
    { label: "锻造、装备与制作", titles: [/锻造|强化/, /护符|幻化/, /制作|供货|年鉴/] },
    { label: "开局、难度与联机", titles: [/开局/, /难度|模式/, /联机|周目|轮回/] },
    { label: "再战与试炼", titles: [/再战|试炼/, /敌军营地|额外敌人/] },
    { label: "异常与生存", titles: [/发狂与咒死/, /治疗|灵体|精力/] },
  ]],
  ["graceborne-guide", [
    { label: "枪反与闪避", titles: [/枪反/, /滑步/, /反击|暴击/], condition: /时机|触发|操作|要求/ },
    { label: "变形武器", titles: [/^变形/, /骑乘.*变形/, /变形.*强化/], condition: /形态|操作|条件|强化/ },
    { label: "回响、符文与装备", titles: [/回响|符文/, /装备重量/] },
    { label: "探索与事件", titles: [/永夜|失落之灯/, /之镜|梅琳娜事件/] },
  ]],
  ["clever-guide", [
    { label: "战技按键", titles: [/按键|输入/, /战技.*第二次/, /松开.*战技/], condition: /点按|按住|松开|按键/ },
    { label: "握法与副手", titles: [/双持|握法/, /副手/, /双手.*防御/], condition: /换手|切换|配对|换握/ },
    { label: "重击与反击", titles: [/蓄力.*重击/, /重击.*变形/, /弹开|防御反击/], condition: /重击|反击|蓄力|闪避/ },
    { label: "装备与战灰", titles: [/战灰.*条件/, /装备栏/, /开局装备/], condition: /质变|战灰|装备|配对/ },
    { label: "招式与消耗", titles: [/远近战切换/, /耗血|专注值/] },
    { label: "版本差异与补救", titles: [/版本.*差异/, /旧攻略|旧版/, /追忆.*补救/] },
  ]],
  ["onimusha-guide", [
    { label: "职业与商店", titles: [/职业|初始/, /商店/], condition: /初始等级|起始能力|商人/ },
    { label: "坐骑与界面", titles: [/坐骑|机关马/, /界面|设置/], condition: /替换对象|菜单路径|显示选择/ },
  ]],
  ["golden-age-guide", [
    { label: "首领与再战", titles: [/首领.*弹反/, /首领.*复活|再战/, /首领.*血量|首领.*周目/], condition: /处决|复活|再战|周目/ },
    { label: "防御与连段", titles: [/完美防御/, /防御派生/, /连段|连击/], condition: /防御|时机|输入|连段/ },
    { label: "武器附魔", titles: [/附魔.*时限/, /可附魔/, /附魔/], condition: /适用|时限|解除|附魔条件/ },
    { label: "骨灰与生存", titles: [/骨灰.*生命/, /骨灰.*强韧/, /骨灰.*招式|抗冲击改动|生存改动/], condition: /生存|失衡|强韧|触发/ },
    { label: "武器招式与处决", titles: [/重击|轻击|跑攻|突刺/, /共持|动作|化解/, /处决/] },
    { label: "特攻与异常", titles: [/特攻/, /出血|冻伤|异常/, /多才多艺|流连若舞/] },
    { label: "强化与获取", titles: [/锻造石|强化用量/, /掉落|兑换|追忆|获取/, /新增|移除|装备限制/] },
    { label: "周目与成长", titles: [/周目|难度/, /成长|回蓝|补正/] },
    { label: "移动与翻滚", titles: [/疾跑|蹬墙跳|翻滚/] },
  ]],
  ["erte-guide", [
    { label: "防御与闪避", titles: [/精准防御|格挡/, /负重.*闪避/, /侧步|连闪|翻滚与闪避/], condition: /时机|负重|防御|闪避/ },
    { label: "取消与衔接", titles: [/攻击取消/, /闪避接战技/, /闪避接滑铲|取消攻击/], condition: /衔接|输入|攻击|取消/ },
    { label: "质变与补正", titles: [/质变.*顺序/, /质变.*回复/, /质变|补正/], condition: /解锁|开放|补正|质变/ },
    { label: "异常与属性伤害", titles: [/中毒|冻伤|雷击/, /黑焰|附魔|伤害类型|雷属性/] },
    { label: "武器与招式", titles: [/武器重量|武器.*目标/, /突进|背刺|精准释放/, /投矛|感应调整/] },
    { label: "施法与骨灰", titles: [/施法|回蓝/, /骨灰/] },
    { label: "敌人与战斗", titles: [/敌人/, /二阶段|弹反处决/] },
    { label: "开局与设置", titles: [/开局|成长/, /存档|联机|替换选项/] },
  ]],
  ["age-of-night-guide", [
    { label: "异常状态", titles: [/异常状态/], condition: /触发|累积|抗性/ },
    { label: "锻造材料", titles: [/锻造石|矿工铃珠/], condition: /锻造|铃珠|解锁/ },
    { label: "卷轴搜集", titles: [/卷轴/], condition: /搜集|前置|要求/ },
  ]],
]);

export function pickMechanics(rows: Title[], priorities: RegExp[]) {
  const ids = new Set<string>();
  for (const pattern of priorities) {
    if (ids.size >= 3) break;
    const row = rows.find(item => !ids.has(item.id) && pattern.test(item.name));
    if (row) ids.add(row.id);
  }
  for (const row of rows) {
    if (ids.size >= 3) break;
    ids.add(row.id);
  }
  return [...ids];
}

export function mechanicTopic(owner: string, title: string) {
  const matches = topics.get(owner)?.filter(topic => topic.titles.some(pattern => pattern.test(title)));
  if (!matches?.[0]) return;
  return { ...matches[0], labels: matches.map(topic => topic.label) };
}

export function mechanicGroups(owner: string, rows: Title[]) {
  const primary = new Map(rows.map(row => [row.id, mechanicTopic(owner, row.name)?.label]));
  return (topics.get(owner) ?? []).flatMap(topic => {
    // A title can be found under several subjects, but occupies only one set of home recommendations.
    const matches = rows.filter(row => primary.get(row.id) === topic.label);
    if (matches.length < 2) return [];
    return [{ ...topic, ids: pickMechanics(matches, topic.titles) }];
  });
}
