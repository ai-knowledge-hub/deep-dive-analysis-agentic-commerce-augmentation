import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
const scope = vi.hoisted(() => ({ user: { id: "human" } as { id: string } | null, clientId: "tenant" }));
vi.mock("../../lib/auth", () => ({ useAppUser: () => ({ user: scope.user }) }));
vi.mock("../tenant/TenantProvider", () => ({ useTenant: () => ({ clientId: scope.clientId }) }));
import { useAIProviders } from "./AIProvidersContext";
import { AIProvidersProvider } from "./AIProvidersProvider";
import { AIProvidersDialog } from "./AIProvidersDialog";
import { SessionRunControls } from "./SessionRunControls";
import { CheckpointRecoveryControls } from "./CheckpointRecoveryControls";
import { RecoveryAuthorization } from "./RecoveryAuthorization";
import { OperatorWorkspacePrompts } from "../agent/OperatorWorkspacePrompts";
import type { AgentRun, AgentAction } from "../../lib/types";
const session = { connected: true, connection_id: "opaque-reference", disconnect_token: "revoke-only", ceiling: "5", model: "provider/first", models: [{ id: "provider/first", name: "First" }, { id: "provider/second", name: "Second" }] };
function Fixture() { const state = useAIProviders(); return <><span data-testid="model">{state?.session.model ?? "disconnected"}</span><AIProvidersDialog open onClose={() => {}} /></>; }
beforeEach(() => {
  scope.clientId = "tenant"; scope.user = { id: "human" };
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", { configurable: true, value: function (this: HTMLDialogElement) { this.open = true; } });
  Object.defineProperty(HTMLDialogElement.prototype, "close", { configurable: true, value: function (this: HTMLDialogElement) { this.open = false; } });
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (_url, init) => {
    const body = JSON.parse(init.body);
    return new Response(JSON.stringify(body.operation === "disconnect" ? { connected: false } : body.operation === "select" ? { ...session, model: body.model } : session));
  }));
  Object.defineProperty(navigator, "sendBeacon", { configurable: true, value: vi.fn(() => true) });
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("shows an accessible model picker and applies only explicit selection", async () => {
  render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  const picker = await screen.findByRole("combobox", { name: "Model for new runs" });
  await waitFor(() => expect(picker).toHaveValue("provider/first"));
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "provider/second" } });
  expect(screen.getByTestId("model")).toHaveTextContent("provider/first");
  fireEvent.click(screen.getByRole("button", { name: "Use this model" }));
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("provider/second"));
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.body))).toEqual({ client_id: "tenant", operation: "select", model: "provider/second" });
  expect(screen.queryByLabelText(/api key/i)).not.toBeInTheDocument();
});
it("forgets only the current revocation capability on pagehide, without browser persistence", async () => {
  const setLocal = vi.spyOn(Storage.prototype, "setItem");
  render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await screen.findByRole("combobox");
  act(() => window.dispatchEvent(new Event("pagehide")));
  expect(navigator.sendBeacon).toHaveBeenCalledWith("/api/ai-providers", expect.any(Blob));
  expect(setLocal).not.toHaveBeenCalled();
});
it("clears stale model access on tenant change and disconnects explicitly", async () => {
  const { rerender } = render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await screen.findByRole("combobox");
  scope.clientId = "other-tenant";
  rerender(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await waitFor(() => expect(navigator.sendBeacon).toHaveBeenCalled());
  await screen.findByRole("combobox");
  fireEvent.click(screen.getByRole("button", { name: "Disconnect OpenRouter" }));
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("disconnected"));
  expect(screen.getByLabelText("Key credit limit")).toHaveValue(5);
});

it("retains a time-bounded connection on pagehide and restores it after remount without browser storage", async () => {
  const retained = { ...session, retention: "until_expiry", expires_at: "2099-01-01T00:00:00Z" };
  vi.mocked(fetch).mockImplementation(async () => new Response(JSON.stringify(retained)));
  const saved = vi.spyOn(Storage.prototype, "setItem");
  const first = render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("provider/first"));
  act(() => window.dispatchEvent(new Event("pagehide")));
  first.unmount();
  expect(navigator.sendBeacon).not.toHaveBeenCalled();
  render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("provider/first"));
  expect(saved).not.toHaveBeenCalled();
  expect(vi.mocked(fetch).mock.calls.map(([, init]) => JSON.parse(String(init?.body)).operation)).toEqual(["state", "state"]);
});

