# M365 Copilot Readiness Assessment

[![ci](https://github.com/Mirmansoorahmed/m365-copilot-readiness-assessment/actions/workflows/ci.yml/badge.svg)](https://github.com/Mirmansoorahmed/m365-copilot-readiness-assessment/actions/workflows/ci.yml)

**Problem.** Microsoft 365 Copilot answers from everything a user can already open. Years of "Everyone" grants, organisation-wide and anonymous links, stale guests, broken inheritance and unlabelled files turn into Copilot answers on day one. Most companies cannot say, site by site, whether it is safe to switch Copilot on.

**What it does.** A read-only assessment that finds oversharing, scores it with explainable rules (sensitivity × audience × reachability), proposes a remediation plan that a named person must approve, and hands the work to the systems the company already runs: ServiceNow change requests, Sentinel-style SIEM events and a go/no-go readiness report per site and rollout wave. It never changes a permission, and every gap fails closed (a site it cannot read is "not assessed", never a go).

**Run it in 3 steps** (Python 3.10+, no cloud account, no tenant; the default source is a seeded synthetic tenant):

```bash
git clone https://github.com/Mirmansoorahmed/m365-copilot-readiness-assessment && cd m365-copilot-readiness-assessment
python3 -m pip install -e ".[dev]"
m365cra assess --approvals examples/approvals.yaml --out out/demo    # then open out/demo/readiness-report.md
```

**Result** (committed run [`runs/2026-12-02/`](runs/2026-12-02/), code at `f1b7f4c46dee`, fictional client Northwind Advisory, synthetic data):

| | |
|---|---|
| Sites | 2 go (Intranet, Sales), 3 no-go (Finance, Research, HR), 1 not assessed (Works council: no read grant) |
| Findings | 11 (9 high, 2 medium); every one carries rule id, evidence and the weights used |
| Plan | 11 proposed actions; 4 approved by a named role and exported to ServiceNow files; 1 approval by someone not on the roster refused |
| What-if | applying all proposals in memory takes high findings from 9 to 0; Works council stays "not assessed" |
| Rules vs planted ground truth | 11 of 11 planted defects found, 0 of 6 decoys fired (see the limits below) |
| Tests | 86 pytest tests pass offline on Python 3.10 and 3.13, including the read-only verb test and a secret scan ([output](runs/2026-12-02/pytest.txt)) |

![Architecture](docs/architecture.png)

The left side (A Identity, B Microsoft 365 tenant) is the customer's tenant, read only. Lane C is this tool: Collector → Exposure scoring → Remediation plan → Approver → Readiness report. Lanes D–F are systems the company already runs: Sentinel, ServiceNow/CAB and the ISMS. Red marks the failure paths; the SPOF badges are the review agenda below.

---

## How it works

| Stage | What happens | Code |
|---|---|---|
| 1 Collect | Reads sites, items, grants, links and principals through one `SourceAdapter` interface. Default: synthetic fixtures. Optional: Microsoft Graph, certificate auth, `Sites.Selected`. Per-site checkpoint, resume, partial-scan flag. | `collector/` |
| 2 Classify | Label from the label import (Purview export or the DG label pack), then site default, then a checksum-checked IBAN / Steuer-ID hint, else **unknown = high**. | `classify/`, `adapters/` |
| 3 Score | Expands nested groups, maps EEEU to all internal users and anonymous links to anyone, and scores 8 YAML rules (R001–R008). Blast radius per site and per user. | `scoring/` |
| 4 Plan | Orders actions by severity and maps each to a native control: SAM Restricted Content Discovery, restore inheritance, replace org-wide link, Entra guest access review, Purview auto-labelling and Copilot DLP proposals, owner assignment. | `plan/planner.py` |
| 5 Approve | `proposed → approved (named human) → exported → verified by re-scan`. No approver means blocked; nothing is auto-approved; a deputy can be named. | `plan/approval.py` |
| 6 Export | ServiceNow change requests and tasks (CSV + JSON files), Sentinel-style JSON events, readiness report (Markdown + JSON) stamped with run id, rule-set version and git SHA. People are pseudonymised by default. | `exports/` |
| 7 Audit | Hash-chained JSONL log of every read, approval and export; `m365cra verify-audit` checks it. | `audit/` |

Read-only by construction: every request passes a guard that allows only GET/HEAD, `$batch` of GETs and (opt-in) `extractSensitivityLabels`; a test walks the source tree and fails if any other code path names a write verb.

Other commands: `pytest` (test suite), `m365cra eval` (precision and recall against the planted ground truth), `m365cra assess --label-pack fixtures/northwind/dg-label-pack.json` (DG import), and the fail-closed drill:

```bash
m365cra assess --approvals examples/approvals.yaml --out out/drill --simulate-throttle site-sales --servicenow-down --siem-down
```

## Fail closed, and the single points of failure

| Failure | Behaviour |
|---|---|
| Source throttled | `Retry-After` and backoff with jitter; after the budget the site is `partial`, the report says PARTIAL SCAN, the site is no-go; a re-run resumes from the checkpoint |
| No `Sites.Selected` grant | Site is "not assessed"; its wave cannot be a go |
| Label import missing or older than 30 days | Every item is unknown = high; every site is no-go |
| ServiceNow hand-off down | Files are queued locally; approved actions stay approved, nothing is marked exported |
| SIEM ingest down | Events buffered to a local file and delivered with the next run |
| Approver absent | Nothing is auto-approved; actions are blocked |

Single points of failure, named on purpose (runbook in [`docs/operations.md`](docs/operations.md)): **single app registration / certificate**, **single collector run**, **scoring engine**, **single approver**.

## How it fits the enterprise

The assessment replaces nothing. It reads from, and hands work back to, what the company already operates and audits.

| Already running | How the assessment fits |
|---|---|
| Entra ID | One app registration with `Sites.Selected`; the SharePoint admin grants `read` per site. Stale-guest findings feed the existing Entra access reviews. |
| SharePoint Advanced Management | The plan targets SAM controls (Restricted Content Discovery, access reviews, inactive-site and ownership policies); SAM executes, the tool plans. |
| Purview labels, DLP, DSPM for AI | Labels are imported, not redefined. The tool reports label gaps and proposes auto-labelling and Copilot DLP rules; it does not replace DSPM for AI. |
| ServiceNow and the change board | Every action is a change request with owner, risk, approval and backout plan, ready for an import set; the CAB keeps its process. |
| Microsoft Sentinel / SIEM | Scan, finding and decision events as JSON for a custom table; the SOC can alert on new high findings. |
| ISMS (ISO/IEC 27001) and running audits | The hash-chained log, stamped reports and approvals are evidence for access control, classification and data-leakage controls and for internal audit. Mappings are illustrative, not a conformity claim. |
| Data governance programme | The DG platform's `label-pack.json` can be the label source; its tags are kept verbatim, no second taxonomy. |
| DPO and works council | People are pseudonymised by default and content is not read. A live run needs DPO and works-council agreement first. |

## Repository map

```
src/m365cra/   collector/ classify/ scoring/ (rules/*.yaml) plan/ exports/ adapters/ audit/ http/ cli.py pipeline.py
fixtures/      northwind/ synthetic tenant, Purview label export, DG label pack, ground truth (seed 7)
runs/          committed runs: demo, fail-closed drill, retry, evaluation, pytest output
docs/          architecture.png, operations.md (SPOFs + certificate runbook), spec/ (requirements, design, tasks)
DESIGN.md      the enterprise design: problem, architecture, integration, control mapping, failure modes
```

## Limits

- All data is synthetic. The Graph adapter is tested only against a mocked transport; it has never run against a real tenant.
- The ground truth was written by the same person as the rules. 11 of 11 shows the rules do what the fixtures expect; it says nothing about precision on a real tenant.
- Findings are not encrypted at rest yet and there is no retention limit (open in `docs/spec/tasks.md` 9.2).
- Out of scope for v1: Teams chats, Exchange, private-channel sites, OneDrive at scale, agent grounding sources. It is not DLP, not a labeller and not an enforcement tool.

## How I built this

**What I owned.** The problem framing and the enterprise design (DESIGN.md, the architecture diagram, the failure-mode table and the SPOF review agenda), the requirements and task plan, and the build: the canonical model, the synthetic Northwind tenant with planted defects and decoys, the eight scoring rules, the approval state machine, the exports, the Graph and DG adapters, and the tests. I chose fail-closed as the default everywhere: missing data must never read as "ready".

**What didn't work.**

1. **A normal install made every site no-go.** Installed with `pip install .` and run outside the repo, the tool could not find the committed label export. Every item became "unknown", the run reported 18 findings instead of 11, and every site was no-go. Fail-closed did its job, but the demo was wrong. Fix: when the repo folder is missing, the tool writes the same seeded fixtures (byte-identical) next to the run, plus a regression test that runs without the folder.
2. **The retry after an outage left stale tickets behind.** In the fail-closed drill the ServiceNow files were queued locally. The retry delivered fresh files, but the old queued copies stayed, and someone could later import them as duplicate change requests. Fix: a successful delivery now removes the superseded queued files, and the run summary says so.
3. **A test passed for the wrong reason.** My first delta-query test for the Graph adapter checked the request path for the delta token, but the token is in the query string, so the assertion could never fail. I rewrote it to record the query and assert that the re-scan starts from the stored delta link.

## License

MIT. Fictional client and synthetic data only; no real company, tenant or person is represented.
