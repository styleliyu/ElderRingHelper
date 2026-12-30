import { expect, it, vi } from "vitest";
import { deferWhilePressed } from "./dom";

it.each([250, -120, 1000])("protects the pressed summary without returning to an offscreen control at %s", top => {
  const section = document.createElement("section");
  section.className = "detail-section";
  section.style.scrollMarginTop = "110px";
  section.innerHTML = "<details><summary>配装</summary></details>";
  document.body.append(section);
  const trigger = section.querySelector("summary")!;
  const controller = new AbortController();
  const { layout } = deferWhilePressed(section, controller.signal);
  const move = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const box = vi.spyOn(trigger, "getBoundingClientRect").mockReturnValue(new DOMRect(0, top, 160, 40));
  try {
    trigger.focus();
    trigger.dispatchEvent(new PointerEvent("pointerdown", { isPrimary: true, bubbles: true }));
    const render = vi.fn(() => box.mockReturnValue(new DOMRect(0, top + 150, 160, 40)));
    layout(render);
    expect(render).not.toHaveBeenCalled();
    trigger.click();
    expect(render).toHaveBeenCalledOnce();
    if (top === 250) expect(move).toHaveBeenCalledWith({ top: 150, behavior: "instant" });
    else expect(move).not.toHaveBeenCalled();
    controller.abort();
    layout(render);
    expect(render).toHaveBeenCalledOnce();
  } finally {
    controller.abort();
    section.remove();
  }
});