it("restores retained access after the same user signs back in using only status reads", async () => {
  const retained = { ...session, retention: "until_expiry", expires_at: "2099-01-01T00:00:00Z" };
  vi.mocked(fetch).mockImplementation(async () => new Response(JSON.stringify(retained)));
  const saved = vi.spyOn(Storage.prototype, "setItem");
  const { rerender } = render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("provider/first"));
  scope.user = null;
  rerender(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("disconnected"));
  scope.user = { id: "human" };
  rerender(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("provider/first"));
  expect(screen.getByText(/signing back in as the same user in this tenant/)).toBeInTheDocument();
  expect(vi.mocked(fetch).mock.calls.map(([, init]) => JSON.parse(String(init?.body)).operation)).toEqual(["state", "state"]);
  expect(navigator.sendBeacon).not.toHaveBeenCalled();
  expect(saved).not.toHaveBeenCalled();
});

it("treats a failed status check as unknown access and recovers the same connection without OAuth or inference", async () => {
  let outage = false;
  const operations: string[] = [];
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const operation = JSON.parse(String(init?.body)).operation; operations.push(operation);
    if (outage) throw new TypeError("Network unavailable");
    return new Response(JSON.stringify({ ...session, retention: "until_expiry" }));
  });
  render(<AIProvidersProvider><Fixture /><SessionRunControls run={run} actions={[{ id: "action", status: "approved" } as AgentAction]} onRefresh={async () => {}} /></AIProvidersProvider>);
  await waitFor(() => expect(screen.getByRole("button", { name: "Run next approved step" })).toBeEnabled());
  outage = true;
  act(() => window.dispatchEvent(new Event("pageshow")));
  await screen.findByText(/Connection status could not be checked/);
  expect(screen.getByRole("button", { name: "Run next approved step" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Connect OpenRouter" })).not.toBeInTheDocument();
  expect(navigator.sendBeacon).not.toHaveBeenCalled();
  outage = false;
  fireEvent.click(screen.getAllByRole("button", { name: "Retry connection status" })[0]);
  await waitFor(() => expect(screen.getByRole("button", { name: "Run next approved step" })).toBeEnabled());
  expect(operations).not.toContain("begin"); expect(operations).not.toContain("step");
});

it("does not let a delayed status reply undo an explicit disconnect", async () => {
  let release!: (value: Response) => void;
  let reads = 0;
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const operation = JSON.parse(String(init?.body)).operation;
    if (operation === "disconnect") return new Response('{"connected":false}');
    if (++reads > 1) return new Promise<Response>((resolve) => { release = resolve; });
    return new Response(JSON.stringify({ ...session, retention: "until_expiry" }));
  });
  render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("provider/first"));
  act(() => window.dispatchEvent(new Event("pageshow")));
  fireEvent.click(screen.getByRole("button", { name: "Disconnect OpenRouter" }));
  await waitFor(() => expect(screen.getByTestId("model")).toHaveTextContent("disconnected"));
  await act(async () => release(new Response(JSON.stringify({ ...session, retention: "until_expiry" }))));
  expect(screen.getByTestId("model")).toHaveTextContent("disconnected");
});

it("requests the time-bounded policy only after showing its retention notice", async () => {
  vi.mocked(fetch).mockResolvedValue(new Response('{"connected":false}'));
  const location = { replace: vi.fn() };
  vi.spyOn(window, "open").mockReturnValue({ location, close: vi.fn(), closed: false } as unknown as Window);
  render(<AIProvidersProvider><Fixture /></AIProvidersProvider>);
  await screen.findByText(/By connecting, you allow our API server/);
  vi.mocked(fetch).mockImplementation(async () => new Response(JSON.stringify({ authorization_url: "https://openrouter.ai/auth?limit=5" })));
  fireEvent.click(screen.getByRole("button", { name: "Connect OpenRouter" }));
  await waitFor(() => expect(location.replace).toHaveBeenCalled());
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.body))).toEqual({ client_id: "tenant", operation: "begin", ceiling: "5", retention: "until_expiry" });
});

