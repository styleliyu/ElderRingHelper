import { afterEach, expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { entryPicture } from "../components/entry-image";
import { setLocale } from "../i18n";
import { iconProvenance } from "./icon-provenance";

const oni = "onimusha-guide";
const reforged = "reforged-guide";
const file = "https://eronimusha.wiki.gg/wiki/File:";
const err = "https://err.fandom.com/wiki/File:";

function owner(id = oni): DatasetChoice {
  return {
    id, label: id, scope: "excerpt", available: true,
    release: { game: "eldenring", dataset: id, release: "10-guide-2026-12-26.4" },
  };
}

function card(url = file + "Item%27s_Blade.png", id = oni): EntryDetailResponse {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
  detail.entry = { ...detail.entry, entity_type: "weapon", entity_id: "er:weapon:" + id + "-blade" };
  const path = "/datasets/" + id + "/media/entry-images/ei-a123456789abcdef/";
  detail.image = {
    thumbnail: { url: path + "thumb/00314.webp", width: 320, height: 180 },
    detail: { url: path + "detail/00314.webp", width: 1280, height: 720 },
  };
  detail.sections = [];
  detail.mod_item = {
    summary_zh: "武器", summary_en: "Weapon", facts: [], image_url: url,
    sources: [{ url: "https://example.org/notes", revision: "v1", locator: "local-private-folder" }],
  };
  return detail;
}

afterEach(() => { setLocale("zh"); });

it("uses the current icon's public file page without loading another image or showing local identifiers", () => {
  const detail = card();
  const source = iconProvenance(detail, owner())!;
  expect(source.open).toBe(false);
  expect(source.querySelector("summary")?.textContent).toBe("图标来源");
  expect(source.querySelectorAll("a")).toHaveLength(1);
  const link = source.querySelector("a")!;
  expect(link.href).toBe(detail.mod_item!.image_url);
  expect(link.target).toBe("_blank");
  expect(link.rel).toBe("noopener noreferrer");
  expect(link.title).toBe("Item's_Blade.png");
  expect(link.getAttribute("aria-label")).toContain("在新标签页打开");
  expect(source.textContent).toContain("Item's Blade.png");
  expect(source.textContent).toContain("展示图 · 1280 × 720 px");
  expect(source.textContent).not.toContain("2026-12-26");
  expect(source.outerHTML).not.toMatch(/local-private|example\.org|ei-a123|00314|\/media\/|<img|v10/);
  const picture = entryPicture(detail.image, "测试", oni)!;
  picture.append(source);
  document.body.append(picture);
  source.querySelector("summary")!.click();
  expect(source.open).toBe(true);
  picture.querySelector("img")!.dispatchEvent(new Event("error"));
  expect(source.isConnected).toBe(false);
});

it("keeps legitimate wiki punctuation and WebP filenames and separates catalog edition from artwork", () => {
  setLocale("en");
  const name = "G._Item_(A%2BB).webp";
  const source = iconProvenance(card(err + name, reforged), owner(reforged))!;
  expect(source.querySelector("summary")!.textContent).toBe("Icon source");
  expect(source.querySelector("a")?.href).toBe(err + name);
  expect(source.textContent).toContain("G. Item (A+B).webp");
  expect(source.textContent).toContain("err.fandom.com");
  expect(source.textContent).not.toContain("2026-12-26");
  expect(source.textContent).toContain("Display image · 1280 × 720 px");
  expect(source.textContent).not.toMatch(/revision|license/i);
  const sourceWithoutVersion = iconProvenance(card(), { ...owner(), release: undefined, version: "C:/private/12" });
  expect(sourceWithoutVersion?.textContent).not.toMatch(/private|Guide 2026/);
});

it.each([
  file + "x.png?auth=private", file + "foo%252Fetc.png", file + "x.png#secret", file + "x..png",
  file + "x%0Asecret.png", file + "%GG.png", file + "..%2Fprivate.png", file + "a%5Cprivate.png",
  file + "movie.mp4", file + "a.png.svg", err + "x.png", "file:///C:/private/image.png",
  "https://eronimusha.wiki.gg.evil.invalid/wiki/File:Item.png", "https://user@eronimusha.wiki.gg/wiki/File:Item.png",
  "https://eronimusha.wiki.gg/wiki/Weapon", "https://127.0.0.1/wiki/File:x.png",
  "https://i.ytimg.com/vi/some-video/cover.png", "https://www.bilibili.com/video/preview.png",
])("skips foreign, private or non-icon destinations %s", url => {
  expect(iconProvenance(card(url), owner())).toBeUndefined();
});

it("requires one matching dataset, artwork pair and unambiguous entry", () => {
  const mismatches: Array<(d: EntryDetailResponse) => void> = [
    d => { d.image = null; },
    d => { d.mod_item = undefined; },
    d => { d.mod_item!.image_url = null; },
    d => { d.entry.entity_id = "er:weapon:reforged-guide-blade"; },
    d => { d.image!.thumbnail.url = d.image!.thumbnail.url.replace(oni, reforged); },
    d => { d.image!.detail.url = d.image!.detail.url.replace("ei-a", "ei-b"); },
    d => { d.image!.detail.url = d.image!.detail.url.replace("00314", "00315"); },
    d => { d.image!.detail.width = 0; },
    d => { d.image!.alternatives = [{ label: "A", thumbnail: d.image!.thumbnail, detail: d.image!.detail }]; },
    d => { d.mod_item!.sources[0]!.url = d.mod_item!.image_url!; },
  ];
  for (const change of mismatches) {
    const data = card();
    change(data);
    expect(iconProvenance(data, owner())).toBeUndefined();
  }
  expect(iconProvenance(card(), { ...owner(), release: owner(reforged).release })).toBeUndefined();
  expect(iconProvenance(card(), { ...owner(), available: false })).toBeUndefined();
  expect(iconProvenance(card(), owner("eldenring"))).toBeUndefined();
});

const clever = "clever-guide";
const night = "age-of-night-guide";
const silverfang = "WeaponName.csv → EquipParamWeapon.csv / 67750000 → SB_Icon_02_A.dds · model review · iconId 8090 · x=163, y=983, 160×163 px";
const lastStep = "AccessoryName.csv → EquipParamAccessory.csv / 2086 → SB_Icon_06.dds · ID fingerprint · iconId 18660 · x=492, y=0, 160×160 px";
const rune = "GoodsName.csv → EquipParamGoods.csv / 2911 → SB_Icon_00.dds · item review · iconId 154 · x=1476, y=492, 160×160 px";

function menuCard(id = clever, kind = "weapon", slug = "silverfang", evidence = silverfang) {
  const release = id === clever ? "26.2" : "1.5.0";
  const dataset = owner(id);
  dataset.release!.release = release + "-guide-2026-12-26.4";
  const url = "https://www.nexusmods.com/eldenring/mods/" + (id === clever ? "1928" : "11844") + "?tab=files";
  const detail = card(url, id);
  detail.entry.entity_type = kind;
  detail.entry.entity_id = "er:" + kind + ":" + id + "-" + slug;
  for (const size of [detail.image!.detail, detail.image!.thumbnail]) {
    size.width = 160;
    size.height = evidence === silverfang ? 163 : 160;
  }
  const record = {
    url, locator: "Native menu atlas · 01_common · " + evidence,
    revision: (id === clever ? id : "The Age of Night") + " · " + release + " · local item identity and icon only",
  };
  detail.mod_item!.sources.push(record);
  return { detail, dataset, record };
}

it("shows only a folded menu credit despite the package also documenting weapon data", () => {
  const { detail, dataset, record } = menuCard();
  const parameters = {
    url: record.url, revision: "Clever’s Moveset Modpack · 26.2 · Same-release equipment parameters",
    locator: "EquipParamWeapon · row 67750000 · iconId 8090 · WeaponName · engus · row 67750000",
  };
  detail.mod_item!.sources.unshift(parameters);
  const box = iconProvenance(detail, dataset)!;
  expect(box.open).toBe(false);
  expect(box.querySelector("summary")?.textContent).toBe("图标来源");
  box.querySelector("summary")!.click();
  expect(box.open).toBe(true);
  expect(box.textContent).toContain("图标来自 Clever 26.2 的游戏菜单");
  expect(box.querySelectorAll("a")).toHaveLength(1);
  const link = box.querySelector("a")!;
  expect(link.href).toBe(record.url);
  expect(link.target).toBe("_blank");
  expect(link.rel).toBe("noopener noreferrer");
  expect(link.getAttribute("aria-label")).toContain("在新标签页打开");
  expect(box.outerHTML).not.toMatch(/沿用|WeaponName|EquipParam|67750000|8090|x=|y=|px|local|review|Icon_|private|2026|\.dds|<img/);
  parameters.locator = parameters.locator.replace("8090", "8091");
  expect(iconProvenance(detail, dataset)).toBeUndefined();
});

it("labels a reused design only for its documented entry and supports non-equipment icons", () => {
  setLocale("en");
  const { detail, dataset } = menuCard(night, "talisman", "last-step-talisman", lastStep);
  const box = iconProvenance(detail, dataset)!;
  expect(box.querySelector("summary")!.textContent).toBe("Icon source");
  expect(box.textContent).toContain("The Age of Night 1.5.0");
  expect(box.textContent).toContain("reused");
  expect(box.querySelector("a")!.href).toBe("https://www.nexusmods.com/eldenring/mods/11844?tab=files");
  expect(box.outerHTML).not.toMatch(/18660|2086|fingerprint|iconId|Accessory|atlas/);
  detail.entry.entity_id = "er:talisman:age-of-night-guide-other";
  expect(iconProvenance(detail, dataset)!.textContent).not.toContain("reused");
  const other = menuCard(night, "consumable", "golden-rune-12", rune);
  const credit = iconProvenance(other.detail, { ...other.dataset, release: undefined, version: "1.5.0" })!;
  expect(credit.textContent).toContain("in-game menu");
  expect(credit.outerHTML).not.toMatch(/reused|2911|item review|local|GoodsName/);
  other.record.locator = other.record.locator.replace("item review", "model review");
  expect(iconProvenance(other.detail, other.dataset)).toBeUndefined();
});

it("rejects stale releases, foreign packages, duplicate records and mismatched item types", () => {
  const invalid: Array<(value: ReturnType<typeof menuCard>) => void> = [
    ({ dataset }) => { dataset.release = undefined; },
    ({ dataset }) => { dataset.release!.release = "26.1-guide-2026-12-26.4"; },
    ({ dataset }) => { dataset.version = "1.5.0"; },
    ({ dataset }) => { dataset.release!.game = "other"; },
    ({ record }) => { record.revision = record.revision.replace("26.2", "26.1"); },
    ({ record }) => { record.url = record.url.replace("1928", "11844"); },
    ({ record, detail }) => { detail.mod_item!.image_url = record.url += "&private=secret"; },
    ({ record, detail }) => { detail.mod_item!.sources.push({ ...record }); },
    ({ detail }) => { detail.mod_item!.sources.pop(); },
    ({ detail }) => { detail.image!.thumbnail.height = 160; },
    ({ detail }) => { detail.entry.entity_type = "armor"; detail.entry.entity_id = "er:armor:clever-guide-silverfang"; },
  ];
  for (const mutate of invalid) {
    const sample = menuCard();
    mutate(sample);
    expect(iconProvenance(sample.detail, sample.dataset)).toBeUndefined();
  }
});

it.each([
  ["WeaponName", "GoodsName"], ["EquipParamWeapon", "EquipParamGoods"],
  ["67750000", "2147483648"], ["8090", "65535"], ["8090", "0"],
  ["model review", "ID fingerprint"], ["model review", "unreviewed"],
  ["SB_Icon_02_A", "SB_Icon_99"], ["SB_Icon_02_A", "D:/private/SB_Icon_02_A"],
  ["x=163", "x=4000"], ["y=983", "y=1999"], ["160×163", "160×160"], ["px", "px\n"],
])("rejects malformed menu evidence when replacing %s with %s", (before, after) => {
  const { detail, dataset, record } = menuCard();
  record.locator = record.locator.replace(before, after);
  expect(iconProvenance(detail, dataset)).toBeUndefined();
});
