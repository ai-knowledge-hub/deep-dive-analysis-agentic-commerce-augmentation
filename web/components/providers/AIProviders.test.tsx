import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
const scope = vi.hoisted(() => ({ user: { id: "human" }, clientId: "tenant" }));
vi.mock("../../lib/auth", () => ({ useAppUser: () => ({ user: scope.user }) }));
vi.mock("../tenant/TenantProvider", () => ({ useTenant: () => ({ clientId: scope.clientId }) }));
import { useAIProviders } from "./AIProvidersContext";
import { AIProvidersProvider } from "./AIProvidersProvider";
import { AIProvidersDialog } from "./AIProvidersDialog";
import { SessionRunControls } from "./SessionRunControls";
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

const run: AgentRun = { id: "reviewed-run", client_id: "tenant", status: "planned", objective: { provider_connection: { connection_id: "opaque-reference", model: "provider/first" } } };
it("lets the user retry budget setup before approving, without running an action", async () => {
  render(<AIProvidersProvider><SessionRunControls run={run} actions={[{ id: "action", status: "proposed" } as AgentAction]} onRefresh={async () => {}} /></AIProvidersProvider>);
  const verify = screen.getByRole("button", { name: "Verify credit budget" });
  await waitFor(() => expect(verify).toBeEnabled());
  fireEvent.click(verify);
  await screen.findByRole("button", { name: "Credit budget verified" });
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.body))).toEqual({ client_id: "tenant", operation: "enroll", run_id: "reviewed-run" });
  expect(screen.getByRole("button", { name: "Run next approved step" })).toBeDisabled();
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
