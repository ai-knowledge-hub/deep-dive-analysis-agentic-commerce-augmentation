"""Inspect, predeclare or seal scoped OpenRouter budget evidence; never run work."""

import argparse
import json
import os
from pathlib import Path
import sqlite3

from domain.workflow.provider_budget import (
    CREDIT_ONLY_POLICY,
    credit_ceiling,
    key_blockers,
)
import infrastructure.db.agent.provider_budget as provider_budget
from shared.config.env import get_settings
from shared.db.connection import set_database_path
from shared.llm.openrouter_budget import read_key_budget


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("inspect", "declare", "seal", "show"))
    parser.add_argument("--database", type=Path)
    parser.add_argument("--tenant-id")
    parser.add_argument("--run-id")
    parser.add_argument(
        "--ceiling",
        help="Explicit ceiling in OpenRouter credits; no currency conversion",
    )
    parser.add_argument(
        "--key-role", choices=("acceptance", "runtime"), default="acceptance"
    )
    parser.add_argument(
        "--credit-only",
        action="store_true",
        help="Declare OpenRouter-credit evidence only; any observed BYOK usage invalidates it. No external provider invoice cap is certified.",
    )
    args = parser.parse_args(argv)
    if args.credit_only and args.operation not in {"inspect", "declare"}:
        parser.error(
            "Saved policy controls show/seal; --credit-only is for inspect/declare"
        )
    if args.operation != "inspect":
        if (
            not args.database
            or not args.database.is_file()
            or not args.tenant_id
            or not args.run_id
        ):
            parser.error(
                "An existing migrated --database, --tenant-id and --run-id are required"
            )
        # Do not migrate, create a database, create a run or consume an approval.
        set_database_path(args.database)
    if args.operation in {"inspect", "declare"} and args.ceiling is None:
        parser.error(
            "--ceiling is required before provider budget evidence can be evaluated"
        )
    try:
        if args.operation == "show":
            result = provider_budget.get_summary(
                tenant_id=args.tenant_id, workflow_id=args.run_id
            )
            if result is None:
                raise ValueError("No predeclared provider budget evidence exists")
        else:
            key = (
                os.getenv("OPENROUTER_ACCEPTANCE_API_KEY")
                if args.key_role == "acceptance"
                else get_settings().openrouter_api_key
            )
            snapshot = read_key_budget(key)
            if args.operation == "inspect":
                ceiling = credit_ceiling(args.ceiling)
                blockers = key_blockers(
                    snapshot, ceiling=ceiling, unused=True, credit_only=args.credit_only
                )
                result = {
                    "state": "blocked" if blockers else "eligible_for_declaration",
                    "ceiling": ceiling,
                    "unit": "openrouter_credits",
                    "blockers": blockers,
                    "key_evidence": snapshot,
                    "hard_spend_cap_certified": False,
                    **(CREDIT_ONLY_POLICY if args.credit_only else {}),
                }
                print(json.dumps(result, sort_keys=True))
                return 1 if blockers else 0
            if args.operation == "declare":
                result = provider_budget.declare_budget(
                    tenant_id=args.tenant_id,
                    workflow_id=args.run_id,
                    ceiling=args.ceiling,
                    snapshot=snapshot,
                    credit_only=args.credit_only,
                )
            else:
                result = provider_budget.seal_budget(
                    tenant_id=args.tenant_id, workflow_id=args.run_id, snapshot=snapshot
                )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, LookupError, sqlite3.Error) as error:
        # Safe diagnostics: no exception chains or provider response bodies.
        print(
            json.dumps(
                {
                    "state": "blocked",
                    "reason": "Provider budget evidence could not commit or the required migration is unavailable."
                    if isinstance(error, sqlite3.Error)
                    else str(error),
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
