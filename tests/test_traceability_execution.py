"""Exercise checker subprocesses without recursively rerunning platform suites."""

import pytest

from scripts.checks import safety_traceability_check, security_traceability_check


@pytest.mark.parametrize(
    "checker", [safety_traceability_check, security_traceability_check]
)
@pytest.mark.parametrize(
    "nodes, expected_error",
    [
        (["test_pass"], None),
        (["test_pass", "test_fail"], "exit code 1"),
        (["test_missing"], "exit code 4"),
        ([], "found no pytest nodes"),
    ],
)
def test_verification_runner_requires_executed_passing_nodes(
    tmp_path, checker, nodes, expected_error
):
    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "test_control.py").write_text(
        "def test_pass():\n    assert 2 + 2 == 4\n\n"
        "def test_fail():\n    assert False, 'control was not enforced'\n"
    )
    catalog = {
        "verification_tests": [
            {
                "status": "implemented",
                "test_refs": [f"tests/test_control.py::{node}" for node in nodes],
            },
            {"status": "planned", "test_refs": ["tests/test_control.py::test_fail"]},
        ]
    }

    errors = checker.run_implemented_verifications(catalog, root=tmp_path)

    if expected_error is None:
        assert errors == []
    else:
        assert len(errors) == 1
        assert expected_error in errors[0]
