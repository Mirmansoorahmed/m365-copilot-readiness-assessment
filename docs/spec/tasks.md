# Tasks — M365 Copilot Readiness Assessment

Status: sections 0–8 implemented on 2 Dec 2026 (v0.1). Open items are marked `[ ]` with a note.

Ordered, testable slices. Sequence: **fixtures first, then scoring, plan, exports, then the optional Graph and DG adapters.** Each task cites the requirement(s) it satisfies and the test hook(s) that prove it. Keep slices small and independently verifiable. Default path stays offline; dependencies stay ordinary. No numbers published until a committed run exists (`TO BE MEASURED` / `TARGET` until then).

Checklist convention: `[x]` only when the cited tests pass; `[ ]` open, with a note.

---

## 0. Project scaffold

- [x] 0.1 Python project skeleton (`src/m365cra/`, `tests/`, `fixtures/`), ordinary tooling, offline default. Optional `graph` extra declared but not required by the core.
  - Requirements: 1.4, 7.7
  - Test hook: `import m365cra` works with no cloud deps installed; CI runs offline.
- [x] 0.2 Read-only HTTP guard (`http/`): allow GET/HEAD + read-POST allowlist (`$batch` of GETs; `extractSensitivityLabels` only when `graph-extract` enabled); raise on any other verb.
  - Requirements: 7.1, 3.1 (no write)
  - Test hook: verb-allowlist test; **CI test fails on any non-allowlisted verb**.
- [x] 0.3 Hash-chained tool audit log (`audit/`): append-only JSONL, each entry chains the prior hash.
  - Requirements: 7.4
  - Test hook: chain-verification test (tamper breaks the chain).

## 1. Canonical model

- [x] 1.1 Dataclasses for Site, Item, Principal, Grant, Link, Label, Owner, Finding, with `assessment_status` and `label.source` (incl. `unknown`). Vendor-neutral; no Microsoft types in the core.
  - Requirements: design §2; 2.2, 6.1
  - Test hook: model construction + invariants test (e.g. `label.source == unknown` surfaces as high).
- [x] 1.2 `SourceAdapter` protocol (`collector/base.py`): `list_containers`, `list_grants`, `list_links`, `list_principals`, `get_label`.
  - Requirements: design §3; 1.2
  - Test hook: protocol conformance test harness reused by every adapter.

## 2. Fixtures first (default, offline)

- [x] 2.1 Seeded synthetic-tenant generator (`fixtures/`): Northwind Advisory sites by department (HR, Finance, Sales, R&D, Works council, Intranet), nested groups, guests (some stale), links, labels. Deterministic from a seed.
  - Requirements: 1.1 (determinism), 7.6
  - Test hook: same-seed byte-stability test.
- [x] 2.2 Planted defects + ground-truth manifest (expected finding per defect): EEEU, org-wide/anonymous links, broken inheritance, stale guests, unlabeled sensitive items, ownerless/inactive sites.
  - Requirements: 1.1 (ground truth), 7.6
  - Test hook: ground-truth manifest presence + schema test.
- [x] 2.3 Fixtures `SourceAdapter` (`collector/fixtures.py`) over the generated tenant; default source.
  - Requirements: 1.1, 1.3
  - Test hook: offline run smoke test; conformance harness from 1.2.
- [x] 2.4 Synthetic SIT classifier (`classify/`): fixture-only IBAN / Tax-ID pattern hints; flags sensitive-looking unlabeled items. (Live content not read by default.)
  - Requirements: 2.1 (evidence), 7.3
  - Test hook: SIT-hint detection test against planted items.

## 3. Exposure scoring

- [x] 3.1 Reachability resolver (`scoring/reachability.py`): nested-group expansion, EEEU (`spo-grid-all-users`) → all internal, anonymous → anyone; broken-inheritance detection (`inheritedFrom` absent).
  - Requirements: 2.2
  - Test hook: group-expansion test; EEEU/anonymous mapping test; broken-inheritance test.
