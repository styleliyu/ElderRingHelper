import { expect, it, vi } from "vitest";
import { weaponWorkshop } from "./weapon-workshop";

it("只在玩家主动展开且首组数值超出屏幕时定位到配置", async () => {
  const section = document.createElement("section");
  section.innerHTML = '<header class="detail-section__header"></header><div class="mechanic-group"></div>';
  const { panel, confirm } = weaponWorkshop(section, {
    levels: [0, 1], level: 0, affinities: ["standard", "heavy"], affinity: "standard",
    variant: null, reference: null, refreshStatus: document.createElement("p"), change: vi.fn(),
  });
  const summary = panel!.querySelector("summary")!;
  const stats = section.querySelector(".mechanic-group")!;
  const scroll = panel!.scrollIntoView = vi.fn();
  const tick = () => new Promise<void>(resolve => requestAnimationFrame(() => resolve()));
  stats.getBoundingClientRect = () => new DOMRect(0, window.innerHeight, 10, 20);
  panel!.open = true;
  await tick();
  expect(scroll).not.toHaveBeenCalled();
  summary.click();
  summary.click();
  await tick();
  expect(scroll).toHaveBeenCalledTimes(1);
  stats.getBoundingClientRect = () => new DOMRect(0, 10, 10, 20);
  summary.click();
  summary.click();
  await tick();
  expect(scroll).toHaveBeenCalledTimes(1);
  confirm("heavy", 1, undefined);
  expect(summary.querySelector('[aria-live="polite"]')?.textContent).toBe("厚重 +1");
});
