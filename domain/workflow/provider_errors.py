"""Host-owned failure types; messages contain no credential or provider body."""


class ProviderBudgetBlocked(ValueError):
    """Budget evidence cannot authorize another provider dispatch."""


class ProviderAccountingPending(ProviderBudgetBlocked):
    """Admission is waiting for billing evidence, not a failed model response."""


class ProviderCounterPending(ProviderAccountingPending):
    """Settled charges exceed the provider's currently reported counter."""


class ProviderCounterMismatch(ProviderBudgetBlocked):
    """Provider usage exceeds known charges; never retry this as counter lag."""


class ProviderMetadataUnavailable(ValueError):
    """Current key metadata could not be verified."""


class ProviderSessionUnavailable(ValueError):
    """Reviewed session access changed before a transport operation."""


class ProviderExecutionBlocked(ValueError):
    """Partial work cannot be replayed merely because billing was delayed."""

    def __init__(self):
        super().__init__(
            "Execution blocked: provider billing evidence is pending. "
            "Preserve recorded work and reconcile before recovery; do not replay paid calls."
        )


class ProviderCheckpointPending(ProviderExecutionBlocked):
    """Known paid responses are saved; another request awaits counter evidence."""

    def __init__(self):
        ValueError.__init__(
            self,
            "Waiting for provider billing counters. Paid responses are checkpointed; "
            "review continuation of this action when counters reconcile.",
        )
