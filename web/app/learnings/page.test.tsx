import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React, { type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import LearningsPage from "./page";

const pushMock = vi.fn();
const getOverviewSummaryMock = vi.fn();
const getOverviewChangesMock = vi.fn();
const listAgentRunsMock = vi.fn();
const getAgentRunEventsMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("@clerk/nextjs", () => ({
  useUser: () => ({ user: { id: "user-a" } }),
}));

vi.mock("../../components/layout/Sidebar", () => ({
  Sidebar: () => null,
}));

vi.mock("../../components/layout/DetailHeader", () => ({
  DetailHeader: ({
    title,
    actions,
  }: {
    title: string;
    actions?: ReactNode;
  }) => (
    <header>
      <h1>{title}</h1>
      {actions}
    </header>
  ),
}));

vi.mock("../../lib/api", () => ({
  getOverviewSummary: (...args: unknown[]) => getOverviewSummaryMock(...args),
  getOverviewChanges: (...args: unknown[]) => getOverviewChangesMock(...args),
  listAgentRuns: (...args: unknown[]) => listAgentRunsMock(...args),
  getAgentRunEvents: (...args: unknown[]) => getAgentRunEventsMock(...args),
}));

describe("LearningsPage", () => {
  beforeEach(() => {
    pushMock.mockReset();
    getOverviewSummaryMock.mockReset();
    getOverviewChangesMock.mockReset();
    listAgentRunsMock.mockReset();
    getAgentRunEventsMock.mockReset();

    getOverviewSummaryMock.mockResolvedValue({
      kpis: {
        validation: { accuracy: 0.82, unlock_ready: false },
        protocol_readiness: { score: 64 },
        battery_health: { coverage_score: 0.71, redundancy_rate: 0.18 },
        simulation: { avg_lift: 0.24 },
        evidence: { avg_lift: 0.12 },
        experiments: {},
      },
    });

    getOverviewChangesMock.mockResolvedValue({
      latest_experiment: {
        name: "Variant sweep for premium landing page",
        winner_label: "Variant B",
      },
      latest_simulation_lesson: {
        summary: "Urgent buyers still miss shipping confidence signals.",
        confidence: 0.73,
      },
      top_gap_signals: [{ signal: "shipping clarity", count: 4 }],
      next_test: null,
    });

    listAgentRunsMock.mockResolvedValue({
      runs: [
        {
          id: "run-1",
          experiment_id: "exp-1",
          status: "failed",
          state: "validation_completed",
          objective: { objective: "policy_sensitive_checkout" },
        },
        {
          id: "run-2",
          experiment_id: "exp-2",
          status: "planned",
          state: "variants_ready",
        },
      ],
    });

    getAgentRunEventsMock.mockResolvedValue({
      events: [
        {
          id: "evt-1",
          status: "failed",
          capability_name: "publish_copy_revision",
          is_policy_event: true,
          timestamp: "2026-03-18T12:00:00Z",
        },
      ],
    });
  });

  it("renders compact learning summaries and follow-ups", async () => {
    render(<LearningsPage />);

    await waitFor(() => expect(getOverviewSummaryMock).toHaveBeenCalled());

    expect(
      await screen.findByText(/Variant sweep for premium landing page/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Validation accuracy/i)).toBeInTheDocument();
    expect(screen.getByText(/82%/i)).toBeInTheDocument();
    expect(screen.getAllByText(/shipping clarity/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Review validation gaps/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Decision signals/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Execution signals/i)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Experiment run · policy sensitive checkout/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Experiment exp-/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Recent policy signal on publish copy revision/i)).toBeInTheDocument();
    expect(screen.queryByText(/Recent policy signal on publish_copy_revision/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Review recent decisions/i)).toBeInTheDocument();
    expect(getAgentRunEventsMock).toHaveBeenCalledTimes(1);
    expect(getAgentRunEventsMock).toHaveBeenCalledWith(
      "run-1",
      { limit: 12, event_type: "all" },
      "user-a",
    );
  });

  it.each([0, 69, 70, 100])("uses the API's 100-point readiness scale for %i", async (score) => {
    getOverviewSummaryMock.mockResolvedValue({ kpis: {
      validation: { verified_runs: 0, accuracy: 0, unlock_ready: false, required_runs: 10 },
      protocol_readiness: { score }, battery_health: {}, simulation: {}, evidence: {},
    } });
    render(<LearningsPage />);
    expect(await screen.findByText(`${score}/100`)).toBeInTheDocument();
    expect(screen.queryAllByText("Improve protocol readiness")).toHaveLength(score < 70 ? 1 : 0);
    expect(screen.getByText("No verified runs")).toBeInTheDocument();
    expect(screen.getByText(/0 of 10 required runs verified/)).toBeInTheDocument();
  });

  it("navigates from a follow-up action", async () => {
    const user = userEvent.setup();
    render(<LearningsPage />);

    await user.click(await screen.findByRole("button", { name: "Open validation" }));
    expect(pushMock).toHaveBeenCalledWith("/validation");
  });

  it("links the original experiment and run and keeps the first recommendation unique", async () => {
    const user = userEvent.setup();
    getOverviewChangesMock.mockResolvedValue({ latest_experiment: { id: "trail", name: "Trail shoes" } });
    render(<LearningsPage />);
    await user.click(await screen.findByRole("button", { name: "Trail shoes" }));
    expect(pushMock).toHaveBeenCalledWith("/experiments?experiment_id=trail");
    await user.click(screen.getByRole("button", { name: /policy sensitive checkout/i }));
    expect(pushMock).toHaveBeenCalledWith("/runs?run_id=run-1");
    expect(screen.getAllByText("Review validation gaps")).toHaveLength(1);
    expect(screen.getByText("Simulated lift")).toBeInTheDocument();
    expect(screen.getByText("Evidence-backed lift")).toBeInTheDocument();
  });

  it("does not infer validation gaps during loading or on a failed refresh", async () => {
    const user = userEvent.setup();
    render(<LearningsPage />);
    expect(screen.getByRole("status")).toHaveTextContent(/Checking results/);
    expect(screen.queryByRole("button", { name: "Open validation" })).not.toBeInTheDocument();
    await screen.findByText("Review validation gaps");
    getOverviewSummaryMock.mockRejectedValueOnce(new Error("Results unavailable"));
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Results unavailable");
    expect(screen.queryByText("Review validation gaps")).not.toBeInTheDocument();
    expect(screen.queryByText("82%")).not.toBeInTheDocument();
  });

  it("reports missing event history without calling the available evidence stable", async () => {
    getOverviewSummaryMock.mockResolvedValue({ kpis: {
      validation: {}, protocol_readiness: {}, battery_health: {}, simulation: {}, evidence: {},
    } });
    getOverviewChangesMock.mockResolvedValue({ top_gap_signals: [] });
    getAgentRunEventsMock.mockRejectedValue(new Error("Event history unavailable"));
    render(<LearningsPage />);
    expect(await screen.findByText(/Event history unavailable for 1 run/)).toBeInTheDocument();
    expect(screen.getByText(/Some information is unavailable/)).toBeInTheDocument();
    expect(screen.queryByText("Review validation gaps")).not.toBeInTheDocument();
    expect(screen.queryByText(/No signals found/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Other follow-ups/)).not.toBeInTheDocument();
  });
});
