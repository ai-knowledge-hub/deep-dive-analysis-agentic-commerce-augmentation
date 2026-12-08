import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SavedRunResume } from "./SavedRunResume";

const state = { available: true, action_id: "baseline", completed_actions: 1, recorded_charge: "0.002", original_ceiling: "5", maximum_replacement_ceiling: "4.99" };
const review = { proposal_digest: "exact-digest", proposal: { proposal_id: "reconnect", expires_at: "2099-01-01T00:00:00Z",
  binding: { model: "provider/first", ceiling: "4.99" }, funding: { original_ceiling: "5", recorded_charge: "0.002", remaining_credits: "4.998" } } };
beforeEach(() => { vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(review)))); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("explains saved progress and reconnects only on separate exact confirmation", async () => {
  const refresh = vi.fn().mockResolvedValue(undefined);
  render(<SavedRunResume clientId="tenant" runId="saved-run" state={state} connected onRefresh={refresh} />);
  expect(screen.getByText(/1 action\(s\) completed/)).toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Review reconnection" }));
  const confirm = await screen.findByRole("button", { name: "Confirm reconnection" });
  expect(screen.getByText(/Remaining original budget: 4.998/)).toBeInTheDocument();
  expect(refresh).not.toHaveBeenCalled();
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ reconnected: true, action_approval_granted: false })));
  fireEvent.click(confirm);
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  const bodies = vi.mocked(fetch).mock.calls.map((call) => JSON.parse(String(call[1]?.body)));
  expect(bodies).toEqual([
    { client_id: "tenant", operation: "prepare_connection_renewal", run_id: "saved-run", action_id: "baseline" },
    { client_id: "tenant", operation: "confirm_connection_renewal", run_id: "saved-run", action_id: "baseline", proposal_id: "reconnect", proposal_digest: "exact-digest" },
  ]);
});

it("lets an expired review be refreshed in place without confirming or restarting the run", async () => {
  const refresh = vi.fn();
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ ...review, proposal: { ...review.proposal, expires_at: "2020-01-01T00:00:00Z" } })));
  render(<SavedRunResume clientId="tenant" runId="saved-run" state={state} connected onRefresh={refresh} />);
  fireEvent.click(screen.getByRole("button", { name: "Review reconnection" }));
  expect(await screen.findByRole("button", { name: "Confirm reconnection" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Refresh reconnection review" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Confirm reconnection" })).toBeEnabled());
  expect(refresh).not.toHaveBeenCalled();
  expect(vi.mocked(fetch).mock.calls.every((call) => JSON.parse(String(call[1]?.body)).operation === "prepare_connection_renewal")).toBe(true);
});

it("rechecks review expiry when the user returns from another tab", async () => {
  const now = Date.now();
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ ...review, proposal: { ...review.proposal, expires_at: new Date(now + 300_000).toISOString() } })));
  render(<SavedRunResume clientId="tenant" runId="saved-run" state={state} connected onRefresh={async () => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Review reconnection" }));
  const confirm = await screen.findByRole("button", { name: "Confirm reconnection" });
  expect(confirm).toBeEnabled();
  vi.useFakeTimers(); vi.setSystemTime(now + 3_600_000);
  act(() => { window.dispatchEvent(new Event("focus")); });
  expect(confirm).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("This review expired");
  expect(fetch).toHaveBeenCalledTimes(1);
});