const run: AgentRun = { id: "reviewed-run", client_id: "tenant", status: "planned", objective: { provider_connection: { connection_id: "opaque-reference", model: "provider/first" } } };
it("reviews remaining budget and confirms recovery without executing the paid action", async () => {
  const refresh = vi.fn().mockResolvedValue(undefined), operations: Record<string, string>[] = [];
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const body = JSON.parse(String(init?.body)); operations.push(body);
    return new Response(JSON.stringify(body.operation === "prepare_reauthorization" ? {
      proposal_digest: "exact-digest", proposal: { proposal_id: "exact-proposal", expires_at: "2026-12-07T10:00:00Z", binding: { model: "provider/first", ceiling: "4.99" }, checkpoint: { saved_responses: 1 }, funding: { original_ceiling: "5", recorded_charge: "0.004972", remaining_credits: "4.995028" } },
    } : { reauthorized: true }));
  });
  render(<RecoveryAuthorization clientId="tenant" runId="saved-run" actionId="saved-action" connected onConfirmed={refresh} />);
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Review recovery authorization" }));
  await screen.findByText(/Recorded charges: 0.004972/);
  expect(operations.map((op) => op.operation)).toEqual(["prepare_reauthorization"]);
  fireEvent.click(screen.getByRole("button", { name: "Confirm recovery authorization" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(operations[1]).toEqual({ client_id: "tenant", run_id: "saved-run", action_id: "saved-action", operation: "confirm_reauthorization", proposal_id: "exact-proposal", proposal_digest: "exact-digest" });
  expect(operations.map((op) => op.operation)).not.toContain("continue");
});

it("uses the server-reviewed replacement connection for later approved actions", async () => {
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const operation = JSON.parse(String(init?.body)).operation;
    return new Response(JSON.stringify(operation === "access" ? { binding: { connection_id: session.connection_id, model: session.model } } : session));
  });
  const saved: AgentRun = { ...run, objective: { provider_connection: { connection_id: "old-connection", model: "provider/first" } } };
  render(<AIProvidersProvider><SessionRunControls run={saved} actions={[{ id: "next-action", status: "approved" } as AgentAction]} onRefresh={async () => {}} /></AIProvidersProvider>);
  const button = screen.getByRole("button", { name: "Run next approved step" });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some((call) => JSON.parse(String(call[1]?.body)).operation === "step")).toBe(true));
});
it("restores the same saved run through a separate reconnection decision before allowing execution", async () => {
  let reconnected = false;
  const operations: string[] = [];
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const body = JSON.parse(String(init?.body)); operations.push(body.operation);
    if (body.operation === "confirm_connection_renewal") reconnected = true;
    const value = body.operation === "access" ? { binding: { connection_id: reconnected ? session.connection_id : "expired", model: session.model }, authorization_valid: reconnected,
      renewal: { available: true, action_id: "baseline", completed_actions: 1, recorded_charge: "0.002", original_ceiling: "5", maximum_replacement_ceiling: "4.99" } }
      : body.operation === "prepare_connection_renewal" ? { proposal_digest: "digest", proposal: { proposal_id: "renew", expires_at: "2099-01-01", binding: session, funding: { remaining_credits: "4.998" } } } : session;
    return new Response(JSON.stringify(value));
  });
  render(<AIProvidersProvider><SessionRunControls run={run} actions={[{ id: "research", status: "executed" }, { id: "baseline", status: "approved" }] as AgentAction[]} onRefresh={async () => {}} /></AIProvidersProvider>);
  await screen.findByText(/1 action\(s\) completed/);
  expect(screen.getByRole("button", { name: "Run next approved step" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Review reconnection" }));
  fireEvent.click(await screen.findByRole("button", { name: "Confirm reconnection" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Run next approved step" })).toBeEnabled());
  expect(operations).not.toContain("step");
  expect(operations).not.toContain("continue");
});
it("can retry an unavailable saved-run access check without reconnecting or spending", async () => {
  let failed = true;
  const operations: string[] = [];
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const body = JSON.parse(String(init?.body)); operations.push(body.operation);
    if (body.operation === "access" && failed) throw new Error("Temporary read failure");
    return new Response(JSON.stringify(body.operation === "access" ? { binding: session, authorization_valid: true } : session));
  });
  render(<AIProvidersProvider><SessionRunControls run={run} actions={[{ id: "baseline", status: "approved" }] as AgentAction[]} onRefresh={async () => {}} /></AIProvidersProvider>);
  const retry = await screen.findByRole("button", { name: "Retry saved run access" });
  expect(screen.getByRole("button", { name: "Run next approved step" })).toBeDisabled();
  failed = false; fireEvent.click(retry);
  await waitFor(() => expect(screen.getByRole("button", { name: "Run next approved step" })).toBeEnabled());
  expect(operations).not.toContain("begin"); expect(operations).not.toContain("step");
});
it("lets the user retry budget setup before approving, without running an action", async () => {
  render(<AIProvidersProvider><SessionRunControls run={run} actions={[{ id: "action", status: "proposed" } as AgentAction]} onRefresh={async () => {}} /></AIProvidersProvider>);
  const verify = screen.getByRole("button", { name: "Verify credit budget" });
  await waitFor(() => expect(verify).toBeEnabled());
  fireEvent.click(verify);
  await screen.findByRole("button", { name: "Credit budget verified" });
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.body))).toEqual({ client_id: "tenant", operation: "enroll", run_id: "reviewed-run" });
  expect(screen.queryByRole("button", { name: "Run next approved step" })).not.toBeInTheDocument();
});
it("sends the exact approved action for the bound run and refreshes its receipts", async () => {
  const refresh = vi.fn().mockResolvedValue(undefined);
  render(<AIProvidersProvider><SessionRunControls run={run} actions={[{ id: "approved-action", status: "approved" } as AgentAction]} onRefresh={refresh} /></AIProvidersProvider>);
  const step = screen.getByRole("button", { name: "Run next approved step" });
  await waitFor(() => expect(step).toBeEnabled());
  fireEvent.click(step);
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.body))).toEqual({ client_id: "tenant", operation: "step", run_id: "reviewed-run", action_id: "approved-action" });
});

