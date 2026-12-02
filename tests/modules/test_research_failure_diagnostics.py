"""Failure provenance survives without retaining provider messages or secrets."""

from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

from application.services.experiment.runner import ExperimentRunner
from domain.conversation.research_failure import ResearchFailure
from domain.workflow.provider_errors import (
    ProviderMetadataUnavailable,
    ProviderCounterPending,
)
from infrastructure.db.core.connection import get_connection
from infrastructure.llm.research_agent import run_research
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    experiment,
)
from tests.test_operator_conversation_api import TENANT


@pytest.fixture(autouse=True)
def injected_provider(monkeypatch):
    # These tests inject both model callbacks and do not use machine credentials.
    monkeypatch.setattr(
        "infrastructure.llm.research_agent.settings",
        SimpleNamespace(llm_provider="openai"),
    )


@pytest.mark.parametrize(
    "failure,code",
    [
        (RuntimeError, "model_request_failed"),
        (ProviderMetadataUnavailable, "provider_metadata_unavailable"),
        (ProviderCounterPending, "provider_counter_pending"),
    ],
)
def test_primary_failure_retains_safe_cause_and_never_requests_confidence(
    workspace_api, failure, code
):
    secret = "synthetic-private-key-and-provider-body"

    def primary(**_):
        raise failure(secret)

    def confidence(*_):
        pytest.fail("Primary failure triggered another model request")

    result = run_research(
        "shopping query",
        ["training"],
        client_id=TENANT,
        generate_with_tools_fn=primary,
        generate_fn=confidence,
    )
    assert result["failure"] == {"stage": "model_request", "code": code}
    assert result["confidence_breakdown"]["llm"]["status"] == "skipped"
    conn = get_connection()
    records = [
        json.loads(r[0]) for r in conn.execute("SELECT record_json FROM replay_records")
    ]
    assert records[-1]["outputs"]["research_failure"] == result["failure"]
    assert secret not in json.dumps(result) and secret not in json.dumps(records)


def test_optional_confidence_failure_is_retained_without_discarding_grounded_products(
    workspace_api,
):
    def confidence(*_):
        raise ProviderCounterPending("synthetic-private-body")

    result = run_research(
        "shopping",
        [],
        client_id=TENANT,
        generate_with_tools_fn=lambda **_: {
            "text": json.dumps(
                {
                    "products": [
                        {"name": "shoe", "source_url": "https://example.com/shoe"}
                    ]
                }
            )
        },
        generate_fn=confidence,
    )
    assert (
        result["failure"] is None
        and result["insights"][0]["url"] == "https://example.com/shoe"
    )
    assert result["replay"]["outputs"]["confidence_failure"] == {
        "stage": "confidence_request",
        "code": "provider_counter_pending",
    }
    assert "synthetic-private-body" not in json.dumps(result)


def test_research_dependency_failure_cannot_become_an_empty_bundle(workspace_api):
    _, deps = workspace_api
    exp = experiment(deps)

    def unavailable(**_):
        raise RuntimeError("synthetic-secret database detail")

    runner = ExperimentRunner(deps=replace(deps, run_research=unavailable))
    with pytest.raises(ResearchFailure, match="research_dependency_failed") as error:
        runner.freeze_retrieval_protocol(experiment_id=exp["id"], client_id=TENANT)
    assert "synthetic-secret" not in str(error.value)
    assert not deps.experiment_retrieval_snapshots.list_snapshots(
        experiment_id=exp["id"]
    )


@pytest.mark.parametrize(
    "details",
    [
        None,
        {},
        {"stage": ["private"], "code": {"private": "key"}},
        {"stage": "private-stage", "code": "private-code"},
    ],
)
def test_untrusted_diagnostic_shapes_cannot_become_error_text(details):
    message = str(ResearchFailure(details))
    assert "research_dependency_failed" in message and "private" not in message
