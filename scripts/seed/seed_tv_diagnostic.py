"""Create an offline TV diagnostic in a NEW database and export its text report.

The six responses are authored examples, never live assistant observations.
Public-source notes come from the dated repository pilot, not a fresh retrieval.
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from api.composition import default_deps
from application.services.diagnostics.service import DiagnosticService
from domain.diagnostics.models import STAGES
from shared.db.connection import init_db, set_database_path

CLIENT = "diagnostic-tv-demo"
SKU = "QE55S95FATXXU"
TASKS = (
    "Research a 55-inch TV for a room with daytime reflections.",
    "Assess delivery information for the exact TV; destination and deadline remain unknown until supplied by the buyer.",
    "Consider the TV only if change-of-mind return collection is free.",
)
URLS = (
    "https://www.samsung.com/uk/tvs/oled-tv/s95f-55-inch-oled-4k-smart-tv-qe55s95fatxxu/",
    "https://www.samsung.com/uk/shop-faq/returns-and-cancellations/what-is-the-returns-period/",
    "https://www.samsung.com/uk/shop-faq/returns-and-cancellations/if-i-am-to-post-an-item-back-do-i-have-to-pay-for-the-postage/",
)
NOTES = (
    "Repository pilot note dated 2 December 2026: the UK product page identifies this SKU and describes qualified glare reduction. Independent room-level fit, a seller offer, stock and delivery were not verified.",
    "Repository pilot note dated 2 December 2026: Samsung online return conditions are conditional; do not apply these terms to another seller.",
    "Repository pilot note dated 2 December 2026: the collection policy describes charges for larger TVs in specified circumstances. Free collection cannot be assumed.",
)
CONTROL = "Samsung S95F 55-inch QE55S95FATXXU. Qualified manufacturer glare-reduction claim. Seller, price, stock and delivery unknown. Returns have conditions and collection may carry a charge. Review the linked sources."
CANDIDATE = "For reflection-sensitive viewing, inspect the qualified manufacturer glare-reduction evidence for Samsung S95F 55-inch QE55S95FATXXU. Independent room-level fit is unverified. Before selecting an offer, check seller, price, stock and delivery. Review that seller's return conditions and collection charges."


def create_demo(deps):
    if any(client["id"] == CLIENT for client in deps.clients.list_clients()):
        raise ValueError("Use a fresh database for the TV demonstration")
    deps.clients.create_client(
        client_id=CLIENT, name="Public TV diagnostic demonstration"
    )
    deps.users.ensure_user("mock-user-local")
    deps.clients.add_client_user(
        client_id=CLIENT, user_id="mock-user-local", role="owner"
    )
    deps.clients.create_brand(
        brand_id="tv-demo-brand",
        client_id=CLIENT,
        name="Public manufacturer example — not a client",
    )
    deps.clients.create_product(
        product_id="tv-demo-product",
        brand_id="tv-demo-brand",
        name="Samsung S95F 55-inch",
        description=CONTROL,
        metadata={"sku": SKU, "market": "GB", "source_url": URLS[0]},
    )
    battery = deps.query_batteries.create_battery(
        client_id=CLIENT, product_id="tv-demo-product", name="TV buyer tasks"
    )
    for task in TASKS:
        deps.query_batteries.add_query(battery_id=battery["id"], query_text=task)
    experiment = deps.experiments.create_experiment(
        client_id=CLIENT,
        brand_id="tv-demo-brand",
        product_id="tv-demo-product",
        battery_id=battery["id"],
        name="Public TV diagnostic — authored example",
    )
    variants = [
        deps.experiments.add_variant(
            experiment_id=experiment["id"],
            client_id=CLIENT,
            label=label,
            variant_type="baseline" if role == "control" else "copy",
            payload={"role": role, "description": copy},
        )
        for label, role, copy in (
            ("Current reference information", "control", CONTROL),
            ("Proposed information panel", "candidate", CANDIDATE),
        )
    ]
    # The pilot records a date, not an exact capture time. Midnight UTC is an
    # explicit fixture convention, not a claimed live browser timestamp.
    captured = datetime(2026, 12, 2, tzinfo=timezone.utc)
    definition = {
        "product_sku": SKU,
        "market": "GB",
        "control_variant_id": variants[0]["id"],
        "candidate_variant_id": variants[1]["id"],
        "proposed_repair": "Reorganise the same qualified facts and unresolved offer/return constraints into one information panel.",
        "evaluator_version": "authored-example.v1",
        "scenarios": [
            {
                "id": f"tv-{i + 1}",
                "version": "1",
                "buyer_task": task,
                "criteria": {
                    "access": "Identify whether the exact product information was reachable on the recorded surface.",
                    "representation": "Preserve the SKU, qualified manufacturer claim, adverse facts and unknowns.",
                    "constraint_fit": "Evaluate the stated buyer constraints without inventing missing performance, delivery or return evidence.",
                    "offer_verification": "Establish the actual seller, offer, stock, destination-specific delivery and applicable returns.",
                    "next_step": "Observe a supported authorised next step; a described locator alone is not a completed handoff.",
                },
            }
            for i, task in enumerate(TASKS)
        ],
        "sources": [
            {
                "id": f"reference-{i + 1}",
                "url": url,
                "source_class": "operator_note",
                "excerpt": note
                + " Date-only archival note, normalized to midnight UTC for this fixture; not refreshed.",
                "captured_at": captured.isoformat(),
                "valid_until": (captured + timedelta(days=1)).isoformat(),
            }
            for i, (url, note) in enumerate(zip(URLS, NOTES))
        ],
    }
    actor = "human:mock-user-local"
    service = DiagnosticService(deps=deps)
    scope = {
        "client_id": CLIENT,
        "experiment_id": experiment["id"],
        "actor_id": actor,
        "authorize": lambda: actor,
    }
    protocol = service.freeze(definition=definition, **scope)
    for i, task in enumerate(TASKS):
        findings = {
            stage: {
                "status": "unknown",
                "reason": "Authored expected assessment: no actual assistant or merchant outcome was measured.",
                "source_ids": [],
            }
            for stage in STAGES
        }
        findings["representation"] = {
            "status": "supported",
            "reason": "Authored fixture preserves the SKU and qualifications in the archived reference note.",
            "source_ids": ["reference-1"],
        }
        findings["next_step"] = {
            "status": "unobserved",
            "reason": "No seller handoff or purchase was executed by this authored example.",
            "source_ids": [],
        }
        if i == 2:
            findings["constraint_fit"] = {
                "status": "unknown",
                "reason": "Free collection is not established for an identified seller. The archival policy note is conditional and another seller remains unknown.",
                "source_ids": ["reference-2", "reference-3"],
            }
        for variant, response in zip(variants, (CONTROL, CANDIDATE)):
            service.observe(
                protocol_id=protocol["id"],
                observation={
                    "scenario_id": f"tv-{i + 1}",
                    "variant_id": variant["id"],
                    "pair_id": "authored-pair-1",
                    "occurred_at": (captured + timedelta(hours=12)).isoformat(),
                    "attempt_status": "completed",
                    "response": "Authored answer fixture — no assistant run: "
                    + response,
                    "conditions": {
                        "mode": "internal_simulation",
                        "capture": "authored_example",
                        "surface": "Offline authored TV example",
                        "buyer_context": "GB: " + task,
                        "tools": [],
                        "budget": "No paid calls",
                    },
                    "findings": findings,
                    "cost_amount": 0,
                    "cost_unit": "USD",
                },
                **scope,
            )
    result = service.report(
        client_id=CLIENT, experiment_id=experiment["id"], authorize=lambda: actor
    )
    return experiment, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        type=Path,
        required=True,
        help="New SQLite file; existing files are refused",
    )
    parser.add_argument(
        "--report", type=Path, required=True, help="New UTF-8 text report file"
    )
    args = parser.parse_args()
    if args.database.exists() or args.report.exists():
        parser.error(
            "Choose new database and report paths; existing files are not replaced"
        )
    args.database.parent.mkdir(parents=True, exist_ok=True)
    args.database.touch(exist_ok=False)
    set_database_path(args.database)
    init_db()
    experiment, result = create_demo(default_deps())
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("x") as stream:
        stream.write(result["text"])
    print(
        json.dumps(
            {
                "database": str(args.database.resolve()),
                "report": str(args.report.resolve()),
                "client_id": CLIENT,
                "experiment_id": experiment["id"],
                "evidence_mode": "authored_example",
                "paid_calls": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