- [x] 3.2 Versioned YAML rule-set (`scoring/rules/`) + engine (`scoring/engine.py`): sensitivity × audience × reachability + modifiers (guest, broken inheritance, stale, ownerless). Every finding carries rule ID, evidence, weights. Rule-set version pinned and recorded.
  - Requirements: 2.1, 6.1 (unknown = high)
  - Test hook: per-rule precision/recall vs ground truth; evidence-and-weights presence test; rule-set version stamp test; **unknown-sensitivity → high → no-go** test.
- [x] 3.3 Blast radius (per-user, per-site) + what-if re-score (`scoring/whatif.py`) with no source mutation.
  - Requirements: 2.3, 3.1 (no mutation)
  - Test hook: blast-radius aggregation test; **what-if purity test** (inputs unchanged).

## 4. Remediation plan

- [x] 4.1 Planner + `PlanAction` (ordered; owner, rollback, approval state) and action→native-mechanism map (SAM RCD/RAC, access review, replace org-wide link, restore inheritance, auto-labeling proposal, Copilot DLP proposal, owner assignment, guest review).
  - Requirements: 3.1
  - Test hook: ordering + field-completeness test; mapping test.
- [x] 4.2 Approval state machine `proposed → approved (named human) → exported → verified`; deputy approver nameable; **no auto-approve** when approver absent (item stays blocked).
  - Requirements: 3.2, 6.1 (approver absent)
  - Test hook: approver-absent blocked-state test; named-approver recording test.
- [x] 4.3 **"No write" guarantee** assertion: no write-capable call path; planner/exports never mutate source model.
  - Requirements: 3.1, 7.1
  - Test hook: no-write guarantee test (static call-path check + runtime mutation assertion).

## 5. Exports

- [x] 5.1 ServiceNow change/task export (`exports/servicenow.py`): **CSV and JSON** files; no live API. ServiceNow-unavailable → queue files locally, plan stays `proposed`.
  - Requirements: 4.1, 6.1 (ServiceNow down)
  - Test hook: CSV + JSON shape tests; unavailable → local-queue + proposed test.
- [x] 5.2 SIEM export (`exports/siem.py`): Sentinel-style JSON events; ingest-down → buffer to local file.
  - Requirements: 4.2, 6.1 (SIEM down)
  - Test hook: event JSON shape test; ingest-down → local-buffer test.
- [x] 5.3 Readiness report (`exports/report.py`): **go/no-go per site + wave summary**; stamped run ID, rule-set version, git SHA; users pseudonymised by default; partial-scan flagged; `not_assessed` excluded from any go.
  - Requirements: 4.3, 6.1 (partial scan; not assessed)
  - Test hook: go/no-go gate test incl. not-assessed exclusion; report-stamp test; pseudonymisation-by-default test; partial-scan flag test.

## 6. Failure modes / fail-closed / SPOF review hardening

These make the `DESIGN.md` §6 failure modes, fail-closed defaults, and SPOF review agenda first-class and tested (requirements §6, review agenda). Some are verified within earlier slices; this section closes the agenda explicitly.

- [x] 6.1 Missing `Sites.Selected` grant → site `not_assessed`, never a go (fail closed).
  - Requirements: 6.1.2; review agenda 2
  - Test hook: missing-grant → not-assessed + excluded-from-go test.
- [x] 6.2 Missing/stale label import (Purview / DG pack) → `unknown = high` → **no-go**.
  - Requirements: 6.1.3; review agenda 3
  - Test hook: missing/stale-label → unknown=high=no-go test.
- [x] 6.3 Collector checkpoint + resume + **partial-scan** report flag (single collector run SPOF).
  - Requirements: 6.1.1; review agenda 2
  - Test hook: interrupt→resume test; partial-scan flag test.
- [x] 6.4 Approver-absent never auto-approves; deputy approver path (single approver SPOF).
  - Requirements: 6.1.6; review agenda 4
  - Test hook: covered by 4.2 + deputy-approver test.
- [x] 6.5 Rule-set version pinned end to end (scoring engine SPOF); README + architecture name all four SPOFs (collector run, app registration/certificate, approver, scoring engine).
  - Requirements: 6.2; review agenda 1 & 3
  - Test hook: rule-set version propagation test; doc check that all four SPOFs are named.
