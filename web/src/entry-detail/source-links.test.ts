import { expect, it } from "vitest";
import { setLocale } from "../i18n";
import { appendGuideSources } from "./source-links";

const page = "https://www.nexusmods.com/eldenring/mods/1928?tab=files";

function anchors(rows: Array<{ url: string; revision?: string; locator?: string }>) {
  const root = document.createElement("div");
  appendGuideSources(root, rows);
  return [...root.querySelectorAll("a")];
}

it("keeps the original page and public release without export names, hashes or internal coordinates", () => {
  const rows = [
    { locator: "WeaponName 67750000 · EquipParamWeapon 67750000 · swordArtsParamId 7500", revision: "Clever’s Moveset Modpack 26.2 · 2026-08-29 · engus" },
    { locator: "EquipParamWeapon · row 67750000 · iconId 8090", revision: "Clever’s Moveset Modpack · 26.2 · Same-release equipment parameters" },
    { locator: "Native menu atlas · 01_common · GemName.csv", revision: "clever-guide · 26.2 · local item identity and icon only" },
    { locator: "lhydrosa · 1.5.0 · engus · GoodsName.fmg", revision: "The Age of Night · 1.5.0 · 2026-12-26" },
    { locator: "old file data.jsonl", revision: "2026-11-01 · r14111" },
    { locator: "365000", revision: "Community guide · SHA256 · " + "a".repeat(64) },
    { locator: "raw ID 756", revision: "Wiki 8399 · 2026-09-22" },
    { locator: "exported SB_Icon_02_A.dds", revision: "oldid 9999999 · 2026-11-13" },
  ].map((row, i) => ({ ...row, url: page + "&file_id=" + (i + 1) }));
  const links = anchors(rows);
  expect(links.map(a => a.href)).toEqual(rows.map(r => r.url));
  expect(links.map(a => a.textContent?.replace("www.nexusmods.com · ", "").replace(" ↗", ""))).toEqual([
    "Clever’s Moveset Modpack 26.2 · 2026-08-29", "Clever’s Moveset Modpack · 26.2", "26.2",
    "The Age of Night · 1.5.0 · 2026-12-26", "2026-11-01", "Community guide", "2026-09-22", "2026-11-13",
  ]);
  for (const link of links) {
    expect(link.target).toBe("_blank");
    expect(link.rel).toBe("noopener noreferrer");
    expect(link.title).toBe("");
  }
});

it("keeps named sources, contributor credit, timecodes and a useful citation after an export at the same URL", () => {
  const credit = "Elden Ring × Onimusha Wiki contributors · Onimusha Shop · CC BY-SA 4.0";
  const revision = "Clever's Moveset Modpack 26.2 (2026-08-29)";
  const links = anchors([
    { url: page, locator: "EquipParamWeapon.csv", revision: "26.2 · engus" },
    { url: page, locator: "Weapon Locations · Silverfang", revision },
    { url: "https://example.org/shop", locator: credit, revision: "Wiki 3322 · 2026-08-29" },
    { url: "https://example.org/demo?t=72", locator: "01:12 · 获取路线" },
  ]);
  expect(links).toHaveLength(3);
  expect(links[0]!.textContent).toBe("www.nexusmods.com ↗");
  expect([...links[0]!.nextElementSibling!.querySelectorAll("li")].map(item => item.textContent)).toEqual([
    "26.2", "Weapon Locations · Silverfang · " + revision,
  ]);
  expect(links[1]!.textContent).toContain(credit);
  expect(links[2]!.textContent).toContain("01:12 · 获取路线");
});

it("rejects private or credentialed URLs and never copies local paths into link captions", () => {
  const links = anchors(["file:///D:/secret", "https://localhost/data", "https://127.0.0.1/", "https://me@example.org/",
    page + "&key=private", page].map(url => ({ url, locator: "D:/private/export.csv", revision: "C:/private" })));
  expect(links.map(link => link.href)).toEqual([page]);
  expect(links[0]?.outerHTML).not.toMatch(/private|export/);
});

it("keeps each public location paired with its own revision without assigning the page one version", () => {
  const root = document.createElement("div");
  appendGuideSources(root, [
    { url: page, locator: "North Gate", revision: "v1" },
    { url: page, locator: "North Gate", revision: "v2" },
    { url: page, locator: "Market", revision: "v1" },
    { url: page, locator: "North Gate", revision: "v1 · engus" },
    { url: page, revision: "v1" },
    { url: page, locator: "D:/private/export.csv", revision: "v2" },
  ], page);
  expect(root.querySelector("summary")?.textContent).toBe("资料来源");
  expect(root.querySelectorAll("a")).toHaveLength(1);
  expect(root.querySelector("a")?.textContent).toBe("配图 · www.nexusmods.com ↗");
  const items = [...root.querySelectorAll("li")].map(item => item.textContent);
  expect(items.sort()).toEqual(["Market · v1", "North Gate · v1", "North Gate · v2"]);
  expect(root.outerHTML).not.toMatch(/private|export|engus/);
});

it("does not transfer a version between a safe location and a source with a private location", () => {
  const root = document.createElement("div");
  appendGuideSources(root, [
    { url: page, locator: "00:12 · South Gate", revision: "internal/revision" },
    { url: page, locator: "EquipParamWeapon.csv", revision: "v3" },
    { url: page, revision: "internal/revision" },
  ]);
  expect([...root.querySelectorAll("li")].map(item => item.textContent)).toEqual(["00:12 · South Gate", "v3"]);
  expect(root.outerHTML).not.toMatch(/internal|EquipParamWeapon|South Gate · v3/);
});

