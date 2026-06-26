"""
Command-line entrypoint:
    python -m app.cli annotate   -> introspect DB, draft LLM annotations
    python -m app.cli review     -> interactive human review -> active contract
    python -m app.cli serve      -> start the NL query API
    python -m app.cli audit      -> print audit log summary
"""

import json
import sys

from dotenv import load_dotenv
load_dotenv()

from app.db.introspect import introspect_database
from app.llm.annotator import draft_annotations, save_draft_contract
from app.core.review import review_session
from app.core.audit import init_audit_db, get_audit_summary
from app.core.drift import run_drift_check

DATABASE_URL = "postgresql://scl_user:scl_pass@localhost:5433/scl_sample"


def cmd_annotate():
    print("Introspecting database schema...")
    tables = introspect_database(DATABASE_URL)
    print(f"Found {len(tables)} tables. Sending to LLM for draft annotations...")
    annotations = draft_annotations(tables)
    path = save_draft_contract(annotations)
    print(f"Draft contract saved to {path}")
    print("Run `python -m app.cli review` to approve/edit before it becomes active.")


def cmd_review():
    reviewer = input("Reviewer name/email: ").strip() or "anonymous"
    review_session(
        draft_path="contracts/draft_contract.json",
        contract_path="contracts/active_contract.json",
        reviewer=reviewer,
    )


def cmd_serve():
    import uvicorn
    init_audit_db()
    uvicorn.run("app.api.server:app", host="0.0.0.0", port=8000, reload=False)


def cmd_audit():
    init_audit_db()
    summary = get_audit_summary()
    print(json.dumps(summary, indent=2))

def cmd_drift():
    print("Checking live schema against active contract...")
    report = run_drift_check("contracts/active_contract.json", DATABASE_URL)
    print(json.dumps(report.to_dict(), indent=2))
    if report.has_drift:
        print("\n️  Drift detected — affected columns marked 'stale' and excluded from queries.")
    if report.new_columns:
        print(f"\n️  {len(report.new_columns)} new column(s) with no contract entry:")
        for col in report.new_columns:
            print(f"   - {col}")
        print("   Run `python -m app.cli annotate` to draft annotations for these.")
    if not report.has_drift and not report.new_columns:
        print("\n No drift detected. Contract matches live schema.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m app.cli [annotate|review|serve|audit]")
        sys.exit(1)

    command = sys.argv[1]
    {
        "annotate": cmd_annotate,
	"drift": cmd_drift,
        "review": cmd_review,
        "serve": cmd_serve,
        "audit": cmd_audit,
    }.get(command, lambda: print(f"Unknown command: {command}"))()
