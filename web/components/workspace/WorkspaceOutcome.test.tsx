import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AgentRun } from "../../lib/types";
import type { WorkspaceOutcome as Outcome } from "../../lib/workspaceOutcome";
import { WorkspaceOutcome } from "./WorkspaceOutcome";
import { SessionRunControls } from "../providers/SessionRunControls";

const run = { id: "run", client_id: "tenant", status: "completed", objective: { provider_connection: { model: "reviewed-model" } } } as AgentRun;
const outcome: Outcome = {
  contract: "workspace-outcome.v1", scope: { tenant_id: "tenant", workflow_id: "run" }, state: "current",
  completion: { verified: true, status: "complete", decision_id: "decision", evaluated_at: "2026-12-12T12:00:00Z" },
  work: { executed: 9, included: 9, has_more: false },
  measurements: [{ role: "control", action_id: "control-action", metric_id: "exact-control", text: "Control baseline: 0 wins across 3 queries; average score 0.2983." }, { role: "candidate", action_id: "candidate-action", metric_id: "exact-candidate", text: "Candidate result: 0 wins across 3 queries; average score 0.3243." }],
  validation_jobs: [{ id: "job", status: "completed" }],
  charges: { state: "observed", coverage: "instrumented_openrouter_requests_only", unit: "openrouter_credits", observed_charge: "0.02014525", total_request_count: 10, included_request_count: 10, included_reported_request_count: 10, included_unreported_request_count: 0, has_more: false },
  next_decision: "Test on fresh buyer scenarios before recommending a change.",
  limitations: ["Current stock and delivery need separate evidence."], warnings: [],
  links: { run: "/runs?run_id=run", experiment: "/experiments?experiment_id=experiment", diagnostic: "/experiments?experiment_id=experiment#product-diagnostic" },
};

describe("saved outcome", () => {
  it("shows verified work, exact scores, cost and a review-only report handoff", () => {
    render(<WorkspaceOutcome run={run} outcome={outcome} />);
    const view = within(screen.getByRole("region", { name: "Run outcome" }));
    expect(view.getByRole("heading", { name: "Run completed" })).toBeVisible();
    expect(view.getByText(/9 of 9 included steps/)).toBeVisible();
    expect(view.getByText(/0.2983/)).toBeVisible();
    expect(view.getByText(/0.3243/)).toBeVisible();
    expect(view.getByText(/0.02014525 OpenRouter credits/)).toBeVisible();
    expect(view.getByText(/Internal simulation/)).toBeVisible();
    expect(view.getByText(/not a total cost or hard-cap guarantee/)).toBeVisible();
    expect(view.getByRole("link", { name: "Review buyer scenarios and diagnostic report" })).toHaveAttribute("href", outcome.links!.diagnostic);
    expect(view.queryByRole("button")).not.toBeInTheDocument();
    expect(view.getByText(/separately reviewed plan and approvals/)).toBeVisible();
  });
  it.each(["stale", "unavailable", "wrong-run", "wrong-tenant", "old-api"])("hides results and charges for %s", (fault) => {
    const changed = structuredClone(outcome);
    if (fault === "wrong-run") changed.scope.workflow_id = "other";
    else if (fault === "wrong-tenant") changed.scope.tenant_id = "other";
    else if (fault === "stale" || fault === "unavailable") changed.state = fault;
    render(<WorkspaceOutcome run={run} outcome={fault === "old-api" ? undefined : changed} />);
    expect(screen.getByRole("heading", { name: "Completion not verified" })).toBeVisible();
    expect(screen.queryByText(/0.02014525/)).not.toBeInTheDocument();
    expect(screen.queryByText(/0.3243/)).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(/Refresh run progress/);
  });
  it.each([null, "0"])("keeps unknown charges distinct from valid zero (%s)", (charge) => {
    render(<WorkspaceOutcome run={run} outcome={{ ...outcome, charges: { ...outcome.charges!, state: "partial", observed_charge: charge, included_reported_request_count: 1, included_unreported_request_count: 1, has_more: true } }} />);
    expect(screen.getByText(/pending or unknown charges/)).toBeVisible();
    expect(screen.getByText(/excludes additional request records/)).toBeVisible();
    expect(screen.getByText(charge === null ? /charges are unavailable/ : /0 OpenRouter credits/)).toBeVisible();
  });
  it.each(["failed", "canceled"])("a %s status cannot be presented as successful completion", (status) => {
    render(<WorkspaceOutcome run={{ ...run, status }} outcome={outcome} />);
    expect(screen.queryByRole("heading", { name: "Run completed" })).not.toBeInTheDocument();
    expect(screen.getByText(/final successful outcome is not verified/)).toBeVisible();
  });
  it("does not ask a finished run to reconnect or expose execution controls", () => {
    const refresh = vi.fn();
    const { container } = render(<SessionRunControls run={run} actions={[]} onRefresh={refresh} />);
    expect(container).toBeEmptyDOMElement();
    expect(refresh).not.toHaveBeenCalled();
  });
});
