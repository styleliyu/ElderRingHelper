// Outline symbols for navigation and type labels, never a substitute game asset.
const paths: Record<string, string> = {
  edit: "M13 5H4v15h15v-9M9 15l1-4L19 2l3 3-9 9zM16 5l3 3",
  image: "M3 4h18v16H3zM3 16l5-5 4 4 3-3 6 6M15 8a1 1 0 1 0 2 0 1 1 0 1 0-2 0",
  lookup: "M9 15l6-6M6 11l-1 1a5 5 0 0 0 7 7l2-2m-4-10 2-2a5 5 0 0 1 7 7l-1 1",
  light: "M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0Z",
  dark: "M20.7 14A9 9 0 0 1 10 3.3 9 9 0 1 0 20.7 14ZM17 3v6m-3-3h6",
  more: "M5 12a1 1 0 1 1-2 0 1 1 0 0 1 2 0Zm8 0a1 1 0 1 1-2 0 1 1 0 0 1 2 0Zm8 0a1 1 0 1 1-2 0 1 1 0 0 1 2 0Z",
  all: "M3 4h7v7H3zM14 4h7v7h-7zM3 15h7v6H3zM14 15h7v6h-7z",
  class: "M5 20v-8C5 5 10 3 12 2c2 1 7 3 7 10v8l-4-1v-6l3-3-6 2-6-2 3 3v6zm7-17v6m0 6v6",
  weapon: "m7 14 10-11 4-1-1 5L10 17M5 12l7 7M3 21l5.5-5.5M2 19l3 3",
  armor: "m8 3-5 2-2 6 5 2 1 8h10l1-8 5-2-2-6-5-2c-1 4-7 4-8 0Zm-5 2 3 8 6 3 6-3 3-8m-9 11v5",
  shield: "M12 2 3 6l1 8q2 5 8 8 6-3 8-8l1-8-9-4Zm0 0v20M4 10h16",
  talisman: "M7 3c-2 4 0 6 5 8 5-2 7-4 5-8M12 10l5 6-5 6-5-6 5-6Zm0 5v2",
  ash_of_war: "M13 2c1 7-5 7-4 13-2-2-3-3-3-6-7 13 11 18 13 7 1-4-1-6-2-7 0 3-1 4-2 4 2-5 0-8-2-11ZM12 21l1-4",
  sorcery: "M12 1 8 9l-7 3 7 3 4 8 4-8 7-3-7-3-4-8Zm0 7 2 4-2 4-2-4 2-4ZM4 4l2 2m12 12 2 2M20 4l-2 2M6 18l-2 2",
  spirit_ash: "M5 16c2-2 2-5 2-8 0-6 10-6 10 0 0 3 0 6 2 8l2 2H3l2-2Zm5 5h4M12 1v3M9 13h6",
  character: "M2 21c1-5 3-6 7-7l3 4 3-4c4 1 6 2 7 7M8 7c0-7 8-7 8 0 0 8-8 8-8 0Z",
  creature: "M8 8C5 8 3 6 2 3c-1 6 2 8 4 9l1 6 5 4 5-4 1-6c3-1 5-3 4-9-1 3-3 5-6 5l-4-2-4 2Zm1 5 1 1m5-1-1 1m-2 4v2",
  location: "M2 20V5l6-2 8 2 6-2v15l-6 3-8-3-6 2Zm6-17v15m8-13v16M5 11l2-2m4 4 3-1m4-3 2-1",
  item: "M9 3h6M10 3v6c-8 5-7 12 2 12s10-7 2-12V3M8 7h8M6 14q3-2 6 0t6 0",
  mechanic: "M3 5q5-2 9 1 4-3 9-1v14q-5-2-9 1-4-3-9-1V5Zm9 1v14M6 9l3 1m-3 3 3 1m9-5-3 1m3 3-3 1",
  history: "M3 12a9 9 0 1 0 2-6L2 9m0-5v5h5m5-2v6l4 2",
  saved: "M5 3h14v19l-7-5-7 5V3Zm4 5h6",
  search: "M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Zm-2 6 6 6",
  compare: "M12 2v20M3 5h6v14H3zM15 5h6v14h-6z",
  integrations: "M3 4h18v13H10l-5 4v-4H3zM7 9h10M7 13h6",
  eldenring: "M12 1v21M5 4c2 4 12 4 14 0M4 19c2-4 14-4 16 0M6 11a6 6 0 1 0 12 0 6 6 0 1 0-12 0Z",
  convergence: "m12 1 9 15-9 6-9-6L12 1Zm0 0v21M3 16l9-6 9 6",
  "the-hollow-throne": "M4 17 2 6l6 5 4-8 4 8 6-5-2 11H4Zm1 3h14m-7-8v2",
  "reforged-guide": "m4 3 7 2 8 8-4 4-8-8-3-6Zm5 11 10-10 2-1-1 3-10 10m-5-3 6 6m-8 2 5-5m7 0 6 5",
  "graceborne-guide": "M12 1c-1 6-7 10-7 14a7 7 0 0 0 14 0c0-4-6-8-7-14ZM9 15q0 3 3 3",
  "clever-guide": "M3 17C14 18 19 8 21 3c0 8-6 17-16 18ZM4 13 16 3M3 6h4",
  "onimusha-guide": "m3 3 6 5 3-3 3 3 6-5-2 9-1 6-6 4-6-4-1-6-2-9Zm4 9 3 2m7-2-3 2m-5 4 3-2 3 2",
  "golden-age-guide": "M2 16h20M6 16a6 6 0 0 1 12 0M12 2v5M4 6l3 3m13-3-3 3M2 11l2 1m18-1-2 1M5 19h14m-10 3h6",
  "age-of-night-guide": "M11 3a9.5 9.5 0 1 0 10 11A8 8 0 0 1 11 3Zm7-1 1.2 3.8L22 7l-2.8 1.2L18 12l-1.2-3.8L14 7l2.8-1.2Z",
  "erte-guide": "M10 3 3 12l7 9m4-18 7 9-7 9M14 2l-5 11h6l-5 9",
};
const aliases: Record<string, string> = {
  ammo: "weapon", boss: "creature", npc: "character", other_npc: "character",
  material: "item", consumable: "item", incantation: "sorcery", skill: "ash_of_war",
};

export function entrySigil(kind: string): HTMLElement {
  const frame = document.createElement("span");
  frame.className = "entry-sigil";
  frame.setAttribute("aria-hidden", "true");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.55");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[aliases[kind] ?? kind] ?? paths.mechanic!);
  svg.append(path);
  frame.append(svg);
  return frame;
}
