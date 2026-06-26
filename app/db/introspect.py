"""
Introspects a Postgres database: tables, columns, types, foreign keys,
and a small sample of real values per column. This raw metadata is what
gets handed to the LLM annotator — the richer this is, the better the
LLM's draft annotations will be.
"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import create_engine, inspect, text


@dataclass
class ColumnMeta:
    name: str
    data_type: str
    nullable: bool
    sample_values: list[Any] = field(default_factory=list)


@dataclass
class TableMeta:
    name: str
    columns: list[ColumnMeta]
    foreign_keys: list[dict]


def introspect_database(database_url: str, sample_size: int = 5) -> list[TableMeta]:
    engine = create_engine(database_url)
    inspector = inspect(engine)
    tables = []

    for table_name in inspector.get_table_names():
        columns = []
        with engine.connect() as conn:
            for col in inspector.get_columns(table_name):
                sample_rows = conn.execute(
                    text(f'SELECT DISTINCT "{col["name"]}" FROM "{table_name}" '
                         f'WHERE "{col["name"]}" IS NOT NULL LIMIT :n'),
                    {"n": sample_size},
                ).fetchall()
                samples = [row[0] for row in sample_rows]
                columns.append(
                    ColumnMeta(
                        name=col["name"],
                        data_type=str(col["type"]),
                        nullable=col.get("nullable", True),
                        sample_values=samples,
                    )
                )

        fks = inspector.get_foreign_keys(table_name)
        tables.append(TableMeta(name=table_name, columns=columns, foreign_keys=fks))

    return tables


def to_prompt_context(tables: list[TableMeta]) -> str:
    """Render introspected schema as compact text for the LLM prompt."""
    lines = []
    for t in tables:
        lines.append(f"TABLE {t.name}")
        for c in t.columns:
            samples = ", ".join(str(s) for s in c.sample_values[:5])
            lines.append(f"  - {c.name} ({c.data_type}): sample values = [{samples}]")
        if t.foreign_keys:
            for fk in t.foreign_keys:
                lines.append(f"  FK: {fk['constrained_columns']} -> {fk['referred_table']}.{fk['referred_columns']}")
        lines.append("")
    return "\n".join(lines)
