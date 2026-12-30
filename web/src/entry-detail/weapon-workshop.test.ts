import { expect, it, vi } from "vitest";
import { weaponWorkshop } from "./weapon-workshop";

it("刷新失败紧跟本次调整行，折叠配置后仍可读", async () => {
  const section = document.createElement("section");
  section.innerHTML = '<header class="detail-section__header"></header>';
  document.body.append(section);
  try {
    const status = document.createElement("p");
    const { panel, placeStatus } = weaponWorkshop(section, {
      levels: [0, 1], level: 0, affinities: ["standard", "heavy"], affinity: "standard",
      variant: null, reference: null, refreshStatus: status, change: () => {
        placeStatus();
        status.textContent = "本次未生效";
      },
    });
    panel!.open = true;
    const upgrade = section.querySelector(".weapon-upgrade-selector")!;
    const plus = upgrade.querySelector<HTMLButtonElement>('button[aria-label="提高强化等级"]')!;
    plus.focus();
    plus.click();
    expect(upgrade.nextElementSibling).toBe(status);
    const choice = section.querySelector<HTMLInputElement>('input[value="heavy"]')!;
    choice.focus();
    choice.click();
    expect(choice.closest(".stat-toolbar__field")?.nextElementSibling).toBe(status);
    const outside = document.createElement("button");
    panel!.append(outside);
    outside.focus();
    placeStatus();
    expect(panel!.querySelector(":scope > summary")?.nextElementSibling).toBe(status);
    panel!.open = false;
    await vi.waitFor(() => expect(panel!.nextElementSibling).toBe(status));
    expect(status.textContent).toBe("本次未生效");
  } finally {
    section.remove();
  }
});

it("只在玩家主动展开且首组数值超出屏幕时定位到配置", async () => {
  const section = document.createElement("section");
  const write = vi.fn();
  section.innerHTML = '<header class="detail-section__header"></header><div class="mechanic-group"></div>';
  const { panel, confirm } = weaponWorkshop(section, {
    levels: [0, 1], level: 0, affinities: ["standard", "heavy"], affinity: "standard",
    views: { write, read: () => undefined },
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
  expect(write).toHaveBeenLastCalledWith("workshop", false);
  summary.click();
  expect(write).toHaveBeenLastCalledWith("workshop", true);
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
