import { t } from "../i18n";
import "./guide-inputs.css";

// Default controller equivalents only. The action bound to a button can change with a weapon's form.
const PAIRS = [
  ["L1", "LB"], ["L2", "LT"], ["R1", "RB"], ["R2", "RT"], ["△", "Y"], ["×", "A"], ["○", "B"],
] as const;
const SYMBOLS = new Map([["Triangle", "△"], ["Cross", "×"], ["Circle", "○"]]);
const TOKEN = /(?<![\p{Script=Latin}\p{M}\p{N}_#@])(?:[LR][12BT]|Triangle|Cross|Circle|[△×○YAB])(?![\p{Script=Latin}\p{M}\p{N}_])/gu;
const DATA_LABEL = /编号|等级|补正|版本|数据行|重量|来源|\b(?:IDs?|level|scaling|version|weight|rank|index|source)\b/iu;
const DATA_PREFIX = /(?:编号|等级|版本|数据行|(?:^|[^a-z])(?:ids?|lv|level|version|rank|row|index|param))[\s.#:：=_\[(（-]*$/iu;

function isControl(text: string, index: number, token: string): boolean {
  const before = text.slice(0, index);
  const after = text.slice(index + token.length);
  if (DATA_PREFIX.test(before) || /[\w-][.:#_-]$/.test(before) || /^[-.:#][\w-]/.test(after)) return false;
  if (/(?:https?:\/\/|er:)[^\s]*$/iu.test(before)) return false;
  if (token === "LB" && /\b\d+(?:[.,]\d+)?\s*$/.test(before)) return false;
  if (token === "RT" && /光追|光线追踪|ray tracing/i.test(text)) return false;
  if (/^[LR][12BT]$/.test(token)) return true;

  // Letters can be grades or words, and × may be a quantity. Require an explicit partner or grip input.
  if (token === "A") return /(?:×|\bCross)\s*[/／]\s*$/.test(before);
  if (token === "B") return /(?:○|\bCircle)\s*[/／]\s*$/.test(before);
  if (token === "×" || token === "Cross") return /^\s*[/／]\s*A\b/.test(after);
  if (token === "○" || token === "Circle") return /^\s*[/／]\s*B\b/.test(after);
  if (/(?:按住|按下|按|松开|\bhold|\bpress|\brelease)\s*$/i.test(before)) return true;
  if (token === "Y") {
    return /(?:△|\bTriangle)\s*[/／]\s*$/.test(before)
      || /^\s*(?:[/／]\s*(?:△|Triangle\b)|(?:[+＋]|接|加|and)\s*(?:tap\s+|press\s+)?[LR][BT]\b)/.test(after);
  }
  return /\bY\s*[/／]\s*$/.test(before)
    || /^\s*(?:[/／]\s*Y\b|(?:[+＋]|接|加|再按|and)\s*(?:tap\s+|press\s+)?[LR][12]\b)/.test(after);
}

function keycap(token: string, key: string): HTMLElement {
  const cap = document.createElement("kbd");
  cap.className = "guide-input";
  cap.textContent = token;
  const pair = PAIRS.find(([ps, xbox]) => ps === key || xbox === key)!;
  cap.title = t("默认手柄键位", "Controller defaults") + " · PlayStation " + pair[0] + " / Xbox " + pair[1];
  if (token === "△" || token === "×" || token === "○") {
    const name = token === "△" ? t("三角键", "Triangle") : token === "×" ? t("叉键", "Cross") : t("圆圈键", "Circle");
    cap.setAttribute("role", "img");
    cap.setAttribute("aria-label", "PlayStation " + name);
  }
  return cap;
}

function decorateField(field: HTMLElement, keys: Set<string>): void {
  const node = field.firstChild;
  if (!node || node !== field.lastChild || node.nodeType !== Node.TEXT_NODE) return;
  const label = field.parentElement?.querySelector(":scope > dt")?.textContent;
  if (label && DATA_LABEL.test(label)) return;

  const text = node.textContent ?? "";
  const fragment = document.createDocumentFragment();
  let offset = 0;
  for (const match of text.matchAll(TOKEN)) {
    const token = match[0];
    if (!isControl(text, match.index, token)) continue;
    const key = SYMBOLS.get(token) ?? token;
    keys.add(key);
    fragment.append(text.slice(offset, match.index), keycap(token, key));
    offset = match.index + token.length;
  }
  if (!offset) return;
  fragment.append(text.slice(offset));
  field.replaceChildren(fragment);
}

export function decorateGuideInputs(overview: HTMLElement, intro: HTMLElement | null, dataset: string): void {
  if (dataset !== "clever-guide" && dataset !== "graceborne-guide") return;
  const keys = new Set<string>();
  if (intro) decorateField(intro, keys);
  const fields = overview.querySelectorAll<HTMLElement>(
    ":scope > .detail-description, .mod-facts > div > dt, .mod-facts > div > dd",
  );
  for (const field of fields) {
    if (!field.closest("details, .guide-sources")) decorateField(field, keys);
  }

  const missing = PAIRS.filter(([ps, xbox]) => keys.has(ps) !== keys.has(xbox));
  if (!missing.length) return;
  const legend = document.createElement("div");
  legend.className = "guide-input-legend";
  legend.setAttribute("role", "note");
  const caption = document.createElement("span");
  caption.textContent = t("默认键位 · PS / Xbox", "Default controls · PS / Xbox");
  legend.append(caption);
  for (const [ps, xbox] of missing) {
    const pair = document.createElement("span");
    pair.className = "guide-input-pair";
    pair.textContent = ps + " / " + xbox;
    legend.append(" ", pair);
  }
  const title = overview.querySelector(":scope > h2");
  if (title) title.after(legend);
  else overview.prepend(legend);
}
