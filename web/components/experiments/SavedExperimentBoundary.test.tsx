import React from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getExperiment } from "../../lib/api";
import type { Experiment } from "../../lib/types";
import { SavedExperimentBoundary } from "./SavedExperimentBoundary";
vi.mock("../../lib/api", () => ({ getExperiment: vi.fn() }));
const get = vi.mocked(getExperiment);
const record = (id = "archived", client = "tenant"): Experiment => ({ id, client_id: client, product_id: "outside-current-filter", name: `Saved ${id}` });
function View({ id = "archived", tenant = "tenant", user = "human" }: { id?: string; tenant?: string; user?: string | null }) {
  return <SavedExperimentBoundary experimentId={id} clientId={tenant} userId={user} backHref="/?conversation=saved">
    {(experiment, refresh) => <>
      <h2>{experiment.name}</h2>
      <button onClick={() => refresh(experiment.id)}>Refresh saved experiment</button>
      <button onClick={() => refresh("unrelated")}>Change another experiment</button>
    </>}
  </SavedExperimentBoundary>;
}
const originalStorage = Object.getOwnPropertyDescriptor(window, "localStorage");
beforeEach(() => {
  get.mockReset();
  const values = new Map<string, string>();
  Object.defineProperty(window, "localStorage", { configurable: true, value: {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  } });
});
afterEach(() => {
  cleanup(); vi.unstubAllGlobals();
  if (originalStorage) Object.defineProperty(window, "localStorage", originalStorage);
  else Reflect.deleteProperty(window, "localStorage");
});

it("loads the exact record without waiting for recent or product-filtered lists", async () => {
  let complete!: (value: { experiment: Experiment }) => void;
  get.mockReturnValueOnce(new Promise((resolve) => { complete = resolve; }));
  render(<View />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading the saved experiment");
  expect(screen.queryByRole("heading", { level: 2 })).not.toBeInTheDocument();
  await act(async () => complete({ experiment: record() }));
  expect(screen.getByRole("heading", { name: "Saved archived" })).toBeVisible();
  expect(get).toHaveBeenCalledWith("archived", "tenant", "human", expect.any(AbortSignal));
});
it("keeps the workspace mounted and ignores a superseded refresh after a second change", async () => {
  let finish!: (value: { experiment: Experiment }) => void;
  get.mockResolvedValueOnce({ experiment: record() })
    .mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }))
    .mockResolvedValueOnce({ experiment: { ...record(), name: "Latest" } });
  render(<View />);
  const refresh = await screen.findByRole("button", { name: "Refresh saved experiment" });
  fireEvent.click(screen.getByText("Change another experiment"));
  expect(get).toHaveBeenCalledTimes(1);
  fireEvent.click(refresh);
  expect(refresh).toBeInTheDocument();
  const pending = get.mock.calls[1][3]!;
  fireEvent.click(refresh);
  expect(pending.aborted).toBe(true);
  expect(await screen.findByRole("heading", { name: "Latest" })).toBeVisible();
  await act(async () => finish({ experiment: record() }));
  expect(screen.getByRole("heading", { name: "Latest" })).toBeVisible();
  expect(get).toHaveBeenLastCalledWith("archived", "tenant", "human", expect.any(AbortSignal));
});

it("blocks a mismatched refresh and retries the read without repeating the change", async () => {
  get.mockResolvedValueOnce({ experiment: record() })
    .mockResolvedValueOnce({ experiment: record("archived", "another-tenant") })
    .mockResolvedValueOnce({ experiment: { ...record(), name: "Recovered" } });
  render(<View />);
  fireEvent.click(await screen.findByRole("button", { name: "Refresh saved experiment" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("could not be read in this tenant");
  expect(screen.queryByText("Saved archived")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Retry experiment lookup" }));
  expect(await screen.findByRole("heading", { name: "Recovered" })).toBeVisible();
});

it.each(["id", "tenant"])("rejects a substituted %s before mounting the workspace", async (fault) => {
  get.mockResolvedValue({ experiment: record(fault === "id" ? "other" : "archived", fault === "tenant" ? "other" : "tenant") });
  render(<View />);
  expect(await screen.findByRole("alert")).toHaveTextContent("could not be read in this tenant");
  expect(screen.queryByRole("heading", { level: 2 })).not.toBeInTheDocument();
});
it.each([404, 503])("explicitly handles %s and retries without choosing a fallback", async (status) => {
  get.mockRejectedValueOnce(new Error(`API error ${status}`)).mockResolvedValueOnce({ experiment: record() });
  render(<View />);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(status === 404 ? "was not found in this tenant" : "could not be read in this tenant");
  expect(alert).toHaveTextContent("No other experiment has been selected");
  expect(screen.getByRole("link", { name: "Back to chat" })).toHaveAttribute("href", "/?conversation=saved");
  fireEvent.click(screen.getByRole("button", { name: "Retry experiment lookup" }));
  expect(await screen.findByRole("heading", { name: "Saved archived" })).toBeVisible();
});
it("hides the previous tenant immediately and ignores its late response", async () => {
  let late!: (value: { experiment: Experiment }) => void;
  get.mockReturnValueOnce(new Promise((resolve) => { late = resolve; }))
    .mockResolvedValueOnce({ experiment: record("new", "new-tenant") });
  const { rerender } = render(<View />);
  const signal = get.mock.calls[0][3]!;
  rerender(<View id="new" tenant="new-tenant" />);
  expect(signal.aborted).toBe(true);
  expect(await screen.findByRole("heading", { name: "Saved new" })).toBeVisible();
  await act(async () => late({ experiment: record() }));
  expect(screen.queryByText("Saved archived")).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Saved new" })).toBeVisible();
});
it("does not read an experiment before tenant and human are available", () => {
  render(<View tenant="" user={null} />);
  expect(get).not.toHaveBeenCalled();
  expect(screen.getByRole("status")).toHaveTextContent("Select a tenant and sign in");
});
it("the API client pins tenant and exact ID while ignoring the current product filter", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  window.localStorage.setItem("client_id", "different-tenant");
  window.localStorage.setItem("product_id", "different-product");
  const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ experiment: record() }) });
  vi.stubGlobal("fetch", fetch);
  await actual.getExperiment("archived", "tenant", "human");
  const url = new URL(fetch.mock.calls[0][0]);
  expect(url.pathname).toBe("/experiments/archived");
  expect(url.searchParams.get("client_id")).toBe("tenant");
  expect(url.searchParams.get("user_id")).toBe("human");
  expect(url.searchParams.has("product_id")).toBe(false);
});
