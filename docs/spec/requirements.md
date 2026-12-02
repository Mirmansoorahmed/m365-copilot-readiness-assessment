# Requirements — M365 Copilot Readiness Assessment

Status: implemented 2 Dec 2026 (v0.1). All data is synthetic; no live tenant is claimed. Build status per task: `tasks.md`.

This document captures user stories and acceptance criteria for the first release (v1). It aligns with `DESIGN.md` (the product brief) and `docs/architecture.png` (the target architecture). The companion `design.md` describes how these requirements are met; `tasks.md` sequences the work.

## Scope and principles

- **Read-only, fails closed.** The tool never changes a permission. The app registration holds no write scopes. A gap, a missed site, or a blocked approval is a **no-go**, never a silent go.
- **Offline by default.** The default collector mode is seeded synthetic tenant fixtures with planted findings and ground truth. The repo and CI run with no cloud account and no tenant.
- **Cloud-agnostic core, Microsoft adapter first.** A vendor-neutral canonical model plus adapters. Microsoft is the first adapter; the core is not shaped around one vendor.
- **Explainable.** Every finding carries a rule ID, the evidence it is based on, and the weights used. The score is a prioritisation device, not ground truth.
- **Human approves every change.** The tool proposes a plan; a named human approves; exports are files, not live writes.
- **No invented metrics.** Any number in a report or the README comes from a committed run with a timestamp and git SHA, else it reads `TO BE MEASURED` or `TARGET`.

Terminology (used consistently across all three spec docs): **finding** = a scored exposure observation tied to one item and one rule; **rule** = a YAML-defined scoring rule with an ID and weights; **plan action** = a proposed remediation step; **export** = a file artifact (CSV/JSON/report); **site not assessed** = a container that could not be evaluated and is therefore excluded from any go decision.

## EARS note

Acceptance criteria use EARS phrasing (`WHEN <trigger> THE SYSTEM SHALL <response>`, or `WHILE`/`IF … THEN`). Each story lists the test hook that `tasks.md` must cover.

---

## 1. Collector

### Story 1.1 — Synthetic tenant fixtures (default, offline)
As a reviewer with no tenant, I want the assessment to run against a seeded synthetic tenant so that the demo and CI work offline.

Acceptance criteria:
1. WHEN the tool runs with no collector mode specified THE SYSTEM SHALL use the synthetic tenant fixture mode as the default.
2. WHEN the synthetic tenant is generated with a fixed seed THE SYSTEM SHALL produce a byte-stable fixture (same seed → same tenant) so runs are reproducible.
3. THE SYSTEM SHALL ship planted findings with a ground-truth manifest (expected finding per planted defect) so precision and recall of the rules can be measured.
4. WHEN the default path runs THE SYSTEM SHALL require no cloud account, no network, and no third-party cloud SDK.

Test hook: fixture generation determinism test; ground-truth manifest presence test; offline run smoke test.

### Story 1.2 — Optional read-only Graph adapter
As an engagement engineer, I want an optional Microsoft Graph adapter so that a scoped pilot can read from a real tenant without any write capability.

Acceptance criteria:
1. WHEN the Graph adapter is selected THE SYSTEM SHALL authenticate with a certificate (no client secret) and operate under `Sites.Selected`.
2. THE SYSTEM SHALL rely on a per-site `read` grant that the customer admin makes; the tool SHALL NOT grant itself any site permission.
3. WHEN Graph returns `429` or a `Retry-After` header THE SYSTEM SHALL honour the delay, back off exponentially with jitter, and resume from the last per-site checkpoint.
4. THE SYSTEM SHALL batch read GETs (`$batch`, max 20 sub-requests) and SHALL use delta queries on re-scan.
5. THE SYSTEM SHALL default the label source to `import`, not `graph-extract` (which needs broader scopes); `graph-extract` is opt-in and the customer decides.

Test hook: adapter interface conformance test; throttle/backoff/resume unit test (mocked transport); label-source-default test.

### Story 1.3 — Adapter-absent path
As a maintainer, I want the default path to work even when the Graph adapter and its dependencies are not installed so that the core stays dependency-light.

Acceptance criteria:
1. IF the Graph adapter or its optional dependencies are absent THEN THE SYSTEM SHALL run the fixture path without error.
2. WHEN a user asks for Graph mode but the adapter is unavailable THE SYSTEM SHALL fail with a clear, actionable message and a non-zero exit code; it SHALL NOT silently fall back to fixtures.

Test hook: adapter-absent import/run test; explicit-request-but-missing error test.

---

## 2. Exposure scoring

### Story 2.1 — Explainable YAML rules
As a security architect, I want scoring driven by explainable YAML rules so that I can tune policy in code and defend every finding.

