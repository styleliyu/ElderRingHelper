import type { DatasetChoice } from "./api/types";
import { datasetCoverageButton } from "./dataset-coverage";
import { entrySigil } from "./components/sigil";
import { datasetScopeLabel, datasetShortName, datasetVersion, guideScope, isGuideDataset } from "./datasets";
import { datasetFullName } from "./dataset-selection";
import { t } from "./i18n";
import type { BrowserPreferences } from "./settings/preferences";

export function themeButton(preferences: BrowserPreferences): HTMLButtonElement {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "theme-toggle";
  button.title = t("切换深浅色", "Toggle light and dark theme");
  button.setAttribute("aria-label", button.title);
  button.append(entrySigil("light"), entrySigil("dark"));
  button.onclick = () => preferences.update({
    theme: document.documentElement.dataset.theme === "light" ? "dark" : "light",
  });
  return button;
}

export function modCreator(dataset: string): { name: string; url: string } | null {
  if (dataset === "the-hollow-throne") return { name: "TransientMoon", url: "https://space.bilibili.com/17365442" };
  if (dataset === "convergence") return { name: "Convergence Team", url: "https://www.convergencemod.com/" };
  return null;
}

export function renderSearchHeading(host: HTMLElement, selected: DatasetChoice[]): void {
  const first = selected[0]!;
  const multi = selected.length > 1;
  const guide = !multi && isGuideDataset(first);
  host.className = "atlas-heading" + (guide ? " guide-scope" : "");
  host.classList.toggle("atlas-heading--multiple", multi);
  const title = document.createElement("h1");
  title.className = "page-title page-title--search" + (guide ? " guide-scope__title" : "");
  const name = datasetShortName(first);
  title.textContent = multi ? t("跨库检索", "Search across datasets")
    : first.id === "eldenring" ? t("艾尔登法环", "Elden Ring")
    : guide && !first.mod_collection ? datasetFullName(first) : name;
  const intro = document.createElement("div");
  intro.className = "atlas-heading__intro";
  const meta = document.createElement("div");
  meta.className = "atlas-heading__meta";
  if (multi) {
    for (const choice of selected) {
      const library = document.createElement("span");
      library.textContent = datasetShortName(choice);
      library.title = [datasetVersion(choice), datasetScopeLabel(choice)].filter(Boolean).join(" · ");
      if (!choice.available) library.classList.add("is-unavailable");
      meta.append(library);
    }
  } else {
    const version = datasetVersion(first);
    const source = !first.available ? datasetScopeLabel(first)
      : first.id === "eldenring" ? t("原版图鉴", "Base game") : first.mod_collection
      ? datasetScopeLabel(first) : guide ? t("玩法摘录", "Guide excerpts") : t("Mod 图鉴", "Mod compendium");
    for (const label of [source, version].filter(Boolean)) {
      const part = document.createElement("span");
      part.textContent = label;
      if (label === version) part.title = version;
      meta.append(part);
    }
  }
  intro.append(title, meta);
  if (selected.some(choice => choice.catalog_summary)) intro.append(datasetCoverageButton(selected));
  host.replaceChildren(intro);
  if (guide && !first.mod_collection) {
    const note = document.createElement("p");
    note.className = "atlas-heading__note";
    note.textContent = guideScope(first);
    host.append(note);
  }
  const creator = !multi && modCreator(first.id);
  if (creator) {
    const credit = document.createElement("a");
    credit.className = "mod-credit mod-credit--banner";
    credit.textContent = t("Mod 作者 ", "Mod by ") + creator.name + " ↗";
    credit.href = creator.url;
    credit.target = "_blank";
    credit.rel = "noopener noreferrer";
    host.append(credit);
  }
}
