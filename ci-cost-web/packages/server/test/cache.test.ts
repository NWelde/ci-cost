import { afterEach, describe, expect, it, vi } from "vitest";
import { DEFAULT_MAX_ENTRIES, DEFAULT_TTL_MS, TtlLruCache } from "../src/cache.js";

afterEach(() => {
  vi.useRealTimers();
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("TtlLruCache.wrap", () => {
  it("calls produce and returns its resolved value on a miss", async () => {
    const cache = new TtlLruCache<number>();
    const produce = vi.fn(async () => 42);
    const value = await cache.wrap("a", produce);
    expect(value).toBe(42);
    expect(produce).toHaveBeenCalledTimes(1);
  });

  it("returns the cached value without calling produce again within the TTL", async () => {
    const cache = new TtlLruCache<number>();
    const produce = vi.fn(async () => 42);
    await cache.wrap("a", produce);
    const second = await cache.wrap("a", produce);
    expect(second).toBe(42);
    expect(produce).toHaveBeenCalledTimes(1);
  });

  it("re-invokes produce once the TTL has elapsed", async () => {
    vi.useFakeTimers();
    const cache = new TtlLruCache<number>({ ttlMs: 1000 });
    const produce = vi.fn(async () => 42);

    await cache.wrap("a", produce);
    vi.advanceTimersByTime(1001);
    await cache.wrap("a", produce);

    expect(produce).toHaveBeenCalledTimes(2);
  });

  it("does not expire a value one millisecond before its TTL", async () => {
    vi.useFakeTimers();
    const cache = new TtlLruCache<number>({ ttlMs: 1000 });
    const produce = vi.fn(async () => 42);

    await cache.wrap("a", produce);
    vi.advanceTimersByTime(999);
    await cache.wrap("a", produce);

    expect(produce).toHaveBeenCalledTimes(1);
  });

  it("dedupes concurrent in-flight calls for the same key into one produce call", async () => {
    const cache = new TtlLruCache<number>();
    const { promise, resolve } = deferred<number>();
    const produce = vi.fn(() => promise);

    const first = cache.wrap("a", produce);
    const second = cache.wrap("a", produce);
    resolve(99);

    const [firstValue, secondValue] = await Promise.all([first, second]);
    expect(firstValue).toBe(99);
    expect(secondValue).toBe(99);
    expect(produce).toHaveBeenCalledTimes(1);
  });

  it("does not cache a rejected produce call", async () => {
    const cache = new TtlLruCache<number>();
    const produce = vi.fn().mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce(7);

    await expect(cache.wrap("a", produce)).rejects.toThrow("boom");
    const value = await cache.wrap("a", produce);

    expect(value).toBe(7);
    expect(produce).toHaveBeenCalledTimes(2);
  });

  it("lets a second caller retry after the first caller's in-flight request fails", async () => {
    const cache = new TtlLruCache<number>();
    const { promise, reject } = deferred<number>();
    const failingProduce = vi.fn(() => promise);

    const first = cache.wrap("a", failingProduce);
    reject(new Error("boom"));
    await expect(first).rejects.toThrow("boom");

    const succeedingProduce = vi.fn(async () => 7);
    const second = await cache.wrap("a", succeedingProduce);
    expect(second).toBe(7);
    expect(succeedingProduce).toHaveBeenCalledTimes(1);
  });

  it("evicts the least-recently-used entry once maxEntries is exceeded", async () => {
    // Each check below runs against its own freshly-populated cache: probing
    // one key at full capacity is itself a miss-or-hit that changes LRU
    // order, so checking two keys in sequence on one instance would let the
    // first check's eviction contaminate the second's result.
    async function populated(): Promise<TtlLruCache<number>> {
      const cache = new TtlLruCache<number>({ maxEntries: 2 });
      await cache.wrap("a", async () => 1);
      await cache.wrap("b", async () => 2);
      await cache.wrap("c", async () => 3); // evicts "a", the least recently touched
      return cache;
    }

    const produceA = vi.fn(async () => 111);
    await (await populated()).wrap("a", produceA);
    expect(produceA).toHaveBeenCalledTimes(1); // "a" was evicted, so this is a miss

    const produceB = vi.fn(async () => 222);
    await (await populated()).wrap("b", produceB);
    expect(produceB).toHaveBeenCalledTimes(0); // "b" was never evicted, still a hit
  });

  it("treats a read as a recency touch, protecting it from eviction", async () => {
    async function populated(): Promise<TtlLruCache<number>> {
      const cache = new TtlLruCache<number>({ maxEntries: 2 });
      await cache.wrap("a", async () => 1);
      await cache.wrap("b", async () => 2);
      await cache.wrap("a", async () => 999); // touches "a" again; "b" is now least recently used
      await cache.wrap("c", async () => 3); // evicts "b", not "a"
      return cache;
    }

    const produceA = vi.fn(async () => 111);
    await (await populated()).wrap("a", produceA);
    expect(produceA).toHaveBeenCalledTimes(0); // "a" still cached

    const produceB = vi.fn(async () => 222);
    await (await populated()).wrap("b", produceB);
    expect(produceB).toHaveBeenCalledTimes(1); // "b" was evicted
  });

  it("defaults to a 15-minute TTL", async () => {
    expect(DEFAULT_TTL_MS).toBe(15 * 60 * 1000);

    vi.useFakeTimers();
    const cache = new TtlLruCache<number>();
    const produce = vi.fn(async () => 42);
    await cache.wrap("a", produce);
    vi.advanceTimersByTime(DEFAULT_TTL_MS + 1);
    await cache.wrap("a", produce);
    expect(produce).toHaveBeenCalledTimes(2);
  });

  it("defaults to a 200-entry cap", async () => {
    expect(DEFAULT_MAX_ENTRIES).toBe(200);

    const cache = new TtlLruCache<number>();
    for (let i = 0; i < DEFAULT_MAX_ENTRIES; i += 1) {
      await cache.wrap(`key-${i}`, async () => i);
    }
    // One more insert should evict "key-0", the least recently used.
    await cache.wrap("key-overflow", async () => -1);

    const produceZero = vi.fn(async () => -999);
    await cache.wrap("key-0", produceZero);
    expect(produceZero).toHaveBeenCalledTimes(1);
  });
});
