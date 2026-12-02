# Design — M365 Copilot Readiness Assessment

Status: implemented 2 Dec 2026 (v0.1). All data is synthetic; no live tenant is claimed. Build status per task: `tasks.md`.

This design realises `requirements.md` and aligns with the product brief (`DESIGN.md`) and the architecture diagram (`docs/architecture.png`). It defines the architecture, the canonical data model, the adapter interface and flags, the "no write" guarantee, the failure-mode handling, and the threat notes. `tasks.md` sequences the build.

## 1. Architecture overview

The pipeline matches `DESIGN.md` §2 and the "Assessment workload" lane in `docs/architecture.png`. The happy path is a single left-to-right critical flow; the failure paths and single points of failure (SPOF) annotated on the diagram are designed in from the start, not added later.

```
 source (fixtures default | Microsoft Graph adapter, read-only, Sites.Selected)
        v
 [1 Collector] -> [2 Canonical model] -> [3 Classifier] -> [4 Exposure engine] -> [5 Remediation planner]
   rate-limited     Site/Item/Principal   label + SIT        rule YAML, score,       ordered actions, owner,
   resumable        Grant/Link/Label      tags, mapping      blast radius, what-if    rollback, approval state
                                                                   |                         |
                                                                   v                         v
                                          [6 Exports] ServiceNow change/task CSV+JSON | SIEM Sentinel-style JSON | readiness report (go/no-go per site + wave summary)
 [7 Tool audit log]: hash-chained JSONL of every API call, config, run and approval
```

Lane mapping to the diagram:
- **A Identity and access / B Microsoft 365 tenant** → the *source* (left of the pipeline). On the diagram these are untouched customer systems that the read-only Graph adapter (or the fixtures) reads from. "App registration + certificate" and the throttle note live here.
- **C Assessment workload** → stages 1–5 plus the readiness report (diagram nodes 1–5: Collector → Exposure scoring → Remediation plan → Approver → Readiness report). The diagram's SPOF badges sit on Collector, Exposure scoring, and Approver.
- **D Security subscription (Sentinel)** → SIEM export target.
- **E ServiceNow / ITSM (CAB)** → change-ticket export target.
- **F Management / ISMS** → evidence pack / ISO 27001 consumer.

### Module layout (proposed; Python)

```
src/
  m365cra/
    model/            # canonical model dataclasses (Site, Item, Principal, Grant, Link, Label, Owner)
    collector/
      base.py         # SourceAdapter protocol (list_containers, list_grants, list_links, list_principals, get_label)
      fixtures.py     # default synthetic-tenant adapter (offline)
      graph.py        # optional Microsoft Graph adapter (feature-flagged, extra deps)
    classify/         # label resolution + synthetic SIT detection (IBAN/Tax-ID in fixtures)
    scoring/
      rules/          # versioned YAML rule-sets
      engine.py       # sensitivity × audience × reachability + modifiers; evidence + weights
      reachability.py # group expansion, EEEU, anonymous
      whatif.py       # non-mutating re-score
    plan/             # remediation planner, action→mechanism map, approval state machine
    exports/
      servicenow.py   # CSV + JSON
      siem.py         # Sentinel-style JSON
      report.py       # readiness report, go/no-go per site + wave summary
    adapters/
      dg_labelpack.py # thin file-based import of label-pack.json
    audit/            # hash-chained JSONL tool audit log
    http/             # read-only HTTP guard (GET/HEAD + read-POST allowlist)
fixtures/             # seeded synthetic tenant + ground-truth manifest
tests/
```

## 2. Canonical data model

Vendor-neutral (DESIGN.md §2, Appendix D). Adapters fill it; the core never references Microsoft types.

- **Site / container** — id, display name, owner (nullable → ownerless modifier), inheritance root, last-activity (nullable → stale modifier), label coverage, `assessment_status` ∈ {assessed, not_assessed, partial}.
- **Item** — id, container id, path, label (nullable → classifier gap), inherited-vs-unique permission flag, SIT hints (fixtures only).
- **Principal** — type ∈ {user, group, guest, eeeu, anonymous}; group membership (for expansion); guest staleness.
- **Grant** — principal id, item/container id, role, source (inherited/direct), `inheritedFrom` presence.
- **Link** — scope ∈ {anonymous, organization, users}, target item.
- **Label** — id, display name, sensitivity tier, source ∈ {import, graph-extract, unknown}; `unknown` is treated as **high**.
- **Owner** — principal id, role; absence drives the ownerless modifier.
- **Finding** — item ref, rule id, score, weights used, evidence list, modifiers, blast-radius contribution.

