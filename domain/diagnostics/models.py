"""Frozen diagnostic inputs, independent of rank scores and learning promotion."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StrictBool,
    StringConstraints,
    model_validator,
)

STAGES = (
    "access",
    "representation",
    "constraint_fit",
    "offer_verification",
    "next_step",
)
Stage = Literal[
    "access", "representation", "constraint_fit", "offer_verification", "next_step"
]
Status = Literal["supported", "contradicted", "unknown", "unobserved"]
Identity = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=160),
]
Text = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=2000
    ),
]


class DiagnosticConflict(ValueError):
    pass


def canonical(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode()) > 131072:
        raise ValueError("Diagnostic record exceeds 128 KiB")
    return encoded


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class FrozenInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(FrozenInput):
    id: Identity
    url: HttpUrl
    source_class: Literal[
        "manufacturer_claim", "policy", "independent_report", "operator_note"
    ]
    excerpt: Annotated[
        str,
        StringConstraints(
            strict=True, strip_whitespace=True, min_length=1, max_length=8000
        ),
    ]
    captured_at: AwareDatetime
    valid_until: AwareDatetime

    @model_validator(mode="after")
    def window(self):
        if self.valid_until <= self.captured_at:
            raise ValueError("Source validity must follow its capture time")
        if self.captured_at > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("Source capture cannot be in the future")
        if self.url.username or self.url.password:
            raise ValueError("Source URLs must not contain credentials")
        return self


class Scenario(FrozenInput):
    id: Identity
    version: Identity
    buyer_task: Text
    criteria: dict[Stage, Text]

    @model_validator(mode="after")
    def complete(self):
        if set(self.criteria) != set(STAGES):
            raise ValueError("Each scenario requires all five stage criteria")
        return self


class ProtocolDefinition(FrozenInput):
    product_sku: Identity
    market: Identity
    control_variant_id: Identity
    candidate_variant_id: Identity
    phase: Literal["development", "confirmation"] = "development"
    parent_protocol_id: Identity | None = None
    proposed_repair: Text
    evaluator_version: Identity
    scenarios: list[Scenario] = Field(min_length=1, max_length=20)
    sources: list[Source] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def identities(self):
        if self.control_variant_id == self.candidate_variant_id:
            raise ValueError("Control and candidate must be different variants")
        for rows in (self.scenarios, self.sources):
            if len({row.id for row in rows}) != len(rows):
                raise ValueError("Scenario and source IDs must be unique")
        if (self.phase == "confirmation") != bool(self.parent_protocol_id):
            raise ValueError("Confirmation requires its original development protocol")
        return self


class Conditions(FrozenInput):
    mode: Literal[
        "manual_inspection",
        "internal_simulation",
        "assistant_observation",
        "merchant_outcome",
    ]
    capture: Literal["authored_example", "operator_capture"]
    surface: Identity
    provider: Identity | None = None
    model: Identity | None = None
    buyer_context: Text
    tools: list[Identity] = Field(default_factory=list, max_length=30)
    budget: Identity
    input_context: Literal["supplied_packet", "live_surface", "unknown"] | None = None

    @model_validator(mode="after")
    def example_mode(self):
        if len(set(self.tools)) != len(self.tools):
            raise ValueError("Tool versions must be unique")
        if self.capture == "authored_example" and self.mode != "internal_simulation":
            raise ValueError("Authored examples must be labelled internal simulation")
        return self


class Finding(FrozenInput):
    status: Status
    reason: Text
    source_ids: list[Identity] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def references(self):
        if len(self.source_ids) != len(set(self.source_ids)):
            raise ValueError("Source references must be unique")
        if self.status in {"supported", "contradicted"} and not self.source_ids:
            raise ValueError(
                "Supported or contradicted findings require source references"
            )
        return self


class CaptureProvenance(FrozenInput):
    schema_version: Literal["diagnostic-capture.v1"]
    protocol_id: Identity
    scenario_id: Identity
    variant_id: Identity
    pair_id: Identity
    prompt: Annotated[str, StringConstraints(strict=True, max_length=16000)] | None = (
        None
    )
    prompt_unavailable_reason: Text | None = None
    conversation_url: HttpUrl | None = None
    presentation_note: (
        Annotated[
            str,
            StringConstraints(
                strict=True, strip_whitespace=True, min_length=1, max_length=4000
            ),
        ]
        | None
    ) = None
    findings_confirmed: StrictBool

    @model_validator(mode="after")
    def reviewed_capture(self):
        if not self.findings_confirmed:
            raise ValueError("Capture findings require operator confirmation")
        if self.prompt is not None and not self.prompt.strip():
            raise ValueError("Record the actual prompt or why it is unavailable")
        if (self.prompt is None) == (self.prompt_unavailable_reason is None):
            raise ValueError(
                "Record the actual prompt or why it is unavailable, not both"
            )
        if self.conversation_url and (
            self.conversation_url.username or self.conversation_url.password
        ):
            raise ValueError("Conversation URLs must not contain credentials")
        return self


class ObservationInput(FrozenInput):
    scenario_id: Identity
    variant_id: Identity
    pair_id: Identity
    occurred_at: AwareDatetime
    conditions: Conditions
    attempt_status: Literal["completed", "failed", "unavailable"]
    response: str = Field(default="", max_length=16000)
    findings: dict[Stage, Finding]
    material_unsupported_claims: list[Text] = Field(default_factory=list, max_length=20)
    source_metric_id: Identity | None = None
    cost_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    cost_unit: Literal["USD", "OpenRouter credits"] | None = None
    provenance: CaptureProvenance | None = None

    @model_validator(mode="after")
    def complete(self):
        if set(self.findings) != set(STAGES):
            raise ValueError("Each observation requires all five stage findings")
        if self.attempt_status != "completed" and any(
            f.status != "unobserved" for f in self.findings.values()
        ):
            raise ValueError(
                "Failed/unavailable attempts must retain unobserved findings"
            )
        if self.attempt_status == "completed" and not self.response.strip():
            raise ValueError("Completed observations require their captured response")
        if self.occurred_at > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("Observation cannot be in the future")
        if (self.cost_amount is None) != (self.cost_unit is None):
            raise ValueError("Cost requires both amount and unit, or both unknown")
        if self.provenance:
            if (
                self.provenance.scenario_id,
                self.provenance.variant_id,
                self.provenance.pair_id,
            ) != (
                self.scenario_id,
                self.variant_id,
                self.pair_id,
            ):
                raise ValueError(
                    "Capture provenance does not match this scenario and representation"
                )
            if self.conditions.input_context is None:
                raise ValueError(
                    "Guided captures must record their input context, including unknown"
                )
        return self


def validate_observation(definition, observation, *, protocol_id=None):
    definition = ProtocolDefinition.model_validate(definition)
    observation = ObservationInput.model_validate(observation)
    if observation.scenario_id not in {s.id for s in definition.scenarios}:
        raise ValueError("Scenario is not in this frozen protocol")
    if observation.variant_id not in {
        definition.control_variant_id,
        definition.candidate_variant_id,
    }:
        raise ValueError("Variant is not in this frozen protocol")
    sources = {s.id for s in definition.sources}
    if any(set(f.source_ids) - sources for f in observation.findings.values()):
        raise ValueError("Finding refers to a source outside this protocol")
    if (
        observation.source_metric_id
        and observation.conditions.mode != "internal_simulation"
    ):
        raise ValueError("Experiment metrics are internal simulation evidence")
    if observation.provenance and observation.provenance.protocol_id != protocol_id:
        raise ValueError("Capture provenance does not match this frozen protocol")
    payload = observation.model_dump(mode="json")
    # Preserve exact historical request hashes when a legacy capture is replayed.
    if observation.provenance is None:
        payload.pop("provenance")
    if observation.conditions.input_context is None:
        payload["conditions"].pop("input_context")
    return payload
