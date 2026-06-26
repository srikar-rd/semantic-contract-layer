# Semantic Contract Layer (SCL)

**The trust layer between your warehouse and your AI agents.**

## The problem

Enterprises are racing to put LLM agents on top of their data warehouses, but
most warehouses have no machine-readable definition of what their columns
*mean*. An agent sees a column called `amt` or `occ_rt` and has to guess:
is `amt` in dollars or cents? Is `occ_rt` a fraction (0–1) or a percentage
(0–100)? Wrong guesses don't crash — they silently produce wrong answers,
which is worse, because nobody notices until a bad decision gets made on top
of it.

This is consistently cited as a top blocker to enterprise AI adoption:
legacy systems with no semantic layer, no governance, and no audit trail
for what an AI agent actually touched.

## What this tool does

1. **Introspects** a real database schema (tables, columns, types, sample
   values, foreign keys).
2. **Auto-annotates** every column using an LLM: business meaning, unit,
   valid range, and a confidence score — so you're not starting from zero.
3. **Routes annotations through human review** — nothing becomes "contract"
   until a person approves it. This is the difference between "AI guessed"
   and "this is trustworthy."
4. **Enforces the contract at query time** — natural-language questions are
   answered only using approved, contract-bound columns. Unapproved or
   out-of-range usage is flagged or rejected, not silently allowed.
5. **Logs every query** against the contract version that answered it, for
   audit and drift detection over time.

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌────────────────────┐
│  Source DB       │────▶│  Schema           │────▶│  LLM Annotator     │
│  (Postgres)      │     │  Introspector     │     │  (draft contracts) │
└─────────────────┘     └──────────────────┘     └─────────┬──────────┘
                                                              ▼
┌─────────────────┐     ┌──────────────────┐     ┌────────────────────┐
│  Audit Log       │◀────│  Contract         │◀────│  Human Review      │
│  (every query)   │     │  Enforcement      │     │  (approve/edit)    │
└─────────────────┘     │  Engine           │     └────────────────────┘
                          └────────┬─────────┘
                                   ▲
                          ┌────────┴─────────┐
                          │  NL Query API     │
                          │  (agent-facing)   │
                          └──────────────────┘
```

## Stack

Python · PostgreSQL · SQLAlchemy · Anthropic API (Claude) · FastAPI · SQLite (contract + audit store)

## Status: Stage 1 (engine, local-first)

This is the core engine, runnable locally against a sample database, before
any SaaS wrapper (auth, billing, multi-tenancy, dashboard UI) is added in
Stage 2.

## Quickstart

```bash
pip install -r requirements.txt
docker compose up -d         # starts sample Postgres DB
python -m app.seed_sample_db # loads sample hospitality schema + data
python -m app.cli annotate   # LLM drafts semantic annotations
python -m app.cli review     # interactively approve/edit annotations
python -m app.cli serve      # starts the NL query API
```

Then query it:
```bash
curl -X POST localhost:8000/query -d '{"question": "What was average occupancy rate last month?"}'
```
