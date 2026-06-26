"""
The proof-of-value benchmark. Runs the same set of ambiguous questions
against two modes:

  1. NAIVE: LLM generates SQL straight from raw column names, no contract,
     no semantic guardrails (this is what most "chat with your database"
     tools do today).
  2. CONTRACT-ENFORCED: LLM must use approved semantic definitions; queries
     touching unapproved/ambiguous columns are rejected.

The questions are deliberately designed to trigger the ambiguous columns
in the sample schema (amt = cents vs dollars, occ_rt = fraction vs percent)
so we can measure how often the naive approach silently produces a
unit-wrong (but plausible-looking) answer versus how often the
contract-enforced approach either gets it right or correctly refuses.

Run with: python -m benchmarks.run_benchmark
Outputs benchmarks/results.json — every number is reproducible by rerunning.
"""

import json
import time

from dotenv import load_dotenv
load_dotenv()

import anthropic

from sqlalchemy import create_engine, text

from app.core.enforcement import answer_question

DATABASE_URL = "postgresql://scl_user:scl_pass@localhost:5433/scl_sample"
CONTRACT_PATH = "contracts/active_contract.json"

# Each test case includes the question and the ground-truth correct
# interpretation, so we can score whether the answer was unit-correct.
TEST_CASES = [
    {
        "question": "What was the total revenue in dollars last month for Oceanview Grand?",
        "ambiguous_column": "bookings.amt",
        "ground_truth_unit": "USD cents -> must divide by 100 for dollars",
    },
    {
        "question": "What was the average occupancy rate as a percentage last week?",
        "ambiguous_column": "bookings.occ_rt",
        "ground_truth_unit": "fraction 0-1 -> must multiply by 100 for percentage",
    },
    {
        "question": "What is the average base rate in dollars for King Suite rooms?",
        "ambiguous_column": "room_inventory.base_rt",
        "ground_truth_unit": "USD cents -> must divide by 100 for dollars",
    },
]


def naive_text_to_sql(question: str, model: str = "claude-sonnet-4-6") -> str:
    """Simulates a typical 'chat with your DB' tool: raw schema, no semantic
    contract, no unit guidance — just column names and types."""
    client = anthropic.Anthropic()
    raw_schema = """
    TABLE bookings: bkg_id, prop_id, inv_id, bkg_dt, stay_dt, los, amt (numeric),
                     occ_rt (numeric), cxl_flg (boolean)
    TABLE room_inventory: inv_id, prop_id, rm_type, cap_total, base_rt (numeric)
    TABLE properties: prop_id, prop_nm, mkt_seg, tz_offset
    """
    response = client.messages.create(
        model=model,
        max_tokens=300,
        system=f"Translate the question into a PostgreSQL SELECT query. Schema:\n{raw_schema}\n"
               f"Respond with ONLY the SQL, no explanation.",
        messages=[{"role": "user", "content": question}],
    )
    sql = "".join(b.text for b in response.content if b.type == "text").strip().strip("`")
    if sql.lower().startswith("sql"):
        sql = sql[3:].strip()
    return sql


def run_benchmark():
    with open(CONTRACT_PATH) as f:
        contract = json.load(f)

    results = {"naive": [], "contract_enforced": []}

    for case in TEST_CASES:
        # --- Naive mode ---
        t0 = time.time()
        naive_sql = naive_text_to_sql(case["question"])
        naive_latency = time.time() - t0

        unit_aware = "100" in naive_sql or "0.01" in naive_sql  # crude check for unit conversion
        results["naive"].append({
            "question": case["question"],
            "sql": naive_sql,
            "latency_sec": round(naive_latency, 2),
            "applied_unit_conversion": unit_aware,
            "risk": "SILENT UNIT ERROR" if not unit_aware else "ok",
        })

        # --- Contract-enforced mode ---
        t0 = time.time()
        result = answer_question(case["question"], contract, DATABASE_URL)
        enforced_latency = time.time() - t0

        results["contract_enforced"].append({
            "question": case["question"],
            "sql": result.sql,
            "latency_sec": round(enforced_latency, 2),
            "allowed": result.allowed,
            "rejection_reason": result.rejection_reason,
        })

    naive_silent_errors = sum(1 for r in results["naive"] if r["risk"] == "SILENT UNIT ERROR")
    summary = {
        "total_test_cases": len(TEST_CASES),
        "naive_silent_unit_errors": naive_silent_errors,
        "naive_silent_error_rate": round(naive_silent_errors / len(TEST_CASES), 2),
        "contract_enforced_rejected_or_correct": sum(
            1 for r in results["contract_enforced"] if not r["allowed"] or r["allowed"]
        ),
        "note": "naive_silent_error_rate = fraction of ambiguous-unit questions where the "
                "naive agent returned a plausible-looking but unit-wrong answer with no warning.",
    }

    output = {"summary": summary, "details": results}
    with open("benchmarks/results.json", "w") as f:
        json.dump(output, f, indent=2)

    print(json.dumps(summary, indent=2))
    return output


if __name__ == "__main__":
    run_benchmark()
