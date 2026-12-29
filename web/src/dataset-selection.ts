import type { DatasetChoice } from "./api/types";
import { datasetDisplayLabel, t } from "./i18n";

const STORAGE_KEY = "elden-rag:datasets:v1";
const DEFAULT_DATASET = "eldenring";

export function datasetIds(values: readonly unknown[]): string[] {
  const ids = new Set<string>();
  for (const value of values) {
    if (typeof value !== "string") continue;
    const id = value.trim();
    if (!/^[a-z][a-z0-9-]{0,47}$/.test(id)) continue;
    ids.add(id === "base" || id === "vanilla" ? DEFAULT_DATASET : id);
  }
  return [...ids];
}

export function linkedDatasets(params: URLSearchParams): string[] {
  return datasetIds(params.getAll("datasets").flatMap(value => value.split(",")));
}

export function selectedDatasets(params: URLSearchParams, choices: DatasetChoice[]): string[] {
  const selected = linkedDatasets(params);
  const [owner] = datasetIds([params.get("dataset")]);
  if (owner && !selected.includes(owner)) selected.unshift(owner);
  if (selected.length) return selected;
  if (params.has("dataset") || params.has("datasets")) return [DEFAULT_DATASET];

  try {
    const raw: unknown = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "[]");
    if (Array.isArray(raw)) {
      const known = new Set(choices.map(choice => choice.id));
      const saved = datasetIds(raw).filter(id => !known.size || known.has(id));
      if (saved.length) return saved;
    }
  } catch { /* A blocked or outdated preference leaves the default in place. */ }
  return [DEFAULT_DATASET];
}

export function rememberDatasets(ids: string[]): void {
  const selected = datasetIds(ids);
  if (!selected.length) return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(selected));
  } catch { /* The URL still carries the current selection. */ }
}

export function isGuideDataset(choice?: Pick<DatasetChoice, "id" | "scope">): boolean {
  return choice?.scope === "excerpt" && choice.id.endsWith("-guide");
}

export function isNameOnlyCatalog(choice?: DatasetChoice): boolean {
  return choice?.capabilities?.catalog_names_only === true;
}

export function datasetReferenceLabel(id: string, position?: number): string {
  const name = datasetDisplayLabel(id);
  if (name && name !== id) return name;
  return position ? t(`第 ${position} 项未加载`, `Library ${position} not loaded`)
    : t("未加载的资料库", "Library not loaded");
}

export function datasetFullName(choice: DatasetChoice): string {
  const zh = choice.label?.trim() === choice.id ? "" : choice.label?.trim();
  const en = choice.label_en?.trim() === choice.id ? "" : choice.label_en?.trim();
  const localized = datasetDisplayLabel(choice.id, zh, en);
  if (localized && localized !== choice.id) return localized;
  return zh || en || (choice.available ? t("未命名资料库", "Unnamed library") : datasetReferenceLabel(choice.id));
}

export function datasetTitle(choice: DatasetChoice): string {
  const name = datasetFullName(choice);
  return name.replace(/\s*·\s*(?:玩法指南|Gameplay Guide|物品图鉴|Mod 图鉴|Mod Compendium|Item Compendium)$/iu, "")
    .replace(/\s+Mod$/iu, "") || name;
}

