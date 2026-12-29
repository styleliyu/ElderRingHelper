import { expect, it, onTestFinished, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { SkillRecord } from "../api/types";
import { mountShieldAshes } from "./shield-ashes";

const id = "er:weapon:30030000";
const source = { source_id: "local_regulation", kind: "fact" as const, game_version: "1.17.1",
  revision: "sha256:" + "a".repeat(64) };
const ash = { id: "er:gem:300", skill_id: "er:skill:3" };
const base: SkillRecord = {
  entity_id: "er:skill:1", canonical_target: "er:skill:1", name_zh: "盾击", classification: "shared",
  binding_kind: "built_in", is_primary: true, is_default: true, slot_role: "default_active", is_replaceable: true,
  resolution_status: "resolved", source_refs: [source], linked_weapons: [], reference_values: [],
};

function shield(level: number) {
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  Object.assign(detail.entry, { entity_id: id, entity_type: "shield", detail_kind: "shield" });
  const context = { context: "shared" as const, game_version: source.game_version, affinity: "standard", upgrade_level: level };
  detail.sections = [{
    kind: "weapon", context, availability: "available", source_refs: [source],
    data: { detail_kind: "shield", equipment_type: "shield",
      stats: [{ ...context, projection_version: "p10-equipment-v1", source_refs: [source] }] },
  }, {
    kind: "skill", context, availability: "available", source_refs: [source],
    data: { records: [base], active_slot: {
      capacity: 1, state: "resolved", active_source: "default", is_replaceable: true, default_skill: base, active_skill: base,
      compatible_candidates: [{ ...base, entity_id: ash.skill_id, canonical_target: ash.skill_id, name_zh: "格挡",
        binding_kind: "ash_compatible", slot_role: "compatible_candidate", is_default: false, is_primary: false }],
    } },
  }];
  const response = { ...context, dataset_id: "eldenring", build_id: detail.build_id, entity_id: id,
    source_revision: source.revision, skill_id: base.entity_id, ashes: [ash] };
  return { detail, response };
}

it("连续强化时保留盾牌战灰行，核对完毕前禁止带入配装并忽略迟到的旧结果", async () => {
  const panel = document.createElement("div");
  panel.innerHTML = '<span class="workshop-ash"></span><div class="stat-toolbar"></div>';
  document.body.append(panel);
  const abort = new AbortController();
  onTestFinished(() => { abort.abort(); panel.remove(); });
  const api = new ApiClient();
  vi.spyOn(api, "localReader").mockReturnValue(api);
  const { detail, response } = shield(0);
  let finish!: (result: unknown) => void;
  const delayed = new Promise(resolve => { finish = resolve; });
  const read = vi.spyOn(api, "shieldAshes").mockResolvedValueOnce(response)
    .mockReturnValueOnce(delayed).mockResolvedValueOnce(shield(2).response);
  const controller = mountShieldAshes(panel, { api, detail, signal: abort.signal, linksAvailable: Promise.resolve(true) });
  await vi.waitFor(() => expect(controller.read()?.level).toBe(0));
  const area = panel.querySelector<HTMLElement>(".shield-ashes")!;
  area.querySelector<HTMLButtonElement>('.ash-option[value="er:gem:300"]')!.click();
  const resume = controller.suspend();
  expect(area.inert).toBe(true);
  expect(controller.read()).toBeUndefined();
  expect(controller.share()).toBeUndefined();
  const first = controller.update(shield(1).detail);
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  expect(area.isConnected).toBe(true);
  expect(area.querySelector("summary")?.textContent).toBe("格挡");
  expect(panel.querySelector(".workshop-ash")?.textContent).toBe("格挡");
  controller.suspend();
  await controller.update(shield(2).detail);
  resume();
  finish({ ...shield(1).response, ashes: [] });
  await first;
  expect(read).toHaveBeenCalledTimes(3);
  expect(read.mock.calls[1]?.[3]?.aborted).toBe(true);
  expect(area.inert).toBe(false);
  expect(area.hasAttribute("aria-busy")).toBe(false);
  expect(controller.read()).toMatchObject({ level: 2, ash: ash.id });
  expect(area.querySelector("summary")?.textContent).toBe("格挡");
  await controller.update({ ...detail, build_id: "wrong" });
  expect(area.isConnected).toBe(false);
  expect(controller.read()).toBeUndefined();
  expect(panel.querySelector(".workshop-ash")?.textContent).toBe("");
});
