from datetime import datetime

from domain.diagnostics.models import ObservationInput, ProtocolDefinition
from domain.diagnostics.report import build_report, render_text


class DiagnosticService:
    def __init__(self, *, deps):
        self._store = deps.experiments

    def freeze(self, *, definition, **scope):
        return self._store.freeze_diagnostic_protocol(
            definition=ProtocolDefinition.model_validate(definition).model_dump(
                mode="json"
            ),
            **scope,
        )

    def observe(self, *, observation, **scope):
        return self._store.record_diagnostic_observation(
            observation=ObservationInput.model_validate(observation).model_dump(
                mode="json"
            ),
            **scope,
        )

    def report(self, *, as_of=None, **scope):
        state = self._store.load_diagnostic_state(**scope)
        report = (
            build_report(
                state["protocol"],
                state["observations"],
                as_of=as_of or datetime.fromisoformat(state["as_of"]),
                representation_changed=state["representation_changed"],
            )
            if state["protocol"]
            else None
        )
        return {
            "setup": state["setup"],
            "versions": state["versions"],
            "report": report,
            "text": render_text(report) if report else "",
        }
