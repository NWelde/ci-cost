// TTL + LRU cache with in-flight dedupe, per plan/02-github-sampler.md.
// Caches only the sampled UsageProfile, never the priced comparison — the
// GitHub sample is the slow, rate-limited part; pricing a cached profile
// against a catalog is microseconds, so a catalog change takes effect
// immediately instead of waiting out a TTL.

interface Entry<V> {
  value: V;
  expiresAt: number;
}

export class TtlLruCache<V> {
  private readonly ttlMs: number;
  private readonly maxEntries: number;
  private readonly entries = new Map<string, Entry<V>>();
  private readonly inFlight = new Map<string, Promise<V>>();

  constructor(opts: { ttlMs: number; maxEntries: number }) {
    this.ttlMs = opts.ttlMs;
    this.maxEntries = opts.maxEntries;
  }

  async wrap(key: string, produce: () => Promise<V>): Promise<V> {
    const cached = this.entries.get(key);
    if (cached) {
      if (cached.expiresAt > Date.now()) {
        // Re-insert to move this key to the end (most-recently-used).
        this.entries.delete(key);
        this.entries.set(key, cached);
        return cached.value;
      }
      this.entries.delete(key);
    }

    const inFlight = this.inFlight.get(key);
    if (inFlight) {
      return inFlight;
    }

    const promise = produce()
      .then((value) => {
        this.set(key, value);
        return value;
      })
      .finally(() => {
        this.inFlight.delete(key);
      });
    this.inFlight.set(key, promise);
    return promise;
  }

  private set(key: string, value: V): void {
    this.entries.set(key, { value, expiresAt: Date.now() + this.ttlMs });
    while (this.entries.size > this.maxEntries) {
      const oldestKey = this.entries.keys().next().value;
      if (oldestKey === undefined) break;
      this.entries.delete(oldestKey);
    }
  }
}
