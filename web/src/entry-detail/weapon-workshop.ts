import { element } from "../dom";
import type { DetailStat } from "../api/types";
import type { PanelHistory } from "../entry-reading";
import { localizeAffinity, t } from "../i18n";
import { upgradeControl } from "./upgrade-control";
import { affinityTitle } from "./matrix-table";
import type { weaponReference } from "./weapon-reference";
import type { AffinityCompatibility } from "./workshop-affinities";
import "./weapon-workshop.css";

interface Options {
  views?: PanelHistory;
  affinities: string[];
  levels: number[];
  affinity: string;
  level?: number;
  initialStat?: DetailStat;
  fixed?: boolean;
  variant: HTMLSelectElement | null;
  reference: ReturnType<typeof weaponReference>;
  refreshStatus: HTMLElement;
  note?: string | null;
  change: () => void;
}

let group = 0;

function affinityChoices({ affinities, affinity, change }: Options) {
  const area = element("div", "weapon-affinity-selector");
  const name = "affinity-" + ++group;
  area.setAttribute("role", "radiogroup");
  area.setAttribute("aria-label", t("武器质变", "Weapon Affinity"));
  const inputs = affinities.map(value => {
    const input = element("input");
    input.type = "radio";
    input.name = name;
    input.value = value;
    input.checked = value === affinity;
    input.onchange = change;
    const label = element("label");
    label.append(input, localizeAffinity(value));
    area.append(label);
    return input;
  });
  return {
    element: area,
    compatibility(results: ReadonlyMap<string, AffinityCompatibility>) {
      for (const input of inputs) {
        const label = input.parentElement!;
        const state = results.get(input.value);
        const note = state === "blocked" ? "不能保留当前搭配" : state === "unknown" ? "搭配尚未核实" : "";
        if (note) {
          label.dataset.compatibility = state;
          label.title = note;
          input.setAttribute("aria-description", note);
        } else {
          delete label.dataset.compatibility;
          label.removeAttribute("title");
          input.removeAttribute("aria-description");
        }
      }
    },
    get value() { return inputs.find(input => input.checked)?.value ?? affinity; },
    set value(next: string) {
      const item = inputs.find(input => input.value === next);
      if (item) item.checked = true;
    },
  };
}

export function weaponWorkshop(section: HTMLElement, options: Options) {
  const { levels, change, reference, variant, refreshStatus, note } = options;
  const toolbar = element("div", "stat-toolbar");
  const panel = element("details", "weapon-workshop");
  const summary = element("summary");
  const placeStatus = () => {
    const focus = document.activeElement;
    const field = focus === document.body ? toolbar.firstElementChild
      : toolbar.contains(focus) && focus ? focus.closest(".stat-toolbar__field") : null;
    (panel.open ? field ?? summary : panel).after(refreshStatus);
  };
  const current = element("strong");
  const enchant = element("span", "workshop-coating");
  const adjust = element("span", "text-link");
  current.setAttribute("aria-live", "polite");
  summary.append(current, element("span", "workshop-ash"), enchant, adjust);
  panel.open = options.views?.read("workshop") === true;
  const updateLabel = () => {
    adjust.textContent = panel.open ? t("完成", "Done") : t("调整配置", "Edit setup");
  };
  updateLabel();
  summary.onclick = () => {
    // A reload can happen before the browser dispatches the queued toggle.
    options.views?.write("workshop", !panel.open);
    if (panel.open) return;
    requestAnimationFrame(() => {
      const result = section.querySelector(".mechanic-group");
      if (panel.open && result && result.getBoundingClientRect().bottom > window.innerHeight) {
        panel.scrollIntoView({ block: "start" });
      }
    });
  };
  panel.ontoggle = () => {
    updateLabel();
    placeStatus();
    options.views?.write("workshop", panel.open);
  };
  const confirm = (affinity: string, level: number | undefined, stat: DetailStat | undefined) => {
    const scale = stat?.projection_version === "p10-equipment-v1" ? stat.scaling_coefficients : undefined;
    current.textContent = [variant?.selectedOptions[0]?.text ?? affinityTitle(affinity, scale),
      level == null ? "" : "+" + level].filter(Boolean).join(" ");
  };
  confirm(options.affinity, options.level, options.initialStat);
  const affinitySelect = options.affinities.length > 1 ? affinityChoices(options) : null;
  const upgradeSelect = levels.length > 1 ? upgradeControl(levels, options.level ?? 0, change) : null;
  function row(label: string, control: HTMLElement, cls = "") {
    const field = element("div", "stat-toolbar__field " + cls);
    field.append(element("span", "stat-toolbar__label", label), control);
    toolbar.append(field);
    return field;
  }
  const upgrade = upgradeSelect && row(t("强化", "Upgrade"), upgradeSelect.element, "weapon-upgrade-selector");
  if (affinitySelect) row(t("质变", "Affinity"), affinitySelect.element);
  if (variant) {
    variant.setAttribute("aria-label", t("武器质变", "Weapon Affinity"));
    row(t("质变", "Affinity"), variant, "weapon-affinity-selector");
  }
  const header = section.querySelector(":scope > .detail-section__header");
  if ((toolbar.childElementCount || options.fixed) && header) {
    panel.hidden = !toolbar.childElementCount;
    panel.append(summary, toolbar);
    if (reference) (upgrade ?? panel).append(reference.toggle);
    header.after(panel, refreshStatus);
    if (reference) refreshStatus.after(reference.note);
  }
  if (note) (panel.parentNode ? panel : header)?.append(element("p", "muted stat-toolbar-note", note));
  return { panel: panel.parentNode ? panel : null, affinitySelect, upgradeSelect, confirm, placeStatus };
}
