# Semantic Contract Layer (SCL)

**The trust layer between your database and your AI agents.**

## The problem

Companies are connecting AI agents directly to their databases so people can
ask questions in plain English instead of writing SQL. The problem: most
databases have no machine-readable definition of what their columns *mean*.
An agent sees a column called `amt` and has to guess — is that dollars or
cents? A column called `occ_rt` — a fraction (0–1) or a percentage (0–100)?

Wrong guesses don't crash. They silently produce a plausible-looking, wrong
answer. Nobody notices until a real decision gets made on top of it.

This is a documented, current blocker to enterprise AI adoption: legacy data
with no semantic layer, no governance, and no audit trail for what an AI
agent actually touched.

## What this tool does

1. **Introspects** a real database schema — tables, columns, types, sample
   values, foreign keys.
2. **Auto-annotates** every column using an LLM: business meaning, unit,
   valid range, and a confidence score, so a human isn't starting from zero.
3. **Routes every annotation through human review.** Nothing becomes
   "contract" until a person explicitly approves or edits it. This is the
   difference between "AI guessed" and "this is trustworthy" — and every
   approved field keeps the original LLM draft attached for audit.
4. **Enforces the contract at query time.** Natural-language questions are
   answered only using approved, contract-bound columns. Out-of-contract
   usage is rejected, not silently allowed.
5. **Detects schema drift.** Databases change — columns get renamed,
   retyped, dropped. SCL re-checks the live schema against the contract,
   marks affected columns `stale`, and excludes them from queries until a
   human re-reviews — instead of either silently breaking or silently
   returning a wrong answer.
6. **Logs every query** against the contract version that answered it, for
   audit and compliance.

## Proof, not just claims

Every number below comes from a script in this repo (`benchmarks/`) — clone
it and rerun it yourself.

**Benchmark: naive LLM-to-SQL vs. contract-enforced**, on a schema with
deliberately ambiguous columns (a price column with no labeled unit, a rate
column that could be a fraction or a percentage):

| | Naive (no contract) | Contract-enforced |
|---|---|---|
| Silent unit-conversion errors | **2 out of 3** (67%) | 0 out of 3 |

The naive agent — given only raw column names, no semantic layer — returned
confident, wrong numbers with no warning. The contract-enforced agent either
answered correctly or refused.

**Drift recovery, demonstrated end-to-end:** a column was renamed live in the
database (`amt` → `total_amount_cents`) to simulate a real schema change.
- Drift detection caught it immediately, marked `bookings.amt` stale with a
  timestamped reason, and persisted that to the contract.
- A query depending on that column failed safe (rejected) instead of
  silently using a non-existent column or guessing at the new one.
- An unrelated query (occupancy rate) kept working normally — the failure
  was surgical, not a full outage.
- The new column was auto-drafted, correctly flagged as ambiguous by the LLM
  (confidence 0.55, due to a naming/precision mismatch worth a human's
  attention), reviewed, and approved.
- The original question, re-asked, now returns the correct answer using the
  new column — full recovery, no manual debugging required.

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌────────────────────┐
│  Source DB       │────▶│  Schema           │────▶│  LLM Annotator     │
│  (any SQLAlchemy │     │  Introspector     │     │  (draft contracts) │
│   relational DB) │     └──────────────────┘     └─────────┬──────────┘
└────────┬─────────┘                                          ▼
         │              ┌──────────────────┐     ┌────────────────────┐
         │              │  Drift Detector   │◀────│  Human Review      │
         │              │  (re-check live   │     │  (approve/edit)    │
         │              │   vs. contract)   │     └────────────────────┘
         │              └────────┬─────────┘
         │                       ▼
         │              ┌──────────────────┐     ┌────────────────────┐
         └─────────────▶│  Contract         │────▶│  Audit Log         │
                         │  Enforcement      │     │  (every query)     │
                         │  Engine           │     └────────────────────┘
                         └────────┬─────────┘
                                  ▲
                         ┌────────┴─────────┐
                         │  NL Query API     │
                         │  (agent-facing)   │
                         └──────────────────┘
```

## Stack

Python · PostgreSQL (sample) · SQLAlchemy · Anthropic API (Claude) · FastAPI · JSON contract store · SQLite (audit log)

## Status: Stage 1 (engine, local-first)

This is the core engine, runnable locally against a sample database. No SaaS
wrapper (auth, billing, multi-tenancy, dashboard UI) exists yet — that's a
deliberate Stage 2, started only after the core engine's value was proven.

## Known limitations

Being upfront about these — they're the honest scope of a Stage 1 proof of
concept, not hidden gaps:

- **Tested against Postgres only.** The codebase is architected to support
  any SQLAlchemy-compatible relational database (MySQL, SQL Server, Oracle,
  SQLite), but only Postgres has actually been run and verified.
- **No support for warehouses, lakehouses, or NoSQL stores yet.** Snowflake/
  Databricks/BigQuery are conceptually similar (still tabular) but need
  warehouse-specific drivers and handling for much larger schemas. MongoDB
  and other document stores need a fundamentally different introspection
  approach, since they have no fixed schema.
- **No support for unstructured data** (PDFs, free text, images). The
  contract model assumes a stable notion of "column" that doesn't apply
  there — a different tool entirely.
- **Column reference-checking is regex-based, not a full SQL parser.** It's
  a best-effort check, not airtight against adversarial SQL.
- **Enforcement checks *which columns* are used, not whether the generated
  SQL logic is correct.** A query can reference all the right columns and
  still compute the wrong thing.
- **No multi-reviewer conflict resolution.** One reviewer's approval is
  final; there's no support yet for requiring multiple approvals or
  designated data-owner roles.
- **The LLM annotation step sends the whole schema in one prompt.** Fine for
  a handful of tables; would need batching for a schema with hundreds of
  columns.

## Quickstart

```bash
pip install -r requirements.txt
docker compose up -d         # starts sample Postgres DB
python -m app.db.seed_sample_db   # loads sample hospitality schema + data
python -m app.cli annotate   # LLM drafts semantic annotations
python -m app.cli review     # interactively approve/edit annotations
python -m app.cli serve      # starts the NL query API
```

Then query it:
```bash
curl -X POST localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What was average occupancy rate last month?"}'
```

Check for schema drift at any time:
```bash
python -m app.cli drift
```

Run the benchmark yourself:
```bash
python -m benchmarks.run_benchmark
```# Semantic Contract Layer (SCL)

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
