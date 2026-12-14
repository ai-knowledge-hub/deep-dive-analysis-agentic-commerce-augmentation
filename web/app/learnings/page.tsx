"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAppUser } from "../../lib/auth";

import { formatAgentRunLabel } from "../../components/agent-runs/agentRunLabels";
import { DetailHeader } from "../../components/layout/DetailHeader";
import { Sidebar } from "../../components/layout/Sidebar";
import {
  InsightsStartGuide,
  type InsightRecommendation,
} from "../../components/learnings/InsightsStartGuide";
import {
  getAgentRunEvents,
  getOverviewChanges,
  getOverviewSummary,
  listAgentRuns,
} from "../../lib/api";
import { formatOperatorActionName } from "../../lib/operatorDisplayLanguage";
import { buildExperimentHref, buildRunsHref } from "../../lib/routes";
import type {
  AgentRun,
  AgentRunEvent,
  OverviewChangesResponse,
  OverviewSummaryResponse,
} from "../../lib/types";

type LearningSignal = {
  run: AgentRun;
  event: AgentRunEvent;
  title: string;
  summary: string;
  category: "policy" | "failure" | "execution";
};

function formatPercent(value?: number | null): string {
  if (value == null || Number.isNaN(value)) return "Unavailable";
  return `${Math.round(value * 100)}%`;
}

function formatDecimal(value?: number | null): string {
  if (value == null || Number.isNaN(value)) return "Unavailable";
  return value.toFixed(2);
}

function formatDateTime(value?: string | null): string {
  if (!value) return "time unavailable";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "time unavailable";
  return parsed.toLocaleString();
}

function buildSignal(run: AgentRun, event: AgentRunEvent): LearningSignal {
  const status = String(event.status || "").toLowerCase();
  const category = event.is_policy_event
    ? "policy"
    : status === "failed"
      ? "failure"
      : "execution";
  const title = formatAgentRunLabel(run);
  const summary =
    event.note ||
    `Recent ${category} signal on ${formatOperatorActionName(event.capability_name ?? "the active workflow")}.`;
  return { run, event, title, summary, category };
}

function isLearningCandidateRun(run: AgentRun): boolean {
  const status = String(run.status || "").toLowerCase();
  return (
    Boolean(run.requires_approval) ||
    ["failed", "completed", "executed", "running", "paused"].includes(status)
  );
}

function pickInterestingEvent(events: AgentRunEvent[]): AgentRunEvent | null {
  return (
    [...events]
      .reverse()
      .find((event) => {
        const status = String(event.status || "").toLowerCase();
        return (
          Boolean(event.is_policy_event) ||
          status === "failed" ||
          status === "executed" ||
          status === "completed"
        );
      }) ?? null
  );
}

function buildRecommendations(
  { kpis }: OverviewSummaryResponse,
  changes: OverviewChangesResponse,
  signals: LearningSignal[],
  missingEvents: number,
): InsightRecommendation[] {
  const recommendations: InsightRecommendation[] = [];
  const { verified_runs: verified, required_runs: required, unlock_ready: ready } = kpis.validation;
  if (ready === false) {
    recommendations.push({
      title: "Review validation gaps",
      summary: verified != null && required != null && verified < required
        ? `${verified} of ${required} required runs verified. Check the remaining results before expanding automation.`
        : "Validation requirements are still unmet. Check accuracy and the number of verified runs.",
      href: "/validation",
      cta: "Open validation",
    });
  }
  const score = kpis.protocol_readiness.score;
  if (score != null && score < 70) {
    recommendations.push({
      title: "Improve protocol readiness",
      summary: "Check which product details external agents still need.",
      href: "/alignment",
      cta: "Open alignment",
    });
  }
  const gap = changes.top_gap_signals?.[0];
  if (gap?.signal) {
    recommendations.push({
      title: "Test the most frequent gap",
      summary: `Plan a comparison that addresses “${gap.signal}”.`,
      href: "/experiments",
      cta: "Open experiments",
    });
  }
  if (signals.some((signal) => signal.category !== "execution")) {
    recommendations.push({
      title: "Review recent decisions",
      summary: "Check whether a failure or policy event needs your attention.",
      href: "/interventions",
      cta: "Open interventions",
    });
  }
  if (!recommendations.length) {
    recommendations.push({
      title: "Review recent runs",
      summary: missingEvents || ready == null || score == null
        ? "Some information is unavailable. Check the run history before deciding what to do next."
        : "No follow-ups surfaced in the available data. Check outcomes in Runs.",
      href: "/runs",
      cta: "View run history",
    });
  }
  return recommendations;
}

