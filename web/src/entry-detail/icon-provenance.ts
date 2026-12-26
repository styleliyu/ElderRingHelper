import type { DatasetChoice, EntryDetailResponse, EntryIdentity, EntryImage, ModItem } from "../api/types";
import { isGuideDataset } from "../dataset-selection";
import { t } from "../i18n";
import { entryEdition } from "./entry-controls";
import { publicSourceUrl } from "./source-links";
import "./icon-provenance.css";

const FILE_HOSTS = new Map([
  ["onimusha-guide", "eronimusha.wiki.gg"],
  ["reforged-guide", "err.fandom.com"],
]);

const MENU_RELEASES = new Map([
  ["clever-guide", { title: "Clever", version: "26.2", project: "1928", revision: "clever-guide" }],
  ["age-of-night-guide", { title: "The Age of Night", version: "1.5.0", project: "11844", revision: "The Age of Night" }],
]);

const MENU_TABLES = new Map([
  ["weapon", "Weapon"], ["armor", "Protector"], ["talisman", "Accessory"], ["ash_of_war", "Gem"],
  ["item", "Goods"], ["consumable", "Goods"], ["material", "Goods"], ["spirit_ash", "Goods"],
]);

// The private evidence identifies the artwork only. Never render its fields.
const MENU_REGION = /^Native menu atlas · 01_common · (Weapon|Protector|Accessory|Gem|Goods)Name(_dlc0[12])?\.csv → EquipParam\1\.csv \/ ([1-9]\d{0,9}) → SB_Icon_(0[0-6]|02_[AB]|03_A|07_dlc(?:_A)?|08_dlc)\.dds · (ID fingerprint|model review|item review) · iconId ([1-9]\d{0,4}) · x=(0|[1-9]\d{0,3}), y=(0|[1-9]\d{0,3}), ([1-9]\d{1,2})×([1-9]\d{1,2}) px$/u;

function checkedRegion(locator: string, kind: string, image: EntryImage) {
  const region = MENU_REGION.exec(locator);
  if (!region) return;
  const [, table, suffix = "", row, page, proof, id, left, top, w, h] = region;
  if (!table || table !== MENU_TABLES.get(kind) || Number(row) > 2147483647 || Number(id) > 65534) return;
  const x = Number(left), y = Number(top), width = Number(w), height = Number(h);
  const pageWidth = page === "07_dlc_A" ? 1024 : page === "02_B" || page === "03_A" ? 2048 : 4096;
  if (width < 96 || width > 168 || height < 96 || height > 168 || x + width > pageWidth || y + height > 2048
    || image.detail.width !== width || image.detail.height !== height
    || image.thumbnail.width !== width || image.thumbnail.height !== height) return;
  if (proof === "ID fingerprint" && (x % 164 || y % 164 || width !== 160 || height !== 160)) return;
  if (proof === "model review" && table !== "Weapon" && table !== "Protector") return;
  const iconField = (table === "Protector" ? "iconIdM/iconIdF " : "iconId ") + id;
  const name = table + "Name" + suffix;
  const parameters = ["EquipParam" + table, "row " + row, iconField, name, "engus", "row " + row].join(" · ");
  return { key: row + "/" + id, parameters };
}

// Reuse is documented per item, not implied by the way its icon was verified.
const REUSED_DESIGNS = new Set([
  "er:weapon:clever-guide-storm-demon/1550000/10010",
  "er:weapon:clever-guide-sacred-arsenal/1560000/10015",
  "er:weapon:clever-guide-deathwalker/4800000/10120",
  "er:weapon:clever-guide-gods-bane/3710000/10127",
  "er:weapon:clever-guide-way-of-the-wind/9000200/10320",
  "er:weapon:clever-guide-blood-lightblade/9950000/10324",
  "er:weapon:clever-guide-moon-lightblade/9940000/10326",
  "er:weapon:clever-guide-martial-arts/60660000/3078",
  "er:talisman:clever-guide-silverfang-dodge-talisman/67750/3226",
  "er:weapon:clever-guide-firebending/60670000/6201",
  "er:weapon:clever-guide-earthbending/60700000/6401",
  "er:talisman:age-of-night-guide-last-step-talisman/2086/18660",
]);

function disclosure(): HTMLDetailsElement {
  const box = document.createElement("details");
  box.className = "icon-provenance";
  const summary = document.createElement("summary");
  summary.textContent = t("图标来源", "Icon source");
  box.append(summary);
  return box;
}

function sourceLink(url: URL, label: string): HTMLAnchorElement {
  const cite = document.createElement("a");
  cite.href = url.href;
  cite.target = "_blank";
  cite.rel = "noopener noreferrer";
  cite.textContent = label;
  cite.setAttribute("aria-label", [label, url.hostname, t("在新标签页打开", "Opens in a new tab")].join(" · "));
  return cite;
}

