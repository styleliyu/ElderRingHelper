// Mention offsets include the catalog caption. Keep the same text nodes in the reading order.
export function foldRepeatedLines(body: HTMLElement, name: string) {
  const raw = body.textContent ?? "";
  const parts = raw.split(/\r?\n\r?\n/);
  if (parts.length < 2) return;
  const end = parts.at(-1) === name ? raw.lastIndexOf(name) : raw.length;
  const lead = parts[0]!;
  const repeated = lead && !lead.includes("\n") && parts.slice(1).some(part =>
    part.split(/\r?\n/).some(line => line === lead || line === lead + "。"));
  const start = repeated ? lead.length + raw.slice(lead.length).search(/[^\r\n]/) : 0;
  if (!raw.slice(start, end).trim()) return;
  const hide = (text: Text) => {
    const span = document.createElement("span");
    span.hidden = true;
    span.className = "description-repeat";
    text.replaceWith(span);
    span.append(text);
  };
  const first = body.firstChild, last = body.lastChild;
  if (last instanceof Text && end < raw.length) {
    const offset = last.length - (raw.length - end);
    if (offset >= 0) hide(last.splitText(last.data.slice(0, offset).trimEnd().length));
  }
  if (first instanceof Text && start > 0 && start <= first.length) {
    first.splitText(start);
    hide(first);
  }
  if (body.querySelector(".description-repeat")) body.dataset.itemTitle = name;
}
