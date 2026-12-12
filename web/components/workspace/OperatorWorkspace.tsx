"use client";
import Link from "next/link";
import { fromConversation } from "../../lib/routes";
import React, { useMemo } from "react";
import type { AgentRun } from "../../lib/types";
import { restoreWorkspaceMessages } from "../agent/operatorChatHistory";
import { OperatorConsoleChat } from "../agent/OperatorConsoleChat";
import { RunCreationDecision } from "./RunCreationDecision";
import { useOperatorWorkspace } from "./useOperatorWorkspace";
import { WorkspaceShell } from "./WorkspaceShell";
import { WorkspaceDetails } from "./WorkspaceDetails";
import { WorkspaceOutcome } from "./WorkspaceOutcome";
import { SessionRunControls } from "../providers/SessionRunControls";
import { ObjectiveComposer } from "./ObjectiveComposer";
import { RunProgress } from "./RunProgress";

export function OperatorWorkspace({ workspace, runs, userId }: {
  workspace: ReturnType<typeof useOperatorWorkspace>; runs: AgentRun[]; userId: string | null;
}) {
  const { history, reply, busy, error } = workspace;
  const messages = useMemo(() => restoreWorkspaceMessages(history), [history]);
  const empty = !history && !busy;
  return <WorkspaceShell conversations={workspace.conversations} activeId={history?.session_id}
    title={history?.confirmed_proposal?.preflight.parameters.objective.goal || "Commerce workspace"}
    subtitle={history?.confirmed_proposal?.preflight.scope.experiment ?? "Scout · Commerce assistant"}
    onNew={workspace.reset} onSelect={(id) => void workspace.select(id)} details={<WorkspaceDetails history={history} proposal={workspace.proposal} />}>
    {(evidenceTarget) => <div className={`workspace-conversation-body ${empty ? "is-empty" : ""}`}>
      {empty && <div className="workspace-welcome"><p className="workspace-eyebrow">New conversation</p><h1>What would you like to improve?</h1><p>Describe your goal for an existing experiment. Scout will prepare a plan for you to review.</p></div>}
      {!userId && <p>Sign in to start or continue a conversation.</p>}
      {userId && !workspace.ready && <p>Select a tenant to start or continue a conversation.</p>}
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">Loading conversation…</p>}
      {history?.turns_has_more && <button className="workspace-text-button" type="button" disabled={workspace.loadingOlder} onClick={() => void workspace.loadOlderTurns()}>{workspace.loadingOlder ? "Loading older messages…" : "Load older messages"}</button>}
      {history?.has_more && <p className="workspace-note">Older creation proposals are outside this view. The latest 100 are shown.</p>}
      {history?.run ? <>
        <RunProgress history={history} busy={busy} refresh={workspace.refresh} />
        <details className="workspace-creation-record"><summary>Run creation decision</summary><RunCreationDecision proposal={history.confirmed_proposal ?? null} receipt={workspace.receipt} busy={busy} onConfirm={() => void workspace.confirm()} /></details>
        {history.actions_has_more && <p>The action list is partial. Inspect Runs for older actions.</p>}
        <OperatorConsoleChat key={`${workspace.generation}:${history.session_id}`} run={history.run} actions={history.actions} events={history.events} userId={userId}
          selectedAction={null} nextRecommendedAction={{ action: null, guardrails: [], hint: "Ask about the next action" }} presentation="workspace" detailsTarget={evidenceTarget}
          outcomeContent={<WorkspaceOutcome sessionId={history.session_id} run={history.run} outcome={history.outcome} />}
          draftValue={workspace.draft} onDraftChange={workspace.setDraft} showCreationDecision={false} initialSessionId={history.session_id} initialMessages={messages} executionControls={<SessionRunControls key={history.run.id} run={history.run} actions={history.actions} onRefresh={workspace.refresh} />} onCommandCommitted={workspace.refresh} />
      </> : <>
        {(history?.turns ?? []).map((turn) => <div className={`workspace-message workspace-message--${turn.speaker}`} key={turn.id}><small>{turn.speaker === "user" ? "You" : "Scout"}</small><p>{turn.content}</p></div>)}
        {reply?.state === "clarification" && <section className="workspace-review" aria-label="Choose experiment"><h2>Choose an experiment</h2>
          {(reply.candidates ?? []).map((candidate) => <button type="button" key={candidate.id} disabled={busy} onClick={() => void workspace.choose(candidate.id)}>{candidate.name}{candidate.product_name ? ` · ${candidate.product_name}` : ""}</button>)}
          {reply.has_more && <p>More experiments are available. Find the exact name in Experiments.</p>}
          {!reply.candidates?.length && <p>No experiment is available in this tenant. <Link href={fromConversation("/experiments", history?.session_id)}>Set up an experiment</Link> first.</p>}
        </section>}
        <RunCreationDecision proposal={workspace.proposal} receipt={workspace.receipt} busy={busy} onConfirm={() => void workspace.confirm()} />
        <ObjectiveComposer workspace={workspace} />
        <details className="workspace-recent-runs"><summary>Continue a recent run</summary><label htmlFor="existing-run">Choose a run</label><select id="existing-run" value="" disabled={busy || !workspace.ready} onChange={(event) => { if (event.target.value) void workspace.open(event.target.value); }}>
          <option value="">Choose a run</option>{runs.map((run) => <option key={run.id} value={run.id}>{String(run.objective?.goal ?? run.id)} · {run.status}</option>)}
        </select></details>
      </>}
    </div>}
  </WorkspaceShell>;
}