it("refreshes a failed step so persisted outcomes replace stale approval prompts", async () => {
  const refresh = vi.fn().mockResolvedValue(undefined);
  vi.mocked(fetch).mockImplementation(async (_url, init) => new Response(JSON.stringify(
    JSON.parse(String(init?.body)).operation === "step" ? { error: "Billing is delayed" } : session
  ), { status: JSON.parse(String(init?.body)).operation === "step" ? 409 : 200 }));
  render(<AIProvidersProvider><SessionRunControls run={run} actions={[{ id: "approved-action", status: "approved" } as AgentAction]} onRefresh={refresh} /></AIProvidersProvider>);
  const step = screen.getByRole("button", { name: "Run next approved step" });
  await waitFor(() => expect(step).toBeEnabled());
  fireEvent.click(step);
  await screen.findByRole("alert");
  expect(refresh).toHaveBeenCalledOnce();
});

it("requires explicit confirmation and refreshes the checkpoint after a continuation response is lost", async () => {
  let digest = "checkpoint-one";
  const operations: Record<string, string>[] = [];
  const refresh = vi.fn().mockResolvedValue(undefined);
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const body = JSON.parse(String(init?.body)); operations.push(body);
    if (body.operation === "continue") { digest = "checkpoint-two"; throw new Error("Response lost"); }
    return new Response(JSON.stringify({ available: true, checkpoint_digest: digest, saved_responses: 1 }));
  });
  render(<CheckpointRecoveryControls clientId="tenant" runId="run" actionId="action" connected onRefresh={refresh} />);
  const confirm = await screen.findByRole("button", { name: "Confirm and continue saved action" });
  expect(operations.map((op) => op.operation)).toEqual(["checkpoint"]);
  fireEvent.click(confirm);
  await waitFor(() => expect(operations).toHaveLength(3));
  expect(operations[1]).toEqual({ client_id: "tenant", operation: "continue", run_id: "run", action_id: "action", checkpoint_digest: "checkpoint-one" });
  expect(refresh).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole("button", { name: "Confirm and continue saved action" }));
  await waitFor(() => expect(operations).toHaveLength(5));
  expect(operations[3].checkpoint_digest).toBe("checkpoint-two");
});

