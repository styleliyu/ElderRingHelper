import { afterEach, describe, expect, it } from "vitest";
import type { DetailSection, EntryIdentity } from "../api/types";
import { setLocale } from "../i18n";
import { renderDetailSection } from "./registry";

const entry: EntryIdentity = {
  entity_id: "er:place:11", entity_type: "location", subcategory: "location", detail_kind: "location",
  name_zh: "试验地", name_en: "Trial Grounds", aliases: [], availability: "available", is_dlc: false,
};
const landmark = {
  data_uri: "data:image/png;base64,YQ==",
  alt: "试验地附近的原版游戏地图，红圈标示大地图地标",
  caption: "试验地 · 原版游戏地图。红圈为大地图地标；具体入口路线需结合地形。",
};
const pickup = {
  data_uri: "data:image/webp;base64,Yg==",
  alt: "样本附近的原版游戏地图，红圈标示物品位置",
  caption: "样本 · 原版游戏地图。红圈标示已核对的原版物品位置；触发条件未确认。",
};
const mount = (images: unknown[], changes: Partial<DetailSection> = {}) => {
  const shell = renderDetailSection({
    kind: "geography", context: { context: "shared" }, availability: "available",
    source_refs: [], data: { map_images: images }, ...changes,
  }, entry);
  document.body.append(shell);
  return shell;
};

