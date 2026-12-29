import type { NumericCondition } from "./api/types";
import { attributes, type Attribute } from "./api/weapon-matrix";
import { MECHANIC_LABELS_ZH } from "./i18n";

export type ElementalRequirement = Omit<NumericCondition, "field"> & { field: Attribute | "weight" };

const names: Record<string, Attribute> = {
  力量: "strength", 力气: "strength", 灵巧: "dexterity", 敏捷: "dexterity",
  智力: "intelligence", 信仰: "faith", 感应: "arcane",
  力: "strength", 敏: "dexterity", 智: "intelligence", 信: "faith", 感: "arcane",
};
const stat = "(?:" + Object.keys(names).join("|") + ")";
const groupedStats = new RegExp(stat, "g");
const points = "(?:[1-9]?[0-9](?![0-9.])|[一二两三四五六七八九]?十[一二三四五六七八九]?|[零〇一二两三四五六七八九])";
const pair = new RegExp(`^(?:(${stat})(?:只有|是|有|:)?(${points})点?|(${points})点?(${stat}))`);
const group = `(智信感|智信|力敏|${stat}(?:(?:、|以及|和|与|及)${stat}){0,4})`;
const need = "(?:的?(?:属性)?(?:需求|要求|门槛))";
const comparison = "(不超过?|不能超过|不高于|不大于|最多|至多|<=|≤|小于|低于|<|大于|超过|>|等于|=)";
const bound = new RegExp(`^${group}${need}?(?:都|均|各自)?`
  + `(?:${comparison}(${points})点?`
  + `|在?(${points})点?(?:及|或)?(?:以下|以内))`);
const absent = new RegExp(`^(?:不需要|无需|不要求|不需)${group}${need}?`);
const amount = `(?:[0-9]+(?:[.][0-9]+)?(?![0-9.])|${points})`;
const weightBound = new RegExp(`^重量(?:${comparison}(${amount})|在?(${amount})(?:及|或)?(?:以下|以内))`);

function elementalNumber(raw: string) {
  if (/^[0-9]/.test(raw)) return Number(raw);
  const digit = (c: string) => "零一二三四五六七八九".indexOf(c.replace("两", "二").replace("〇", "零"));
  if (!raw.includes("十")) return digit(raw);
  const [tens, ones] = raw.split("十");
  return (tens ? digit(tens) : 1) * 10 + (ones ? digit(ones) : 0);
}

function limit(field: ElementalRequirement["field"], value: number, op?: string): ElementalRequirement {
  if (op === "等于" || op === "=") return { field, operator: "eq", value };
  if (op === "小于" || op === "低于" || op === "<") return { field, operator: "lt", value };
  if (op === "大于" || op === "超过" || op === ">") return { field, operator: "gt", value };
  return { field, operator: "between", value: 0, upper: value };
}

export function elementalRequirement(text: string) {
  const weight = weightBound.exec(text);
  if (weight) {
    const value = elementalNumber(weight[2] ?? weight[3]!);
    if (!Number.isFinite(value)) return;
    return { rest: text.slice(weight[0].length), rules: [limit("weight", value, weight[1])] };
  }
  const explicit = bound.exec(text) ?? absent.exec(text);
  if (explicit) {
    const fields = explicit[1]!.match(groupedStats)!.map(key => names[key]!);
    const value = elementalNumber(explicit[3] ?? explicit[4] ?? "0");
    return { rest: text.slice(explicit[0].length), rules: fields.map(field => limit(field, value, explicit[2])) };
  }

  // Bare points only constrain the query if the entire list ends in a wielding phrase.
  let rest = text.replace(/^(?:我的?)?(?:目前|现在|当前)?(?:只有|有)?/, "");
  const rules: ElementalRequirement[] = [];
  for (let i = 0; i < attributes.length; i++) {
    const match = pair.exec(rest);
    if (!match) return;
    const field = names[match[1] ?? match[4]!]!;
    if (rules.some(rule => rule.field === field)) return;
    rules.push(limit(field, elementalNumber(match[2] ?? match[3]!)));
    rest = rest.slice(match[0].length);
    const action = /^[,、]?(?:就?可以|就?能)(?:使用|装备|拿起|拿得动|拿|用得了|用)(?:哪些|什么|哪几把|哪种)?/.exec(rest);
    if (action) return { rest: rest.slice(action[0].length), rules };
    rest = rest.replace(/^[,、]?(?:以及|并且|和|与|及|且)?/, "");
  }
}

export function manualRequirement(condition: NumericCondition): ElementalRequirement | undefined {
  const field = condition.field === "weight" ? "weight" : attributes.find(attr => condition.field === "requirements." + attr);
  const { operator, value, upper } = condition;
  if (!field || !Number.isFinite(value) || !["gt", "lt", "eq", "between"].includes(operator)
    || (operator === "between" ? upper === undefined || !Number.isFinite(upper) || upper < value : upper !== undefined)) return;
  return { field, operator, value, upper };
}

export function meetsRequirements(needs: Record<Attribute, number>, weight: number | null, rules: ElementalRequirement[]) {
  return rules.every(({ field, operator, value, upper }) => {
    const actual = field === "weight" ? weight : needs[field];
    if (actual === null) return false;
    switch (operator) {
      case "gt": return actual > value;
      case "lt": return actual < value;
      case "eq": return actual === value;
      case "between": return upper !== undefined && actual >= value && actual <= upper;
    }
  });
}

export function describeRequirement({ field, value, operator, upper }: ElementalRequirement) {
  const label = field === "weight" ? "重量 " : MECHANIC_LABELS_ZH[field] + "需求 ";
  if (operator === "between") return label + (value === 0 ? "≤ " + upper : value + "～" + upper);
  return label + ({ lt: "< ", gt: "> ", eq: "= " })[operator] + value;
}
