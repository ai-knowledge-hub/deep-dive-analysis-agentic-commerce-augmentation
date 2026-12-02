"""Provider accounting, budget evidence and ephemeral session dependency ports."""

from typing import Any, Protocol

from domain.workflow.model_usage import ModelUsageSink


class ProviderUsageStore(Protocol):
    """The existing append-only store contract; its v1 codec is OpenRouter-only."""

    def start_request(self, **kwargs: Any) -> None: ...
    def settle_request(self, **kwargs: Any) -> None: ...
    def get_summary(self, **kwargs: Any) -> dict: ...
    def get_budget_policy(self, **kwargs: Any) -> dict | None: ...
    def get_budget_declaration(self, **kwargs: Any) -> dict | None: ...
    def declare_budget(self, **kwargs: Any) -> dict: ...
    def require_unenrolled_key(self, **kwargs: Any) -> None: ...


class ProviderAccountingAdapter(Protocol):
    def get_enrollment(
        self,
        *,
        store: ProviderUsageStore,
        tenant_id: str,
        workflow_id: str,
        binding: dict,
    ) -> dict | None: ...

    def bind(
        self,
        *,
        store: ProviderUsageStore,
        scope: dict,
        lock_token: str,
    ) -> ModelUsageSink: ...

    def enroll(
        self,
        *,
        store: ProviderUsageStore,
        tenant_id: str,
        workflow_id: str,
        binding: dict,
        credentials: dict,
    ) -> dict: ...


class ProviderSessions(Protocol):
    def begin(self, *, owner: tuple, callback: str, ceiling: str) -> dict: ...
    def complete(self, *, owner: tuple, state: str, code: str) -> dict: ...
    def select(self, *, owner: tuple, model: str) -> dict: ...
    def state(self, *, owner: tuple) -> dict: ...
    def heartbeat(self, *, owner: tuple) -> dict: ...
    def disconnect(self, *, owner: tuple) -> dict: ...
    def forget(self, *, identity: str, token: str) -> dict: ...
    def binding(self, *, owner: tuple, identity: str) -> dict: ...
    def credentials(
        self,
        *,
        tenant_id: str,
        principal_id: str,
        binding: dict,
    ) -> dict: ...
