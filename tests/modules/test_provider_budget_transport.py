"""Only fixed-origin provider metadata can enter budget acceptance evidence."""

import json
import traceback
from types import SimpleNamespace

import pytest
import requests

from scripts.ops import provider_budget_evidence as command
from shared.llm.openrouter_budget import read_key_budget
from tests.modules.test_provider_budget_evidence import (
    budgeted_run as budgeted_run,
    workspace_api as workspace_api,
    KEY,
    FINGERPRINT,
    snapshot,
    http_metadata,
)


def test_provider_metadata_reader_has_bounded_origin_and_whitelisted_output(
    monkeypatch,
):
    seen = []
    response = http_metadata(snapshot(usage="0.123456789123456789"))

    def get(url, **kwargs):
        seen.append((url, kwargs))
        return response

    monkeypatch.setattr("shared.llm.openrouter_budget.requests.get", get)
    record = read_key_budget(KEY)
    assert record["credential_fingerprint"] == FINGERPRINT
    assert record["usage"] == "0.123456789123456789"
    assert "private" not in json.dumps(record)
    assert seen[0][0] == "https://openrouter.ai/api/v1/key"
    assert seen[0][1]["allow_redirects"] is False
    assert seen[0][1]["timeout"] == (5, 15)
    assert seen[0][1]["headers"] == {"Authorization": "Bearer " + KEY}


@pytest.mark.parametrize("status", [301, 302, 401, 402, 429, 500])
def test_metadata_errors_never_expose_bodies_or_follow_redirects(monkeypatch, status):
    response = http_metadata(snapshot(), status=status)
    response._content = b"private-error-body-with-key"
    monkeypatch.setattr(
        "shared.llm.openrouter_budget.requests.get", lambda *a, **kw: response
    )
    with pytest.raises(ValueError) as error:
        read_key_budget(KEY)
    diagnostic = "".join(traceback.format_exception(error.value))
    assert "private-error-body-with-key" not in diagnostic and KEY not in diagnostic


@pytest.mark.parametrize(
    "field,value",
    [
        ("usage", True),
        ("usage", "NaN"),
        ("usage", "Infinity"),
        ("usage", -1),
        ("limit", "1e1000"),
        ("limit_remaining", {}),
        ("include_byok_in_limit", 1),
        ("limit_reset", "unexpected"),
        ("expires_at", "not-a-time"),
    ],
)
def test_malformed_key_metadata_cannot_become_authority(monkeypatch, field, value):
    response = http_metadata(snapshot())
    data = json.loads(response.content)
    data["data"][field] = value
    response._content = json.dumps(data).encode()
    monkeypatch.setattr(
        "shared.llm.openrouter_budget.requests.get", lambda *a, **kw: response
    )
    with pytest.raises(ValueError, match="could not be verified"):
        read_key_budget(KEY)


def test_missing_flags_are_unknown_and_not_safe_defaults(monkeypatch):
    response = http_metadata(snapshot())
    data = json.loads(response.content)
    del data["data"]["is_management_key"]
    response._content = json.dumps(data).encode()
    monkeypatch.setattr(
        "shared.llm.openrouter_budget.requests.get", lambda *a, **kw: response
    )
    with pytest.raises(ValueError):
        read_key_budget(KEY)


def test_metadata_read_is_bounded_and_closes_response(monkeypatch):
    closed = []
    response = SimpleNamespace(
        status_code=200,
        iter_content=lambda **kw: iter([b"x" * 8192] * 9),
        close=lambda: closed.append(True),
    )
    monkeypatch.setattr(
        "shared.llm.openrouter_budget.requests.get", lambda *a, **kw: response
    )
    with pytest.raises(ValueError):
        read_key_budget(KEY)
    assert closed == [True]


def test_transport_exception_is_sanitized(monkeypatch):
    def fail(*args, **kw):
        raise requests.Timeout("private-key-private-header")

    monkeypatch.setattr("shared.llm.openrouter_budget.requests.get", fail)
    with pytest.raises(ValueError) as error:
        read_key_budget(KEY)
    diagnostic = "".join(traceback.format_exception(error.value))
    assert "private-key-private-header" not in diagnostic and KEY not in diagnostic


