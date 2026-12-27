import { describe, expect, it, vi } from "vitest";
import { fixtureRelations } from "../api/fixtures";
import { createRelationGraph } from "./relation-graph";

function star(count: number) {
  const source = fixtureRelations("er:character:ranni");
  const center = source.center;
  const others = Array.from({ length: count }, (_, index) => ({
    ...source.nodes[1]!, entity_id: "demo:character:" + index, name_zh: "很长的测试人物名称" + index,
  }));
  const edges = others.map(node => ({
    ...source.edges[0]!, relationship_id: "line-" + node.entity_id, target_entity_id: node.entity_id,
    path: [center.entity_id, node.entity_id],
  }));
  return { center, nodes: [center, ...others], edges, build: source.build_id, pageSize: 3 };
}

describe("SVG star layout", () => {
  it.each([[267, 7], [334, 9], [680, 14], [1022, 7]])("keeps all labels separated at %i px with %i neighbors", (width, n) => {
    const height = Math.max(320, Math.ceil(n / 2) * 80 + 88);
    const canvas = document.createElement("div");
    Object.defineProperties(canvas, { clientWidth: { value: width }, clientHeight: { value: height } });
    const view = createRelationGraph(canvas, star(n), vi.fn(), vi.fn());
    const cards = [...canvas.querySelectorAll("[data-star-node]")].map(node => {
      const coords = node.getAttribute("transform")!.slice("translate(".length, -1).split(" ");
      const rect = node.querySelector("rect")!;
      return { x: Number(coords[0]), y: Number(coords[1]),
        w: Number(rect.getAttribute("width")) / 2, h: Number(rect.getAttribute("height")) / 2 };
    });
    expect(cards).toHaveLength(n + 1);
    expect(canvas.querySelectorAll("[data-star-edge]")).toHaveLength(n);
    for (const card of cards) {
      expect(Math.abs(card.x) + card.w).toBeLessThan(width / 2);
      expect(Math.abs(card.y) + card.h).toBeLessThan(height / 2);
      for (const other of cards) {
        if (other === card) continue;
        const gapX = Math.abs(card.x - other.x) - card.w - other.w;
        const gapY = Math.abs(card.y - other.y) - card.h - other.h;
        expect(Math.max(gapX, gapY)).toBeGreaterThan(2);
      }
    }
    view.destroy();
    expect(canvas.childElementCount).toBe(0);
  });
});
