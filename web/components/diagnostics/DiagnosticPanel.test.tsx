import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DiagnosticProtocol, DiagnosticState } from "../../lib/diagnostics";
import { DiagnosticPanel } from "./DiagnosticPanel";
import { DiagnosticObservationForm } from "./DiagnosticObservationForm";
import { DiagnosticProtocolForm } from "./DiagnosticProtocolForm";
import { DiagnosticReportView } from "./DiagnosticReportView";

const stageKeys = ["access", "representation", "constraint_fit", "offer_verification", "next_step"] as const;
const criteria = { access: "Read the page", representation: "Preserve the SKU", constraint_fit: "Check bright-room constraints", offer_verification: "Verify seller terms", next_step: "Observe an authorised handoff" };
const protocol: DiagnosticProtocol = { product_snapshot: { name: "Example TV", description: "Original qualified description" }, variants: { control: { id: "control", label: "Current copy", type: "baseline", payload: { role: "control" } }, candidate: { id: "candidate", label: "Proposed copy", type: "copy", payload: { role: "candidate", description: "Clear qualified description" } } }, id: "p", client_id: "a", experiment_id: "e", version: 1, actor_id: "human:reviewer", created_at: "2026-12-03T12:00:00Z", definition: {
  product_sku: "TV-55", market: "GB", control_variant_id: "control", candidate_variant_id: "candidate", phase: "development", parent_protocol_id: null,
  proposed_repair: "Clarify qualified glare evidence", evaluator_version: "review.v1", scenarios: [{ id: "bright", version: "1", buyer_task: "Find a TV for a bright room", criteria }],
  sources: [{ id: "source", url: "https://example.com/tv", source_class: "manufacturer_claim", excerpt: "Qualified claim", captured_at: "2026-12-03T10:00:00Z", valid_until: "2026-12-04T10:00:00Z" }],
} };
const state: DiagnosticState = { versions: [{ id: "p", version: 1, created_at: protocol.created_at, phase: "development" }], can_record: true, setup: { client_id: "a", experiment_id: "e", product_id: "tv", product_name: "Example TV", product_sku: "TV-55", variants: [
  { id: "control", label: "Current copy", type: "baseline", payload: { role: "control" } }, { id: "candidate", label: "Proposed copy", type: "copy", payload: { role: "candidate" } },
] }, report: { protocol, representations: {
  control: { name: "Example TV", description: "Original qualified description", price: 999, url: "https://merchant.example/current", source: "product", metadata: { price: 999, currency: "GBP" } },
  candidate: { name: "Example TV", description: "Clear qualified description", price: 799, url: "https://merchant.example/candidate", source: "product", metadata: { price: 799, currency: "GBP", returns: { days: 14 } } },
}, as_of: "2026-12-03T12:00:00Z", representation_changed: false, groups: [], independent_confirmation: "unverified", assessment_authority: "Recorded operator assessments.", limitation: "No platform rank or conversion lift is established." }, text: "REPORT" };
const response = (body: unknown, ok = true) => ({ ok, json: async () => body });
afterEach(() => vi.unstubAllGlobals());