it.each(["zh", "en"] as const)("keeps a review date separate from a bare date at the same URL in %s", locale => {
  setLocale(locale, false);
  try {
    const root = document.createElement("div");
    const bare = "Eldenpedia · base game · 2026-12-26";
    const review = "Eldenpedia · base game · reviewed 2026-12-26";
    const shown = "Eldenpedia · base game · " + (locale === "en" ? "Reviewed " : "核对日期 ") + "2026-12-26";
    appendGuideSources(root, [
      { url: page, revision: review, locator: "Trade · Enia" },
      { url: page, revision: bare, locator: "Paired weapon" },
      { url: page, revision: review, locator: "Shop" },
      { url: page, revision: review, usage_restrictions: "local-full" },
      { url: page + "&file_id=7", revision: review, locator: "Shop" },
    ]);
    const links = [...root.querySelectorAll("a")];
    expect(links.map(a => a.href)).toEqual([page, page + "&file_id=7"]);
    expect([...root.querySelectorAll("li")].map(el => el.textContent)).toEqual([
      "Trade · Enia · " + shown, "Shop · " + shown, "Paired weapon · " + bare,
    ]);
    expect(links[1]?.textContent).toBe("www.nexusmods.com · Shop · " + bare + " ↗");
    expect(root.textContent).not.toMatch(/隐藏|hidden|发布|released/i);
  } finally { setLocale("zh", false); }
});

it("shows both local overview dates under one link without requiring card locators", () => {
  const root = document.createElement("div");
  const local = { url: page, usage_restrictions: "local-full" };
  appendGuideSources(root, [
    { ...local, revision: "2026-11-03" },
    { ...local, revision: "reviewed 2026-11-03" },
    { ...local, revision: "2026-11-03" },
  ]);
  expect(root.querySelector("a")?.textContent).toBe("www.nexusmods.com ↗");
  expect([...root.querySelectorAll("li")].map(item => item.textContent)).toEqual([
    "2026-11-03", "核对日期 2026-11-03",
  ]);
  expect(root.querySelector("p")).toBeNull();
});

it.each(["zh", "en"] as const)("marks indistinguishable local revisions without exposing their private suffixes in %s", locale => {
  setLocale(locale, false);
  try {
    const root = document.createElement("div");
    const label = "The Age of Night · 1.5.0";
    const one = { url: page, revision: label + " · Same-release equipment parameters", locator: "EquipParamWeapon.csv" };
    const two = { url: page, revision: label + " · local item identity and icon only", locator: "Native menu atlas" };
    appendGuideSources(root, [one, two, one]);
    expect(root.querySelectorAll("a")).toHaveLength(1);
    expect(root.textContent?.split(label)).toHaveLength(2);
    expect(root.textContent).toMatch(locale === "en" ? /multiple distinct .*revisions.*hidden/i : /多个版本.*版本信息已隐藏/);
    expect(root.outerHTML).not.toMatch(/parameters|EquipParam|\.csv|atlas|identity|icon only|#\d|修订 [12]|revision [12]/i);
  } finally { setLocale("zh", false); }
});

it("scopes the notice to the local link even when neither revision can be displayed", () => {
  const root = document.createElement("div");
  const other = "https://example.org/wiki";
  appendGuideSources(root, [
    { url: page, revision: "private/path", usage_restrictions: "local-full" },
    { url: other, revision: "private/path", usage_restrictions: "local-full" },
    { url: page, revision: "a".repeat(64), usage_restrictions: "local-full" },
    { url: other, revision: "private/path", locator: "Gate" },
  ]);
  const [first, second] = root.querySelectorAll("a");
  expect(first?.textContent).toBe("www.nexusmods.com ↗");
  expect(first?.nextElementSibling?.textContent).toContain("已隐藏");
  expect(first?.nextElementSibling?.nextElementSibling).toBe(second);
  expect(second?.textContent).toBe("example.org · Gate ↗");
  expect(second?.nextElementSibling).toBeNull();
  expect(root.outerHTML).not.toMatch(/private|path|a{16}|local-full/);
});

it("does not infer a collision from repeated citations, missing revisions or projected public references", () => {
  const root = document.createElement("div");
  const revision = "reviewed 2026-12-26";
  const other = "https://example.org/wiki";
  appendGuideSources(root, [
    { url: page, revision, locator: "Gate" }, { url: page, revision, locator: "Shop" },
    { url: page, revision, usage_restrictions: "local-full" }, { url: page, revision: null },
    { url: other, revision, source_id: other }, { url: other, revision: "2026-12-26", source_id: other },
  ]);
  expect(root.querySelectorAll("a")).toHaveLength(2);
  expect(root.textContent).not.toMatch(/核对|reviewed|隐藏|hidden|多个|multiple/i);
});

it("keeps long lists folded under the right link with a localized count", () => {
  setLocale("en", false);
  try {
    const root = document.createElement("div");
    const other = "https://example.org/wiki";
    appendGuideSources(root, [
      ...Array.from({ length: 8 }, (_, i) => ({ url: page, locator: "Gate " + i, revision: "v1" })),
      { url: other, locator: "Tower", revision: "v2" },
    ]);
    const [first, second] = root.querySelectorAll("a");
    const more = first?.nextElementSibling;
    expect(more?.matches("details:not([open])")).toBe(true);
    expect(more?.querySelector("summary")?.textContent).toBe("References");
    expect(more?.querySelectorAll("li")).toHaveLength(8);
    expect(more?.querySelectorAll("li")).toHaveLength(8);
    expect(more?.nextElementSibling).toBe(second);
    expect(second?.textContent).toContain("Tower · v2");
    expect(root.querySelector("summary")?.textContent).toBe("Sources");
  } finally { setLocale("zh", false); }
});
