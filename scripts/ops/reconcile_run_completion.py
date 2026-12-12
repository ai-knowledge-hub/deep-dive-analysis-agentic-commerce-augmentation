"""Close an already executed sequential run from saved receipts; never run work."""

import argparse
import json
from pathlib import Path

from api.composition import default_deps
from application.services.workflow_outcomes.production import (
    PRODUCTION_HOST_AUTHORITY,
    SequentialCompletionCoordinator,
)
from infrastructure.db.workflow.outcome_ledger import SQLiteWorkflowOutcomeLedger
from application.services.workflow_outcomes.contracts import OutcomeLedgerConflict


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument(
        "--apply", action="store_true", help="Append verified closure authority"
    )
    args = parser.parse_args(argv)
    if not args.database.is_file():
        parser.error("An existing migrated database is required")
    deps = default_deps()
    deps.set_database_path(args.database)
    coordinator = SequentialCompletionCoordinator(
        deps=deps,
        store=SQLiteWorkflowOutcomeLedger(host_authority=PRODUCTION_HOST_AUTHORITY),
    )
    try:
        if args.apply:
            coordinator.reconcile_completed_run(
                tenant_id=args.tenant_id, workflow_id=args.run_id
            )
        view = coordinator.get_completion_read_model(
            tenant_id=args.tenant_id, workflow_id=args.run_id
        )
        if view is None:
            raise OutcomeLedgerConflict("Run is unavailable in this tenant")
        print(json.dumps({"run_id": args.run_id, "completion": view}, indent=2))
    except (OutcomeLedgerConflict, ValueError) as exc:
        parser.exit(1, f"Completion reconciliation blocked: {exc}\n")


if __name__ == "__main__":
    main()
