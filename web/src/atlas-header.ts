import { element, textLink } from "./dom";
import type { DatasetChoice } from "./api/types";
import { datasetCoverageButton } from "./dataset-coverage";
import { entrySigil } from "./components/sigil";
import { datasetScopeLabel, datasetShortName, datasetVersion, guideScope, isGuideDataset } from "./datasets";
import { datasetFullName, isNameOnlyCatalog } from "./dataset-selection";
import { replacementDataset, replacementVersions } from "./mod-replacement-intent";
import { selectionHref } from "./router";
import { t } from "./i18n";
import type { BrowserPreferences } from "./settings/preferences";

export function libraryDirectory(book?: DatasetChoice) {
  if (book?.available && book.capabilities?.entry_links === true && book.capabilities.catalog === true
    && book.capabilities.detail === true && !isNameOnlyCatalog(book)) {
    if (book.id === "eldenring") return "boss-resistances";
    if (book.id === "convergence" || book.id === "the-hollow-throne") return "mod-changes";
  }
}

export function hasReplacementDirectory(books: DatasetChoice[], ids: string[]): boolean {
  const sides = ["eldenring", replacementDataset];
  if (ids.length === 1 ? !sides.includes(ids[0]!) : !sides.every(id => ids.includes(id))) return false;
  return !!replacementVersions(books);
}

export function libraryTools(books: DatasetChoice[], ids: string[], local: boolean) {
  const links: HTMLAnchorElement[] = [];
  const book = books.find(item => item.id === (ids.length > 1 ? "eldenring" : ids[0]));
  const directory = book && ids.includes(book.id) && libraryDirectory(book);
  if (directory) {
    const href = ids.length > 1 ? selectionHref("eldenring", ids, "#/" + directory) : "#/" + directory;
    links.push(textLink(href, directory === "boss-resistances"
      ? t("首领抗性", "Boss resistances") : t("浏览改动", "Browse changes"), "auxiliary-button"));
  }
  if (local && ids.includes(replacementDataset) && hasReplacementDirectory(books, ids)) {
    links.push(textLink("#/mod-replacements", ids.length > 1
      ? t("鬼武者替换对照", "Onimusha replacements") : t("原版替换对照", "Original items"), "auxiliary-button"));
  }
  return links;
}

export function themeButton(preferences: BrowserPreferences): HTMLButtonElement {
  const button = element("button");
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

export function renderSearchHeading(host: HTMLElement, selected: DatasetChoice[], hasRegistry = true): void {
  const first = selected[0]!;
  const multi = selected.length > 1;
  const guide = !multi && isGuideDataset(first);
  host.className = "atlas-heading" + (guide ? " guide-scope" : "");
  host.classList.toggle("atlas-heading--multiple", multi);
  const title = element("h1", "page-title page-title--search" + (guide ? " guide-scope__title" : ""));
  const name = datasetShortName(first);
  title.textContent = multi ? t("跨库检索", "Search across datasets")
    : first.id === "eldenring" ? t("艾尔登法环", "Elden Ring")
    : guide && !first.mod_collection ? datasetFullName(first) : name;
  const intro = element("div", "atlas-heading__intro");
  const meta = element("div", "atlas-heading__meta");
  if (multi) {
    for (const choice of selected) {
      const library = element("span", undefined, datasetShortName(choice));
      if (hasRegistry) {
        library.title = [datasetVersion(choice), datasetScopeLabel(choice)].filter(Boolean).join(" · ");
        if (!choice.available) library.classList.add("is-unavailable");
      }
      meta.append(library);
    }
  } else {
    const version = datasetVersion(first);
    const source = hasRegistry && !first.available ? datasetScopeLabel(first)
      : first.id === "eldenring" ? t("原版图鉴", "Base game") : first.mod_collection
      ? datasetScopeLabel(first) : guide ? t("玩法摘录", "Guide excerpts") : t("Mod 图鉴", "Mod compendium");
    for (const label of [source, version].filter(Boolean)) {
      const part = element("span", undefined, label);
      if (label === version) part.title = version;
      meta.append(part);
    }
  }
  intro.append(title, meta);
  if (selected.some(choice => choice.catalog_summary)) intro.append(datasetCoverageButton(selected));
  host.replaceChildren(intro);
  if (guide && !first.mod_collection) {
    const note = element("p", "atlas-heading__note", guideScope(first));
    host.append(note);
  }
  const creator = !multi && modCreator(first.id);
  if (creator) {
    const credit = textLink(creator.url, t("Mod 作者 ", "Mod by ") + creator.name + " ↗", "mod-credit mod-credit--banner");
    credit.target = "_blank";
    credit.rel = "noopener noreferrer";
    host.append(credit);
  }
}
