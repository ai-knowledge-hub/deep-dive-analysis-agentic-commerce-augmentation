"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useAppUser } from "../../lib/auth";

import { WorkspaceState } from "../../components/layout/WorkspaceState";
import { useTenant } from "../../components/tenant/TenantProvider";
import { Sidebar } from "../../components/layout/Sidebar";
import { DetailHeader } from "../../components/layout/DetailHeader";
import {
  getAgentRun,
  getAgentRunEvents,
  listAgentRuns,
} from "../../lib/api";
import {
  formatOperatorActionName,
  softenOperatorText,
} from "../../lib/operatorDisplayLanguage";
import { buildInterventionsHref, buildRunsHref } from "../../lib/routes";
import type { AgentAction, AgentRun, AgentRunEvent } from "../../lib/types";

type InboxItem = {
  run: AgentRun;
  title: string;
  summary: string;
  statusLabel?: string;
  kind: "failed" | "policy" | "approval" | "watching";
  urgency: "critical" | "review" | "watching";
  latestEvent?: AgentRunEvent | null;
  proposedCount?: number;
};

type InboxGroup = {
  id: string;
  title: string;
  summary: string;
  badgeTone: "warning" | "secondary";
  items: InboxItem[];
};

type InboxNextAction = {
  label: string;
  summary: string;
  cta: string;
  href: string;
};

function formatRunLabel(run: AgentRun): string {
  if (run.experiment_id) {
    return "Experiment run";
  }
  return "Standalone run";
}

function formatEventTime(value?: string | null): string {
  if (!value) return "time unavailable";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "time unavailable";
  return parsed.toLocaleString();
}

function buildApprovalSummary(run: AgentRun, actions: AgentAction[]): InboxItem | null {
  const proposed = actions.filter(
    (item) => String(item.status || "").toLowerCase() === "proposed",
  );
  if (proposed.length === 0) return null;
  const first = proposed[0];
  return {
    run,
    kind: "approval",
    urgency: "review",
    title: `${formatRunLabel(run)} needs approval`,
    summary: first?.rationale
      ? `Next proposed action is ${formatOperatorActionName(first.capability_name)}. ${first.rationale}`
      : `There are ${proposed.length} proposed action${proposed.length === 1 ? "" : "s"} waiting for operator review.`,
    statusLabel: `${proposed.length} proposed`,
    proposedCount: proposed.length,
  };
}

function buildPolicySummary(run: AgentRun, events: AgentRunEvent[]): InboxItem | null {
  const policyEvents = events.filter((item) => Boolean(item.is_policy_event));
  const latest = policyEvents.at(-1) ?? null;
  if (!latest) return null;
  return {
    run,
    kind: "policy",
    urgency: "review",
    title: `${formatRunLabel(run)} triggered a policy alert`,
    summary:
      latest.note ||
      `Policy event recorded for ${formatOperatorActionName(latest.capability_name ?? "unknown capability")}.`,
    statusLabel: latest.status || "policy",
    latestEvent: latest,
  };
}

function buildFailureSummary(run: AgentRun, events: AgentRunEvent[]): InboxItem | null {
  if (String(run.status || "").toLowerCase() !== "failed") return null;
  const failureEvent =
    [...events]
      .reverse()
      .find((item) => String(item.status || "").toLowerCase() === "failed") ?? null;
  return {
    run,
    kind: "failed",
    urgency: "critical",
    title: `${formatRunLabel(run)} failed`,
    summary:
      failureEvent?.note ||
      run.error ||
      "Open the run to check what went wrong.",
    latestEvent: failureEvent,
  };
}

function buildWatchingSummary(run: AgentRun): InboxItem | null {
  const status = String(run.status || "").toLowerCase();
  if (!["running", "active", "executing", "paused"].includes(status)) return null;
  return {
    run,
    kind: "watching",
    urgency: "watching",
    title: `${formatRunLabel(run)} is ${status}`,
    summary:
      status === "paused"
        ? "Check whether this run is ready to resume."
        : "Open the run to see the latest progress.",
  };
}

