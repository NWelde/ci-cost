// Caches a produced value, not the eventual comparison built from it:
// sampling is the slow, rate-limited part, and the pricing replay is
// microseconds, so caching only the profile means a catalog change takes
// effect immediately instead of waiting out a TTL. See github.ts.

export const DEFAULT_TTL_MS = 15 * 60 * 1000;
export const DEFAULT_MAX_ENTRIES = 200;

export interface TtlLruCacheOptions {
  ttlMs?: number;
  maxEntries?: number;
}

interface CacheEntry<V> {
  value: V;
  expiresAt: number;
}

export class TtlLruCache<V> {
  private readonly ttlMs: number;
  private readonly maxEntries: number;
  private readonly entries = new Map<string, CacheEntry<V>>();
  // Tracks calls still in flight so two callers for the same key produce one
  // sample instead of two. Deliberately separate from `entries` and not
  // itself LRU-bounded: it only ever holds keys currently being produced,
  // which clears itself as each one settles.
  private readonly pending = new Map<string, Promise<V>>();

  constructor(options: TtlLruCacheOptions = {}) {
    this.ttlMs = options.ttlMs ?? DEFAULT_TTL_MS;
    this.maxEntries = options.maxEntries ?? DEFAULT_MAX_ENTRIES;
  }

  async wrap(key: string, produce: () => Promise<V>): Promise<V> {
    const cached = this.entries.get(key);
    if (cached !== undefined && cached.expiresAt > Date.now()) {
      // Re-inserting moves the key to the end of the Map's iteration order,
      // which is what makes it "most recently used" for eviction purposes.
      this.entries.delete(key);
      this.entries.set(key, cached);
      return cached.value;
    }

    const inFlight = this.pending.get(key);
    if (inFlight !== undefined) {
      return inFlight;
    }

    const promise = produce();
    this.pending.set(key, promise);

    try {
      const value = await promise;
      this.store(key, value);
      return value;
    } finally {
      // Cleared on both success and failure: a failed produce must not
      // poison later callers into joining a rejection that already happened.
      this.pending.delete(key);
    }
  }

  private store(key: string, value: V): void {
    if (!this.entries.has(key) && this.entries.size >= this.maxEntries) {
      const oldestKey = this.entries.keys().next().value;
      if (oldestKey !== undefined) {
        this.entries.delete(oldestKey);
      }
    }
    this.entries.delete(key);
    this.entries.set(key, { value, expiresAt: Date.now() + this.ttlMs });
  }
}
