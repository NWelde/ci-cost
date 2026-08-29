// Tests for packages/server/src/cache.ts — a TTL + LRU cache with in-flight
// dedupe, per plan/02-github-sampler.md's "cache.ts" section: 15-minute
// TTL, 200 entries max, keyed `owner/repo@windowDays`, wrapping the
// (slow, rate-limited) GitHub sample so a catalog change still takes
// effect immediately (only the profile is cached, never the priced
// comparison — but that's resolvers.ts's concern, not this module's).
//
// This module does not exist yet. Running this file today must fail with
// a "Cannot find module '../src/cache.js'" style error, not a bug in this
// test file.
//
// Chosen public contract (implementation MUST match this):
//   export class TtlLruCache<V> {
//     constructor(opts: { ttlMs: number; maxEntries: number });
//     wrap(key: string, produce: () => Promise<V>): Promise<V>;
//   }
//
// `wrap` is the sole entry point exercised here:
// - a cache hit within the TTL returns the cached value without calling
//   `produce` again;
// - after the TTL elapses, the next `wrap` call for that key calls
//   `produce` again;
// - two concurrent `wrap` calls for the same key, while `produce` is still
//   pending, share the same in-flight promise — `produce` is called
//   exactly once (this is the most important behavior: the Done-when list
//   for the task that introduces this file says "Two concurrent calls for
//   the same key produce one set of HTTP requests");
// - a rejected `produce` is not cached — the key is retried on the next
//   `wrap` call, so one failed sample doesn't poison every request for the
//   next 15 minutes;
// - past `maxEntries`, the least-recently-used entry is evicted, where a
//   successful `wrap` resolution counts as a "use" that refreshes recency.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TtlLruCache } from "../src/cache.js";

describe("TtlLruCache — TTL behavior", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("returns the cached value on a hit within the TTL, without calling produce again", async () => {
    const cache = new TtlLruCache<number>({ ttlMs: 15 * 60 * 1000, maxEntries: 200 });
    const produce = vi.fn().mockResolvedValue(42);

    const first = await cache.wrap("acme/widgets@30", produce);
    vi.advanceTimersByTime(60 * 1000);
    const second = await cache.wrap("acme/widgets@30", produce);

    expect(first).toBe(42);
    expect(second).toBe(42);
    expect(produce).toHaveBeenCalledTimes(1);
  });

  it("calls produce again once the TTL has elapsed", async () => {
    const cache = new TtlLruCache<number>({ ttlMs: 1000, maxEntries: 200 });
    const produce = vi.fn().mockResolvedValueOnce(1).mockResolvedValueOnce(2);

    const first = await cache.wrap("acme/widgets@30", produce);
    vi.advanceTimersByTime(1001);
    const second = await cache.wrap("acme/widgets@30", produce);

    expect(first).toBe(1);
    expect(second).toBe(2);
    expect(produce).toHaveBeenCalledTimes(2);
  });

  it("treats different keys independently", async () => {
    const cache = new TtlLruCache<number>({ ttlMs: 1000, maxEntries: 200 });
    const produceA = vi.fn().mockResolvedValue(1);
    const produceB = vi.fn().mockResolvedValue(2);

    await cache.wrap("acme/a@30", produceA);
    await cache.wrap("acme/b@30", produceB);
    await cache.wrap("acme/a@30", produceA);

    expect(produceA).toHaveBeenCalledTimes(1);
    expect(produceB).toHaveBeenCalledTimes(1);
  });
});

describe("TtlLruCache — in-flight dedupe", () => {
  it("calls produce exactly once for two concurrent wrap calls on the same key", async () => {
    const cache = new TtlLruCache<number>({ ttlMs: 15 * 60 * 1000, maxEntries: 200 });
    let resolveProduce!: (value: number) => void;
    const produce = vi.fn(
      () =>
        new Promise<number>((resolve) => {
          resolveProduce = resolve;
        }),
    );

    const callA = cache.wrap("acme/widgets@30", produce);
    const callB = cache.wrap("acme/widgets@30", produce);

    expect(produce).toHaveBeenCalledTimes(1);
    resolveProduce(7);

    const [a, b] = await Promise.all([callA, callB]);
    expect(a).toBe(7);
    expect(b).toBe(7);
    expect(produce).toHaveBeenCalledTimes(1);
  });

  it("does not dedupe a second wrap call issued after the first has already resolved", async () => {
    const cache = new TtlLruCache<number>({ ttlMs: 15 * 60 * 1000, maxEntries: 200 });
    const produce = vi.fn().mockResolvedValue(1);

    await cache.wrap("acme/widgets@30", produce);
    await cache.wrap("acme/widgets@30", produce);

    // Cached (not in-flight) after the first resolves — still one call, but
    // via the TTL cache path rather than in-flight dedupe.
    expect(produce).toHaveBeenCalledTimes(1);
  });
});

describe("TtlLruCache — failure handling", () => {
  it("does not cache a rejected produce; the next wrap call retries it", async () => {
    const cache = new TtlLruCache<number>({ ttlMs: 15 * 60 * 1000, maxEntries: 200 });
    const produce = vi.fn().mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce(9);

    await expect(cache.wrap("acme/widgets@30", produce)).rejects.toThrow("boom");
    const result = await cache.wrap("acme/widgets@30", produce);

    expect(result).toBe(9);
    expect(produce).toHaveBeenCalledTimes(2);
  });

  it("does not leave a rejected in-flight promise shared with a second concurrent caller forever", async () => {
    const cache = new TtlLruCache<number>({ ttlMs: 15 * 60 * 1000, maxEntries: 200 });
    let rejectProduce!: (err: Error) => void;
    const produce = vi.fn(
      () =>
        new Promise<number>((_resolve, reject) => {
          rejectProduce = reject;
        }),
    );

    const callA = cache.wrap("acme/widgets@30", produce);
    const callB = cache.wrap("acme/widgets@30", produce);
    rejectProduce(new Error("boom"));

    await expect(callA).rejects.toThrow("boom");
    await expect(callB).rejects.toThrow("boom");
    expect(produce).toHaveBeenCalledTimes(1);
  });
});

describe("TtlLruCache — LRU eviction", () => {
  it("evicts the least-recently-used entry once maxEntries is exceeded", async () => {
    const cache = new TtlLruCache<string>({ ttlMs: 15 * 60 * 1000, maxEntries: 3 });
    const produceFor = (value: string) => vi.fn().mockResolvedValue(value);

    await cache.wrap("k1", produceFor("v1"));
    await cache.wrap("k2", produceFor("v2"));
    await cache.wrap("k3", produceFor("v3"));
    // touch k1 so it's most-recently-used, leaving k2 as the LRU entry
    await cache.wrap("k1", produceFor("should-not-be-called"));
    // inserting a 4th key exceeds maxEntries=3 and should evict k2
    await cache.wrap("k4", produceFor("v4"));

    const k2Produce = vi.fn().mockResolvedValue("v2-recomputed");
    const k2Result = await cache.wrap("k2", k2Produce);
    expect(k2Result).toBe("v2-recomputed");
    expect(k2Produce).toHaveBeenCalledTimes(1);

    const k1Produce = vi.fn().mockResolvedValue("v1-recomputed");
    const k1Result = await cache.wrap("k1", k1Produce);
    expect(k1Result).toBe("v1");
    expect(k1Produce).not.toHaveBeenCalled();
  });
});
