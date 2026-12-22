import { useCallback, useEffect, useRef, useState } from "react";

interface CacheEntry<T = unknown> {
  data?: T;
  error?: Error;
  updatedAt: number;
  stale: boolean;
  promise?: Promise<T>;
  listeners: Set<() => void>;
}

const STORAGE_PREFIX = "pms_qcache_v1:";
const MAX_PERSISTED_AGE_MS = 10 * 60 * 1000; // 10 minutes
const MAX_PERSISTED_KEYS = 40;

const cache = new Map<string, CacheEntry>();

function loadPersistedEntry<T>(key: string): CacheEntry<T> | undefined {
  try {
    const raw = localStorage.getItem(`${STORAGE_PREFIX}${key}`);
    if (!raw) return undefined;
    const parsed = JSON.parse(raw) as { data: T; updatedAt: number };
    if (!parsed || typeof parsed.updatedAt !== "number") return undefined;
    if (Date.now() - parsed.updatedAt > MAX_PERSISTED_AGE_MS) {
      localStorage.removeItem(`${STORAGE_PREFIX}${key}`);
      return undefined;
    }
    return {
      data: parsed.data,
      updatedAt: parsed.updatedAt,
      stale: false,
      listeners: new Set(),
    };
  } catch {
    return undefined;
  }
}

function savePersistedEntry<T>(key: string, data: T, updatedAt: number): void {
  try {
    const payload = JSON.stringify({ data, updatedAt });
    // Skip unusually large payloads (> 300 KB) to keep localStorage fast
    if (payload.length > 300_000) return;

    const storageKeys: Array<{ k: string; ts: number }> = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith(STORAGE_PREFIX)) {
        try {
          const item = JSON.parse(localStorage.getItem(k) || "{}") as { updatedAt?: number };
          storageKeys.push({ k, ts: item.updatedAt || 0 });
        } catch {
          storageKeys.push({ k, ts: 0 });
        }
      }
    }
    if (storageKeys.length >= MAX_PERSISTED_KEYS) {
      storageKeys.sort((a, b) => a.ts - b.ts);
      const removeCount = storageKeys.length - MAX_PERSISTED_KEYS + 1;
      for (let i = 0; i < removeCount; i++) {
        localStorage.removeItem(storageKeys[i].k);
      }
    }
    localStorage.setItem(`${STORAGE_PREFIX}${key}`, payload);
  } catch {
    // ignore storage quota errors
  }
}

function removePersistedByPrefixes(prefixes: string[]): void {
  try {
    const toRemove: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const fullKey = localStorage.key(i);
      if (!fullKey || !fullKey.startsWith(STORAGE_PREFIX)) continue;
      const cacheKey = fullKey.slice(STORAGE_PREFIX.length);
      if (prefixes.some((p) => cacheKey === p || cacheKey.startsWith(p))) {
        toRemove.push(fullKey);
      }
    }
    toRemove.forEach((k) => localStorage.removeItem(k));
  } catch {
    // ignore storage errors
  }
}

function clearPersistedCache(): void {
  try {
    const toRemove: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith(STORAGE_PREFIX)) toRemove.push(k);
    }
    toRemove.forEach((k) => localStorage.removeItem(k));
  } catch {
    // ignore storage errors
  }
}

function getOrCreateEntry<T>(key: string): CacheEntry<T> {
  let entry = cache.get(key) as CacheEntry<T> | undefined;
  if (!entry) {
    entry = loadPersistedEntry<T>(key) ?? {
      updatedAt: 0,
      stale: false,
      listeners: new Set(),
    };
    cache.set(key, entry as CacheEntry);
  }
  return entry;
}

function notify(entry: CacheEntry) {
  entry.listeners.forEach((fn) => fn());
}

export async function fetchWithCache<T>(
  key: string,
  fetcher: () => Promise<T>,
  options: { staleTime?: number; force?: boolean; persist?: boolean } = {}
): Promise<T> {
  const { staleTime = 30_000, force = false, persist = true } = options;
  const entry = getOrCreateEntry<T>(key);

  const isFresh =
    !force &&
    !entry.stale &&
    entry.data !== undefined &&
    Date.now() - entry.updatedAt < staleTime;

  if (isFresh) {
    return entry.data as T;
  }

  if (entry.promise) {
    return entry.promise;
  }

  const p = fetcher()
    .then((data) => {
      const now = Date.now();
      entry.data = data;
      entry.error = undefined;
      entry.updatedAt = now;
      entry.stale = false;
      entry.promise = undefined;
      if (persist) savePersistedEntry(key, data, now);
      notify(entry as CacheEntry);
      return data;
    })
    .catch((err) => {
      entry.error = err instanceof Error ? err : new Error(String(err));
      entry.promise = undefined;
      notify(entry as CacheEntry);
      throw err;
    });

  entry.promise = p;
  notify(entry as CacheEntry);
  return p;
}