function buildInboxNextAction(
  criticalItems: InboxItem[],
  reviewItems: InboxItem[],
  watchingItems: InboxItem[],
): InboxNextAction | null {
  const critical = criticalItems[0] ?? null;
  if (critical) {
    return {
      label: "Start with failed work",
      summary: `${critical.title}: ${critical.summary}`,
      cta: "Review intervention",
      href: buildInterventionsHref({ runId: critical.run.id }),
    };
  }

  const review = reviewItems[0] ?? null;
  if (review) {
    return {
      label: review.kind === "approval" ? "Review the pending approval" : "Review the alert",
      summary: `${review.title}: ${review.summary}`,
      cta: review.kind === "approval" ? "Review approval" : "Review alert",
      href: buildInterventionsHref({ runId: review.run.id }),
    };
  }

  const watching = watchingItems[0] ?? null;
  if (watching) {
    return {
      label: "Continue supervision",
      summary: `${watching.title}: ${watching.summary}`,
      cta: "Open watched run",
      href: buildRunsHref({ runId: watching.run.id }),
    };
  }

  return null;
}

export default function InboxPage() {
  const { user } = useAppUser();
  const { clientId } = useTenant();
  return <Inbox key={JSON.stringify([user?.id, clientId])} userId={user?.id} clientId={clientId} />;
}

