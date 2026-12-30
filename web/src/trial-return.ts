import type { Attribute } from "./api/weapon-matrix";
import type { InvestmentDraft } from "./entry-detail/workshop-investment";

export interface WorkshopDraft {
  kind: "workshop";
  fields: string[];
  open: boolean;
  equipped: boolean;
  twoHanded: boolean;
  investment?: InvestmentDraft;
}

type TrialDraft = WorkshopDraft | { kind: "compare"; fields: ReadonlyMap<Attribute, string> };
interface Trial {
  source: string;
  destination: string;
  marker: number;
  signature: string;
  draft: TrialDraft;
  visited: boolean;
  returning: boolean;
  target?: number;
}

const trials = new WeakMap<object, Trial>();
let sequence = 0;

// Only the marker goes in history. A copied link or a new visit has no draft.
export function startTrial(owner: object, destination: string, signature: string, draft: TrialDraft) {
  const marker = ++sequence;
  history.replaceState({ ...history.state, loadoutReturn: marker }, "");
  trials.set(owner, {
    source: location.href, destination: new URL(destination, location.href).href,
    marker, signature, draft, visited: false, returning: false,
  });
}

export function observeTrial(owner: object) {
  const trip = trials.get(owner);
  if (!trip) return;
  if (!trip.returning && location.href === trip.destination
      && (!trip.visited || trip.target === history.state?.p10Navigation)) {
    trip.visited = true;
    trip.target = history.state?.p10Navigation;
  } else if (trip.visited && location.href === trip.source && history.state?.loadoutReturn === trip.marker) {
    trip.returning = true;
  } else trials.delete(owner);
}

export function discardTrial(owner: object) {
  trials.delete(owner);
}

export function takeTrial(owner: object, signature?: string) {
  const trip = trials.get(owner);
  if (!trip?.returning) return;
  trials.delete(owner);
  if (location.href === trip.source && history.state?.loadoutReturn === trip.marker
      && signature === trip.signature) return trip.draft;
}
