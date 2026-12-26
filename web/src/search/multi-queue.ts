interface Pending {
  id: string;
  signal: AbortSignal;
  metadata: boolean;
  start(): void;
}

const PARALLEL = 4;

// Keep one additional connection available for a library the reader opens or pages through.
export class DatasetRequestQueue {
  private readonly pending: Pending[] = [];
  private readonly interactive = new WeakSet<AbortSignal>();
  private active = 0;
  private selected?: string;

  focus(id?: string): void {
    this.selected = id;
    this.drain();
  }

  prioritize(signal: AbortSignal): void {
    this.interactive.add(signal);
  }

  run<T>(id: string, signal: AbortSignal, request: () => Promise<T>, metadata = false): Promise<T> {
    return new Promise<T>((resolve, reject) => {
      let started = false;
      let done = false;
      const finish = (): boolean => {
        if (done) return false;
        done = true;
        signal.removeEventListener("abort", cancel);
        if (started) this.active--;
        else {
          const index = this.pending.indexOf(job);
          if (index >= 0) this.pending.splice(index, 1);
        }
        // A replacement query aborts every group in one turn. Don't start stale siblings mid-abort.
        queueMicrotask(() => this.drain());
        return true;
      };
      const cancel = () => {
        if (finish()) reject(new DOMException("Cancelled", "AbortError"));
      };
      const job: Pending = {
        id, signal, metadata,
        start: async () => {
          started = true;
          this.active++;
          try {
            const value = await request();
            if (finish()) resolve(value);
          } catch (error) {
            if (finish()) reject(error);
          }
        },
      };
      if (signal.aborted) return cancel();
      signal.addEventListener("abort", cancel, { once: true });
      this.pending.push(job);
      this.drain();
    });
  }

  private drain(): void {
    while (this.active < PARALLEL + 1 && this.pending.length) {
      let index = this.pending.findIndex(job =>
        !job.metadata && (job.id === this.selected || this.interactive.has(job.signal)),
      );
      if (index < 0) {
        if (this.active >= PARALLEL) return;
        index = this.pending.findIndex(job => !job.metadata);
      }
      this.pending.splice(Math.max(index, 0), 1)[0]!.start();
    }
  }
}