type Insights = {
  summary: OverviewSummaryResponse;
  changes: OverviewChangesResponse;
  signals: LearningSignal[];
  missingEvents: number;
};

function InsightDetails({ data, onOpen }: { data: Insights; onOpen: (href: string) => void }) {
  const { summary, changes, signals, missingEvents } = data;
  const { validation, protocol_readiness, battery_health, simulation, evidence } = summary.kpis;
  const experiment = changes.latest_experiment;
  const lesson = changes.latest_simulation_lesson;
  const gap = changes.top_gap_signals?.[0];
  const recommendations = buildRecommendations(summary, changes, signals, missingEvents);
  const groups = [
    { title: "Decision signals", items: signals.filter((item) => item.category !== "execution") },
    { title: "Execution signals", items: signals.filter((item) => item.category === "execution") },
  ];

  return (
    <>
      <InsightsStartGuide recommendations={recommendations} onOpen={onOpen} />
      <div className="insight-columns">
        <section className="review-section" id="changes" aria-labelledby="changes-title" tabIndex={-1}>
          <h3 id="changes-title">What changed</h3>
          <dl className="insight-changes">
            <div>
              <dt>Latest experiment</dt>
              <dd>
                {experiment?.id ? (
                  <button type="button" onClick={() => onOpen(buildExperimentHref(experiment.id))}>
                    {experiment.name || "Open latest experiment"}
                  </button>
                ) : experiment?.name || "No experiment recorded"}
                {experiment?.winner_label && <small>Winner · {experiment.winner_label}</small>}
              </dd>
            </div>
            <div>
              <dt>Latest simulation lesson</dt>
              <dd>{lesson?.summary || "No lesson recorded"}
                {lesson?.confidence != null && <small>Confidence · {formatDecimal(lesson.confidence)}</small>}
              </dd>
            </div>
            <div>
              <dt>Most frequent gap · Last 30 days</dt>
              <dd>{gap?.signal ? `${gap.signal} · ${gap.count} ${gap.count === 1 ? "mention" : "mentions"}`
                : "No gap recorded"}</dd>
            </div>
          </dl>
        </section>
        <section className="review-section" id="readiness" aria-labelledby="readiness-title" tabIndex={-1}>
          <h3 id="readiness-title">Readiness</h3>
          <dl className="insight-metrics">
            <div><dt>Validation accuracy</dt><dd>{validation.verified_runs === 0 ? "No verified runs" : formatPercent(validation.accuracy)}</dd></div>
            <div><dt>Validation requirements</dt>
              <dd>{validation.unlock_ready == null ? "Unavailable" : validation.unlock_ready ? "Met" : "Not met"}</dd>
            </div>
            <div><dt>Protocol readiness</dt><dd>{protocol_readiness.score == null ? "Unavailable" : `${protocol_readiness.score}/100`}</dd></div>
            <div><dt>Battery coverage</dt><dd>{formatPercent(battery_health.coverage_score)}</dd></div>
            <div><dt>Query redundancy</dt><dd>{formatPercent(battery_health.redundancy_rate)}</dd></div>
            <div><dt>Simulated lift</dt><dd>{formatDecimal(simulation.avg_lift)}</dd></div>
            <div><dt>Evidence-backed lift</dt><dd>{formatDecimal(evidence.avg_lift)}</dd></div>
          </dl>
        </section>
      </div>

      <section className="review-section" id="signals" aria-labelledby="signals-title" tabIndex={-1}>
        <h3 id="signals-title">Run signals <span>{signals.length}</span></h3>
        {missingEvents > 0 && (
          <p role="status">Event history unavailable for {missingEvents} {missingEvents === 1 ? "run" : "runs"}. Refresh to try again.</p>
        )}
        {!signals.length && !missingEvents && <p>No signals found in recent runs.</p>}
        {groups.map(({ title, items }) => items.length > 0 && (
          <div key={title} className="insight-signals">
            <h4>{title}</h4>
            {items.map(({ run, event, category, title: runLabel, summary: note }) => (
              <button key={run.id} type="button" onClick={() => onOpen(buildRunsHref({ runId: run.id }))}>
                <strong>{runLabel}</strong>
                <span>{note}</span>
                <small>{category} · {run.status || "unknown"} · {formatDateTime(event.timestamp)}</small>
              </button>
            ))}
          </div>
        ))}
      </section>

      {recommendations.length > 1 && (
        <section className="review-section" id="follow-ups" aria-labelledby="follow-ups-title" tabIndex={-1}>
          <h3 id="follow-ups-title">Other follow-ups</h3>
          {recommendations.slice(1).map((item) => (
            <div className="insight-follow-up" key={item.href}>
              <div><h4>{item.title}</h4><p>{item.summary}</p></div>
              <button type="button" className="button button--ghost" onClick={() => onOpen(item.href)}>
                {item.cta}
              </button>
            </div>
          ))}
        </section>
      )}
    </>
  );
}

