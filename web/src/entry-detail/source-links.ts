import { element } from "../dom";
import type { DetailSourceReference } from "../api/types";
import { t } from "../i18n";

export function publicSourceUrl(value?: string | null): URL | null {
  if (!value || !/^https:\/\//i.test(value)) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

const guideQueryKeys = new Set(["tab", "file_id", "BH", "v", "category", "t"]);

function guideSourceUrl(value?: string | null): URL | null {
  if (typeof value !== "string" || !value.startsWith("https://") || value.length > 1024
    || /[\s\\\u0000-\u001f\u007f]/u.test(value)) return null;
  const url = publicSourceUrl(value);
  const host = value.slice(8).split(/[/?#]/, 1)[0];
  if (!url || host !== url.hostname || !/^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$/.test(host)
    || /\.(?:local|internal|localhost)$/.test(host)) return null;
  if (url.searchParams.size > 8 || (url.search && url.search.slice(1).split("&").some(pair => !pair.includes("=")))) return null;
  for (const [name, item] of url.searchParams) {
    if (!guideQueryKeys.has(name) || !/^[a-zA-Z0-9._-]{1,80}$/.test(item)) return null;
  }
  return url;
}

export function internalGuideText(value: string): boolean {
  return /[0-9a-f]{16,}|\b(?:sha(?:-?(?:1|224|256|384|512))?|md5|checksum|hash|engus|zhocn|jpnjp)\b/i.test(value)
    || /\b(?:(?:raw|row|icon|asset|param|item|skill|entity|source|effect|text|model|spirit_ash)[_ -]?)?id(?:[mf])?\b/i.test(value)
    || /\b(?:EquipParam\w*|\w*ParamId|(?:Weapon|Goods|Gem|Accessory|Protector|Npc|Arts|Magic)(?:Name|Caption|Info)(?:_dlc0[12])?|SB_Icon\w*|MENU_\w+)\b/i.test(value)
    || /\.(?:fmg|tpf|dds|dcx|csv|xml|jsonl?|sqlite3?|bnd|bin|param|layout|xlsx?|tsv|zip|7z|rar|png|jpe?g|webp)\b/i.test(value)
    || /\b(?:native menu (?:atlas|icon)|local (?:package|item identity)|same-release equipment parameters|(?:model|item) review|row\s*#?\d+)\b/i.test(value)
    || /(?:^|\s)er:[a-z_]+:|[a-z]:[\\/]|\\\\|参数表|导出文件|哈希|校验和|骨灰编号/i.test(value);
}

function publicRevision(value?: string | null, distinguishReview = false): string {
  if (typeof value !== "string" || value.includes("..") || !/^[\p{L}\p{N}_ .’'·()+（）–-]{1,96}$/u.test(value)) return "";
  return value.split(/\s*·\s*/).map(part => {
    if (distinguishReview && /^reviewed \d{4}-\d{2}-\d{2}$/i.test(part)) {
      return part.replace(/^reviewed /i, t("核对日期 ", "Reviewed "));
    }
    return part.replace(/(?:公开索引|public index read|reviewed|consulted) (?=\d{4}-\d{2}-\d{2})/gi, "");
  }).filter(part => part && !internalGuideText(part)
    && !/^(?:(?:r|oldid |wiki )\d+|\d{5,}|[a-z-]+-guide|public table snapshot)$/i.test(part)).join(" · ");
}

function publicLocator(value?: string | null): string {
  if (!value || typeof value !== "string" || value.length > 200) return "";
  const normalized = value.replace(/\b\d{1,2}:\d{2}(?::\d{2})?\b/g, "time").replaceAll(" / ", " ");
  if (normalized.includes("..") || internalGuideText(value) || /^\d+$|(?:^|\s)\d{5,}(?=\s|$)/.test(normalized)) return "";
  return /^[\p{L}\p{N}_ .’'·()+（）,，、–—×-]+$/u.test(normalized) ? value : "";
}

type GuideSource = Pick<DetailSourceReference, "url" | "revision" | "usage_restrictions"> & {
  locator?: string | null;
  source_id?: string;
};

function sourceRevisions(sources: GuideSource[]) {
  // Only local card records and full local references can establish distinct registrations.
  const variants = new Map<string, Set<string>>();
  for (const { revision, locator, usage_restrictions } of sources) {
    const local = usage_restrictions === "local-full" || (typeof locator === "string" && locator.trim().length > 0);
    if (!local || typeof revision !== "string" || !revision.trim()) continue;
    const label = publicRevision(revision);
    const originals = variants.get(label) ?? new Set<string>();
    originals.add(revision);
    variants.set(label, originals);
  }
  const labels = new Map<string, string>();
  for (const [label, originals] of variants) {
    for (const raw of originals) labels.set(raw, originals.size > 1 ? publicRevision(raw, true) : label);
  }

  const revisions = new Map<string, Set<string>>();
  for (const source of sources) {
    const revision = labels.get(source.revision ?? "") ?? publicRevision(source.revision);
    const locator = publicLocator(source.locator);
    const locations = revisions.get(revision) ?? new Set<string>();
    if (locator) locations.add(locator);
    revisions.set(revision, locations);
  }
  return { revisions, hidden: new Set(labels.values()).size < labels.size };
}

function sourceCaptions(revisions: Map<string, Set<string>>): string[] {
  const captions: string[] = [];
  for (const [revision, locations] of revisions) {
    if (!locations.size && revision) captions.push(revision);
    for (const location of locations) {
      captions.push(revision && revision !== location ? location + " · " + revision : location);
    }
  }
  return captions;
}

export function appendGuideSources(
  container: HTMLElement,
  sources: GuideSource[],
  imageUrl?: string | null,
): void {
  const links = new Map<string, GuideSource[]>();
  const image = guideSourceUrl(imageUrl);
  for (const source of sources) {
    const url = guideSourceUrl(source?.url);
    if (!url) continue;
    const group = links.get(url.href) ?? [];
    group.push(source);
    links.set(url.href, group);
  }
  if (image && !links.has(image.href)) links.set(image.href, []);
  if (!links.size) return;
  const row = element("details", "guide-sources");
  const heading = element("summary", undefined, t("资料来源", "Sources"));
  row.append(heading);
  for (const [href, group] of links) {
    const { revisions, hidden } = sourceRevisions(group);
    const anchor = element("a", "text-link");
    anchor.href = href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    const credit = href === image?.href ? t("配图", "Image") : "";
    const captions = sourceCaptions(revisions);
    const single = captions.length === 1 && revisions.size === 1;
    anchor.textContent = [credit, anchor.hostname, single && captions[0]].filter(Boolean).join(" · ") + " ↗";
    row.append(anchor);
    if (hidden) {
      const note = element("p", "muted");
      note.textContent = t("此来源登记了多个不同的修订，部分标识已隐藏，无法逐一区分。",
        "Multiple distinct revisions are registered. Details needed to tell them apart are hidden.");
      row.append(note);
    }
    if (single || !captions.length) continue;
    const list = element("ul");
    for (const caption of captions) {
      const item = element("li", undefined, caption);
      list.append(item);
    }
    if (captions.length > 3) {
      const more = element("details");
      const summary = element("summary", undefined, t("引用明细", "References"));
      more.append(summary, list);
      row.append(more);
    } else row.append(list);
  }
  container.append(row);
}
