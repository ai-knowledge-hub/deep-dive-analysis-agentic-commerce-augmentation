"use client";
import { useEffect, useState } from "react";

// Recheck after sleep/background throttling; expiry never extends authority.
export function useReviewExpiry(expiresAt?: string) {
  const [, refresh] = useState(0);
  useEffect(() => {
    if (!expiresAt) return;
    const update = () => refresh((value) => value + 1);
    const delay = new Date(expiresAt).getTime() - Date.now();
    const timer = delay > 0 ? window.setTimeout(update, Math.min(delay + 1, 2147483647)) : undefined;
    window.addEventListener("focus", update);
    document.addEventListener("visibilitychange", update);
    return () => { window.clearTimeout(timer); window.removeEventListener("focus", update); document.removeEventListener("visibilitychange", update); };
  }, [expiresAt]);
  return Boolean(expiresAt && new Date(expiresAt).getTime() <= Date.now());
}