function Inbox({ userId, clientId }: { userId?: string; clientId: string }) {
  const router = useRouter();
  const [checkedAt, setCheckedAt] = useState<string>();
  const [partial, setPartial] = useState(false);
  const [criticalItems, setCriticalItems] = useState<InboxItem[]>([]);
  const [reviewItems, setReviewItems] = useState<InboxItem[]>([]);
  const [watchingItems, setWatchingItems] = useState<InboxItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isSidebarOpen, setSidebarOpen] = useState(false);

  const loadInbox = useCallback(async () => {
    if (!userId || !clientId) return;
    setLoading(true);
    setError(null);
    try {
      const response = await listAgentRuns({ limit: 12 }, userId);
      if (!Array.isArray(response.runs)) throw new Error("Run list unavailable.");
      const nextRuns = response.runs;

      const failedRunItems = nextRuns
        .map((run) => buildFailureSummary(run, []))
        .filter((item): item is InboxItem => Boolean(item));
      const watchingRunItems = nextRuns
        .map(buildWatchingSummary)
        .filter((item): item is InboxItem => Boolean(item));
      const detailLimit = 8;
      const approvalCandidates = nextRuns.filter((run) => run.requires_approval);
      const eventCandidates = nextRuns
        .filter((run) => {
          const status = String(run.status || "").toLowerCase();
          return (
            Boolean(run.requires_approval) ||
            ["failed", "running", "active", "executing", "paused"].includes(status)
          );
        });

      let incomplete = eventCandidates.length > detailLimit;
      const [detailRows, eventRows] = await Promise.all([
        Promise.all(
          approvalCandidates.slice(0, detailLimit).map(async (run) => {
            try {
              const detail = await getAgentRun(run.id, { limit: 30 }, userId);
              if (!Array.isArray(detail.actions)) throw new Error("Actions unavailable.");
              return { run, actions: detail.actions };
            } catch {
              incomplete = true;
              return { run, actions: [] };
            }
          }),
        ),
        Promise.all(
          eventCandidates.slice(0, detailLimit).map(async (run) => {
            try {
              const eventData = await getAgentRunEvents(
                run.id,
                { limit: 30, event_type: "all" },
                userId,
              );
              if (!Array.isArray(eventData.events)) throw new Error("Events unavailable.");
              return { run, events: eventData.events };
            } catch {
              incomplete = true;
              return { run, events: [] };
            }
          }),
        ),
      ]);

      const failedEventItems = eventRows
        .map(({ run, events }) => buildFailureSummary(run, events))
        .filter((item): item is InboxItem => Boolean(item));
      const failedByRunId = new Map(
        [...failedRunItems, ...failedEventItems].map((item) => [item.run.id, item]),
      );

      const approvals = detailRows
        .map(({ run, actions }) => buildApprovalSummary(run, actions))
        .filter((item): item is InboxItem => Boolean(item));
      setCriticalItems([...failedByRunId.values()]);
      setReviewItems(
        [
          ...eventRows
            .map(({ run, events }) => buildPolicySummary(run, events))
            .filter((item): item is InboxItem => Boolean(item)),
          ...approvals,
        ].sort((a, b) => (a.kind === "policy" && b.kind !== "policy" ? -1 : 0)),
      );
      setWatchingItems(watchingRunItems.slice(0, 6));
      setPartial(incomplete || approvals.length < approvalCandidates.length);
      setCheckedAt(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load inbox.");
    } finally {
      setLoading(false);
    }
  }, [clientId, userId]);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  const groups: InboxGroup[] = [
    {
      id: "critical",
      title: "Critical",
      summary: "Check these failures first.",
      badgeTone: "warning",
      items: criticalItems,
    },
    {
      id: "review",
      title: "Review",
      summary: "Alerts and actions waiting for your decision.",
      badgeTone: "secondary",
      items: reviewItems,
    },
    {
      id: "watching",
      title: "Watching",
      summary: "Active and paused runs.",
      badgeTone: "secondary",
      items: watchingItems,
    },
  ];

  const nextAction = useMemo(
    () => buildInboxNextAction(criticalItems, reviewItems, watchingItems),
    [criticalItems, reviewItems, watchingItems],
  );

  function renderItem(item: InboxItem) {
    const stage = item.run.state !== item.run.status ? item.run.state : null;
    const metadata = [stage, item.statusLabel].filter(Boolean).join(" · ").replaceAll("_", " ");
    return (
      <button
        key={`${item.kind}-${item.run.id}`}
        type="button"
        className="control-list__row inbox-list__item"
        onClick={() => router.push(buildRunsHref({ runId: item.run.id }))}
      >
        <div className="control-list__title">{item.title}</div>
        {metadata && <div className="control-list__meta">{softenOperatorText(metadata)}</div>}
        <div className="panel__muted">{softenOperatorText(item.summary)}</div>
        {item.latestEvent?.timestamp ? (
          <div className="control-list__meta">
            Latest event: {formatEventTime(item.latestEvent.timestamp)}
          </div>
        ) : null}
      </button>
    );
  }

  function renderGroup(group: InboxGroup) {
    return (
      <section key={group.id} className="control-surface">
        <div className="control-section__header">
          <div>
            <h3 className="control-section__title">{group.title}</h3>
            <div className="control-section__summary">{group.summary}</div>
          </div>
          <span
            className={`control-chip ${
              group.badgeTone === "warning" ? "control-chip--attention" : ""
            }`}
          >
            {group.items.length}
          </span>
        </div>
        <div className="control-list">{group.items.map(renderItem)}</div>
      </section>
    );
  }

  return (
    <div className="app inbox">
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
        <div className="detail">
          <DetailHeader
            title="Inbox"
            subtitle={checkedAt ? `Recent runs · Last checked at ${checkedAt}` : "Approvals, alerts and active runs"}
            onMenu={() => setSidebarOpen(true)}
            onBack={() => router.push("/runs")}
            backLabel="Open runs"
            actions={
              <button
                type="button"
                className="button button--ghost"
                onClick={() => loadInbox()}
                disabled={loading || !userId || !clientId}
              >
                {loading ? "Refreshing..." : "Refresh"}
              </button>
            }
          />

          {!userId || !clientId ? <WorkspaceState title="Sign in and select a workspace to check your inbox" />
            : loading ? <WorkspaceState title="Checking recent runs…" />
            : error ? <WorkspaceState title="Couldn’t check your inbox" detail={error} retry={loadInbox} />
            : <>
              {partial && <p role="alert" className="panel__notice panel__notice--warning">
                Some run details are missing. Open Runs to check approvals and alerts.
              </p>}
              {nextAction ? <>
                <section className="inbox-priority">
                  <div>
                    <h3>{nextAction.label}</h3>
                    <p>{softenOperatorText(nextAction.summary)}</p>
                  </div>
                  <button type="button" className="button button--primary"
                    onClick={() => router.push(nextAction.href)}>{nextAction.cta}</button>
                </section>
                <section className="control-grid control-grid--compact control-grid--full">
                  {groups.filter((group) => group.items.length).map(renderGroup)}
                </section>
              </> : !partial && <WorkspaceState clear title="Nothing needs your attention"
                detail="No approvals, alerts or active runs were found in the recent runs checked."
                action="Review insights" href="/learnings" />}
            </>}
        </div>
      </main>
    </div>
  );
}