export function prefetchQuery<T>(
  key: string,
  fetcher: () => Promise<T>,
  staleTime = 30_000
): void {
  const entry = getOrCreateEntry<T>(key);
  if (!entry.stale && entry.data !== undefined && Date.now() - entry.updatedAt < staleTime) {
    return;
  }
  fetchWithCache(key, fetcher, { staleTime }).catch(() => {
    // Silent background prefetch failure
  });
}

export function setQueryData<T>(
  key: string,
  updater: T | ((prev: T | undefined) => T),
  persist = true
): void {
  const entry = getOrCreateEntry<T>(key);
  const nextData =
    typeof updater === "function" ? (updater as (prev: T | undefined) => T)(entry.data) : updater;
  const now = Date.now();
  entry.data = nextData;
  entry.updatedAt = now;
  entry.stale = false;
  entry.error = undefined;
  if (persist) savePersistedEntry(key, nextData, now);
  notify(entry as CacheEntry);
}

export function invalidateQueries(prefixes: string | string[]): void {
  const list = Array.isArray(prefixes) ? prefixes : [prefixes];
  removePersistedByPrefixes(list);
  for (const [key, entry] of cache.entries()) {
    if (list.some((prefix) => key === prefix || key.startsWith(prefix))) {
      entry.stale = true;
      notify(entry);
    }
  }
}

export function clearQueryCache(): void {
  clearPersistedCache();
  for (const entry of cache.values()) {
    entry.data = undefined;
    entry.error = undefined;
    entry.updatedAt = 0;
    entry.stale = true;
    entry.promise = undefined;
    notify(entry);
  }
  cache.clear();
}

export interface UseCachedQueryOptions<T> {
  enabled?: boolean;
  staleTime?: number;
  keepPreviousData?: boolean;
  initialData?: T;
}

export interface UseCachedQueryResult<T> {
  data: T | undefined;
  error: Error | null;
  isLoading: boolean;
  isFetching: boolean;
  refetch: () => Promise<T | undefined>;
}

/**
 * Stale-while-revalidate query hook with localStorage persistence, deduplication, and cache invalidation.
 */
export function useCachedQuery<T>(
  key: string,
  fetcher: () => Promise<T>,
  options: UseCachedQueryOptions<T> = {}
): UseCachedQueryResult<T> {
  const { enabled = true, staleTime = 30_000, keepPreviousData = true, initialData } = options;
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const lastDataRef = useRef<T | undefined>(initialData);
  const [, setTick] = useState(0);

  const entry = getOrCreateEntry<T>(key);
  if (entry.data !== undefined) {
    lastDataRef.current = entry.data;
  }

  useEffect(() => {
    const listener = () => setTick((t) => t + 1);
    entry.listeners.add(listener);
    return () => {
      entry.listeners.delete(listener);
    };
  }, [key, entry]);

  const runFetch = useCallback(
    async (force = false) => {
      if (!enabled) return undefined;
      try {
        return await fetchWithCache(key, () => fetcherRef.current(), { staleTime, force });
      } catch {
        return undefined;
      }
    },
    [key, enabled, staleTime]
  );

  useEffect(() => {
    if (!enabled) return;
    const isFresh =
      !entry.stale && entry.data !== undefined && Date.now() - entry.updatedAt < staleTime;
    if (!isFresh && !entry.promise) {
      runFetch(false);
    }
  }, [key, enabled, staleTime, entry.stale, entry.updatedAt, entry.data, entry.promise, runFetch]);

  const resolvedData =
    entry.data !== undefined
      ? entry.data
      : keepPreviousData
        ? lastDataRef.current
        : initialData;

  const isFetching = Boolean(entry.promise);
  const isLoading = enabled && resolvedData === undefined && (isFetching || entry.updatedAt === 0);

  return {
    data: resolvedData,
    error: entry.error ?? null,
    isLoading,
    isFetching,
    refetch: () => runFetch(true),
  };
}

export function useDebouncedValue<T>(value: T, delayMs = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(id);
  }, [value, delayMs]);
  return debounced;
}
