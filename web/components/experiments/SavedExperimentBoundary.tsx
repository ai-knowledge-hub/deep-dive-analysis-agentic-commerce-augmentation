"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { getExperiment } from "../../lib/api";
import type { Experiment } from "../../lib/types";

type Props = {
  experimentId: string; clientId: string; userId: string | null; backHref: string;
  children: (experiment: Experiment, refresh: (changedId: string) => void) => React.ReactNode;
};

export function SavedExperimentBoundary({ experimentId, clientId, userId, backHref, children }: Props) {
  const scope = JSON.stringify([experimentId, clientId, userId]);
  const [attempt, retry] = useState(0);
  const refresh = useCallback((changedId: string) => {
    if (changedId === experimentId) retry((value) => value + 1);
  }, [experimentId]);
  const [result, setResult] = useState<{ scope: string; experiment?: Experiment; error?: string } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    // Keep the workspace mounted during a refresh, but never across scopes.
    setResult((previous) => previous?.scope === scope && previous.experiment ? previous : null);
    if (clientId && userId) {
      void getExperiment(experimentId, clientId, userId, controller.signal).then(({ experiment }) => {
        if (controller.signal.aborted) return;
        if (!experiment || experiment.id !== experimentId || experiment.client_id !== clientId) throw new Error("scope");
        setResult({ scope, experiment });
      }).catch((error) => {
        if (controller.signal.aborted) return;
        setResult({ scope, error: error instanceof Error && error.message === "API error 404"
          ? "The saved experiment was not found in this tenant."
          : "The saved experiment could not be read in this tenant." });
      });
    }
    return () => controller.abort();
  }, [experimentId, clientId, userId, scope, attempt]);
  const current = result?.scope === scope ? result : null;
  if (current?.experiment) return <>{children(current.experiment, refresh)}</>;
  return <main className="workspace-main">
    <h1>Saved experiment</h1>
    {!clientId || !userId ? <p role="status">Select a tenant and sign in to view the saved experiment.</p>
      : current?.error ? <><p role="alert">{current.error} No other experiment has been selected.</p><button type="button" className="button button--ghost" onClick={() => retry((value) => value + 1)}>Retry experiment lookup</button></>
      : <p role="status">Loading the saved experiment…</p>}
    <Link href={backHref}>Back to chat</Link>
  </main>;
}