function menuDisclosure(item: ModItem, image: EntryImage, entry: EntryIdentity, owner: DatasetChoice): HTMLDetailsElement | undefined {
  const release = MENU_RELEASES.get(owner.id);
  if (!release || (owner.release && owner.release.game !== "eldenring") || !Array.isArray(item.sources)) return;
  const versions = [owner.release?.release, owner.version].filter(v => v != null);
  const edition = /^(\d+(?:\.\d+)+)(?:-guide-\d{4}-\d{2}-\d{2}(?:\.\d+)?)?$/;
  if (!versions.length || !versions.every(v => typeof v === "string" && edition.exec(v)?.[1] === release.version)) return;
  const page = "https://www.nexusmods.com/eldenring/mods/" + release.project + "?tab=files";
  const revision = release.revision + " · " + release.version + " · local item identity and icon only";
  const records = item.sources.filter(s => s?.revision === revision
    || (typeof s?.locator === "string" && s.locator.startsWith("Native menu")));
  const record = records[0];
  if (records.length !== 1 || !record || item.image_url !== page || record.url !== page || record.revision !== revision) return;
  if (typeof record.locator !== "string") return;
  const region = checkedRegion(record.locator, entry.entity_type, image);
  if (!region) return;
  const parameters = item.sources.filter(s => typeof s?.revision === "string"
    && s.revision.endsWith(" · Same-release equipment parameters"));
  const pack = owner.id === "clever-guide" ? "Clever’s Moveset Modpack" : release.title;
  const expectedRevision = pack + " · " + release.version + " · Same-release equipment parameters";
  if (parameters.length > 1 || parameters.some(s => s.url !== page || s.revision !== expectedRevision
    || s.locator !== region.parameters)) return;

  const box = disclosure();
  const note = document.createElement("span");
  note.className = "icon-menu-note";
  const title = (owner.id === "age-of-night-guide" ? t("黑夜时代", release.title) : release.title) + " " + release.version;
  note.textContent = t("图标来自 " + title + " 的游戏菜单。", "From the in-game menu in " + title + ".");
  if (REUSED_DESIGNS.has(entry.entity_id + "/" + region.key)) {
    note.append(t("作者在此版本沿用了已有图案。", " The author reused an existing design."));
  }
  box.append(note, sourceLink(new URL(page), t("原包页", "Mod files") + " · Nexus Mods ↗"));
  return box;
}

function matchesImage(image: EntryImage, dataset: string): boolean {
  if (image.alternatives?.length) return false;
  const { thumbnail, detail } = image;
  const dimensions = [thumbnail?.width, thumbnail?.height, detail?.width, detail?.height];
  if (!dimensions.every(n => Number.isInteger(n) && n > 0 && n <= 4096)) return false;
  const path = /^\/datasets\/([a-z0-9-]+)\/media\/entry-images\/ei-[a-f0-9]{16}\/detail\/\d{5}\.webp$/;
  return path.exec(detail.url)?.[1] === dataset && thumbnail.url === detail.url.replace("/detail/", "/thumb/");
}

function wikiFile(value: string, host: string): { url: URL; filename: string } | undefined {
  const prefix = "https://" + host + "/wiki/File:";
  if (!value.startsWith(prefix) || value.length > 512) return;
  const url = publicSourceUrl(value);
  if (!url || url.href !== value || url.hostname !== host || url.search || url.hash) return;
  try {
    const filename = decodeURIComponent(value.slice(prefix.length));
    if (!filename.includes("..") && /^[\p{L}\p{N}][\p{L}\p{N}_ .+’'()-]{0,158}\.(?:png|webp)$/u.test(filename)) {
      return { url, filename };
    }
  } catch { /* Ignore malformed percent escapes. */ }
}

export function iconProvenance(detail: EntryDetailResponse, owner: DatasetChoice): HTMLDetailsElement | undefined {
  const host = FILE_HOSTS.get(owner.id);
  const { image, mod_item: item, entry } = detail;
  if (!owner.available || !isGuideDataset(owner) || (owner.release && owner.release.dataset !== owner.id)
    || detail.status !== "found" || !image || !matchesImage(image, owner.id) || typeof item?.image_url !== "string") return;
  const prefix = "er:" + entry.entity_type + ":" + owner.id + "-";
  if (!entry.entity_id.startsWith(prefix) || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(entry.entity_id.slice(prefix.length))) return;
  if (!host) return menuDisclosure(item, image, entry, owner);
  const source = wikiFile(item.image_url, host);
  if (!source || item.sources?.some(ref => ref.url === item.image_url)
    || detail.sections?.some(section => section.kind === "overview"
      && section.source_refs?.some(ref => ref.url === item.image_url))) return;

  const box = disclosure();
  const cite = sourceLink(source.url, source.filename.replaceAll("_", " "));
  cite.title = source.filename;
  const site = document.createElement("span");
  site.textContent = source.url.hostname + " ↗";
  cite.append(site);
  const size = document.createElement("span");
  size.textContent = t("展示图", "Display image") + " · " + image.detail.width + " × " + image.detail.height + " px";
  box.append(cite, size);
  const edition = entryEdition(owner);
  if (edition) {
    const note = document.createElement("span");
    note.textContent = edition.startsWith("v") && !edition.includes(" · ")
      ? t("资料库 ", "Library ") + edition : edition.split(" · ").at(-1)!;
    box.append(note);
  }
  return box;
}
