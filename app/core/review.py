"""
Human-in-the-loop review. Nothing from the LLM annotator becomes part of
the binding contract until a human explicitly approves or edits it here.
This is the trust mechanism: every approved field is traceable to a
specific person, at a specific time, with the original LLM draft preserved
for audit.
"""

import json
from datetime import datetime, timezone


def review_session(draft_path: str, contract_path: str, reviewer: str):
    with open(draft_path) as f:
        draft = json.load(f)

    approved = {}
    print(f"\n=== Reviewing {len(draft['annotations'])} draft annotations ===\n")

    for col_name, ann in draft["annotations"].items():
        print(f"\nColumn: {col_name}")
        print(f"  LLM says: {ann['business_meaning']}")
        print(f"  Unit: {ann['unit']}  |  Range: {ann['valid_range']}  |  Confidence: {ann['confidence']}")
        if ann.get("ambiguity_flag"):
            print("  ⚠️  FLAGGED AS AMBIGUOUS — please verify carefully")

        decision = input("  [a]pprove / [e]dit / [r]eject > ").strip().lower()

        if decision == "a":
            final = ann
        elif decision == "e":
            final = dict(ann)
            final["business_meaning"] = input(f"  New meaning [{ann['business_meaning']}]: ").strip() or ann["business_meaning"]
            unit_in = input(f"  New unit [{ann['unit']}]: ").strip()
            final["unit"] = unit_in or ann["unit"]
        else:
            print("  Rejected — column will NOT be queryable until annotated.")
            continue

        approved[col_name] = {
            **final,
            "approved_by": reviewer,
            "approved_at": datetime.now(timezone.utc).isoformat(),
            "llm_draft": ann,  # preserved for audit
        }

    contract = {
        "version": datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S"),
        "status": "active",
        "reviewer": reviewer,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "columns": approved,
    }

    with open(contract_path, "w") as f:
        json.dump(contract, f, indent=2)

    print(f"\n✅ Contract {contract['version']} saved with {len(approved)} approved columns -> {contract_path}")
    return contract
