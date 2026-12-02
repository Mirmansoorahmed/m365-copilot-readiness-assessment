# Spec prompt — M365 Copilot Readiness Assessment

Copy into Kiro **spec mode**. Work on branch **`spec`**. Treat `DESIGN.md` as the product brief and `docs/architecture.png` as the architecture to align with.

Produce **`requirements.md`**, **`design.md`**, and **`tasks.md`**, then **STOP for review**. Do **not** start implementation, open a coding PR, or scaffold the app in this turn.

## Context
Standalone repo **`m365-copilot-readiness-assessment`**. Fictional client **Northwind Advisory**. Synthetic data only. Python. Cloud-agnostic core with a Microsoft adapter. Read-only Graph if used (`Sites.Selected`). The tool **never changes permissions**. No live tenant claims. No invented metrics. No AI commit attribution.

## Spec must cover

### 1. Collector
Default: seeded **synthetic tenant fixtures** with planted findings and ground truth, so demo and CI run offline. Optional **Graph adapter** (certificate auth, `Sites.Selected`, per-site `read` grant by the customer admin, throttle and resume). Label default is import, not `extractSensitivityLabels`.

### 2. Exposure scoring
Explainable YAML rules: **sensitivity × audience × reachability**, plus blast radius and what-if. Every finding carries rule ID, evidence, and weights. Do not treat the score as ground truth.

### 3. Remediation plan
Ordered actions with owner, rollback, and approval state. Map actions to native mechanisms (e.g. SAM RCD/RAC, access review, replace org-wide links). **Proposed only** — a named human approves; the tool has no write permission.

### 4. Exports
- ServiceNow change/task **CSV and JSON** (files, not a live ticket API in v1)
- SIEM events (Sentinel-style JSON)
- Readiness report with a **go / no-go per site** (and a wave-level summary)

### 5. DG label-pack import adapter
Thin, optional, file-based import from **enterprise-data-governance-quality-platform** (`label-pack.json`, classification tags, evidence conventions). Do not merge the two repos. Do not invent a second taxonomy.

## Deliverables from this spec turn
1. `requirements.md` — user stories and acceptance criteria
2. `design.md` — architecture (align with `DESIGN.md` and `docs/architecture.png`), data model, adapter flags, "no write" guarantee, threat notes
3. `tasks.md` — ordered implementation tasks with test hooks; fixtures first, then scoring, plan, exports, optional Graph and DG adapters

## Then STOP
Wait for Mir's review before any implementation. Prefer small, testable slices. Do not start coding in this turn.
