import type { DetailStat } from "../api/types";
import { attributes } from "../api/weapon-matrix";
import { button, element as el, statusElement, textLink } from "../dom";
import { clearPlayerStats, readPlayerStats, savePlayerStats, workshopSearch, type PlayerStats } from "../player-stats";
import { t } from "../i18n";
import { estimatedAttackTotal, workshopInvestment, type InvestmentSource } from "./workshop-investment";
import { mechanicLabel } from "./entry-summary";
import { strengthRequirement, validScore } from "./workshop-attack";
import { workshopEquipment, type EquippedSource } from "./workshop-equipment";
import type { WorkshopDraft } from "../trial-return";

const names = ["力气", "灵巧", "智力", "信仰", "感应"];

export function workshopAttributes(panel: HTMLElement, initial: DetailStat, preview?: (points: PlayerStats | null, twoHanded: boolean) => void,
  search?: (points: PlayerStats) => void, source?: EquippedSource, restored?: WorkshopDraft,
  onDraft?: (draft: WorkshopDraft) => void) {
  const editor = el("details", "workshop-extra workshop-attributes");
  editor.open = restored?.open === true;
  const summary = el("summary");
  const message = statusElement("span", "muted");
  summary.append(t("用我的属性试算", "My attributes"), message);
  const fields = el("div", "workshop-stats");
  const grip = el("label", "workshop-grip");
  const hands = el("input");
  hands.type = "checkbox";
  hands.checked = restored?.twoHanded === true;
  const gripHint = el("small", "muted");
  grip.append(hands, "双手共持", gripHint);
  grip.hidden = true;
  const twoHanded = () => !grip.hidden && hands.checked;
  hands.onchange = () => { note.textContent = ""; render(); };
  const stored = readPlayerStats();
  const gear = source && workshopEquipment(source, () => { note.textContent = ""; render(); }, restored?.equipped);
  const bonus = (key: keyof PlayerStats) => gear?.bonus(key) ?? 0;
  const inputs = attributes.map((key, index) => {
    const field = el("label");
    const input = el("input");
    input.inputMode = "numeric";
    input.autocomplete = "off";
    input.value = restored?.fields[index] ?? stored?.[key]?.toString() ?? "";
    input.oninput = () => { note.textContent = ""; render(); };
    const gap = el("small");
    const adjusted = el("small", "workshop-equipped-value");
    const gain = el("small", "workshop-gain");
    field.append(mechanicLabel(key) ?? names[index]!, input, adjusted, gap, gain);
    fields.append(field);
    return { key, input, gap, gain, adjusted };
  });
  const note = statusElement("span", "muted");
  const browse = textLink(workshopSearch, t("用当前点数筛选武器", "Find weapons"));
  browse.onclick = event => {
    if (!draft || !search || !editor.isConnected || event.defaultPrevented || event.button
      || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    search(draft);
  };
  const save = button(t("保存到本机", "Save locally"), () => {
    render();
    if (basePoints) note.textContent = savePlayerStats(basePoints) ? "已保存基础点数" : "未能保存";
  }, "text-link");
  const clear = button(t("清空", "Clear"), () => {
    inputs.forEach(({ input }) => { input.value = ""; });
    note.textContent = clearPlayerStats() ? "" : "未能清除本机记录";
    render();
    inputs[0]?.input.focus();
  }, "text-link");
  const fill = button("补足需求", () => {
    let changed: HTMLInputElement | undefined;
    for (const { key, input } of inputs) {
      const need = requirement(key);
      const base = need && Math.max(1, need - bonus(key));
      if (base && Number(input.value.trim()) < base) {
        input.value = String(base);
        changed ??= input;
      }
    }
    note.textContent = "";
    render();
    changed?.focus();
  }, "text-link");
  const actions = el("div", "workshop-stats__actions");
  actions.append(fill, browse, save, clear, note);
  const caption = el("small", "muted");
  caption.hidden = true;
  editor.append(summary, grip);
  if (gear) editor.append(gear.label);
  editor.append(fields, caption, actions);
  panel.querySelector(".stat-toolbar")!.after(editor);
  const capture = (): WorkshopDraft => ({
    kind: "workshop", fields: inputs.map(row => row.input.value), open: editor.open,
    equipped: !!gear?.included(), twoHanded: hands.checked, investment: previewInvestment.capture(),
  });
  const remember = () => { if (editor.isConnected) onDraft?.(capture()); };
  editor.ontoggle = remember;
  let stat = initial;
  let strengthCap = 99;
  let spell: PlayerStats | undefined;
  let participating: (keyof PlayerStats)[] = [];
  function requirement(key: keyof PlayerStats) {
    const requirements = stat.requirements;
    const value = requirements && !Array.isArray(requirements) && !stat.not_applicable_fields?.some(field =>
      field === "requirements" || field === "requirements." + key) ? requirements[key] : undefined;
    return value === 0 || validScore(value)
      ? Math.max(key === "strength" ? strengthRequirement(value, twoHanded()) : value, spell?.[key] ?? 0) : undefined;
  }
  let draft: PlayerStats | null | undefined;
  let basePoints: PlayerStats | null | undefined;
  let requirementsMet = false;
  function render(updatePreview = true) {
    const values: PlayerStats = {};
    const base: PlayerStats = {};
    const outside: string[] = [];
    let missing = 0, invalid = false, unknown = false, incomplete = false;
    const needed: string[] = [];
    inputs.forEach(({ key, input, gap, adjusted }, index) => {
      const raw = input.value.trim();
      const entered = raw !== "";
      const score = Number(raw);
      const valid = /^\d+$/.test(raw) && validScore(score);
      const value = score + bonus(key);
      adjusted.textContent = valid && bonus(key) ? "装备后 " + value : "";
      if (valid) {
        base[key] = score;
        if (value < 1 || value > 99) outside.push(names[index]!);
      }
      input.setAttribute("aria-invalid", String(entered && !valid));
      if (entered && !valid) invalid = true;
      if (valid) values[key] = value;
      const need = requirement(key);
      const known = need !== undefined;
      const short = known && valid && value < need ? need - value : 0;
      missing += short;
      if (!known || (!valid && need > 0)) unknown = true;
      if (need && !entered) incomplete = true;
      const scales = !entered && participating.includes(key);
      if (scales) needed.push(names[index]!);
      gap.textContent = !known ? "—" : short ? "差 " + short : need ? (valid ? "满足" : "需 " + need)
        : scales ? "补正需填" : "";
      gap.classList.toggle("is-short", short > 0);
    });
    const dual = twoHanded();
    const scope = spell ? "武器与附魔" : "武器";
    const empty = !Object.keys(values).length;
    const beyond = dual && participating.includes("strength") && (values.strength ?? 0) > strengthCap;
    const strength = !Array.isArray(stat.requirements) && typeof stat.requirements?.strength === "number" ? stat.requirements.strength : undefined;
    gripHint.textContent = dual && beyond ? "双手攻击力仅估算至力气 " + strengthCap
      : dual && strength && requirement("strength") != null ? "力气需求 " + strength + " → " + requirement("strength")
      : dual ? "按 1.5 倍力气估算" : "";
    const feedback = invalid ? "请输入 1 至 99 的整数" : outside.length ? outside.join("、") + "装备后超出试算范围"
      : empty ? spell ? "含附魔需求" : "" : missing
      ? scope + (unknown ? "至少" : "") + "还差 " + missing + " 点" : unknown ? "部分属性待填"
        : needed.length ? "已满足需求，试算还需填写" + needed.join("、") : "满足" + scope + "属性需求";
    requirementsMet = !invalid && !outside.length && !empty && !missing && !unknown && !needed.length;
    message.textContent = [dual && "双手", feedback].filter(Boolean).join(" · ");
    browse.textContent = dual ? "按单手需求筛选武器" : t("用当前点数筛选武器", "Find weapons");
    save.disabled = invalid || empty;
    browse.hidden = save.disabled || !search || !!outside.length;
    fill.hidden = invalid || (!incomplete && !missing);
    basePoints = invalid ? undefined : empty ? null : base;
    const result = save.disabled || outside.length ? null : values;
    draft = invalid ? undefined : result;
    if (updatePreview) {
      preview?.(result, hands.checked);
      remember();
    }
    return result;
  }
  const previewInvestment = workshopInvestment(editor, values => {
    for (const { key, input } of inputs) input.value = values[key] == null ? "" : String(values[key]! - bonus(key));
    note.textContent = "";
    render();
  }, restored?.investment, remember);
  render(false);
  return {
    editor, capture,
    read() { return draft; },
    base() { return basePoints; },
    update(next: DetailStat, restore?: PlayerStats) {
      stat = next;
      if (restore) {
        for (const { input, key } of inputs) input.value = restore[key]?.toString() ?? "";
        note.textContent = "";
      }
      render();
    },
    setRequirements(fields: (keyof PlayerStats)[] = [], needs?: PlayerStats, eligible?: boolean, limit = 99) {
      strengthCap = limit;
      if (eligible === false && hands.checked) {
        hands.checked = false;
        remember();
      }
      grip.hidden = !eligible;
      participating = fields;
      spell = needs;
      render(false);
    },
    showGains(gains?: PlayerStats, nextIncrease?: PlayerStats, investment?: InvestmentSource, casting?: number) {
      if (casting != null && requirementsMet) {
        message.textContent = "单手施法补正估算 " + casting;
      } else if (investment && requirementsMet) {
        message.textContent = (investment.twoHanded ? "双手" : "单手") + "攻击力估算 " + estimatedAttackTotal(investment);
      }
      previewInvestment.update(investment);
      caption.textContent = casting != null ? "每加 1 点的施法补正变化，或下次提升所需属性值。"
        : "每加 1 点的攻击力变化，或下次提升所需属性值。";
      caption.hidden = !gains || !Object.keys(gains).length;
      for (const { key, gain } of inputs) {
        const diff = gains?.[key];
        const target = nextIncrease?.[key];
        const limit = key === "strength" && twoHanded() ? strengthCap : 99;
        gain.textContent = diff == null ? "" : diff > 0 ? "+" + diff : target ? "到 " + target : "至 " + limit + " 不变";
      }
    },
  };
}
