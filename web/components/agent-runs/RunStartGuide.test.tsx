import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { RunStartGuide } from "./RunStartGuide";
import type { AgentAction, AgentRun } from "../../lib/types";

describe("RunStartGuide cancellation", () => {
  it.each(["canceled", "cancelled"])("routes %s runs with pending work to the receipt instead of execution", async (status) => {
    const onApprove = vi.fn();
    const onOpenInterventions = vi.fn();
    render(<RunStartGuide
      selectedRun={{ id: "run-a", status } as AgentRun}
      nextRecommendedAction={{ action: { id: "action-a", rationale: "Pending work" } as AgentAction, guardrails: [], hint: "Continue" }}
      loading={false}
      onApprove={onApprove}
      onOpenInterventions={onOpenInterventions}
      onReviewAction={vi.fn()}
    />);
    expect(screen.getByText(/This run is terminal/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start or step run" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve next action" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "View cancellation record" }));
    expect(onOpenInterventions).toHaveBeenCalledOnce();
    expect(onApprove).not.toHaveBeenCalled();
  });
});

describe("Run guidance", () => {
  it.each([
    ["completed", "View outcome"],
    ["failed", "Open interventions"],
    ["paused", "View controls"],
    ["running", "View timeline"],
  ])("offers a review path for a %s run", (status, label) => {
    const proposal = ["completed", "failed"].includes(status) ? { id: "old" } as AgentAction : null;
    render(<RunStartGuide
      selectedRun={{ id: "run", status } as AgentRun}
      nextRecommendedAction={{ action: proposal, guardrails: [], hint: "Check the run" }}
      loading={false}
      onApprove={vi.fn()}
      onOpenInterventions={vi.fn()}
      onReviewAction={vi.fn()}
    />);
    expect(screen.getByRole("button", { name: label })).toBeVisible();
    expect(screen.queryByRole("button", { name: /approve|start run|step run/i })).not.toBeInTheDocument();
  });

  it("keeps a blocked proposal available for inspection without offering approval", async () => {
    const review = vi.fn();
    const approve = vi.fn();
    render(<RunStartGuide
      selectedRun={{ id: "run", status: "planned" } as AgentRun}
      nextRecommendedAction={{
        action: { id: "variant", capability_name: "run_variant" } as AgentAction,
        guardrails: ["Action budget reached."], hint: "",
      }}
      loading={false}
      onApprove={approve}
      onOpenInterventions={vi.fn()}
      onReviewAction={review}
    />);
    expect(screen.getByText(/Action budget reached/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Approve next action" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Review action detail" }));
    expect(review).toHaveBeenCalledWith("variant");
    expect(approve).not.toHaveBeenCalled();
  });
});
