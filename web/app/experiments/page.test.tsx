import React from "react";
import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import Page from "./page";

let params = new URLSearchParams();
vi.mock("next/navigation", () => ({ useSearchParams: () => params }));
vi.mock("../../lib/auth", () => ({ useAppUser: () => ({ user: { id: "human" } }) }));
vi.mock("../../components/tenant/TenantProvider", () => ({ useTenant: () => ({ clientId: "tenant" }) }));
vi.mock("./ExperimentHistoryWorkspace", () => ({ default: () => <p>Historical validation: 20 verified</p> }));
vi.mock("../../components/experiments/RunExperimentResults", () => ({ RunExperimentResults: ({ runId }: { runId: string }) => <p>Results for {runId}</p> }));
beforeEach(() => { params = new URLSearchParams(); });

it("keeps historical experiment progress out of a run result", () => {
  params = new URLSearchParams("experiment_id=experiment&run_id=saved-run");
  render(<Page />);
  expect(screen.getByText("Results for saved-run")).toBeInTheDocument();
  expect(screen.queryByText(/20 verified/)).not.toBeInTheDocument();
});

it("preserves the experiment history view without a run context", () => {
  params = new URLSearchParams("experiment_id=experiment");
  render(<Page />);
  expect(screen.getByText(/20 verified/)).toBeInTheDocument();
});

it("does not fall back to history when a run link has incomplete scope", () => {
  params = new URLSearchParams("run_id=saved-run");
  render(<Page />);
  expect(screen.getByRole("alert")).toHaveTextContent("experiment reference is missing");
  expect(screen.queryByText(/20 verified/)).not.toBeInTheDocument();
});
