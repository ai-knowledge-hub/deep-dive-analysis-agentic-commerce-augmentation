"""Closed capability set whose bounded outputs may be attested by the host."""

HOST_RECEIPT_CAPABILITIES = frozenset(
    {
        "freeze_retrieval_protocol",
        "run_control_baseline",
        "seed_hypotheses",
        "generate_variants",
        "run_variant",
        "review_validation_readiness",
        "update_posterior_and_decisions",
        "recommend_next_action",
    }
)