Acceptance criteria:
1. THE SYSTEM SHALL compute a finding score as a function of **sensitivity × audience × reachability**, with modifiers (guest present, broken inheritance, stale, ownerless).
2. WHEN a finding is produced THE SYSTEM SHALL attach the rule ID, the evidence that triggered it, and the exact weights used.
3. THE SYSTEM SHALL pin and record the rule-set version on every run and in every report.
4. THE SYSTEM SHALL treat the score as a prioritisation device and SHALL NOT present it as ground truth in any report.

Test hook: per-rule scoring test against planted ground truth (precision/recall); evidence-and-weights presence test; rule-set version stamp test.

### Story 2.2 — Reachability resolution
As an architect, I want "who can really reach this" resolved so that audience reflects effective access, not just direct grants.

Acceptance criteria:
1. WHEN resolving reachability THE SYSTEM SHALL expand nested groups, treat EEEU (`spo-grid-all-users`) as all internal users, and treat anonymous links as anyone.
2. WHEN inheritance is broken (direct/unique permission, `inheritedFrom` absent) THE SYSTEM SHALL record it as a modifier with evidence.

Test hook: group-expansion test; EEEU and anonymous mapping test; broken-inheritance detection test.

### Story 2.3 — Blast radius and what-if
As a rollout owner, I want per-user and per-site blast radius plus a what-if re-score so that I can see impact before anyone touches production.

Acceptance criteria:
1. THE SYSTEM SHALL output a per-user and per-site Copilot blast radius.
2. WHEN a proposed action is applied in what-if mode THE SYSTEM SHALL re-score without mutating any source data and report the before/after blast radius.

Test hook: blast-radius aggregation test; what-if re-score purity test (no source mutation).

---

## 3. Remediation plan

### Story 3.1 — Ordered, proposed-only plan
As a change manager, I want an ordered remediation plan with owner, rollback, and approval state so that work can go to the change board.

Acceptance criteria:
1. THE SYSTEM SHALL produce an ordered list of actions, each with an owner, a rollback note, and an approval state.
2. THE SYSTEM SHALL map each action to a native mechanism (SAM Restricted Content Discovery / Restricted Access Control, site access review, replace org-wide link with named people, restore inheritance, auto-labeling proposal, Copilot-scoped DLP proposal, owner assignment, guest review).
3. THE SYSTEM SHALL model action state as `proposed → approved (named human) → exported → verified by re-scan`.
4. THE SYSTEM SHALL hold no write permission and SHALL NOT change any permission in any mode; actions are proposals only.

Test hook: plan ordering and field-completeness test; action→mechanism mapping test; **"no write" guarantee test** (asserts no write-capable call path exists and no source mutation occurs).

### Story 3.2 — Approval gate (no auto-approve)
As a compliance owner, I want approval to require a named human so that nothing is approved by default.

Acceptance criteria:
1. IF no approver is present THEN THE SYSTEM SHALL keep the item blocked; it SHALL NOT auto-approve.
2. THE SYSTEM SHALL record the named approver on any item that moves to `approved`.

Test hook: approver-absent blocked-state test; named-approver recording test.

---

## 4. Exports

### Story 4.1 — ServiceNow change/task export (files)
As an ITSM owner, I want ServiceNow change/task payloads as files so that they can be loaded without a live ticket API in v1.

Acceptance criteria:
1. THE SYSTEM SHALL export ServiceNow change/task records as both **CSV and JSON** files.
2. THE SYSTEM SHALL NOT call a live ticket API in v1; exports are files only.

Test hook: ServiceNow CSV and JSON shape/schema tests.

### Story 4.2 — SIEM events (Sentinel-style JSON)
As a SOC engineer, I want scan and finding events as Sentinel-style JSON so that they can be ingested as events.

Acceptance criteria:
1. THE SYSTEM SHALL export scan and finding events as Sentinel-style JSON.

Test hook: SIEM event JSON shape test.

### Story 4.3 — Readiness report with go/no-go
As a programme lead, I want a readiness report with a go/no-go decision per site and a wave-level summary so that rollout can be gated.

Acceptance criteria:
1. THE SYSTEM SHALL produce a readiness report containing a **go / no-go decision per site** and a **wave-level summary**.
2. THE SYSTEM SHALL stamp each report with the run ID, rule-set version, and git SHA.
3. WHEN a site is `not assessed` THE SYSTEM SHALL exclude it from any go decision and show it as `not assessed`, never as a go.
4. THE SYSTEM SHALL pseudonymise user identifiers in the report by default.

Test hook: go/no-go gate test (including not-assessed exclusion); report stamp test; pseudonymisation-by-default test.

---

## 5. DG label-pack import adapter