function open(shell: HTMLElement, index = 0) {
  const trigger = shell.querySelectorAll<HTMLButtonElement>(".location-map__frame")[index]!;
  trigger.click();
  const dialog = shell.querySelector("dialog")!;
  const viewport = dialog.querySelector<HTMLElement>(".location-reference__viewport")!;
  Object.defineProperties(viewport, { clientWidth: { value: 256 }, clientHeight: { value: 180 } });
  const loaded = (image = dialog.querySelector("img")!) => {
    Object.defineProperties(image, { naturalWidth: { value: 512 }, naturalHeight: { value: 256 } });
    image.dispatchEvent(new Event("load"));
  };
  const action = (name: string) => dialog.querySelector<HTMLButtonElement>(`[data-action="${name}"]`)!;
  const key = (key: string) => dialog.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  return { trigger, dialog, viewport, loaded, action, key };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("map references in visible geography sections", () => {
  it("does not render restricted images or accept untrusted, malformed and oversized sources", () => {
    const blocked = mount([landmark], { availability: "restricted_by_profile" });
    expect(blocked.querySelector("img")).toBeNull();
    expect(blocked.textContent).not.toContain(landmark.caption);
    const bad = [
      "https://example.org/map.png", "file:///map.png", "javascript:alert(1)", "data:image/svg+xml;base64,YQ==",
      "data:image/png;base64,?", "data:image/webp;base64," + "A".repeat(2_000_000),
    ];
    const invalid = mount(bad.map(data_uri => ({ ...landmark, data_uri })));
    expect(invalid.querySelector(".location-map, dialog, .location-map__scope")).toBeNull();
  });

  it("retains captions and distinguishes landmarks and pickup references without applying nearby coordinates", () => {
    const unknown = { ...landmark, caption: "地图 · <img src=x> · 未核实", alt: "示意图" };
    const root = mount([], { availability: "partial", data: {
      map_images: [landmark, pickup], map_image: unknown, positions: [{ role: "pickup", map_layer: null }],
    } });
    expect(root.querySelectorAll(".location-map")).toHaveLength(3);
    expect(root.querySelectorAll(".location-map__pin")).toHaveLength(2);
    expect([...root.querySelectorAll("img")].map(image => image.alt)).toEqual([landmark.alt, pickup.alt, unknown.alt]);
    expect(root.textContent).toContain(landmark.caption);
    expect(root.textContent).toContain(pickup.caption);
    expect(root.textContent).toContain(unknown.caption);
    expect(root.textContent).toContain("无法据此确定楼层或到达路线");
    expect(root.querySelector("dialog")).toBeNull();
  });

  it("localizes known image wording without substituting an unrelated entry name or losing uncertainty", () => {
    setLocale("en", false);
    const root = mount([landmark, pickup]);
    expect(root.querySelector("img")?.alt).toContain("Trial Grounds");
    expect(root.textContent).toContain("Check the terrain for the entrance");
    const { dialog } = open(root, 1);
    expect(dialog.querySelector("img")?.alt).toContain("样本");
    expect(dialog.textContent).not.toContain("Trial Grounds");
    expect(dialog.textContent).toContain("Trigger conditions are unconfirmed");
    expect(dialog.textContent).toContain("Pickup");
  });

  it("keeps the approved Mod warning in the viewer and does not pin conflicting image descriptions", () => {
    const root = mount([], {
      data: { coverage_note: "原版位置仅供参考，实际放置可能不同。", map_image: { ...landmark, alt: pickup.alt } },
      source_refs: [{ source_id: "convergence:fixture" }],
    });
    const { dialog, trigger } = open(root);
    expect(dialog.textContent).toContain("原版位置仅供参考，实际放置可能不同。");
    expect(root.querySelector(".location-map__pin")).toBeNull();
    expect(dialog.querySelector('[data-action="next"]')).toBeNull();
    dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
    expect(dialog.isConnected).toBe(false);
    expect(document.activeElement).toBe(trigger);
  });

  it("shows the original size, clamps panning and fits a rectangular image after reset", () => {
    const { viewport, loaded, action, key, dialog } = open(mount([landmark]));
    const plane = dialog.querySelector<HTMLElement>(".location-reference__plane")!;
    expect(action("zoom-in").disabled).toBe(true);
    loaded();
    expect(plane.style.width).toBe("256px");
    expect(plane.style.height).toBe("128px");
    expect(dialog.querySelector("output")?.textContent).toBe("50%");
    action("original").click();
    expect(plane.style.width).toBe("512px");
    key("ArrowLeft");
    expect(plane.style.transform).toContain("48px");
    for (let step = 0; step < 12; step++) key("ArrowRight");
    expect(plane.style.transform).toContain("-128px");
    viewport.dispatchEvent(new WheelEvent("wheel", { deltaY: -20, clientX: 0, clientY: 0 }));
    expect(dialog.querySelector("output")?.textContent).toBe("120%");
    action("reset").click();
    expect(plane.style.transform).toContain("translate(0px, 0px)");
    expect(dialog.querySelector("output")?.textContent).toBe("50%");
    key("1");
    action("zoom-in").click();
    expect(dialog.querySelector("output")?.textContent).toBe("125%");
    action("zoom-out").click();
    expect(dialog.querySelector("output")?.textContent).toBe("100%");
  });

  it("handles one-finger drag, two-finger zoom and a cancelled gesture", () => {
    const { viewport, loaded, key, dialog } = open(mount([landmark]));
    const pointer = (event: string, id: number, x: number) =>
      viewport.dispatchEvent(new PointerEvent(event, { clientX: x, pointerId: id, button: 0 }));
    loaded();
    key("1");
    pointer("pointerdown", 1, 10);
    pointer("pointermove", 1, 40);
    expect(viewport.dispatchEvent(new Event("touchmove", { cancelable: true }))).toBe(false);
    const plane = dialog.querySelector<HTMLElement>(".location-reference__plane")!;
    expect(plane.style.transform).toContain("30px");
    pointer("pointerdown", 2, 80);
    pointer("pointermove", 2, 120);
    expect(dialog.querySelector("output")?.textContent).toBe("200%");
    pointer("pointercancel", 2, 120);
    pointer("pointerup", 1, 40);
    const previous = plane.style.transform;
    pointer("pointermove", 2, 90);
    expect(plane.style.transform).toBe(previous);
  });

  it("resets between images, ignores late loads and restores focus to the invoking thumbnail on Escape", () => {
    const { trigger, loaded, dialog, action, key, viewport } = open(mount([landmark, pickup]), 1);
    expect(document.activeElement).toBe(action("close"));
    const stale = dialog.querySelector("img")!;
    expect(stale.getAttribute("src")).toBe(pickup.data_uri);
    key("PageUp");
    loaded(stale);
    expect(action("original").disabled).toBe(true);
    expect(dialog.querySelector("img")?.alt).toBe(landmark.alt);
    loaded();
    key("1");
    action("zoom-in").focus();
    key("PageDown");
    expect(document.activeElement).toBe(viewport);
    loaded();
    expect(dialog.querySelector("output")?.textContent).toBe("50%");
    expect(dialog.textContent).toContain(pickup.caption);
    expect(dialog.querySelector(".location-reference__count")?.textContent).toBe("2 / 2");
    expect(key("Escape")).toBe(false);
    expect(dialog.isConnected).toBe(false);
    expect(document.activeElement).toBe(trigger);
  });

  it("leaves scrolling keys to the caption when it has keyboard focus", () => {
    const { dialog, loaded, key } = open(mount([landmark, pickup]));
    loaded();
    const notes = dialog.querySelector(".location-reference__notes")!;
    for (const key of ["ArrowDown", "ArrowUp", "PageDown", "PageUp"]) {
      expect(notes.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }))).toBe(true);
    }
    expect(dialog.querySelector(".location-reference__count")?.textContent).toBe("1 / 2");
    expect(key("PageDown")).toBe(false);
    expect(dialog.querySelector(".location-reference__count")?.textContent).toBe("2 / 2");
  });

  it("keeps a broken map's caption and allows switching to another approved image", () => {
    const root = mount([pickup, landmark]);
    const { dialog, loaded, action } = open(root);
    dialog.querySelector("img")!.dispatchEvent(new Event("error"));
    expect(dialog.textContent).toContain("地图暂时无法显示");
    expect(dialog.textContent).toContain(pickup.caption);
    action("next").click();
    loaded();
    expect(dialog.textContent).not.toContain("地图暂时无法显示");
    action("close").click();
    root.querySelector("img")!.dispatchEvent(new Event("error"));
    expect(root.querySelector<HTMLButtonElement>(".location-map__frame")?.disabled).toBe(true);
    expect(root.textContent).toContain(pickup.caption);
  });
});