export function datasetShortName(choice: DatasetChoice): string {
  const name = datasetTitle(choice);
  if (choice.id === "erte-guide" && /[（(]ERTE[）)]$/iu.test(name)) return "ERTE";
  if (choice.id === "golden-age-guide" && /^褪色燃烧\s*·\s*黄金时代$/u.test(name)) return "黄金时代";
  if (!isGuideDataset(choice)) return name;
  return name.replace(/^Elden Ring(?:\s*[×:：]\s*|\s+)/iu, "")
    .replace(/^Clever[’']s Moveset Modpack$/iu, "Clever’s Moveset") || name;
}

function searchKey(value: string): string {
  return value.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
}

const searchAliases = new Map<string, string[]>([
  ["eldenring", ["游戏原版", "Base Game", "vanilla"]],
  ["convergence", ["法魂"]],
  ["the-hollow-throne", ["重回巅峰"]],
  ["reforged-guide", ["ERR"]],
]);

export function datasetSearchTerms(choice: DatasetChoice): string[] {
  const fields = [choice.id, choice.label, choice.label_en, datasetShortName(choice), ...(searchAliases.get(choice.id) ?? [])];
  if (isNameOnlyCatalog(choice)) fields.push("目录", "catalog", datasetScopeLabel(choice));
  const terms = new Set<string>();
  for (const field of fields) {
    if (!field) continue;
    terms.add(searchKey(field));
    const title = field.split("·")[0]!.replace(/-guide$/iu, "").replace(/['’]s\b/giu, "");
    const words = title.match(/[a-z]+/giu);
    if (words && words.length > 1) terms.add(words.map(word => word[0]).join("").toLowerCase());
  }
  return [...terms];
}

export function datasetFilter(query: string): (terms: readonly string[], name?: string) => boolean {
  if (!query.trim()) return () => true;
  const groups = query.normalize("NFKC").split(/[,、]/u)
    .map(part => part.trim().split(/\s+/u).map(searchKey).filter(Boolean)).filter(group => group.length);
  return (terms, name = "") => {
    const label = searchKey(name);
    return groups.some(group => group.every(word => label.includes(word) || terms.some(term => term.includes(word))));
  };
}

export function datasetRelease(choice: DatasetChoice): string {
  const tag = choice.release;
  return (tag?.dataset === choice.id && tag?.release?.trim()) || choice.version?.trim() || "";
}

function playerVersion(id: string, source: string): string {
  const prefix = id === "the-hollow-throne" ? "tht" : id;
  let version = source.startsWith(prefix + "-") ? source.slice(prefix.length + 1) : source;
  version = version.replace(/\/regulation-\d+$/i, "");
  if (id === "the-hollow-throne") version = version.replace(/-[\d.]+$/, "");
  if (/^(?:alpha|beta)$/i.test(version)) return version[0]!.toUpperCase() + version.slice(1).toLowerCase();
  if (/^(?:alpha|beta|preview|rc)[. -]?\d{1,3}$/i.test(version)) return version;
  return /^v?\d{1,3}(?:\.\d{1,4}){0,4}(?:[a-z]|[- ]?(?:alpha|beta|rc|hotfix)[. -]?\d{0,3})?$/i.test(version)
    ? version : "";
}

export function datasetVersion(choice: DatasetChoice): string {
  const release = datasetRelease(choice);
  const guide = /^(?:(.+)-)?(?:guide|notes)-(\d{4}-\d{2}-\d{2})(?:\.\d+)?$/i.exec(release);
  if (!guide) return playerVersion(choice.id, release);
  const [, source, date] = guide;
  const version = source && source !== choice.id.replace(/-guide$/, "") ? playerVersion(choice.id, source) : "";
  const stamp = isNameOnlyCatalog(choice) ? t(`目录 ${date}`, `Catalog ${date}`) : t(`资料 ${date}`, `Guide ${date}`);
  return [version, stamp].filter(Boolean).join(" · ");
}

export function datasetScopeLabel(choice: DatasetChoice): string {
  if (!choice.available) return t("暂不可用", "Unavailable");
  if (isNameOnlyCatalog(choice)) return t("仅名称与分类", "Names & categories only");
  if (choice.mod_collection) return t("精选图鉴", "Curated entries");
  if (isGuideDataset(choice)) return t("玩法摘录", "Guide excerpts");
  if (choice.scope === "overlay") return t("原版与改动", "Base & changes");
  if (choice.scope === "excerpt") return t("部分收录", "Partial coverage");
  if (choice.scope === "snapshot") return choice.id === DEFAULT_DATASET
    ? t("原版图鉴", "Base game") : t("独立图鉴", "Standalone collection");
  return t("收录范围未标注", "Coverage unspecified");
}
