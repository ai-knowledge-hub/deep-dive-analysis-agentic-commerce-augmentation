import type { ValidationSummary } from "../../lib/types";

/** Presentation only: synthetic results never satisfy observed-evidence gates. */
export function describeValidationEvidence(summary: ValidationSummary | null) {
  if (!summary) return { status: "Validation evidence unavailable", message: "Validation evidence is unavailable. Review saved work before starting another test." };
  const count = summary.synthetic_jobs_completed;
  const known = typeof count === "number" && Number.isInteger(count) && count >= 0;
  const completed = known && count > 0;
  const synthetic = !known ? "Synthetic job history is unavailable in this summary."
    : completed ? `${count} completed synthetic validation job${count === 1 ? "" : "s"} with saved results.`
    : "No completed synthetic validation results are recorded.";
  const observed = summary.observed_signals_logged ?? summary.total_logged;
  const observations = observed > 0 ? `${observed} observed validation log${observed === 1 ? "" : "s"} recorded.` : "No observed validation is logged.";
  return {
    status: completed ? "Synthetic complete · independent confirmation unverified" : observed > 0 ? "Observed logs recorded · independence unverified" : "Observed validation pending",
    message: `${synthetic} ${observations} Independent confirmation remains unverified. Review saved work before planning another test.`,
  };
}
