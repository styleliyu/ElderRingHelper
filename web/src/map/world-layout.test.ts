import { expect, it } from "vitest";
import { worldLayout } from "./world-layout";

const regionIds = {
  lands_between: [
    "Altus", "Ashen Capital", "Caelid", "Capital Outskirts", "Consecrated Snowfield", "Farum Azula",
    "Flame Peak", "Forbidden Lands", "Greyoll's Dragonbarrow", "Haligtree", "Leyndell", "Limgrave",
    "Liurnia", "Mountaintops of the Giants", "Mt. Gelmir", "Raya Lucaria Academy", "Stormhill",
    "Stormveil", "Weeping",
  ],
  underground: ["Ainsel River", "Deeproot Depths", "Mohgwyn", "Siofra River"],
  realm_of_shadow: [
    "Abyssal", "Ancient Ruins", "Belurat", "Cerulean", "Charo's Hidden Grave", "Enir Ilim", "Ensis",
    "Gravesite", "Jagged Peak", "Rauh Base", "Scadu Altus", "Shadow Keep", "Specimen Storehouse",
  ],
};

it("maps 36 region groups on their own layers without placing Roundtable Hold", () => {
  expect(Object.keys(worldLayout).sort()).toEqual(Object.keys(regionIds).sort());
  for (const layer of Object.keys(regionIds) as (keyof typeof regionIds)[]) {
    const sheet = worldLayout[layer];
    expect(Object.keys(sheet)).toEqual(["anchors"]);
    expect(sheet.anchors.map(a => a.id).sort()).toEqual(regionIds[layer]);
    expect(new Set(sheet.anchors.map(a => [a.x, a.y].join(","))).size).toBe(sheet.anchors.length);
    for (const { x, y } of sheet.anchors) {
      expect([x, y].every(pixel => Number.isInteger(pixel) && pixel >= 0 && pixel < 41 * 256)).toBe(true);
    }
  }
});

it("keeps landmark districts in absolute L0 space before any tile crop", () => {
  const areas = Object.values(worldLayout).flatMap(sheet => sheet.anchors);
  function district(id: string, west: number, north: number, east: number, south: number) {
    const { x, y } = areas.find(anchor => anchor.id === id)!;
    expect(x >= west && x <= east && y >= north && y <= south, id).toBe(true);
  }
  district("Haligtree", 5460, 780, 5800, 1280);
  district("Farum Azula", 8350, 4270, 8820, 4760);
  district("Leyndell", 4080, 3300, 4500, 3710);
  district("Ashen Capital", 4080, 3300, 4500, 3710);
  district("Deeproot Depths", 4110, 3010, 4650, 3560);
  district("Mohgwyn", 5480, 6440, 6000, 7090);
  district("Shadow Keep", 5250, 4210, 5680, 4590);
  district("Specimen Storehouse", 5250, 4210, 5680, 4590);
  district("Cerulean", 4550, 6770, 5530, 7410);
});
