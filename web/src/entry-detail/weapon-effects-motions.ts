import { t } from "../i18n";

// Each reading is scoped to the weapon whose own description names the input.
// An attack family alone cannot identify another weapon's moves.
const motions: Record<string, [string, string]> = {
  "er:weapon:12500000": ["重攻击和冲刺重攻击都会先旋转，再把大槌掷出。",
    "A strong attack or running strong attack starts with a spin and throws the hammer."],
  "er:weapon:14500000": ["用重攻击或跳跃重攻击掷出斧头。",
    "Use a strong attack or a jumping strong attack to throw the axe."],
  "er:weapon:16500000": ["重攻击可以投矛，冲刺中或骑马时也能用重攻击投掷。",
    "A strong attack throws the spear, including while running or on horseback."],
  "er:weapon:63500000": ["普通攻击也会掷出短剑，投出后短剑会在手中重新成形。",
    "Even normal attacks throw the dagger. It re-forms in your hand after the throw."],
  "er:weapon:64510000": ["重攻击把圆刃刀掷出，刀刃沿弧线飞行。",
    "A strong attack sends the blade flying in an arc."],
  "er:weapon:17500000": ["重攻击能投矛，冲刺和骑马时也可以。蓄力命中后会燃起火焰。",
    "Strong attacks throw the spear, including while running or mounted. A charged hit creates fire."],
  "er:weapon:12520000": ["防御反击会引发额外的祷告效果。这把大锤在附加圣属性攻击力时还有额外强化。",
    "A guard counter releases an incantation. The hammer also gains extra power when imbued with holy damage."],
  "er:weapon:12530000": ["重攻击会让武器向外喷洒鲜血。", "Strong attacks spray blood from the weapon."],
  "er:weapon:21540000": ["用重攻击将拳头向正前方发射。", "A strong attack launches the fist straight ahead."],
  "er:weapon:22500000": ["用重攻击同时掷出三支钩爪。", "A strong attack throws all three claws at once."],
  "er:weapon:2530000": ["用重攻击施放选中的辉石魔法。", "Use a strong attack to cast the selected glintstone sorcery."],
  "er:weapon:3520000": ["重攻击会从剑尖射出分岔的舌头。", "A strong attack shoots out a forked tongue."],
  "er:weapon:5050000": ["重攻击可将冰制剑身射出去。", "A strong attack launches the frozen blade."],
  "er:weapon:7070000": ["重攻击会在挥剑时发出魔力光波。", "Strong attacks send out a wave of magic as you swing."],
  "er:weapon:7060000": ["重攻击会变成一串舞步般的斩击。", "A strong attack performs a flowing series of slashes."],
  "er:weapon:7520000": ["用重攻击打出舞蹈连击，双手共持时左右手各持一把剑。",
    "Strong attacks chain into a dance. Two-handing puts a sword in each hand."],
  "er:weapon:67520000": ["双手共持时，左手会拔出另一把带金色火焰纹饰的直剑。",
    "Two-hand the weapon to draw the second straight sword, marked with golden flames, in your left hand."],
  "er:weapon:1500000": ["左手持此匕首，右手搭配刺剑类武器时，可使用特殊的双武器动作。",
    "Wield this dagger in the left hand with a thrusting sword in the right to use their paired moveset."],
  "er:weapon:16000000": ["重攻击会连续向前突刺。", "A strong attack delivers successive thrusts."],
  "er:weapon:17510000": ["蓄力攻击能接连打出多次攻击。", "Charging the attack turns it into a sequence of hits."],
  "er:weapon:66520000": ["攻击中被反击时更难陷入硬直，但承受的伤害也会大幅提高。",
    "During an attack, counterattacks are less likely to stagger you but inflict considerably more damage."],
};

const throwingRestrictions = new Set([
  "er:weapon:12500000", "er:weapon:14500000", "er:weapon:16500000", "er:weapon:63500000", "er:weapon:64510000",
]);

export function weaponMotion(id: string) {
  const motion = motions[id];
  if (!motion) return;
  return {
    text: t(...motion),
    restriction: throwingRestrictions.has(id)
      ? t("不能装上会通过战技给武器附加属性攻击力的战灰。", "Ashes whose skills add elemental attack power to the weapon cannot be applied.")
      : undefined,
  };
}
