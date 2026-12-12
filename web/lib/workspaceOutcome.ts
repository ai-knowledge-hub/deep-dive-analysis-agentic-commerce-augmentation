export type WorkspaceOutcome = {
  contract: "workspace-outcome.v1";
  scope: { tenant_id: string; workflow_id: string };
  state: "current" | "stale" | "unavailable";
  as_of?: string;
  snapshot_digest?: string;
  completion?: { verified: boolean; status: string | null; decision_id: string | null; evaluated_at: string | null };
  work?: { executed: number; included: number; has_more: boolean };
  measurements?: Array<{ role: "control" | "candidate"; action_id: string; metric_id: string; text: string }>;
  validation_jobs?: Array<{ id: string; status: string }>;
  charges?: {
    state: string; coverage: string; unit: string; observed_charge: string | null;
    total_request_count: number; included_request_count: number;
    included_reported_request_count: number; included_unreported_request_count: number; has_more: boolean;
  };
  next_decision?: string;
  limitations?: string[];
  warnings?: string[];
  links?: { run: string; experiment: string | null; diagnostic: string | null };
};
