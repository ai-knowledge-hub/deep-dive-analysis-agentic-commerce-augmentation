"use client";

import React, { createContext, useContext, useMemo, useState } from "react";
import { useAppUser } from "../../lib/auth";
import { useTenant } from "../tenant/TenantProvider";

// The cache lives above route changes. Keep only unsent, session-bound text in
// this React tree. Replace the cache entirely when the account or tenant changes.
function createDraftCache(scope: string) {
  return { scope, messages: new Map<string, string>() };
}

const DraftContext = createContext<ReturnType<typeof createDraftCache> | null>(null);

export function WorkspaceDrafts({ children }: { children: React.ReactNode }) {
  const { user } = useAppUser();
  const { clientId } = useTenant();
  const scope = JSON.stringify([clientId, user?.id]);
  const cache = useMemo(() => createDraftCache(scope), [scope]);
  return <DraftContext.Provider value={cache}>{children}</DraftContext.Provider>;
}

export function useWorkspaceDrafts(scope: string) {
  const cache = useContext(DraftContext);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const saved = cache?.scope === scope ? cache.messages : null;

  function updateDraft(key: string, value: string) {
    if (key !== "new") {
      if (value) saved?.set(key, value);
      else saved?.delete(key);
    }
    setDrafts((current) => ({ ...current, [key]: value }));
  }
  return { drafts, setDrafts, saved, updateDraft };
}
