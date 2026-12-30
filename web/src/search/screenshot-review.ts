import { button, element } from "../dom";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { t } from "../i18n";
import type { createIconLookup } from "./icon-lookup";
import type { CropReview } from "./icon-query";
import { verifiedCropItem, type IconSaveScope } from "./icon-saved";
import { mountScreenshotRecipes } from "./screenshot-recipes";
import { cropLabel } from "./screenshot-results";
import { mountSelectedCrops, type Choice } from "./screenshot-selected";
import { mountScreenshotSkills } from "./screenshot-skills";
import { mountScreenshotTopics, type ScreenshotTopicsApi } from "./screenshot-topics";
import "./screenshot-review.css";

export interface ScreenshotReviewScope extends IconSaveScope {
  topics?: () => ScreenshotTopicsApi | undefined;
}

function options(select: HTMLSelectElement, choices: Choice[]) {
  const single = new Set(choices.map(row => row.target.owner)).size < 2;
  select.replaceChildren(...choices.map(choice => {
    const option = element("option", "", single ? cropLabel(choice, choices) : choice.label);
    option.value = choice.key;
    return option;
  }));
}

export function mountScreenshotReview(
  dialog: HTMLDialogElement, bar: HTMLElement, review: CropReview, scope: ScreenshotReviewScope,
  lookup: ReturnType<typeof createIconLookup> | undefined, revisit: (key: string) => void,
) {
  const address = location.href;
  const panel = element("div", "screenshot-review");
  panel.hidden = true;
  const active = () => dialog.open && dialog.isConnected && !bar.inert && !bar.hidden
    && !panel.hidden && location.href === address;
  const list = mountSelectedCrops(panel, dialog, review, scope, {
    active, valid, revisit, accepts: lookup?.choose.accepts,
    inspect: (choice, trigger) => lookup?.inspectCrops(choice.target, trigger, { current: () => valid(choice) }),
  });
  const pair = element("details", "screenshot-relations");
  pair.hidden = true;
  const two = element("summary", "", t("只查其中两项", "Check two picks"));
  const controls = element("div", "screenshot-review__pair");
  const selected = element("select");
  selected.setAttribute("aria-label", t("两项反查的第一项", "First of two picks"));
  const other = element("select");
  other.setAttribute("aria-label", t("同库另一词条", "Another pick in this library"));
  const names = element("span");
  const shared = button("", undefined, "button button--secondary");
  controls.append(names, selected, other, shared);
  pair.append(two, controls);
  const recipes = lookup && mountScreenshotRecipes(panel, lookup);
  const skills = lookup && mountScreenshotSkills(panel, lookup);
  panel.append(pair);
  const topics = scope.topics && mountScreenshotTopics(panel, scope.topics);
  bar.append(panel);

  let choices: Choice[] = [];
  const find = (key: string) => choices.find(choice => choice.key === key);
  function valid(choice: Choice) {
    const { key, pick, target } = choice;
    if (find(key) !== choice || !active()) return false;
    const item = verifiedCropItem(review, key, pick, scope);
    return !!item && item.id === target.id && item.type === target.type && item.name === target.name
      && item.owner === target.owner && item.build === target.build;
  }
  shared.onclick = () => {
    const primary = find(selected.value);
    const partner = find(other.value);
    if (!lookup || !primary || !pair.open || pair.hidden || shared.disabled || !partner) return;
    const current = () => selected.value === primary.key && valid(primary)
      && other.value === partner.key && valid(partner);
    lookup.inspectCrops(primary.target, shared, { other: partner.target, current });
  };
  let pairable: Choice[] = [];
  function partnersFor({ target: { owner, type, build, id } }: Choice) {
    return pairable.filter(({ target }) => target.owner === owner && target.build === build
      && target.type === type && target.id !== id);
  }
  function showPartners() {
    const primary = find(selected.value);
    const partners = primary ? partnersFor(primary) : [];
    pair.hidden = !partners.length;
    names.textContent = "";
    options(other, partners);
    if (!primary || !partners.length) return;
    const type = primary.target.type;
    if (selected.hidden) {
      const both = [primary, partners[0]!];
      names.textContent = both.map(item => cropLabel(item, both)).join(" + ");
    }
    if (partners.length > 1) {
      const prompt = element("option", "", type === "material"
        ? t("选择另一种材料", "Choose another material") : t("选择另一种战技", "Choose another skill"));
      prompt.value = "";
      other.prepend(prompt);
      other.value = "";
    }
    shared.disabled = !other.value;
    shared.textContent = type === "material" ? t("查共同配方", "Shared recipes") : t("查共同武器", "Shared weapons");
  }
  function updatePairs() {
    const previous = selected.value;
    const seen = new Set<string>();
    pairable = choices.filter(({ target: { owner, build, type, id } }) => {
      const key = JSON.stringify([owner, build, type, id]);
      if (!lookup?.canPair(owner, type) || seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    const starts = pairable.filter(item => partnersFor(item).length);
    const direct = starts.length === 2;
    pair.open = two.hidden = direct;
    selected.hidden = other.hidden = direct;
    names.hidden = !direct;
    options(selected, starts);
    if (starts.some(item => item.key === previous)) selected.value = previous;
    else if (starts.some(item => item.key === review.key)) selected.value = review.key;
    showPartners();
  }
  selected.onchange = () => { lookup?.clear(); showPartners(); };
  other.onchange = () => { lookup?.clear(); shared.disabled = !other.value; };

  function syncGroups(uncertain: Set<string>, uncertainSkills: Set<string>) {
    if (bar.inert) return;
    const confirmed = choices;
    const current = () => confirmed.every(valid);
    recipes?.sync(uncertain.size ? confirmed.filter(item => !uncertain.has(item.target.owner)) : confirmed, current);
    skills?.sync(uncertainSkills.size ? confirmed.filter(item => !uncertainSkills.has(item.target.owner)) : confirmed, current);
    topics?.sync(confirmed, current);
  }
  function refresh(cropName: (key: string) => string | undefined) {
    const next: Choice[] = [];
    const uncertain = new Set<string>();
    const uncertainSkills = new Set<string>();
    for (const [key, { pick }] of review.records) {
      if (!pick) continue;
      const crop = cropName(key);
      if (!crop) continue;
      const target = verifiedCropItem(review, key, pick, scope);
      if (!target) {
        if (!pick.item?.entryType || pick.item.entryType === "material") uncertain.add(pick.owner);
        if (!pick.item?.entryType || pick.item.entryType === "skill") uncertainSkills.add(pick.owner);
        continue;
      }
      const label = [pick.name, entryTypeLabel(target.type), crop].filter(Boolean).join(" · ");
      next.push({ key, crop, pick, target, label });
    }
    const unchanged = next.length === choices.length && next.every((row, i) => {
      const prior = choices[i];
      return prior && row.key === prior.key && row.pick === prior.pick && row.label === prior.label
        && row.target.id === prior.target.id && row.target.owner === prior.target.owner
        && row.target.name === prior.target.name && row.target.type === prior.target.type
        && row.target.build === prior.target.build;
    });
    if (!unchanged) {
      if (choices.some(row => !next.some(choice => choice.pick === row.pick))) lookup?.resetScope();
      else lookup?.clear();
      choices = next;
      updatePairs();
    }
    panel.hidden = !list.refresh(choices, cropName);
    syncGroups(uncertain, uncertainSkills);
    return !panel.hidden;
  }
  return { refresh, clearTopics: () => { recipes?.clear(); skills?.clear(); topics?.clear(); } };
}
