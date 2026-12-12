"use client";

import { useEffect, useRef, type RefObject } from "react";

/** Native fragment scrolling can run before the selected diagnostic mounts. */
export function useDiagnosticFragment(target: RefObject<HTMLElement>, experimentId: string, ready: boolean) {
  const handled = useRef<string | null>(null);
  useEffect(() => {
    if (!ready) return;
    function reveal() {
      const { pathname, search, hash } = window.location;
      if (hash !== "#product-diagnostic") { handled.current = null; return; }
      const requested = new URLSearchParams(search).get("experiment_id");
      if (requested && requested !== experimentId) return;
      const navigation = pathname + search + hash;
      if (handled.current === navigation || !target.current) return;
      handled.current = navigation;
      target.current.focus({ preventScroll: true });
      target.current.scrollIntoView({ block: "start", behavior: "instant" });
    }
    reveal();
    window.addEventListener("hashchange", reveal);
    return () => window.removeEventListener("hashchange", reveal);
  }, [target, experimentId, ready]);
}
