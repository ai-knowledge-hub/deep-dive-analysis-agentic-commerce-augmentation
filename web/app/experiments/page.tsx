"use client";

import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useAppUser } from "../../lib/auth";
import { useTenant } from "../../components/tenant/TenantProvider";
import { RunExperimentResults } from "../../components/experiments/RunExperimentResults";
import ExperimentHistoryWorkspace from "./ExperimentHistoryWorkspace";

function ExperimentView() {
  const params = useSearchParams();
  const { user } = useAppUser();
  const { clientId } = useTenant();
  const runId = params.get("run_id")?.trim();
  const experimentId = params.get("experiment_id")?.trim();
  if (runId) {
    if (!experimentId) return <main><h1>Saved run results</h1><p role="alert">The experiment reference is missing. Open the result from its saved run.</p></main>;
    return <RunExperimentResults runId={runId} experimentId={experimentId} clientId={clientId} userId={user?.id ?? null} />;
  }
  return <ExperimentHistoryWorkspace />;
}

export default function ExperimentsPage() {
  return <Suspense fallback={null}><ExperimentView /></Suspense>;
}