export default function LearningsPage() {
  const { user } = useAppUser();
  return <InsightsWorkspace key={user?.id} userId={user?.id ?? null} />;
}

function InsightsWorkspace({ userId }: { userId: string | null }) {
  const router = useRouter();
  const [data, setData] = useState<Insights | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isSidebarOpen, setSidebarOpen] = useState(false);

  const loadLearnings = useCallback(async () => {
    if (!userId) return;
    setLoading(true);
    setError(null);
    try {
      const [summaryData, changesData, runsResponse] = await Promise.all([
        getOverviewSummary("client", 30, userId),
        getOverviewChanges("client", 30, userId),
        listAgentRuns({ limit: 8 }, userId),
      ]);
      const runs = runsResponse.runs ?? [];
      const eventCandidates = runs.filter(isLearningCandidateRun).slice(0, 6);
      const eventRows = await Promise.allSettled(
        eventCandidates.map(async (run) => {
          const response = await getAgentRunEvents(run.id, { limit: 12, event_type: "all" }, userId);
          const interesting = pickInterestingEvent(response.events ?? []);
          return interesting ? buildSignal(run, interesting) : null;
        }),
      );
      setData({
        summary: summaryData,
        changes: changesData,
        signals: eventRows.flatMap((row) => row.status === "fulfilled" && row.value ? [row.value] : []),
        missingEvents: eventRows.filter((row) => row.status === "rejected").length,
      });
    } catch (err) {
      setData(null);
      setError(err instanceof Error ? err.message : "Unable to load insights.");
    } finally {
      setLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    void loadLearnings();
  }, [loadLearnings]);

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
            title="Insights"
            subtitle="Review recent findings and decide what to test next."
            onMenu={() => setSidebarOpen(true)}
            onBack={() => router.push("/runs")}
            backLabel="Open runs"
            actions={
              <button
                type="button"
                className="button button--ghost"
                onClick={() => loadLearnings()}
                disabled={loading || !userId}
              >
                {loading && userId ? "Refreshing…" : "Refresh"}
              </button>
            }
          />

          {!userId ? <p>Sign in to review insights.</p> : loading ? (
            <p className="panel__muted" role="status">Checking results and run history…</p>
          ) : error ? (
            <p role="alert" className="panel__notice panel__notice--error">{error} Refresh to try again.</p>
          ) : data && <InsightDetails data={data} onOpen={(href) => router.push(href)} />}
        </div>
      </main>
    </div>
  );
}
