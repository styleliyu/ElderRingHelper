import type { QuestlineData } from "../api/types";
import { emptyProgress, validProgress, type Progress } from "./state";

export const PREFIX = "elden-rag:quest-player:v1:";
export interface ProgressContext { profile: string; quest: string; version: string | null; fingerprint: string; slot: string; dataset?: string }
export class ProgressStore {
  state = emptyProgress();
  message = "";
  blocked = false;
  temporary = false;
  readonly key: string;
  private raw: string | null = null;
  private history: Progress[] = [];
  private storage: Storage | null = null;
  constructor(readonly context: ProgressContext, private quest: QuestlineData, storage: () => Storage = () => window.localStorage) {
    const namespace = context.dataset && context.dataset !== "eldenring" ? `${PREFIX}${context.dataset}:` : PREFIX;
    this.key = namespace + JSON.stringify([context.profile, context.quest, context.slot, context.version]);
    if (!context.version || !context.fingerprint) { this.temporary = true; this.message = "资料版本无法确认，本次使用临时进度。"; return; }
    try {
      this.storage = storage();
      this.raw = this.storage.getItem(this.key);
      if (this.raw !== null) {
        if (this.raw.length > 262144) throw new Error("invalid record");
        const saved = JSON.parse(this.raw);
        if (saved.schema_version !== 1 || JSON.stringify(saved.context) !== JSON.stringify(context) || !validProgress(saved.progress, quest)) {
          this.blocked = true; this.message = "保存记录与当前资料不一致，请复核后重置当前记录；原记录未覆盖。";
        } else this.state = saved.progress;
      } else {
        for (let i = 0; i < this.storage.length; i++) {
          const key = this.storage.key(i);
          if (!key?.startsWith(namespace)) continue;
          try {
            const parts = JSON.parse(key.slice(namespace.length));
            if (parts[0] === context.profile && parts[1] === context.quest && parts[2] === context.slot && parts[3] !== context.version) {
              this.message = "发现其他资料版本的进度。请对照复核后重新记录；旧记录保留，未自动迁移。";
              break;
            }
          } catch { /* Foreign malformed keys are left untouched. */ }
        }
      }
    } catch {
      if (this.raw !== null) { this.blocked = true; this.message = "当前保存记录无法读取，请复核后重置；原记录未覆盖。"; }
      else { this.temporary = true; this.storage = null; this.message = "浏览器存储不可用，本次进度仅在页面内保留。"; }
    }
  }
  get canUndo(): boolean { return this.history.length > 0 && !this.blocked; }
  update(change: (state: Progress) => void): void {
    if (this.blocked) return;
    const next = structuredClone(this.state); change(next);
    if (!validProgress(next, this.quest) || JSON.stringify(next) === JSON.stringify(this.state)) return;
    if (!this.save(next)) return;
    this.history.push(structuredClone(this.state)); this.history = this.history.slice(-30);
    this.state = next;
  }
  undo(): void {
    const previous = this.history.at(-1);
    if (!previous || this.blocked || !this.save(previous)) return;
    this.history.pop(); this.state = previous;
  }
  private save(state: Progress): boolean {
    if (!this.storage) return true;
    try {
      if (this.storage.getItem(this.key) !== this.raw) {
        this.blocked = true; this.message = "其他页面已更改此进度，请刷新复核；本页未覆盖记录。"; return false;
      }
      const raw = JSON.stringify({ schema_version: 1, context: this.context, progress: state });
      this.storage.setItem(this.key, raw); this.raw = raw;
    } catch {
      this.storage = null; this.temporary = true;
      this.message = "保存失败，原记录保留；本次改动暂存在页面内，刷新后可能丢失。";
    }
    return true;
  }
  reset(): void {
    try { this.storage?.removeItem(this.key); this.raw = null; }
    catch { this.storage = null; this.temporary = true; }
    this.state = emptyProgress(); this.history = []; this.blocked = false;
    this.message = this.temporary ? "已重置本页临时进度；浏览器原记录可能仍需复核。" : "已重置当前支线、记录槽与资料版本；其他记录保留。";
  }
}
