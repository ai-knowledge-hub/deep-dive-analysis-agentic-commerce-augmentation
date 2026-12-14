"use client";
import { RunCreationDecision } from "../../components/workspace/RunCreationDecision";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAppUser } from "../../lib/auth";

import { DetailHeader } from "../../components/layout/DetailHeader";
import { Sidebar } from "../../components/layout/Sidebar";
import {
  buildCompensatingProposalCommand,
  compensatingProposalKey,
} from "../../components/agent/compensatingProposal";
import {
  ApprovalsSection,
  CommandWorkSection,
  EscalationsSection,
  PausesSection,
  RetriesSection,
} from "../../components/interventions/InterventionQueueSections";
import { InterventionStartGuide } from "../../components/interventions/InterventionStartGuide";
import { formatActionLabel } from "../../components/interventions/interventionDisplay";
import {
  buildApprovalItems,
  buildCommandItems,
  commandNeedsIntervention,
  buildEscalationItem,
  buildPauseItem,
  buildRetryItem,
  sortByPriorityAndRisk,
} from "../../components/interventions/interventionLogic";
import type {
  InterventionDetail,
  CommandItem,
  EscalationItem,
  PauseItem,
  RetryItem,
} from "../../components/interventions/interventionTypes";
import { loadInterventionDetailRows } from "../../components/interventions/operatorCommandProjection";
import {
  controlAgentRun,
  decideAgentAction,
  issueAgentRunCommand,
  preflightAgentRunCommand,
} from "../../lib/api";
import { buildRunsHref } from "../../lib/routes";
import type {
  AgentCompensatingAction,
  AgentRunCommandPreflight,
} from "../../lib/types";

function buildQueue(details: InterventionDetail[]) {
  const approvals = sortByPriorityAndRisk(details.flatMap(buildApprovalItems));
  const commands = sortByPriorityAndRisk(details.flatMap(buildCommandItems));
  const escalations = sortByPriorityAndRisk(details.map(buildEscalationItem)
    .filter((item): item is EscalationItem => Boolean(item)));
  const pauses = sortByPriorityAndRisk(details.map(buildPauseItem)
    .filter((item): item is PauseItem => Boolean(item)));
  const retries = sortByPriorityAndRisk(details.map(buildRetryItem)
    .filter((item): item is RetryItem => Boolean(item)));
  const [first] = sortByPriorityAndRisk([
    ...escalations, ...commands.filter(commandNeedsIntervention), ...approvals, ...retries, ...pauses,
  ]);

  const creationDecisions = details.flatMap((row) => row.creationDecision ?? []);
  const commandProjectionFailures = details.filter((row) => !row.operatorCommandsAvailable).length;
  const commandProjectionTruncations = details.filter(
    (row) => row.operatorCommandsAvailable && !row.operatorCommandsComplete,
  ).length;

  return {
    approvals, commands, escalations, pauses, retries, first,
    creationDecisions, commandProjectionFailures, commandProjectionTruncations,
  };
}

function InterventionsPageContent() {
  const searchParams = useSearchParams();
  const { user } = useAppUser();
  const userId = user?.id ?? null;
  const runIdParam = searchParams.get("run_id")?.trim() || "";
  return <InterventionQueue key={JSON.stringify([userId, runIdParam])}
    userId={userId} runIdParam={runIdParam} />;
}