def test_inspection_does_not_create_or_mutate_a_database(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(
        command, "get_settings", lambda: SimpleNamespace(openrouter_api_key=KEY)
    )
    monkeypatch.setattr(
        command,
        "read_key_budget",
        lambda key: snapshot(
            limit=None,
            limit_remaining=None,
            usage="0.32",
            include_byok_in_limit=False,
            byok_usage="0.04",
        ),
    )
    monkeypatch.setattr(
        command,
        "set_database_path",
        lambda *a: pytest.fail("inspection touched a database"),
    )
    assert command.main(["inspect", "--key-role", "runtime", "--ceiling", "5"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["state"] == "blocked"
    assert "provider_key_is_uncapped" in result["blockers"]
    assert "provider_key_has_prior_usage" in result["blockers"]
    assert "external_byok_cost_is_unverified" in result["blockers"]
    assert not list(tmp_path.iterdir()) and "private" not in json.dumps(result)


def test_declaration_command_requires_explicit_scope_and_ceiling(tmp_path):
    absent = tmp_path / "must-not-create.db"
    with pytest.raises(SystemExit):
        command.main(
            [
                "declare",
                "--database",
                str(absent),
                "--tenant-id",
                "tenant",
                "--run-id",
                "run",
                "--ceiling",
                "5",
            ]
        )
    assert not absent.exists()


def test_local_show_replays_without_network_or_a_credential(
    budgeted_run, monkeypatch, capsys
):
    from infrastructure.db.core.connection import get_connection

    _, _, run, _, _, _, _, _ = budgeted_run
    database = get_connection().execute("PRAGMA database_list").fetchone()[2]
    monkeypatch.setattr(
        command, "read_key_budget", lambda *a: pytest.fail("show attempted network")
    )
    monkeypatch.delenv("OPENROUTER_ACCEPTANCE_API_KEY", raising=False)
    assert (
        command.main(
            [
                "show",
                "--database",
                database,
                "--tenant-id",
                run["client_id"],
                "--run-id",
                run["id"],
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["state"] == "declared"


@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini", "gemini_cli"])
def test_enrolled_effect_rejects_other_model_providers_before_construction(
    monkeypatch, provider
):
    from shared.llm import clients
    from shared.provider_usage import observe_provider_usage

    marker = object()
    monkeypatch.setattr(clients, "get_openrouter_client", lambda: marker)
    monkeypatch.setattr(clients, "get_openai_client", lambda: marker)
    with observe_provider_usage(None, budget_enrolled=True):
        with pytest.raises(ValueError, match="does not cover"):
            clients.get_llm_client(provider)
        assert clients.get_llm_client("openrouter") is marker
    assert clients.get_llm_client("openai") is marker


@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini"])
def test_validation_cannot_bypass_budget_by_constructing_a_provider_directly(
    monkeypatch, provider
):
    from application.services import validation_service
    from shared.provider_usage import observe_provider_usage

    monkeypatch.setattr(
        validation_service,
        "get_settings",
        lambda: pytest.fail("uncovered provider reached configuration"),
    )
    with observe_provider_usage(None, budget_enrolled=True):
        with pytest.raises(ValueError, match="does not cover"):
            validation_service._run_validation_prompt(
                prompt="private", provider=provider
            )


@pytest.mark.parametrize("batch", [False, True])
def test_cached_paid_embedding_client_cannot_escape_enrolled_budget(batch):
    from shared.llm.embeddings import EmbeddingConfig, GeminiEmbeddingProvider
    from shared.provider_usage import observe_provider_usage

    calls = []
    provider = GeminiEmbeddingProvider(EmbeddingConfig(gemini_api_key="private-key"))

    def embed(**kwargs):
        calls.append(True)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0, 2.0])])

    provider._client = SimpleNamespace(models=SimpleNamespace(embed_content=embed))
    provider._initialized = True
    with observe_provider_usage(None, budget_enrolled=True):
        with pytest.raises(ValueError, match="does not cover"):
            provider.embed_batch(["text"]) if batch else provider.embed("text")
    assert calls == []
    assert provider.embed("legacy text") == [1.0, 2.0]
    assert calls == [True]
