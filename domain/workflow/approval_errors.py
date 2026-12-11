"""Failure signals for durable approval recovery."""


class ApprovalRequestPersistenceError(ValueError):
    """The replacement request transaction did not commit."""
