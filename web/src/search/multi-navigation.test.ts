import { afterEach, describe, expect, it, vi } from "vitest";
import { button, createGroup, enableGroupNavigation, node, renderGroupPage } from "./multi-results";

function setup() {
  const root = node("section", "multi-results");
  const tabs = node("div", "multi-tabs");
  const source = node("select", "multi-source");
  const panels = node("div", "multi-groups");
  root.append(tabs, source, panels);
  document.body.append(root);
  const activated = vi.fn();
  const groups = ["first", "second"].map(id => {
    const section = node("section", "multi-group");
    section.dataset.datasetId = id;
    const title = node("h3", "", id);
    title.tabIndex = -1;
    const closed = node("details", "multi-related");
    const hidden = node("a", "result-link", "hidden");
    hidden.href = "#hidden";
    closed.append(node("summary", "", "related"), hidden);
    const link = node("a", "result-link", id);
    link.href = "#" + id;
    section.append(title, closed, link);
    panels.append(section);
    return { section, link };
  });
  const buttons = ["all", "first", "second"].map((name, i) => {
    const tab = button("multi-tab", name, () => {
      activated(name);
      groups.forEach(({ section }, j) => { section.hidden = i > 0 && j !== i - 1; });
      buttons.forEach((control, j) => control.setAttribute("aria-pressed", String(i === j)));
    });
    tab.setAttribute("aria-pressed", String(i === 0));
    tabs.append(tab);
    return tab;
  });
  const scroll = vi.fn();
  panels.scrollIntoView = scroll;
  enableGroupNavigation(tabs, panels);
  const key = (name: string, init?: KeyboardEventInit): KeyboardEvent => {
    const event = new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: name, ...init });
    document.activeElement?.dispatchEvent(event);
    return event;
  };
  buttons[0]!.focus();
  return { tabs, panels, groups, buttons, activated, key, scroll, source };
}

afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

it("uses the list of visible candidates for an appearance query and refuses a wholly foreign group", () => {
  const dataset = "echo-guide";
  const group = createGroup({ id: dataset, label: "回响", available: true }, vi.fn(), vi.fn());
  const cards = ["echo-guide", "other-guide"].map(owner => ({
    thumbnail: `/datasets/${dataset}/media/entry-images/icon/thumb/1.webp`, match: "strong" as const,
    entries: [{ id: `er:weapon:${owner}-sword`, name: "剑", type: "weapon" }],
  }));
  const render = () => renderGroupPage(group, {
    kind: "visual", data: { dataset_id: dataset, build_id: "test", cards },
  }, { page: 1, actions: () => node("button", ""), go: vi.fn(), findText: vi.fn() });
  expect(render()).toBe(1);
  expect(group.body.querySelector<HTMLElement>(".visual-grid")?.dataset.items).toBe("1");
  cards.shift();
  expect(render).toThrow();
  cards.shift();
  expect(render()).toBe(0);
});

describe("multi-library keyboard and scroll navigation", () => {
  it("moves between dataset buttons without activating them and leaves browser shortcuts alone", () => {
    const { buttons, key, activated } = setup();
    expect(key("ArrowLeft").defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(buttons[2]);
    key("ArrowRight");
    expect(document.activeElement).toBe(buttons[0]);
    key("End");
    expect(document.activeElement).toBe(buttons[2]);
    key("Home");
    expect(document.activeElement).toBe(buttons[0]);
    expect(key("ArrowRight", { altKey: true }).defaultPrevented).toBe(false);
    expect(document.activeElement).toBe(buttons[0]);
    expect(activated).not.toHaveBeenCalled();
  });

  it("opens the chosen dataset and focuses the first visible result, skipping hidden and collapsed links", () => {
    const { groups, buttons, key, activated } = setup();
    key("End");
    key("ArrowDown");
    expect(activated).toHaveBeenCalledWith("second");
    expect(document.activeElement).toBe(groups[1]!.link);
    key("Escape");
    expect(document.activeElement).toBe(buttons[2]);
    key("ArrowDown");
    expect(activated).toHaveBeenCalledOnce();
  });

  it("returns to the mobile picker but does not take Escape away from pagination inputs", () => {
    const { groups, tabs, key, source } = setup();
    tabs.style.display = "none";
    const input = node("input", "");
    groups[0]!.section.append(input);
    input.focus();
    expect(key("Escape").defaultPrevented).toBe(false);
    expect(document.activeElement).toBe(input);
    groups[0]!.link.focus();
    key("Escape");
    expect(document.activeElement).toBe(source);
  });

  it("realigns scrolled results below the sticky bar without jumping when the first group is already visible", () => {
    const { tabs, panels, buttons, scroll } = setup();
    vi.spyOn(tabs, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 64, 900, 52));
    const rect = vi.spyOn(panels, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 134, 900, 900));
    buttons[1]!.click();
    expect(scroll).not.toHaveBeenCalled();
    rect.mockReturnValue(new DOMRect(0, -880, 900, 1200));
    const count = node("span", "multi-tab__count", "6");
    buttons[2]!.append(count);
    count.click();
    expect(scroll).toHaveBeenCalledExactlyOnceWith({ block: "start", behavior: "instant" });
  });
});
