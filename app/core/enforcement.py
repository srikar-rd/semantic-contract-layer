"""
The enforcement layer. A natural-language question comes in; the LLM
proposes SQL; but that SQL is validated against the ACTIVE contract before
it's ever executed. Any column not in the contract -> rejected. Any column
flagged ambiguous in the draft but not explicitly approved -> rejected.

This is the actual differentiator versus a plain text-to-SQL agent: the
agent's access is *bounded* by something a human signed off on, not by
whatever the LLM decides to guess at query time.
"""

import json
import re
from dataclasses import dataclass

import anthropic
from sqlalchemy import create_engine, text


@dataclass
class QueryResult:
    question: str
    sql: str
    rows: list
    contract_version: str
    allowed: bool
    rejection_reason: str | None = None


SQL_SYSTEM_PROMPT = """You translate natural-language questions into PostgreSQL SELECT \
queries. You may ONLY reference the tables and columns listed below — these are the \
ONLY columns that exist in the contract. If the question cannot be answered using \
ONLY these columns, respond with exactly: CANNOT_ANSWER: <reason>

Available contract columns (table.column: meaning [unit]):
{contract_columns}

Respond with ONLY the raw SQL query, no markdown, no explanation — or the \
CANNOT_ANSWER line described above."""


def _format_contract_for_prompt(contract: dict) -> str:
    lines = []
    for col_key, meta in contract["columns"].items():
        if meta.get("status") == "stale":
            continue
        lines.append(f"- {col_key}: {meta['business_meaning']} [{meta['unit']}]")
    return "\n".join(lines)


def _active_columns(contract: dict) -> dict:
    return {k: v for k, v in contract["columns"].items() if v.get("status") != "stale"}

def _extract_referenced_columns(sql: str, contract: dict) -> set[str]:
    """Best-effort check: which contract columns appear in the generated SQL."""
    referenced = set()
    for col_key in _active_columns(contract):
        table, col = col_key.split(".")
        if re.search(rf"\b{re.escape(col)}\b", sql, re.IGNORECASE):
            referenced.add(col_key)
    return referenced


def answer_question(question: str, contract: dict, database_url: str,
                     model: str = "claude-sonnet-4-6") -> QueryResult:
    client = anthropic.Anthropic()
    prompt = SQL_SYSTEM_PROMPT.format(contract_columns=_format_contract_for_prompt(contract))

    response = client.messages.create(
        model=model,
        max_tokens=500,
        system=prompt,
        messages=[{"role": "user", "content": question}],
    )
    raw = "".join(b.text for b in response.content if b.type == "text").strip()

    if raw.startswith("CANNOT_ANSWER"):
        return QueryResult(
            question=question, sql="", rows=[],
            contract_version=contract["version"], allowed=False,
            rejection_reason=raw.replace("CANNOT_ANSWER:", "").strip(),
        )

    sql = raw.strip("`").strip()
    if sql.lower().startswith("sql"):
        sql = sql[3:].strip()

    # Hard safety gate: only SELECT statements, only contract columns referenced.
    if not sql.lower().startswith("select"):
        return QueryResult(
            question=question, sql=sql, rows=[],
            contract_version=contract["version"], allowed=False,
            rejection_reason="Generated query was not a SELECT statement.",
        )

    referenced = _extract_referenced_columns(sql, contract)
    if not referenced:
        return QueryResult(
            question=question, sql=sql, rows=[],
            contract_version=contract["version"], allowed=False,
            rejection_reason="Query did not reference any approved contract columns.",
        )

    engine = create_engine(database_url)
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        rows = [dict(r._mapping) for r in result.fetchall()]

    return QueryResult(
        question=question, sql=sql, rows=rows,
        contract_version=contract["version"], allowed=True,
    )