it("blocks continuation when the bound session or complete checkpoint is unavailable", async () => {
  const refresh = vi.fn();
  vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ available: true, checkpoint_digest: "saved", saved_responses: 1 })));
  const view = render(<CheckpointRecoveryControls key="disconnected" clientId="tenant" runId="run" actionId="action" connected={false} onRefresh={refresh} />);
  await screen.findByText(/Open AI providers to connect a session/);
  expect(screen.queryByRole("button", { name: "Confirm and continue saved action" })).not.toBeInTheDocument();
  vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ available: false, reason: "Historical response unavailable" })));
  view.rerender(<CheckpointRecoveryControls key="historical" clientId="tenant" runId="run" actionId="action" connected onRefresh={refresh} />);
  await screen.findByText("Historical response unavailable");
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  expect(refresh).not.toHaveBeenCalled();
});

it("advances recovery review, confirmation and execution as separate visible steps", async () => {
  let authorized = false;
  const operations: string[] = [];
  vi.mocked(fetch).mockImplementation(async (_url, init) => {
    const body = JSON.parse(String(init?.body)); operations.push(body.operation);
    const value = body.operation === "access" ? { binding: { connection_id: authorized ? session.connection_id : "expired-original", model: session.model } }
      : body.operation === "checkpoint" ? { available: true, authorization_required: !authorized, saved_responses: 1, checkpoint_digest: "same-saved-response", original_ceiling: "5", recorded_charge: "0.004972" }
      : body.operation === "prepare_reauthorization" ? { proposal_digest: "review-digest", proposal: { proposal_id: "review-id", expires_at: "2099-01-01", checkpoint: { saved_responses: 1 }, binding: { model: session.model, ceiling: "4.99" }, funding: { original_ceiling: "5", recorded_charge: "0.004972", remaining_credits: "4.995028" } } }
      : body.operation === "confirm_reauthorization" ? (authorized = true, { reauthorized: true }) : session;
    return new Response(JSON.stringify(value));
  });
  const saved: AgentRun = { ...run, status: "paused", objective: { provider_connection: { connection_id: "expired-original", model: session.model } } };
  render(<AIProvidersProvider><SessionRunControls run={saved} actions={[{ id: "saved-action", sequence: 1, capability_name: "freeze_retrieval_protocol", status: "executing" } as AgentAction]} onRefresh={async () => {}} /></AIProvidersProvider>);
  const review = await screen.findByRole("button", { name: "Review recovery authorization" });
  expect(screen.queryByRole("button", { name: "Confirm and continue saved action" })).not.toBeInTheDocument();
  fireEvent.click(review);
  const confirmButton = await screen.findByRole("button", { name: "Confirm recovery authorization" });
  expect(confirmButton).toHaveClass("button--primary");
  expect(operations).not.toContain("confirm_reauthorization");
  expect(operations).not.toContain("continue");
  fireEvent.click(confirmButton);
  const continueButton = await screen.findByRole("button", { name: "Confirm and continue saved action" });
  await waitFor(() => expect(continueButton).toHaveFocus());
  expect(screen.queryByRole("button", { name: "Confirm recovery authorization" })).not.toBeInTheDocument();
  expect(operations).not.toContain("continue");
  fireEvent.click(continueButton);
  await waitFor(() => expect(operations.filter((op) => op === "continue")).toHaveLength(1));
});

it("keeps later approvals and generic resume hidden while an earlier action needs recovery", () => {
  const actions = [
    { id: "first", sequence: 1, status: "executing" } as AgentAction,
    { id: "next", sequence: 2, status: "proposed" } as AgentAction,
  ];
  const view = render(<OperatorWorkspacePrompts run={{ ...run, status: "paused", error: "Paid responses are checkpointed" }} actions={actions} busy={false} send={vi.fn()} />);
  expect(screen.getByText(/current action has not completed/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Review action|Review resume/ })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Review cancellation" })).toBeInTheDocument();
  view.rerender(<OperatorWorkspacePrompts run={{ ...run, status: "paused" }} actions={actions} busy={false} send={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Review resume" })).toBeInTheDocument();
});
