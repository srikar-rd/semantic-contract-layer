"""
Every query — allowed or rejected — gets logged here, tied to the contract
version active at the time. This is what lets a compliance team later
answer: "what did the AI agent actually touch, when, and under what
approved definitions?" It also lets you detect contract drift: if a column's
real-world values start falling outside its approved valid_range, that's
a signal the contract is stale and needs re-review.
"""

import sqlite3
from datetime import datetime, timezone

DB_PATH = "audit_log.sqlite"


def init_audit_db(path: str = DB_PATH):
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS query_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            question TEXT,
            sql TEXT,
            contract_version TEXT,
            allowed INTEGER,
            rejection_reason TEXT,
            row_count INTEGER
        )
    """)
    conn.commit()
    conn.close()


def log_query(result, path: str = DB_PATH):
    conn = sqlite3.connect(path)
    conn.execute(
        """INSERT INTO query_log
           (timestamp, question, sql, contract_version, allowed, rejection_reason, row_count)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            datetime.now(timezone.utc).isoformat(),
            result.question,
            result.sql,
            result.contract_version,
            int(result.allowed),
            result.rejection_reason,
            len(result.rows) if result.allowed else 0,
        ),
    )
    conn.commit()
    conn.close()


def get_audit_summary(path: str = DB_PATH) -> dict:
    conn = sqlite3.connect(path)
    total = conn.execute("SELECT COUNT(*) FROM query_log").fetchone()[0]
    allowed = conn.execute("SELECT COUNT(*) FROM query_log WHERE allowed=1").fetchone()[0]
    rejected = total - allowed
    conn.close()
    return {"total_queries": total, "allowed": allowed, "rejected": rejected,
            "rejection_rate": round(rejected / total, 3) if total else 0.0}