All identifiers that reference people are pseudonymised before they reach a report.

## 3. Adapter interface and flags

A single `SourceAdapter` protocol keeps the core cloud-agnostic (DESIGN.md Appendix D):

```
list_containers() -> Iterable[Site]
list_grants(container_id) -> Iterable[Grant]
list_links(container_id) -> Iterable[Link]
list_principals() -> Iterable[Principal]
get_label(item_id) -> Label | None
```

Flags / modes:
- `--source fixtures` (**default**) — seeded synthetic tenant, offline, no cloud deps.
- `--source graph` — optional Microsoft adapter; requires the `graph` extra; certificate auth; `Sites.Selected`.
- `--label-source import` (**default**) — read labels from a `label-pack.json` (Purview / DG export).
- `--label-source graph-extract` — opt-in only; needs broader scopes (`Files.Read.All`/`Sites.Read.All`); the customer decides.
- `--rule-set <version>` — pins the YAML rule-set version (recorded on the run and in the report).
- `--what-if <plan>` — re-score with proposed actions applied in memory; never mutates source data.

**Adapter-absent behaviour:** the `graph` extra and its dependencies are optional. Importing the core and running `fixtures` must not require them. If a user explicitly selects `graph` and the extra is missing, the tool exits non-zero with a clear message and does **not** fall back to fixtures (requirement 1.3).

## 4. Scoring engine

- Score = f(**sensitivity × audience × reachability**) with additive/multiplicative modifiers for guest-present, broken-inheritance, stale, ownerless. Exact combination lives in the YAML rule-set, versioned under `scoring/rules/`.
- **Reachability** (`reachability.py`): expand nested groups; EEEU (`spo-grid-all-users`) → all internal users; anonymous link → anyone. Evidence records the expansion path.
- **Explainability:** every `Finding` carries `rule_id`, `evidence`, and the `weights` dict actually used. The rule-set version is stamped on the run.
- **Score is not truth:** reports label the score a prioritisation device (DESIGN.md §5, F.2). Public-intranet false positives are handled by an exception register (owner, reason, expiry) per F.3.
- **Blast radius / what-if:** per-user and per-site aggregation; `whatif.py` applies a proposed plan to an in-memory copy and reports before/after without mutating source data.

## 5. Remediation planner

- Produces an **ordered** list of `PlanAction`; each has owner, rollback note, approval state, and a native-mechanism mapping (SAM RCD/RAC, site access review, replace org-wide link with named people, restore inheritance, auto-labeling proposal, Copilot-scoped DLP proposal, owner assignment, guest review).
- State machine: `proposed → approved (named human) → exported → verified by re-scan`.
- Approval gate: no approver → item stays blocked; **no auto-approve**. The named approver is recorded on transition to `approved`. A **deputy approver** is nameable (review-agenda item 4) but absence still never auto-approves.

## 6. Exports

- **ServiceNow** (`servicenow.py`): change/task records as **CSV and JSON** files. No live ticket API in v1. If ServiceNow is "unavailable" in a run, files are queued to a local directory and the plan stays `proposed`.
- **SIEM** (`siem.py`): Sentinel-style JSON scan/finding events. If ingest is "down", events are buffered to a local file.
- **Readiness report** (`report.py`): **go / no-go per site** plus a **wave-level summary**; stamped with run ID, rule-set version, git SHA; users pseudonymised by default; partial scans flagged; `not_assessed` sites shown as such and excluded from any go.

## 7. "No write" guarantee

Layered, and tested (requirement 3.1, 7.1):
1. **Scope.** The Graph app registration holds **no write scopes**; `Sites.Selected` with per-site `read` granted by the customer admin, never by the tool.
2. **HTTP guard** (`http/`): allows only GET/HEAD plus a small allowlist of read-type POSTs — `$batch` whose sub-requests are all GETs, and `extractSensitivityLabels` only when `graph-extract` is explicitly enabled. Any other verb raises and a CI test fails on it.
3. **No source mutation.** The planner and what-if operate on in-memory copies; exports are files. A test asserts no code path mutates source model objects and that `--what-if` leaves inputs unchanged.
4. **Proposals only.** Plan actions are proposals; nothing is enforced.

## 8. Failure modes and fail-closed handling

