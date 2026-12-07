import { diagnosticStages, stageNames, type DiagnosticFinding, type DiagnosticObservation, type DiagnosticReport } from "./diagnostics";

export type CaptureRole = "control" | "candidate";
export type CaptureDraft = {
  scenarioId: string; role: CaptureRole; pairId: string; occurredAt: string;
  mode: string; authored: boolean; inputContext: "supplied_packet" | "live_surface" | "unknown";
  surface: string; provider: string; model: string; buyerContext: string; tools: string; budget: string;
  attempt: string; response: string; prompt: string; promptMissing: boolean; promptUnavailableReason: string;
  conversationUrl: string; presentationNote: string; claims: string; metric: string; cost: string; costUnit: string;
  findings: Record<typeof diagnosticStages[number], DiagnosticFinding>; confirmed: boolean;
};

export function nextCaptureTrial(report: DiagnosticReport, scenarioId: string): string {
  const used = new Set(report.groups.flatMap((g) => g.comparisons.filter((c) => c.scenario_id === scenarioId).map((c) => c.pair_id)));
  let n = 1; while (used.has(`trial-${n}`)) n++;
  return `trial-${n}`;
}

export function newCaptureDraft(report: DiagnosticReport, scenarioId: string, role: CaptureRole, pairId: string, paired?: CaptureDraft): CaptureDraft {
  const scenario = report.protocol.definition.scenarios.find((s) => s.id === scenarioId);
  if (!scenario || !report.representations?.[role]) throw new Error("The frozen comparison is unavailable. Refresh the diagnostic.");
  if (!pairId.trim()) throw new Error("Enter a trial ID for this capture.");
  return {
    scenarioId, role, pairId, occurredAt: new Date().toISOString().slice(0, 23),
    mode: paired?.mode ?? "manual_inspection", authored: paired?.authored ?? false, inputContext: paired?.inputContext ?? "unknown",
    surface: paired?.surface ?? "", provider: paired?.provider ?? "", model: paired?.model ?? "",
    buyerContext: paired?.buyerContext ?? `${report.protocol.definition.market}: ${scenario.buyer_task}`,
    tools: paired?.tools ?? "", budget: paired?.budget ?? "No paid calls",
    attempt: "completed", response: "", prompt: "", promptMissing: false, promptUnavailableReason: "",
    conversationUrl: "", presentationNote: "", claims: "", metric: "", cost: "", costUnit: "USD",
    findings: unobservedFindings("Not evaluated in this capture."),
    confirmed: false,
  };
}

export function captureObservation(report: DiagnosticReport, draft: CaptureDraft): DiagnosticObservation["observation"] {
  if (!draft.confirmed) throw new Error("Review and confirm the recorded findings before saving.");
  if (!draft.promptMissing && !draft.prompt.trim()) throw new Error("Record the actual prompt or mark it unavailable.");
  if (draft.promptMissing && !draft.promptUnavailableReason.trim()) throw new Error("Explain why the actual prompt is unavailable.");
  if (draft.attempt === "completed") for (const stage of diagnosticStages) {
    const finding = draft.findings[stage];
    if (!finding.reason.trim()) throw new Error(`Record a reason for ${stageNames[stage]}.`);
    if (["supported", "contradicted"].includes(finding.status) && !finding.source_ids.length) throw new Error(`Cite a frozen reference for ${stageNames[stage]}.`);
  }
  const variantId = report.protocol.definition[`${draft.role}_variant_id`];
  if (!report.protocol.definition.scenarios.some((s) => s.id === draft.scenarioId)) throw new Error("This task is outside the frozen comparison.");
  const findings = draft.attempt === "completed" ? draft.findings : unobservedFindings(`Attempt ${draft.attempt}: ${draft.response || "No response available"}`.slice(0, 2000));
  return {
    scenario_id: draft.scenarioId, variant_id: variantId, pair_id: draft.pairId,
    occurred_at: new Date(`${draft.occurredAt}Z`).toISOString(), attempt_status: draft.attempt,
    response: draft.response, findings, material_unsupported_claims: lines(draft.claims),
    source_metric_id: draft.metric.trim() || null,
    cost_amount: draft.cost.trim() === "" ? null : Number(draft.cost), cost_unit: draft.cost.trim() === "" ? null : draft.costUnit,
    conditions: { mode: draft.mode, capture: draft.mode === "internal_simulation" && draft.authored ? "authored_example" : "operator_capture",
      surface: draft.surface.trim(), provider: draft.provider.trim() || null, model: draft.model.trim() || null,
      buyer_context: draft.buyerContext.trim(), tools: lines(draft.tools), budget: draft.budget.trim(), input_context: draft.inputContext },
    provenance: { schema_version: "diagnostic-capture.v1", protocol_id: report.protocol.id, scenario_id: draft.scenarioId, variant_id: variantId, pair_id: draft.pairId,
      prompt: draft.promptMissing ? null : draft.prompt, prompt_unavailable_reason: draft.promptMissing ? draft.promptUnavailableReason.trim() : null,
      conversation_url: draft.conversationUrl.trim() || null, presentation_note: draft.presentationNote.trim() || null, findings_confirmed: true },
  };
}

function lines(text: string): string[] { return text.split("\n").map((s) => s.trim()).filter(Boolean); }

function unobservedFindings(reason: string): CaptureDraft["findings"] {
  const finding = (): DiagnosticFinding => ({ status: "unobserved", reason, source_ids: [] });
  return { access: finding(), representation: finding(), constraint_fit: finding(), offer_verification: finding(), next_step: finding() };
}
