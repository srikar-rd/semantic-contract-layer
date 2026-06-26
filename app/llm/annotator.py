"""
The core value-add: turns raw, ambiguous column metadata into draft
semantic annotations using Claude. Output is *always* a draft — it carries
a confidence score and never becomes a binding contract until a human
approves it in the review step.
"""

import json
import os

import anthropic

from app.db.introspect import TableMeta, to_prompt_context

SYSTEM_PROMPT = """You are a data governance assistant. You will be given a raw \
database schema with sample values. For EVERY column, infer:

- business_meaning: a one-sentence plain-English description of what this column represents
- unit: the unit of measurement if applicable (e.g. "USD cents", "fraction 0-1", "nights", "boolean flag"), or null
- valid_range: a {"min":..., "max":...} object if inferable from sample data and type, or null
- confidence: a float 0-1 for how confident you are in this annotation
- ambiguity_flag: true if the column name or values are genuinely ambiguous \
(e.g. could be cents vs dollars, fraction vs percentage) and a human MUST verify

Respond with ONLY valid JSON, no markdown fences, no preamble. Structure:
{
  "table_name.column_name": {
    "business_meaning": "...",
    "unit": "...",
    "valid_range": {"min": 0, "max": 1} or null,
    "confidence": 0.0-1.0,
    "ambiguity_flag": true/false
  },
  ...
}
"""


def draft_annotations(tables: list[TableMeta], model: str = "claude-sonnet-4-6") -> dict:
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
    schema_context = to_prompt_context(tables)

    response = client.messages.create(
        model=model,
        max_tokens=4000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": f"Schema:\n\n{schema_context}"}],
    )

    raw_text = "".join(block.text for block in response.content if block.type == "text")
    raw_text = raw_text.strip()
    if raw_text.startswith("```"):
        raw_text = raw_text.split("```")[1]
        if raw_text.startswith("json"):
            raw_text = raw_text[4:]

    try:
        annotations = json.loads(raw_text)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM did not return valid JSON: {e}\nRaw output:\n{raw_text}")

    # Inject the REAL observed data type ourselves rather than trusting the
    # LLM to report it — drift detection compares against this later.
    type_lookup = {f"{t.name}.{c.name}": c.data_type for t in tables for c in t.columns}
    for col_key, ann in annotations.items():
        ann["observed_type"] = type_lookup.get(col_key)

    return annotations

def save_draft_contract(annotations: dict, path: str = "contracts/draft_contract.json"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"version": "draft", "status": "pending_review", "annotations": annotations}, f, indent=2)
    return path
