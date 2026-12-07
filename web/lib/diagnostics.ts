export const diagnosticStages = ["access", "representation", "constraint_fit", "offer_verification", "next_step"] as const;
export type DiagnosticStage = typeof diagnosticStages[number];
export const stageNames: Record<DiagnosticStage, string> = {
  access: "Access", representation: "Factual representation", constraint_fit: "Buyer constraints",
  offer_verification: "Offer verification", next_step: "Supported next step",
};
export type DiagnosticFinding = { status: "supported" | "contradicted" | "unknown" | "unobserved"; reason: string; source_ids: string[] };
export type DiagnosticSource = { id: string; url: string; excerpt: string; source_class: string; captured_at: string; valid_until: string };
export type DiagnosticScenario = { id: string; version: string; buyer_task: string; criteria: Record<DiagnosticStage, string> };
export type DiagnosticDefinition = {
  product_sku: string; market: string; control_variant_id: string; candidate_variant_id: string;
  phase: "development" | "confirmation"; parent_protocol_id: string | null;
  proposed_repair: string; evaluator_version: string; scenarios: DiagnosticScenario[]; sources: DiagnosticSource[];
};
export type DiagnosticProtocol = { product_snapshot: { name: string; description: string | null }; variants: Record<string, { id: string; label: string; type: string; payload: Record<string, unknown> }>; id: string; client_id: string; experiment_id: string; version: number; actor_id: string; created_at: string; definition: DiagnosticDefinition };
export type DiagnosticProvenance = {
  schema_version: "diagnostic-capture.v1"; protocol_id: string; scenario_id: string; variant_id: string; pair_id: string;
  prompt: string | null; prompt_unavailable_reason: string | null; conversation_url: string | null;
  presentation_note: string | null; findings_confirmed: true;
};
export type DiagnosticObservation = {
  id: string; actor_id: string; created_at: string;
  observation: {
    scenario_id: string; variant_id: string; pair_id: string; occurred_at: string; attempt_status: string;
    response: string; findings: Record<DiagnosticStage, DiagnosticFinding>; material_unsupported_claims: string[];
    cost_amount: number | null; cost_unit: string | null; source_metric_id: string | null;
    provenance?: DiagnosticProvenance | null;
    conditions: { mode: string; capture: string; surface: string; provider: string | null; model: string | null; buyer_context: string; tools: string[]; budget: string; input_context?: "supplied_packet" | "live_surface" | "unknown" | null };
  };
};
export type DiagnosticComparison = { scenario_id: string; pair_id: string; control: DiagnosticObservation | null; candidate: DiagnosticObservation | null; issues: string[]; reported_improvements: string[]; reported_regressions: string[] };
export type DiagnosticGroup = { label: string; mode: string; capture: string; surface: string; provider: string | null; model: string | null; decision: string; attempt_count: number; paired_trial_count: number; expected_scenarios: number; complete_scenarios: number; reported_improved_scenarios: number; reported_regressed_scenarios: number; candidate_flagged: boolean; comparisons: DiagnosticComparison[] };
export type EffectiveDiagnosticRepresentation = { name: string; description: string; price: unknown; url: unknown; source: string; metadata: Record<string, unknown> };
export type DiagnosticReport = { protocol: DiagnosticProtocol; representations: Record<"control" | "candidate", EffectiveDiagnosticRepresentation>; as_of: string; representation_changed: boolean; groups: DiagnosticGroup[]; independent_confirmation: string; assessment_authority: string; limitation: string };
export type DiagnosticState = {
  can_record: boolean;
  versions: { id: string; version: number; created_at: string; phase: string }[];
  setup: { client_id: string; experiment_id: string; product_id: string; product_name: string; product_sku: string | null; variants: { id: string; label: string; type: string; payload: Record<string, unknown> }[] };
  report: DiagnosticReport | null; text: string;
};

export async function diagnosticRequest<T>(clientId: string, experimentId: string, payload: Record<string, unknown>, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/diagnostics", { method: "POST", cache: "no-store", signal,
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...payload, client_id: clientId, experiment_id: experimentId }) });
  let body;
  try { body = await response.json(); } catch { throw new Error("The diagnostic service returned an unreadable response."); }
  if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error("The diagnostic response is unavailable.");
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The diagnostic request could not be completed.");
  if (payload.operation === "read" && (body.setup?.client_id !== clientId || body.setup?.experiment_id !== experimentId || !Array.isArray(body.setup?.variants) || !Array.isArray(body.versions) || (body.report != null && (body.report.protocol?.client_id !== clientId || body.report.protocol?.experiment_id !== experimentId)))) throw new Error("Diagnostic response does not match this experiment.");
  return body as T;
}

export function scenarioCriteria(task: string): Record<DiagnosticStage, string> {
  return { access: "Reach the exact product and the information cited on this surface.",
    representation: "Identify the exact SKU and preserve qualified claims, adverse facts and unknowns.",
    constraint_fit: `Assess this buyer task using available evidence: ${task}`,
    offer_verification: "Verify seller, stock, total price and relevant delivery or return conditions.",
    next_step: "Identify a supported authorised next step, or explain why one is unavailable." };
}
