import { expect, it } from "vitest";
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
  expect(links[0]!.textContent).toContain("Weapon Locations · Silverfang · " + revision);
  expect(links[1]!.textContent).toContain(credit);
  expect(links[2]!.textContent).toContain("01:12 · 获取路线");
});

it("rejects private or credentialed URLs and never copies local paths into link captions", () => {
  const links = anchors(["file:///D:/secret", "https://localhost/data", "https://127.0.0.1/", "https://me@example.org/",
    page + "&key=private", page].map(url => ({ url, locator: "D:/private/export.csv", revision: "C:/private" })));
  expect(links.map(link => link.href)).toEqual([page]);
  expect(links[0]?.outerHTML).not.toMatch(/private|export/);
});
