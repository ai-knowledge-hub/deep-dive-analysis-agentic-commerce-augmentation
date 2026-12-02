import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { getAgentRun, getAgentRunCompletion, listExperimentMetrics } from "../../lib/api";
import { workspaceRequest } from "../../lib/workspace";
import { RunExperimentResults } from "./RunExperimentResults";

vi.mock("../../lib/api", () => ({ getAgentRun: vi.fn(), getAgentRunCompletion: vi.fn(), listExperimentMetrics: vi.fn() }));
vi.mock("../../lib/workspace", () => ({ workspaceRequest: vi.fn() }));
const run = { id: "run", experiment_id: "experiment", client_id: "tenant", objective: { goal: "Compare one candidate" } };
const action = { id: "baseline", capability_name: "run_control_baseline", status: "executed", outputs: { metric_id: "exact", variant_id: "control" }, receipt_id: "host-completion:effect" };
const completion = { workflow_id: "run", tenant_id: "tenant", authoritative_decision: { status: "incomplete" }, projection: { freshness: "current" }, accepted_results: [{ task_id: "baseline", validation_status: "accepted" }] };
const metric = { id: "exact", experiment_id: "experiment", variant_id: "control", metrics: { wins: 0, total_runs: 5, win_rate: 0, avg_score: 0.4014, snapshot_version: 1, retrieval_fallback_runs: 0 } };
const props = { runId: "run", experimentId: "experiment", clientId: "tenant", userId: "human" };
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(getAgentRun).mockResolvedValue({ run, actions: [action, { id: "validation", capability_name: "request_synthetic_validation", status: "proposed" }] } as never);
  vi.mocked(getAgentRunCompletion).mockResolvedValue({ completion } as never);
  vi.mocked(listExperimentMetrics).mockResolvedValue({ metrics: [{ ...metric, id: "newer", metrics: { wins: 99, win_rate: 1 } }, metric] });
});

it("shows the exact accepted metric and pending run validation, separate from history", async () => {
  render(<RunExperimentResults {...props} />);
  expect(await screen.findByText("0.4014")).toBeInTheDocument();
  expect(screen.getByText("0 / 5")).toBeInTheDocument();
  expect(screen.getByText("0%")).toBeInTheDocument();
  expect(screen.getByText(/Pending — this run has no accepted/)).toBeInTheDocument();
  expect(screen.queryByText("99")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "View experiment history" })).toHaveAttribute("href", "/experiments?experiment_id=experiment");
});

it.each(["stale", "not accepted"])("withholds unverified measurements: %s", async (state) => {
  vi.mocked(getAgentRunCompletion).mockResolvedValue({ completion: { ...completion, projection: { freshness: state === "stale" ? "stale" : "current" }, accepted_results: state === "stale" ? completion.accepted_results : [] } } as never);
  render(<RunExperimentResults {...props} />);
  expect(await screen.findByText(/Objective completion:/)).toBeInTheDocument();
  expect(screen.queryByText("0.4014")).not.toBeInTheDocument();
});

it("rejects a metric substituted from another variant", async () => {
  vi.mocked(listExperimentMetrics).mockResolvedValue({ metrics: [{ ...metric, variant_id: "another-variant" }] });
  render(<RunExperimentResults {...props} />);
  expect(await screen.findByText(/exact metric record is not available/)).toBeInTheDocument();
  expect(screen.queryByText("0.4014")).not.toBeInTheDocument();
});

it("discards a delayed result when the selected tenant changes", async () => {
  let finish!: (value: unknown) => void;
  vi.mocked(getAgentRun).mockImplementationOnce(() => new Promise((resolve) => { finish = resolve as typeof finish; }));
  const { rerender } = render(<RunExperimentResults {...props} />);
  rerender(<RunExperimentResults {...props} clientId="other-tenant" />);
  finish({ run, actions: [action] });
  expect(await screen.findByRole("alert")).toHaveTextContent("unavailable");
  expect(screen.queryByText("0.4014")).not.toBeInTheDocument();
});

it("returns to chat through the owner-scoped saved-run workspace operation", async () => {
  vi.mocked(workspaceRequest).mockRejectedValue(new Error("test stops before navigation"));
  render(<RunExperimentResults {...props} />);
  await userEvent.click(screen.getByRole("button", { name: "Back to chat" }));
  await waitFor(() => expect(workspaceRequest).toHaveBeenCalledWith("tenant", { operation: "open", run_id: "run", reuse_existing: true }));
  expect(await screen.findByRole("alert")).toHaveTextContent("conversation could not be opened");
});

it("waits for identity and tenant without fetching or showing an endless loader", () => {
  render(<RunExperimentResults {...props} clientId="" userId={null} />);
  expect(screen.getByRole("status")).toHaveTextContent("Select a tenant and sign in");
  expect(getAgentRun).not.toHaveBeenCalled();
  expect(getAgentRunCompletion).not.toHaveBeenCalled();
});
