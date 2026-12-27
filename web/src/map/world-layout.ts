type Layer = "lands_between" | "underground" | "realm_of_shadow";
interface Sheet {
  anchors: readonly { id: string; x: number; y: number; label?: string; label_en?: string }[];
}

// Region labels use absolute L0 pixels. Only the renderer applies the basemap crop.
// These centers never locate an item or supply a route endpoint.
export const worldLayout: Record<Layer, Sheet> = {
  lands_between: {
    anchors: [
      { id: "Haligtree", x: 5650, y: 1050, label_en: "Haligtree" },
      { id: "Consecrated Snowfield", x: 5380, y: 2220, label_en: "Snowfield" },
      { id: "Mountaintops of the Giants", x: 6250, y: 2150, label_en: "Mountaintops" },
      { id: "Mt. Gelmir", x: 2260, y: 2870 },
      { id: "Altus", x: 3250, y: 3100 },
      { id: "Capital Outskirts", x: 4080, y: 3150, label_en: "Outskirts" },
      // The two phases of the capital share the same city footprint.
      { id: "Leyndell", x: 4230, y: 3520 },
      { id: "Ashen Capital", x: 4410, y: 3620, label: "灰城" },
      { id: "Forbidden Lands", x: 5250, y: 3260 },
      { id: "Flame Peak", x: 6210, y: 2920 },
      { id: "Farum Azula", x: 8550, y: 4510, label: "法姆·亚兹拉" },
      { id: "Raya Lucaria Academy", x: 1800, y: 4810, label: "魔法学院", label_en: "Raya Lucaria" },
      { id: "Liurnia", x: 2260, y: 5170, label: "利耶尼亚" },
      { id: "Stormveil", x: 3210, y: 6780 },
      { id: "Stormhill", x: 3680, y: 6670 },
      { id: "Limgrave", x: 4020, y: 7170 },
      { id: "Weeping", x: 4010, y: 8100 },
      { id: "Caelid", x: 5370, y: 6770 },
      { id: "Greyoll's Dragonbarrow", x: 5860, y: 6140, label_en: "Dragonbarrow" },
    ],
  },
  underground: {
    anchors: [
      { id: "Ainsel River", x: 2470, y: 4510 },
      { id: "Deeproot Depths", x: 4350, y: 3300 },
      { id: "Siofra River", x: 5030, y: 6780 },
      { id: "Mohgwyn", x: 5700, y: 6890 },
    ],
  },
  realm_of_shadow: {
    anchors: [
      { id: "Ancient Ruins", x: 4440, y: 4680, label_en: "Rauh ruins" },
      { id: "Rauh Base", x: 4670, y: 4920 },
      { id: "Shadow Keep", x: 5500, y: 4480 },
      { id: "Specimen Storehouse", x: 5440, y: 4330, label_en: "Storehouse" },
      { id: "Scadu Altus", x: 5500, y: 5080 },
      { id: "Enir Ilim", x: 4190, y: 5090 },
      { id: "Belurat", x: 4290, y: 5500, label: "贝瑞特" },
      { id: "Ensis", x: 5100, y: 5210 },
      { id: "Gravesite", x: 4770, y: 5840 },
      { id: "Abyssal", x: 5960, y: 5870 },
      { id: "Jagged Peak", x: 6710, y: 6410 },
      { id: "Charo's Hidden Grave", x: 5100, y: 6500, label_en: "Charo's Grave" },
      { id: "Cerulean", x: 5050, y: 6940 },
    ],
  },
};