- [x] 6.6 Document app-registration/certificate recovery and rotation (single credential SPOF).
  - Requirements: review agenda 1
  - Test hook: docs presence check (runbook section exists).

## 7. Optional Graph adapter (after the offline path is complete)

- [x] 7.1 Microsoft Graph adapter (`collector/graph.py`), behind the `graph` extra: certificate auth (no client secret), `Sites.Selected`, per-site admin `read` grant (never self-granted). Implements `SourceAdapter`.
  - Requirements: 1.2
  - Test hook: conformance harness (1.2) with a mocked transport; certificate-auth config test.
- [x] 7.2 Throttling + resume: honour `Retry-After`, exponential backoff with jitter, `$batch` (≤20 GETs), delta queries on re-scan, per-site checkpoint.
  - Requirements: 1.2, 6.1.1
  - Test hook: throttle/backoff/resume unit test (mocked 429 + Retry-After).
- [x] 7.3 Label-source modes: `import` default; `graph-extract` opt-in only (broader scope, customer decides).
  - Requirements: 1.2 (label default)
  - Test hook: label-source-default test; graph-extract-gated test.
- [x] 7.4 **Adapter-absent path**: core + fixtures run without the `graph` extra; explicit `--source graph` while missing → clear error, non-zero exit, no silent fallback.
  - Requirements: 1.3
  - Test hook: adapter-absent import/run test; explicit-request-but-missing error test.

## 8. Optional DG label-pack import adapter

- [x] 8.1 Thin file-based `label-pack.json` import (`adapters/dg_labelpack.py`): classification tags + evidence conventions → canonical `Label`. No repo merge; no second taxonomy.
  - Requirements: 5.1
  - Test hook: import mapping test; "no second taxonomy" structural test.
- [x] 8.2 Missing/stale pack behaviour ties into 6.2 (unknown = high = no-go).
  - Requirements: 5.1, 6.1.3
  - Test hook: covered by 6.2 with DG-pack source.

## 9. CI and evidence (cross-cutting)

- [ ] 9.1 CI: offline run, full test suite, **read-only verb test**, **secret scan**; no network, no cloud deps for the default path.
  - Status: the verb test and secret scan are in the pytest suite and pass on Python 3.10 and 3.13 locally; the GitHub Actions workflow is written but not yet pushed.
  - Requirements: 7.1, 7.2, 1.4
  - Test hook: CI green offline; verb test + secret scan enforced.
- [ ] 9.2 Confidentiality: findings encrypted at rest, retention limit, content not read by default, pseudonymisation by default.
  - Status: pseudonymisation by default and "content not read" are done and tested. Encryption at rest and a retention limit are **not built yet**.
  - Requirements: 7.3
  - Test hook: encryption-at-rest test; retention test; pseudonymisation test.
- [x] 9.3 Reproducible eval run → commit run files with timestamp + git SHA; only then replace `TO BE MEASURED` / `TARGET` in README/report with measured numbers.
  - Requirements: 7.6; steering "never invent metrics"
  - Test hook: run-file presence + stamp test; README has no unmeasured numeric claims.

---

## Sequencing summary

1. Scaffold + guards (§0) → 2. Model (§1) → 3. **Fixtures** (§2) → 4. **Scoring** (§3) → 5. **Plan** (§4) → 6. **Exports** (§5) → 7. Fail-closed/SPOF hardening (§6) → 8. **Optional Graph adapter** (§7) → 9. **Optional DG adapter** (§8) → 10. CI/evidence (§9, run throughout).

## Notes from the build

- 6.5: the four single points of failure are named in `README.md` and `docs/operations.md`; `docs/architecture.png` badges three of them on nodes and the app registration in the Identity lane.
- 7: the Graph adapter is tested only against a mocked transport. It has never been run against a real tenant.
- 3.2: precision and recall are measured against a ground truth written by the same author as the rules, so 1.00 shows the rules do what the fixtures expect, not how they behave on a real tenant.