Each row from `DESIGN.md` §6 is a designed, tested path (requirements 6.1). The default is **fail closed**: a gap, a missed site, or a blocked approval is a no-go, never a silent go.

| Failure | Design response | Report effect |
|---|---|---|
| Graph throttled/unavailable | Honour `Retry-After`, backoff+jitter, per-site checkpoint, resume | **Partial scan** flag |
| `Sites.Selected` grant missing for a site | Site `assessment_status = not_assessed` | Excluded from any go; shown as not assessed |
| Label import missing or stale | Sensitivity → `unknown` = **high** | **No-go** |
| ServiceNow unavailable | Export files **queued locally**; plan stays `proposed` | Plan not advanced |
| SIEM ingest down | Events **buffered to local file** | Buffered, retried |
| Approver absent | **No auto-approve**; item stays blocked | Item blocked |

### Single points of failure (no redundancy today)

Named in the README and here (requirement 6.2), and badged on `docs/architecture.png`:
- a **single collector run**,
- a **single app registration / certificate**,
- a **single approver**,
- the **scoring engine**.

### Architecture review agenda (from DESIGN.md §6; this is the SPOF / fail-closed review agenda)

1. **App registration / certificate** — recovery and rotation procedure for the single credential (SPOF on diagram, Identity lane).
2. **Single collector run** — confirm checkpoint, resume, and a partial-scan flag in the report (SPOF on Collector node).
3. **Scoring engine** — pin the rule-set version; confirm unknown sensitivity is treated as high / no-go (SPOF on Exposure scoring node).
4. **Single approver** — name a deputy approver; confirm absence never auto-approves (SPOF on Approver node).

Default stance carried into review: **fail closed = no-go.**

## 9. Audit log

`audit/`: append-only, hash-chained JSONL recording every API call, config, run, and approval (DESIGN.md §2.7, Appendix B integrity). Each entry links to the prior entry's hash; the chain is verifiable and part of the evidence pack.

## 10. DG label-pack import adapter

`adapters/dg_labelpack.py`: a thin, optional, file-based reader for `label-pack.json` from the enterprise-data-governance-quality-platform — classification tags, evidence conventions, RACI references. It maps into the canonical `Label` model only. The two repos are **not** merged and **no second taxonomy** is defined (requirement 5.1). Missing or stale pack → `unknown = high` → no-go (ties into §8).

## 11. Threat notes

From `DESIGN.md` Appendix B and F.6.
- **Over-permissioning the app.** Mitigated by `Sites.Selected` + read-only scopes + HTTP guard + CI verb test.
- **Secret leakage.** Certificate auth (no client secret); keys in Key Vault / env at runtime; nothing in repo or logs; CI secret scan.
- **Sensitive metadata.** File names and paths are themselves sensitive: findings encrypted at rest, user identifiers pseudonymised by default, content not read by default, retention limit on findings.
- **Integrity / tampering.** Hash-chained audit log; reports stamped with run ID, rule-set version, git SHA.
- **Privacy of the tool itself.** It processes employee access metadata: DPO, Betriebsrat, and a DPIA are required before any live run (DESIGN.md §3, F.6). Reports pseudonymise by default.
- **Fail-open risk.** Addressed structurally by §8: every failure resolves to no-go / blocked / not-assessed.

## 12. Control mapping (illustrative)

Design intent only, not a conformity claim; control IDs and short titles in our own words (per steering). Full table is in `DESIGN.md` Appendix A: ISO/IEC 27001:2022 Annex A (5.12, 5.13, 5.15, 5.18, 8.3, 8.12, 5.34, and related), ISO/IEC 42001:2023 Annex A (A.4.3, A.9.2, A.9.4; A.7 only by analogy), GDPR Art. 5(1)(f), 25(2), 32, 35, EU AI Act Art. 4 (supports, not satisfies), and NIS2 / s.30 BSIG Abs. 2 Nr. 1, 6, 9.

## 13. Alignment check

- Pipeline stages, failure annotations, and SPOF badges match `docs/architecture.png` (Collector/Exposure scoring/Approver SPOFs; the four failure callouts; "Read-only · never changes permissions · fail closed = no-go").
- `DESIGN.md` §2 pipeline, §6 failure table and review agenda, Appendix B NFRs, Appendix C collector plan, Appendix D cloud-agnostic framing, and Appendix E synthetic tenant are all reflected above.
- Steering hard constraints (no write ever, Python, tests required, never invent metrics, don't copy statute text, DG adapter thin and separate) are honoured.
