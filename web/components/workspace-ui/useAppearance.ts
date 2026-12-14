"use client";

import { useSyncExternalStore } from "react";

const key = "workspace-appearance";
const event = "workspace-appearance-change";

function isDark() {
  return document.documentElement.dataset.appearance === "dark";
}

function subscribe(notify: () => void) {
  function onStorage(change: StorageEvent) {
    if (change.key !== key && change.key !== null) return;
    document.documentElement.dataset.appearance = change.newValue === "dark" ? "dark" : "light";
    notify();
  }
  window.addEventListener(event, notify);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(event, notify);
    window.removeEventListener("storage", onStorage);
  };
}

function toggleTheme() {
  const appearance = isDark() ? "light" : "dark";
  document.documentElement.dataset.appearance = appearance;
  try { localStorage.setItem(key, appearance); }
  catch { /* The document retains the choice when storage is blocked. */ }
  window.dispatchEvent(new Event(event));
}

export function useAppearance() {
  const dark = useSyncExternalStore(subscribe, isDark, () => false);
  return { dark, toggleTheme };
}