describe("buyer diagnostic", () => {
  it("shows unobserved coverage and keeps confirmation uncertainty visible", () => {
    render(<DiagnosticReportView report={state.report!} />);
    expect(screen.getByText(/All 1 scenarios remain unobserved/)).toBeInTheDocument();
    expect(screen.getByText(/Independent confirmation: unverified/)).toBeInTheDocument();
    expect(screen.getByText(/No platform rank or conversion lift/)).toBeInTheDocument();
  });

  it("shows the server-resolved frozen offer and text rather than rebuilding raw overrides", () => {
    const report = structuredClone(state.report!);
    report.protocol.variants.candidate.payload = { name: "", description: "", metadata: { price: 799, offer_url: "https://merchant.example/candidate" } };
    report.representations.candidate.description = "Original qualified description";
    report.representations.candidate.metadata.note = "<script>untrusted offer note</script>";
    const view = render(<DiagnosticReportView report={report} />);
    fireEvent.click(screen.getByText("Frozen current and proposed representations"));
    const candidate = screen.getByRole("heading", { name: "Proposed / candidate: Proposed copy" }).closest("section")!;
    expect(within(candidate).getByText("Example TV")).toBeInTheDocument();
    expect(within(candidate).getByText("Original qualified description")).toBeInTheDocument();
    const terms = within(candidate).getAllByRole("term");
    const values = within(candidate).getAllByRole("definition");
    expect(terms.map((el) => el.textContent)).toEqual(["Price", "Currency", "Offer URL", "Source"]);
    expect(values.map((el) => el.textContent)).toEqual(["799", '"GBP"', '"https://merchant.example/candidate"', '"product"']);
    expect(candidate.querySelector("pre")).toHaveTextContent('"returns": { "days": 14 }');
    expect(candidate.querySelector("pre")).toHaveTextContent("<script>untrusted offer note</script>");
    expect(view.container.querySelector("script")).toBeNull();
  });

  it("preserves zero prices and explicitly missing effective fields", () => {
    const report = structuredClone(state.report!);
    report.representations.candidate = { name: "Product", description: "", price: 0, url: null, source: "product", metadata: {} };
    render(<DiagnosticReportView report={report} />);
    fireEvent.click(screen.getByText("Frozen current and proposed representations"));
    const candidate = screen.getByRole("heading", { name: "Proposed / candidate: Proposed copy" }).closest("section")!;
    expect(within(candidate).getAllByRole("definition").map((el) => el.textContent)).toEqual(["0", "Not provided", "Not provided", '"product"']);
  });

  it("loads scoped data and hides capture controls for a reader", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response({ ...state, can_record: false })));
    render(<DiagnosticPanel clientId="a" experimentId="e" />);
    expect(await screen.findByText(/Operator access is required/)).toBeInTheDocument();
    expect(screen.queryByText("Record a scenario observation")).not.toBeInTheDocument();
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls[0][1]?.body))).toEqual({ client_id: "a", experiment_id: "e", operation: "read" });
  });

  it("does not carry an old experiment's delayed report into the new scope", async () => {
    let oldResolve!: (r: unknown) => void;
    vi.stubGlobal("fetch", vi.fn().mockImplementationOnce(() => new Promise((resolve) => { oldResolve = resolve; })).mockResolvedValue(response({ ...state, setup: { ...state.setup, experiment_id: "new" }, report: null })));
    const view = render(<DiagnosticPanel clientId="a" experimentId="e" />);
    view.rerender(<DiagnosticPanel clientId="a" experimentId="new" />);
    expect(await screen.findByText(/No diagnostic is frozen/)).toBeInTheDocument();
    oldResolve(response(state));
    await waitFor(() => expect(screen.queryByText("TV-55 · GB")).not.toBeInTheDocument());
  });

  it("rejects a mismatched report scope without displaying its content", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response({ ...state, setup: { ...state.setup, client_id: "foreign" } })));
    render(<DiagnosticPanel clientId="a" experimentId="e" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("does not match this experiment");
    expect(screen.queryByText("TV-55 · GB")).not.toBeInTheDocument();
  });

  it("keeps an older selected version when refreshing its retained evidence", async () => {
    const newer = { ...state, versions: [{ id: "new", version: 2, created_at: protocol.created_at, phase: "development" }, ...state.versions], report: { ...state.report!, protocol: { ...protocol, id: "new", version: 2 } } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(response(newer)).mockResolvedValue(response({ ...state, versions: newer.versions })));
    render(<DiagnosticPanel clientId="a" experimentId="e" />);
    const versions = await screen.findByLabelText("Diagnostic version");
    expect(versions).toHaveValue("new");
    fireEvent.change(versions, { target: { value: "p" } });
    await waitFor(() => expect(versions).toHaveValue("p"));
    fireEvent.click(screen.getByRole("button", { name: "Refresh diagnostic" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
    for (const [, init] of vi.mocked(fetch).mock.calls.slice(1)) expect(JSON.parse(String(init?.body))).toMatchObject({ operation: "read", protocol_id: "p" });
  });

  it("requires review, preserves actual evidence and unknown cost, and clears the paired answer", async () => {
    const save = vi.fn().mockResolvedValue(true);
    openCapture(save);
    fillCapture();
    fireEvent.submit(screen.getByRole("form", { name: "Retain the observed evidence", hidden: true }));
    fireEvent.submit(screen.getByRole("form", { name: "Review and confirm findings", hidden: true }));
    expect(save).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("checkbox", { name: /I reviewed these recorded findings/, hidden: true }));
    fireEvent.submit(screen.getByRole("form", { name: "Review and confirm findings", hidden: true }));
    await screen.findByRole("heading", { name: "Capture saved", hidden: true });
    const capture = save.mock.calls[0][0];
    expect(Object.keys(capture.findings)).toEqual(stageKeys);
    expect(capture).toMatchObject({ variant_id: "control", pair_id: "trial-1", cost_amount: null, cost_unit: null,
      response: "Actual captured answer", provenance: { protocol_id: "p", scenario_id: "bright", variant_id: "control", prompt: "\n  Actual prompt\n", findings_confirmed: true } });
    expect(capture.conditions).toMatchObject({ mode: "assistant_observation", capture: "operator_capture", input_context: "supplied_packet" });
    expect(Object.values(capture.findings).every((v: any) => v.status === "unobserved")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Capture the other representation", hidden: true }));
    expect(screen.getByLabelText("Observed surface (required)")).toHaveValue("Real assistant surface");
    expect(screen.getByLabelText("Actual prompt (required)")).toHaveValue("");
    expect(screen.getByLabelText("Captured response or failure note (required)")).toHaveValue("");
    expect(screen.getByText(/Proposed \/ candidate: Proposed copy/)).toBeInTheDocument();
  });

  it("retains a failed save for exact retry and clears confirmation when evidence changes", async () => {
    const save = vi.fn().mockResolvedValue(false);
    openCapture(save); fillCapture();
    fireEvent.submit(screen.getByRole("form", { name: "Retain the observed evidence", hidden: true }));
    fireEvent.click(screen.getByRole("checkbox", { name: /I reviewed these recorded findings/, hidden: true }));
    fireEvent.submit(screen.getByRole("form", { name: "Review and confirm findings", hidden: true }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    fireEvent.submit(screen.getByRole("form", { name: "Review and confirm findings", hidden: true }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
    expect(save.mock.calls[1][0]).toEqual(save.mock.calls[0][0]);
    fireEvent.click(screen.getByRole("button", { name: "Back to capture", hidden: true }));
    expect(screen.getByLabelText("Actual prompt (required)")).toHaveValue("\n  Actual prompt\n");
    fireEvent.change(screen.getByLabelText("Captured response or failure note (required)"), { target: { value: "Revised answer" } });
    fireEvent.submit(screen.getByRole("form", { name: "Retain the observed evidence", hidden: true }));
    expect(screen.getByRole("checkbox", { name: /I reviewed these recorded findings/, hidden: true })).not.toBeChecked();
    fireEvent.submit(screen.getByRole("form", { name: "Review and confirm findings", hidden: true }));
    expect(save).toHaveBeenCalledTimes(2);
  });

  it("requires a source for supported findings and an explicit unavailable-prompt reason", async () => {
    const save = vi.fn().mockResolvedValue(true);
    openCapture(save); fillCapture();
    fireEvent.click(screen.getByRole("checkbox", { name: "The actual prompt is unavailable", hidden: true }));
    fireEvent.change(screen.getByLabelText("Why is the prompt unavailable? (required)"), { target: { value: "Original chat no longer accessible" } });
    fireEvent.submit(screen.getByRole("form", { name: "Retain the observed evidence", hidden: true }));
    const factual = screen.getByRole("group", { name: "Factual representation", hidden: true });
    fireEvent.change(within(factual).getByLabelText("Finding"), { target: { value: "supported" } });
    fireEvent.change(within(factual).getByLabelText("Reason (required)"), { target: { value: "Exact SKU retained" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /I reviewed these recorded findings/, hidden: true }));
    fireEvent.submit(screen.getByRole("form", { name: "Review and confirm findings", hidden: true }));
    expect(await screen.findByRole("alert", { hidden: true })).toHaveTextContent("Cite a frozen reference");
    expect(save).not.toHaveBeenCalled();
    fireEvent.click(within(factual).getByRole("checkbox", { name: /^Reference 1:/, hidden: true }));
    expect(screen.getByRole("checkbox", { name: /I reviewed these recorded findings/, hidden: true })).not.toBeChecked();
    fireEvent.click(screen.getByRole("checkbox", { name: /I reviewed these recorded findings/, hidden: true }));
    fireEvent.submit(screen.getByRole("form", { name: "Review and confirm findings", hidden: true }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0][0].provenance).toMatchObject({ prompt: null, prompt_unavailable_reason: "Original chat no longer accessible" });
  });

  it("freezes buyer tasks and the source date without calling any provider", () => {
    const save = vi.fn();
    render(<DiagnosticProtocolForm state={state} busy={false} onSave={save} />);
    fireEvent.submit(screen.getByRole("form", { name: "Freeze the comparison criteria", hidden: true }));
    expect(save.mock.calls[0][0]).toMatchObject({ product_sku: "TV-55", control_variant_id: "control", candidate_variant_id: "candidate", phase: "development" });
    expect(save.mock.calls[0][0].sources[0].captured_at).toBe("2026-12-03T10:00:00.000Z");
    expect(save.mock.calls[0][0].scenarios[0].buyer_task).toBe("Find a TV for a bright room");
  });
});

function openCapture(save: ReturnType<typeof vi.fn>) {
  render(<DiagnosticObservationForm report={state.report!} busy={false} onSave={save} />);
  fireEvent.click(screen.getByText("Record a scenario observation"));
  fireEvent.submit(screen.getByRole("form", { name: "Choose the comparison", hidden: true }));
}

function fillCapture() {
  fireEvent.change(screen.getByLabelText("Observed surface (required)"), { target: { value: "Real assistant surface" } });
  fireEvent.change(screen.getByLabelText("Evidence mode"), { target: { value: "assistant_observation" } });
  fireEvent.change(screen.getByLabelText("How was the evidence supplied?"), { target: { value: "supplied_packet" } });
  fireEvent.change(screen.getByLabelText("Actual prompt (required)"), { target: { value: "\n  Actual prompt\n" } });
  fireEvent.change(screen.getByLabelText("Captured response or failure note (required)"), { target: { value: "Actual captured answer" } });
}
