# Durable Job-Search Workflow

![Durable Job-Search Workflow — persistent state, crash recovery, and human approval](https://getamesay-ml-cloud-ai.getgad-uss.chatgpt.site/assets/durable-job-search-workflow.png)

Deterministic job-search ingestion, evaluation, and application-packet pipeline built with SQLite WAL persistence, idempotent step execution, lease-based crash recovery, strict Pydantic schema validation, and human-in-the-loop approval gates.

## Core Architecture

```mermaid
flowchart TD
  N1["Read postings from Greenhouse and Lever"]
  N2["Normalize each posting into a JobPosting record"]
  N3["Derive a stable casefile ID and persist the case in SQLite WAL"]
  N4["Claim pending work with a time-limited worker lease"]
  N5["Enrich, score, and draft the application packet"]
  N6["Validate structured output and enforce execution budgets"]
  N7["Mark the packet as awaiting human approval"]
  N8["Review the casefile through the CLI"]
  N9["Persist completed steps and reclaim expired leases"]
  N10["Approve the packet"]
  N11["Export approved packets as JSON or Markdown"]
  N12["Reject the packet"]
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N4 --> N5
  N5 --> N6
  N6 --> N7
  N7 --> N8
  N4 --> N9
  N9 --> N4
  N8 --> N10
  N10 --> N11
  N8 --> N12
```

The stable casefile ID supports repeat ingestion without creating duplicate cases. SQLite records case state and step progress. A later worker can reclaim interrupted work after the lease expires. Pydantic validates structured outputs, while bounded repairs and per-run and per-case API budgets limit retries. Export is available for packets a human has approved.

- **Persistent State Machine (`job_workflow/storage.py`, `job_workflow/pipeline.py`):** Tracks every posting as a durable casefile across `DISCOVERED -> ENRICHED -> SCORED -> AWAITING_APPROVAL -> APPROVED | REJECTED` in SQLite (`data/state.db`) paired with JSON casefile artifacts (`data/casefiles/<id>.json`).
- **Idempotency & Crash Recovery (`job_workflow/recovery.py`):** Deterministic casefile IDs prevent duplicate ingestion across runs, while time-bounded worker leases reclaim interrupted jobs safely.
- **Validation & Budget Guardrails (`job_workflow/schemas.py`, `job_workflow/limits.py`):** Enforces Pydantic output contracts with bounded repair loops alongside per-run and per-casefile token/API call budgets.
- **Board Connectors (`job_workflow/sources.py`):** Normalizes postings from Greenhouse and Lever job boards into unified `JobPosting` records.
- **Human-in-the-Loop CLI (`job_workflow/cli.py`):** Inspect pending casefiles, approve or reject packets, and export approved packets as JSON or Markdown digests.

## Quickstart

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

## CLI Usage

```powershell
# Ingest and process a batch from configured Greenhouse/Lever sources
python -m job_workflow.cli --data-dir data run-sources --sources-file sources.json --run-id batch-01

# List casefiles awaiting human review
python -m job_workflow.cli --data-dir data pending

# Inspect a specific casefile
python -m job_workflow.cli --data-dir data inspect --casefile-id <casefile_id>

# Approve and export ready-to-submit packets
python -m job_workflow.cli --data-dir data approve --casefile-id <casefile_id> --notes "Strong systems fit"
python -m job_workflow.cli --data-dir data export-approved --format md --output data/approved_digest.md
python -m job_workflow.cli --data-dir data export-approved --format json --output data/approved_packets.json
```

## Verification

```powershell
mypy job_workflow
pytest
```
