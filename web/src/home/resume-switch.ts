import { button, element } from "../dom";
import { t } from "../i18n";

export function resumeSwitch(home: HTMLElement, signal: AbortSignal) {
  const menu = element("div", "home-resume-switch");
  menu.role = "group";
  menu.ariaLabel = t("继续浏览", "Resume");
  let wanted = history.state?.homeResume;
  let previous: HTMLElement[] = [];

  function refresh() {
    const panels = [...home.querySelectorAll<HTMLElement>(":scope > [data-resume]:not([hidden])")];
    if (panels.length === previous.length && panels.every((p, i) => previous[i] === p)) return;
    previous = panels;
    const current = panels.find(p => p.contains(document.activeElement))
      ?? panels.find(p => p.dataset.resume === wanted) ?? panels[0];
    menu.remove();
    menu.replaceChildren();
    if (!current) return;

    const choose = (panel: HTMLElement) => {
      for (const p of panels) p.toggleAttribute("inert", p !== panel);
      for (const tab of menu.querySelectorAll("button")) tab.ariaPressed = String(tab.value === panel.dataset.resume);
      if (panels.length > 1) panel.querySelector(".wiki-home__line")?.prepend(menu);
    };
    for (const panel of panels) {
      const label = panel.querySelector("h2")!.textContent!;
      panel.ariaLabel = label;
      const tab = button(label, () => {
        if (tab.ariaPressed === "true") return;
        wanted = tab.value;
        history.replaceState({ ...history.state, homeResume: wanted }, "");
        choose(panel);
        tab.focus({ preventScroll: true });
      });
      tab.value = panel.dataset.resume!;
      menu.append(tab);
    }
    choose(current);
  }
  home.addEventListener("resume-empty", refresh, { signal });
  return refresh;
}
