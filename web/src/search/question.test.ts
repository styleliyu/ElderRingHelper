import { afterEach, describe, expect, it } from "vitest";

import type { PlayerSearchResponse } from "../api/types";
import { setLocale } from "../i18n";
import { prepareSearchPresentation } from "./question";

function response(conditions: PlayerSearchResponse["query_conditions"]): PlayerSearchResponse {
  return {
    schema_version: "test", build_id: "test", groups: [], status: "no_results", total: 0, weak_results: [],
    query_conditions: conditions,
  };
}

afterEach(() => setLocale("zh", false));

describe("automatic condition messages", () => {
  it("only offers direct acquisition reading for an actionable result on this page", () => {
    const data = response({ question: { kind: "subject", subjects: ["Moonveil"], goals: ["detail", "acquisition"] } });
    const row = {
      group_id: "weapon", entity_id: "er:weapon:9060000", entity_type: "weapon", display_name: "Moonveil",
      intent_section: "acquisition" as const, hit_channels: ["exact"],
    };
    data.groups = [{ name: "weapon", total: 1, results: [row] }];
    expect(prepareSearchPresentation(data).notice).toContain("详情和获取方式");
    setLocale("en", false);
    expect(prepareSearchPresentation(data).notice).toContain("details and ways to obtain");
    row.hit_channels = ["fuzzy"];
    expect(prepareSearchPresentation(data).notice).toContain("No direct acquisition links");
    setLocale("zh", false);
    expect(prepareSearchPresentation(data).notice).toContain("暂无可直达的获取记录");
  });

  it("filters internal diagnostics without changing an applied condition, its undo id or the cached response", () => {
    const data = response({
      applied: [{ id: "stat:strength", label: "requirements.strength ≤ 20", label_en: "requirements.strength ≤ 20" }],
      issues: ["score=0.721 via bm25"], issues_en: ["Model index: text_encoder"],
      notices: ["重量不详的条目已排除。"], notices_en: ["Entries without a known weight are excluded."],
      interpretation: "traceback /private/data", interpretation_en: "traceback /private/data",
      choices: [{ id: "invalid", label: "internal_implementation" }, { id: "and", label: "同时满足" }],
    });
    const cached = JSON.stringify(data);
    const first = prepareSearchPresentation(data).conditions!;
    expect(first.applied?.[0]).toMatchObject({ id: "stat:strength", label: "力量需求 ≤ 20" });
    expect(first.issues?.[0]).toContain("调整条件");
    expect(first.notices).toEqual(["重量不详的条目已排除。"]);
    expect(first.interpretation).toBeUndefined();
    expect(first.choices).toMatchObject([{ id: "and", label: "同时满足" }]);
    setLocale("en", false);
    const second = prepareSearchPresentation(data).conditions!;
    expect(second.issues_en?.[0]).toContain("Adjust");
    expect(second.applied?.[0]?.label_en).toBe("Strength Req ≤ 20");
    expect(second.notices_en).toEqual(["Entries without a known weight are excluded."]);
    expect(JSON.stringify(data)).toEqual(cached);
  });

  it("removes the matching translation pair only and keeps other actionable guidance", () => {
    const message = "请补充名称。";
    const message_en = "Which item?";
    const data = response({
      question: { kind: "clarify", subjects: [], goals: [], message, message_en },
      issues: [message, "仅核对 +25。"], issues_en: ["Which item do you mean?", "Checking +25 only."],
      notices: ["仅限 PvP。", message], notices_en: ["PvP only.", message_en],
    });
    setLocale("en", false);
    const { conditions, prompt } = prepareSearchPresentation(data);
    expect(prompt?.message).toBe(message_en);
    expect(conditions?.issues).toEqual(["仅核对 +25。"]);
    expect(conditions?.issues_en).toEqual(["Checking +25 only."]);
    expect(conditions?.notices_en).toEqual(["PvP only."]);
    expect(conditions?.notices).toEqual(["仅限 PvP。"]);
  });

  it("does not echo a raw model exception in an unsupported question prompt", () => {
    const message = "ValueError: invalid candidate_id /private/model";
    const { prompt, conditions } = prepareSearchPresentation(response({
      question: { kind: "unsupported", subjects: [], goals: [], message },
      issues: [message, "可按重量搜索。"],
    }));
    expect(prompt?.message).toContain("改用原句");
    expect(conditions?.issues).toEqual(["可按重量搜索。"]);
  });
});