### Story 5.1 — Thin, optional, file-based DG import
As an architect, I want a thin file-based import from the existing enterprise-data-governance-quality-platform so that labels and evidence conventions are reused without merging the two repos.

Acceptance criteria:
1. THE SYSTEM SHALL import labels and classification tags from a `label-pack.json` produced by the enterprise-data-governance-quality-platform, following its evidence conventions.
2. THE SYSTEM SHALL NOT merge the two repositories and SHALL NOT invent a second label taxonomy.
3. THE SYSTEM SHALL keep the DG adapter optional and file-based.

Test hook: `label-pack.json` import mapping test; "no second taxonomy" structural test.

---

## 6. Failure modes, fail-closed behaviour, and single points of failure

Derived directly from `DESIGN.md` section 6 and shown on `docs/architecture.png`. These are first-class requirements, not edge cases: each must be designed and tested, and the review agenda below is the agenda `design.md` carries into the architecture review.

### Story 6.1 — Fail-closed failure modes
As a risk owner, I want every failure to fail closed so that a gap is never read as readiness.

Acceptance criteria:
1. WHEN the Graph API is throttled or unavailable THE SYSTEM SHALL checkpoint and resume, and the readiness report SHALL flag a **partial scan**.
2. IF the `Sites.Selected` grant is missing for a site THEN THE SYSTEM SHALL mark that site **not assessed**; it SHALL NOT count as a go.
3. IF a label import is missing or stale (Purview / DG label-pack) THEN THE SYSTEM SHALL treat sensitivity as **unknown = high** and the result SHALL be a **no-go**.
4. IF ServiceNow is unavailable THEN THE SYSTEM SHALL queue export files locally and the plan SHALL stay **proposed**.
5. IF SIEM ingest is down THEN THE SYSTEM SHALL buffer events to a local file.
6. IF the approver is absent THEN THE SYSTEM SHALL NOT auto-approve; the item SHALL stay blocked.

Test hook: one failure-path test per case above (throttle→partial-scan flag; missing grant→not assessed; missing/stale label→unknown=high=no-go; ServiceNow down→local queue + proposed; SIEM down→local buffer; approver absent→blocked).

### Story 6.2 — Single points of failure called out
As an architect, I want the known single points of failure stated in the README and the architecture review agenda so that the lack of redundancy is explicit.

Acceptance criteria:
1. THE SYSTEM's documentation (README and architecture) SHALL name these single points of failure: a **single collector run**, a **single app registration / certificate**, a **single approver**, and the **scoring engine**.

### Review agenda (carried into `design.md`'s architecture review; from DESIGN.md §6)
1. Recovery and rotation for the single app registration / certificate.
2. Checkpoint, resume, and a partial-scan flag for the single collector run.
3. Pin the scoring rule-set version, and confirm unknown sensitivity is treated as high / no-go.
4. Name a deputy approver, and confirm absence never auto-approves.

Default stance: **fail closed.** A gap, a missed site, or a blocked approval is a no-go, never a silent go.

---

## 7. Cross-cutting non-functional requirements

From `DESIGN.md` Appendix B. These apply across the stories above.

1. **Read-only guard.** THE SYSTEM SHALL allow only GET/HEAD plus an allowlist of read-type POSTs (`$batch` containing GETs only; `extractSensitivityLabels` when `graph-extract` is explicitly enabled). A CI test SHALL fail on any other verb.
2. **Secrets.** THE SYSTEM SHALL use certificate-based auth (no client secret), keep keys out of the repo and logs, and a CI secret scan SHALL run.
3. **Confidentiality.** THE SYSTEM SHALL store findings encrypted at rest, pseudonymise user identifiers in reports by default, not read content by default, and apply a retention limit to findings.
4. **Integrity.** THE SYSTEM SHALL keep a hash-chained append-only tool audit log of every API call, config, run, and approval; reports SHALL carry run ID, rule-set version, and git SHA.
5. **Availability.** THE SYSTEM SHALL keep scans idempotent and resumable and off any business-critical path.
6. **Reproducibility.** THE SYSTEM SHALL support a seeded synthetic tenant with planted findings and ground truth to measure rule precision and recall.
7. **Python, ordinary dependencies, offline default.** THE SYSTEM SHALL be written in Python with ordinary dependencies and keep the default path offline.

## 8. Out of scope for v1

From `DESIGN.md` Appendix F.4. Stated openly: Teams chats, Exchange, private-channel sites, OneDrive at scale, and agent-grounding sources are out of v1 scope. The tool is not DLP, not a labeler, not enforcement, not Insider Risk, and not a Copilot prompt-injection test. The Google Workspace adapter is roadmap-only and built only if the Microsoft path is finished.
