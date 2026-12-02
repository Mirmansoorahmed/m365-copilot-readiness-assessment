# Steering — M365 Copilot Readiness Assessment

## Product
Portfolio project: **M365 Copilot Readiness Assessment** (`m365-copilot-readiness-assessment`). A read-only assessment of Microsoft 365 oversharing and Copilot exposure, with explainable scoring, a human-approved remediation plan, and exports. It is not a replacement for Purview DSPM or SharePoint Advanced Management.

Fictional client: **Northwind Advisory** (mid-size German company). Synthetic data only. Never claim a live tenant, a real customer, or production delivery experience. No employer branding.

## Enterprise-integration rule
The assessment sits beside what the enterprise already runs. It does not replace Entra ID, Purview labels or DLP/DSPM, SharePoint Advanced Management, the ISMS, ServiceNow, or the SIEM. It reads (or imports) from those systems and hands work back as change tickets, SIEM events, audit evidence, and a readiness report.

Keep a thin, optional, file-based adapter for the existing **enterprise-data-governance-quality-platform** (classification tags, RACI, `label-pack.json`, evidence conventions). Do not merge this project into that repo. Do not invent a second label taxonomy.

## Collector and Graph
- Default mode: **synthetic tenant fixtures** (seeded, planted findings, ground truth). The repo and CI must run with no cloud account and no tenant.
- Optional adapter: read-only Microsoft Graph, certificate auth, **`Sites.Selected`** with an explicit per-site `read` grant made by the customer admin, never by the tool. Honour throttling and resume checkpoints.
- Label source default is **import** (e.g. Purview / DG label-pack), not `extractSensitivityLabels` (that needs broader Graph scopes).
- Cloud-agnostic core: a vendor-neutral model plus adapters. Microsoft is first. Do not shape the core around one vendor.

## Hard constraints
- **No permission changes ever.** The app registration holds no write scopes. The tool may only propose a plan; a named human approves; exports are files, not live writes to SharePoint, Entra, or ServiceNow in the demo.
- **Python** for the service, rules, fixtures, tests, and reports. Keep dependencies ordinary and the default path offline.
- **Tests required** for fixtures, scoring rules (sensitivity × audience × reachability), the planner's "no write" guarantee, export shapes, and the Graph adapter-absent path.
- **Never invent metrics.** Numbers in the README or report come from a committed run with timestamp and git SHA. Until then write "TO BE MEASURED" or "TARGET".
- **Do not copy** statute or standard text. Control IDs plus short titles in our own words. Mappings are illustrative, not a conformity claim.

## Failure modes (fail closed = no-go)
Happy-path design is not enough. Implement and test these paths; never fail open.

- **Graph API throttled or unavailable** → checkpoint and resume; the report flags a partial scan.
- **Sites.Selected grant missing** for a site → mark the site **not assessed**. Never a silent go.
- **Label import missing or stale** (Purview / DG label-pack) → treat sensitivity as **unknown = high**; no-go.
- **ServiceNow unavailable** → queue export files locally; the plan stays **proposed**.
- **SIEM ingest down** → buffer events to a local file.
- **Approver absent** → **no auto-approve**; the item stays blocked.

Single points of failure (no redundancy) to call out in the README and the architecture review agenda: a **single collector run**, a **single app registration / certificate**, a **single approver**, and the **scoring engine**.

## README
The first screen is four parts, skimmable in about three minutes: (1) problem, (2) what it does, (3) run in 3 steps, (4) result. Then a short **How I built this** section that starts with **What I owned**, then **What didn't work** (2–3 real failures that were fixed). No built or verified claims until the code and runs exist.

## Git
Commit author and committer are **Mir Mansoor Ahmed \<mirmansoor7@gmail.com\>**. Plain, short, imperative messages. **No AI / Cursor / Kiro attribution** and **no `Co-authored-by`** (or similar) on any commit.
