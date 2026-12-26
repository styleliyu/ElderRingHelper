import { displayEntryNames } from "./i18n";

export function readableEntryText(text?: string | null, id?: string): string {
  const label = text?.trim() ?? "";
  if (!label || /^er:[a-z][\w.-]*:\S+$/iu.test(label)) return "";
  if (label === id && /[:_./-]/u.test(label)) return "";
  return label;
}

export function entryLabel(id: string, zh?: string | null, en?: string | null, fallback?: string): string {
  const local = readableEntryText(zh, id);
  const english = readableEntryText(en, id);
  return local || english ? displayEntryNames(local, english).primary
    : readableEntryText(fallback, id) || displayEntryNames(null, null).primary;
}
