"""
The agent-facing API. This is what an LLM agent (or a person) hits to ask
questions of the warehouse. Every call is enforced against the active
contract and logged to the audit trail — nothing bypasses this path.
"""

import json

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.core.audit import init_audit_db, log_query, get_audit_summary
from app.core.enforcement import answer_question

app = FastAPI(title="Semantic Contract Layer", version="0.1.0")

DATABASE_URL = "postgresql://scl_user:scl_pass@localhost:5433/scl_sample"
CONTRACT_PATH = "contracts/active_contract.json"


class QueryRequest(BaseModel):
    question: str


def load_active_contract() -> dict:
    try:
        with open(CONTRACT_PATH) as f:
            return json.load(f)
    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="No active contract found. Run `annotate` then `review` first.",
        )


@app.on_event("startup")
def startup():
    init_audit_db()


@app.post("/query")
def query(req: QueryRequest):
    contract = load_active_contract()
    result = answer_question(req.question, contract, DATABASE_URL)
    log_query(result)

    if not result.allowed:
        return {
            "allowed": False,
            "reason": result.rejection_reason,
            "contract_version": result.contract_version,
        }

    return {
        "allowed": True,
        "sql": result.sql,
        "rows": result.rows,
        "contract_version": result.contract_version,
    }


@app.get("/contract")
def get_contract():
    return load_active_contract()


@app.get("/audit/summary")
def audit_summary():
    return get_audit_summary()


@app.get("/health")
def health():
    return {"status": "ok"}
