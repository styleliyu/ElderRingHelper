import { describe, expect, it } from "vitest";
import type { EvidenceItem } from "../api/types";
import { orderedEvidence, sourceGroup } from "./evidence-order";

const item = (id: string, extra: Partial<EvidenceItem> = {}): EvidenceItem => ({
  evidence_id: id, evidence_type: "stat", owner_entity_id: "er:weapon:1", source_refs: [], ...extra,
});

describe("evidence presentation", () => {
  it("groups sources, retains series neighbors and sorts upgrade numbers", () => {
    const two = item("two", { upgrade_level: 2, series_id: "series-a" });
    const ten = item("ten", { upgrade_level: 10, series_id: "series-a" });
    const other = item("other", { owner_entity_id: "er:weapon:2", series_id: "series-b" });
    const text = item("text", { evidence_type: "chunk", evidence_kind: "对话片段" });
    const unknown = item("unknown", { owner_entity_id: null });
    expect(orderedEvidence([unknown, ten, other, two, text]).map((x) => x.evidence_id)).toEqual(["text", "two", "ten", "other", "unknown"]);
    expect(sourceGroup(unknown)).toBe("未归属");
  });

  it("deduplicates exact records without erasing other sources or contexts", () => {
    const first = item("same", { text: "同文", upgrade_level: 0 });
    const crossSource = { ...first, source_refs: [{ source_id: "other" }] };
    const upgraded = { ...first, upgrade_level: 10 };
    expect(orderedEvidence([first, structuredClone(first), crossSource, upgraded])).toHaveLength(3);
  });

  it("never infers ownership from a mere related entity", () => {
    const unknown = item("unknown", { owner_entity_id: undefined, related_entities: [{ entity_id: "er:weapon:1", name_zh: "武器", role: "文本关联词条" }] });
    expect(sourceGroup(unknown)).toBe("未归属");
  });
});