function InterventionQueue({ userId, runIdParam }: { userId: string | null; runIdParam: string }) {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isSidebarOpen, setSidebarOpen] = useState(false);
  const [rows, setRows] = useState<InterventionDetail[] | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [pendingCompensatingKey, setPendingCompensatingKey] = useState<string | null>(null);
  const [compensatingPreflights, setCompensatingPreflights] = useState<
    Record<string, AgentRunCommandPreflight>
  >({});

  const loadInterventions = useCallback(async () => {
    if (!userId) return;
    setLoading(true);
    setError(null);
    try {
      const detailRows = await loadInterventionDetailRows(userId, runIdParam);

      setRows(detailRows.filter((row) => !runIdParam || row.run.id === runIdParam));
    } catch (err) {
      setRows(null);
      setError(err instanceof Error ? err.message : "Unable to load interventions.");
    } finally {
      setLoading(false);
    }
  }, [runIdParam, userId]);

  useEffect(() => {
    void loadInterventions();
  }, [loadInterventions]);

  const {
    approvals, commands, escalations, pauses, retries, first,
    creationDecisions, commandProjectionFailures, commandProjectionTruncations,
  } = useMemo(() => buildQueue(rows ?? []), [rows]);

  const handleDecision = useCallback(
    async (actionId: string, decision: "approve" | "reject") => {
      if (!userId) return;
      setBusyKey(`decision:${actionId}:${decision}`);
      setError(null);
      setStatusMessage(null);
      try {
        await decideAgentAction(actionId, { decision }, userId);
        setStatusMessage(
          decision === "approve"
            ? "Action approved."
            : "Action rejected.",
        );
        await loadInterventions();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to update action.");
      } finally {
        setBusyKey(null);
      }
    },
    [loadInterventions, userId],
  );

  const handleRunControl = useCallback(
    async (runId: string, action: "start" | "pause" | "cancel" | "step") => {
      if (!userId) return;
      setBusyKey(`control:${runId}:${action}`);
      setError(null);
      setStatusMessage(null);
      try {
        const response = await controlAgentRun(runId, action, userId);
        setStatusMessage(
          response.message ||
            (action === "pause"
              ? "Run paused."
              : action === "cancel"
                ? "Run canceled."
                : action === "start"
                  ? "Run resumed."
                  : "Run stepped forward."),
        );
        await loadInterventions();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to control run.");
      } finally {
        setBusyKey(null);
      }
    },
    [loadInterventions, userId],
  );

  const handleCompensatingAction = useCallback(
    async (item: CommandItem, recommendation: AgentCompensatingAction) => {
      if (!userId || !recommendation.capability_name) return;
      const busy = compensatingProposalKey(item.event.id, recommendation);
      if (!busy) return;
      const pendingKey = busy;
      const command = buildCompensatingProposalCommand(
        { event: item.event, experimentId: item.run.experiment_id },
        recommendation,
      );
      if (!command) return;
      setBusyKey(busy);
      setError(null);
      setStatusMessage(null);
      try {
        const response = await preflightAgentRunCommand(item.run.id, command, userId);
        setCompensatingPreflights((current) => ({
          ...current,
          [pendingKey]: response.preflight,
        }));
        if (!response.preflight.allowed) {
          setPendingCompensatingKey(null);
          return;
        }
        if (
          response.preflight.requires_confirmation &&
          pendingCompensatingKey !== pendingKey
        ) {
          setPendingCompensatingKey(pendingKey);
          return;
        }
        await issueAgentRunCommand(item.run.id, command, userId);
        setPendingCompensatingKey(null);
        setStatusMessage(
          `Recovery proposal created for ${formatActionLabel(recommendation.capability_name)}.`,
        );
        await loadInterventions();
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Unable to create recovery proposal.",
        );
      } finally {
        setBusyKey(null);
      }
    },
    [loadInterventions, pendingCompensatingKey, userId],
  );

  function openRun(runId: string) {
    router.push(buildRunsHref({ runId }));
  }

  const groups = [
    {
      id: "escalation", title: "Escalations", items: escalations,
      content: <EscalationsSection items={escalations} onOpenRun={openRun} />,
    },
    {
      id: "command", title: "Commands and recovery", items: commands,
      content: <CommandWorkSection items={commands} busyKey={busyKey}
        pendingCompensatingKey={pendingCompensatingKey}
        compensatingPreflights={compensatingPreflights}
        onCreateCompensatingAction={handleCompensatingAction} onOpenRun={openRun} />,
    },
    {
      id: "approval", title: "Approvals", items: approvals,
      content: <ApprovalsSection items={approvals} busyKey={busyKey}
        onDecision={handleDecision} onOpenRun={openRun} />,
    },
    {
      id: "retry", title: "Retries and resumes", items: retries,
      content: <RetriesSection items={retries} busyKey={busyKey}
        onRunControl={handleRunControl} onOpenRun={openRun} />,
    },
    {
      id: "pause", title: "Pauses", items: pauses,
      content: <PausesSection items={pauses} busyKey={busyKey}
        onRunControl={handleRunControl} onOpenRun={openRun} />,
    },
  ].filter((group) => group.items.length)
    .sort((a, b) => Number(b.id === first?.kind) - Number(a.id === first?.kind));

  return (
    <div className="app">
      <Sidebar
        mobileOpen={isSidebarOpen}
        onMobileClose={() => setSidebarOpen(false)}
        onNewConversation={() => router.push("/")}
        sessions={[]}
        activeSessionId={null}
        onSelectSession={() => {}}
        onDeleteSession={() => {}}
        onOpenHistory={() => {}}
        showHistoryButton={false}
      />

      <main className="main main--detail">
        <div className="detail review-page">
          <DetailHeader
            title="Interventions"
            subtitle={runIdParam ? "Showing items for the selected run." : "Review decisions and recovery options for recent runs."}
            onMenu={() => setSidebarOpen(true)}
            onBack={() => router.push(buildRunsHref({ runId: runIdParam || null }))}
            backLabel={runIdParam ? "Back to selected run" : "Open runs"}
            actions={
              <>
                {runIdParam && (
                  <button type="button" className="button button--ghost"
                    onClick={() => router.push("/interventions")}>Show all runs</button>
                )}
                <button type="button" className="button button--ghost"
                  onClick={() => void loadInterventions()} disabled={!userId || loading || !!busyKey}>
                  {loading && userId ? "Refreshing…" : "Refresh"}
                </button>
              </>
            }
          />

          {statusMessage && <p role="status" className="panel__notice panel__notice--info">{statusMessage}</p>}
          {error && <p role="alert" className="panel__notice panel__notice--error">{error}</p>}
          {!userId ? <p>Sign in to review interventions.</p> : loading ? (
            <p role="status" className="panel__muted">Checking recent runs…</p>
          ) : rows && (
            <>
              {commandProjectionFailures ? (
                <div role="status" className="panel__notice panel__notice--warning">
                  Durable operator command history is unavailable for{" "}
                  {commandProjectionFailures} run{commandProjectionFailures === 1 ? "" : "s"}.
                  Proposal and receipt counts may be incomplete until the projection reloads.
                </div>
              ) : null}
              {commandProjectionTruncations ? (
                <div role="status" className="panel__notice panel__notice--warning">
                  Showing only the newest durable operator commands for{" "}
                  {commandProjectionTruncations} run
                  {commandProjectionTruncations === 1 ? "" : "s"}. Older proposal and receipt
                  evidence remains available by opening each run&apos;s paginated command history.
                </div>
              ) : null}
              <InterventionStartGuide first={first}
                incomplete={Boolean(commandProjectionFailures || commandProjectionTruncations)}
                sections={groups.map(({ id, title, items }) => [`${title} (${items.length})`, id])}
              />
              {creationDecisions.map((decision) => (
                <RunCreationDecision key={decision.receipt.run_id} proposal={decision.proposal}
                  receipt={decision.receipt} busy={false} onConfirm={() => {}} />
              ))}
              {groups.map(({ id, title, items, content }) => (
                <section key={id} id={id} tabIndex={-1} className="review-section"
                  aria-labelledby={`${id}-title`}>
                  <h3 id={`${id}-title`}>{title} <span>{items.length}</span></h3>
                  {content}
                </section>
              ))}
            </>
          )}
        </div>
      </main>
    </div>
  );
}

export default function InterventionsPage() {
  return (
    <Suspense fallback={null}>
      <InterventionsPageContent />
    </Suspense>
  );
}
