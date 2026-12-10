"use client";

import { useEffect, useState } from "react";

/**
 * useState backed by localStorage. The stored value is read after mount so the
 * statically exported HTML hydrates with `initial`. For plain-object values the
 * stored copy is merged over `initial`, so newly added keys keep their defaults.
 */
export function useStoredState<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(initial);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(key);
      if (raw != null) {
        const stored = JSON.parse(raw) as T;
        const isPlainObject = typeof initial === "object" && initial !== null && !Array.isArray(initial);
        setValue(isPlainObject ? { ...initial, ...stored } : stored);
      }
    } catch {
      // Unreadable storage falls back to defaults.
    }
    setLoaded(true);
    // `initial` is a default, not a dependency: re-reading on every render would loop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(() => {
    if (!loaded) return;
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // Storage full or disabled: preferences just won't persist.
    }
  }, [key, value, loaded]);

  return [value, setValue] as const;
}
