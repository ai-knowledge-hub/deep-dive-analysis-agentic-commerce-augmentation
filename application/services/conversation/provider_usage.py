"""Read-only, explicitly partial cost evidence for the operator snapshot."""

from domain.workflow.provider_usage import summarize_charges


def usage_summary(deps, *, tenant_id, workflow_id):
    store = getattr(deps, "provider_usage", None)
    if store is None:
        return summarize_charges([], total_count=0)
    try:
        return store.get_summary(tenant_id=tenant_id, workflow_id=workflow_id)
    except Exception:
        # Storage/integrity failure must not become zero spend.
        return {
            **summarize_charges([], total_count=0),
            "state": "unavailable",
            "budget_evidence_unavailable": True,
        }


def usage_text(summary):
    count = summary.get("included_reported_request_count", 0)
    amount = summary.get("observed_charge")
    if amount is None:
        evidence = "Provider charge evidence is unavailable; unmeasured cost is unknown, not zero."
    else:
        evidence = f"Observed OpenRouter account charge: {amount} credits across {count} recorded requests."
    tokens = summary.get("observed_token_counts") or {}
    if any(value is not None for value in tokens.values()):
        counts = {
            key: value if value is not None else "unknown"
            for key, value in tokens.items()
        }
        evidence += (
            f" Known included token counts: {counts.get('prompt_tokens', 'unknown')} input, "
            f"{counts.get('completion_tokens', 'unknown')} output, {counts.get('total_tokens', 'unknown')} total."
        )
        if not summary.get("token_counts_complete"):
            evidence += " Token coverage is incomplete."
    unknown = summary.get("included_unreported_request_count", 0)
    if unknown:
        evidence += f" {unknown} included requests have no reported charge or are still pending."
    if summary.get("has_more"):
        evidence += " This bounded view excludes additional request records."
    budget = summary.get("budget")
    if budget:
        declaration = budget["declaration"]
        evidence += (
            f" Predeclared OpenRouter ceiling: {declaration['ceiling']} credits. "
            f"Budget evidence is {budget['state']}."
        )
        if declaration.get("budget_policy") == "openrouter_credits_only":
            evidence += (
                " This credit-only policy excludes external provider invoices; "
                "any observed BYOK usage invalidates its budget outcome."
            )
        if budget.get("outcome"):
            evidence += " Recorded request charges and the provider key counter reconcile within the declared ceiling."
    return (
        evidence
        + " Coverage is limited to instrumented OpenRouter requests inside approved actions. "
        "Historical work, other providers, conversation calls and external/BYOK charges may be unmeasured. "
        "This is not the total objective cost or proof of a hard spending cap."
    )
