import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApprovalRenewalControls } from "./ApprovalRenewalControls";

const review = { proposal_digest: "exact-digest", proposal: { proposal_id: "refresh", expires_at: "2099-01-01T00:00:00Z", proof: { completed_actions: 4 } } };
const props = { clientId: "tenant", runId: "saved-run", actionId: "action-5", onRefresh: vi.fn().mockResolvedValue(undefined) };
beforeEach(() => {
  props.onRefresh.mockClear();
  vi.stubGlobal("fetch", vi.fn(async (_url, init) => {
    const { operation } = JSON.parse(String(init?.body));
    return new Response(JSON.stringify(operation === "approval_renewal_state" ? { available: true } : review));
  }));
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("separates read, review, exact confirmation and later execution", async () => {
  render(<ApprovalRenewalControls {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "Review approval refresh" }));
  const confirm = await screen.findByRole("button", { name: "Confirm fresh approval request" });
  expect(screen.getByText(/4 completed action/)).toBeInTheDocument();
  expect(props.onRefresh).not.toHaveBeenCalled();
  fireEvent.click(confirm);
  await waitFor(() => expect(props.onRefresh).toHaveBeenCalledOnce());
  expect(vi.mocked(fetch).mock.calls.map((call) => JSON.parse(String(call[1]?.body)))).toEqual([
    { client_id: "tenant", operation: "approval_renewal_state", run_id: "saved-run", action_id: "action-5" },
    { client_id: "tenant", operation: "prepare_approval_renewal", run_id: "saved-run", action_id: "action-5" },
    { client_id: "tenant", operation: "confirm_approval_renewal", run_id: "saved-run", action_id: "action-5", proposal_id: "refresh", proposal_digest: "exact-digest" },
  ]);
});

it("refreshes an elapsed review in place and never confirms on returning to the tab", async () => {
  const now = Date.now();
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ available: true })))
    .mockResolvedValueOnce(new Response(JSON.stringify({ ...review, proposal: { ...review.proposal, expires_at: new Date(now + 300000).toISOString() } })));
  render(<ApprovalRenewalControls {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "Review approval refresh" }));
  const confirm = await screen.findByRole("button", { name: "Confirm fresh approval request" });
  vi.useFakeTimers(); vi.setSystemTime(now + 3600000);
  await act(async () => { window.dispatchEvent(new Event("focus")); });
  expect(confirm).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("This review expired");
  vi.useRealTimers();
  fireEvent.click(screen.getByRole("button", { name: "Refresh review" }));
  await waitFor(() => expect(confirm).toBeEnabled());
  expect(props.onRefresh).not.toHaveBeenCalled();
  expect(vi.mocked(fetch).mock.calls.some((call) => JSON.parse(String(call[1]?.body)).operation === "confirm_approval_renewal")).toBe(false);
});

it("does not apply a delayed review after leaving the selected run", async () => {
  let resolve: (value: Response) => void = () => {};
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ available: true })))
    .mockImplementationOnce(() => new Promise<Response>((done) => { resolve = done; }));
  const view = render(<ApprovalRenewalControls {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "Review approval refresh" }));
  view.unmount();
  await act(async () => { resolve(new Response(JSON.stringify(review))); });
  expect(props.onRefresh).not.toHaveBeenCalled();
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("shows a failed confirmation and preserves the review for retry", async () => {
  render(<ApprovalRenewalControls {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "Review approval refresh" }));
  const confirm = await screen.findByRole("button", { name: "Confirm fresh approval request" });
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Saved work changed; review again" }), { status: 409 }));
  fireEvent.click(confirm);
  expect(await screen.findByRole("alert")).toHaveTextContent("Saved work changed");
  expect(props.onRefresh).not.toHaveBeenCalled();
});

it("recovers a failed view refresh after confirmation without sending the decision twice", async () => {
  props.onRefresh.mockRejectedValueOnce(new Error("View refresh unavailable"));
  render(<ApprovalRenewalControls {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "Review approval refresh" }));
  fireEvent.click(await screen.findByRole("button", { name: "Confirm fresh approval request" }));
  expect(await screen.findByText(/Fresh approval request recorded/)).toBeInTheDocument();
  const refresh = await screen.findByRole("button", { name: "Refresh saved run" });
  await waitFor(() => expect(refresh).toBeEnabled());
  fireEvent.click(refresh);
  await waitFor(() => expect(props.onRefresh).toHaveBeenCalledTimes(2));
  expect(vi.mocked(fetch).mock.calls.filter((call) => JSON.parse(String(call[1]?.body)).operation === "confirm_approval_renewal")).toHaveLength(1);
});
