# M365 Copilot Readiness Assessment: enterprise design

M365 Copilot Readiness Assessment. Status: design written 1–2 Dec 2026; v0.1 implemented 2 Dec 2026 (see README and `docs/spec/tasks.md`). All data is synthetic; no live tenant is claimed.

Scenario: a Copilot-readiness engagement for **Northwind Advisory** (fictional client, about 1,800 employees, Germany, NIS2 "wichtige Einrichtung", ISO 27001 certified, Entra ID + Purview labels partly deployed, ServiceNow + Sentinel).

---

## 1. Problem

Microsoft 365 Copilot does not bypass permissions. It answers from everything the signed-in user can technically open, and it finds that content in seconds. So every sharing shortcut taken in the last ten years becomes a Copilot answer:

- libraries with **broken inheritance** and one forgotten "full control" entry,
- **"Everyone except external users"** (EEEU) on a site, folder or file (every employee),
- **organisation-wide and anonymous ("Anyone") links**,
- **stale guests** and ex-partners still in groups,
- **unlabeled sensitive files** (HR, finance, customer data) in broadly shared places,
- ownerless or inactive sites nobody will ever review.

A Copilot rollout without an exposure assessment is a data-leak project with a licence invoice. The assessment answers three questions: *what can each user reach, how sensitive is it, and what do we change first (and who approves it)?*

## 2. Architecture (read-only, human approves every change)

```
 Entra ID / SharePoint / OneDrive / Teams            (customer tenant, untouched)
        |  Graph, app-only, read-only, Sites.Selected     OR   synthetic tenant JSON (demo default)
        v
 [1 Collector] -> [2 Canonical model] -> [3 Classifier] -> [4 Exposure engine] -> [5 Remediation planner]
   rate-limited     Site/Item/Principal    label + SIT        rule YAML, score,      ordered actions, owner,
   resumable        Grant/Link/Label       tags, mapping      blast radius, what-if   rollback, approval state
                                                                    |                         |
                                                                    v                         v
                                           [6 Exports] ServiceNow change/task JSON | SIEM events (Sentinel-style) | Copilot readiness report (PDF)
 [7 Tool audit log]: hash-chained JSONL of every API call, config, run and approval
```

1. **Collector.** Read-only Microsoft Graph connector. Least-privilege app registration, certificate auth, `Sites.Selected` with an explicit per-site `read` grant made by the customer admin, never by the tool. Fixture mode reads a synthetic tenant and is the default, so the repo runs without any cloud account.
2. **Canonical model.** Site, Item, Principal (user, group, guest, EEEU, anonymous), Grant, Link, Label, Owner. Vendor-neutral; adapters fill it.
3. **Classifier.** Takes existing Purview sensitivity labels first; flags sensitive-looking items with no label (fixture: synthetic content features such as IBAN or Tax-ID patterns; live: off by default, content is not read).
4. **Exposure engine.** Resolves who can really reach an item (group expansion, EEEU = all internal users, anonymous = anyone) and scores it with explainable YAML rules: sensitivity x audience x reachability, plus modifiers (guest present, inheritance broken, stale, ownerless). Every finding carries rule ID, evidence and the weights used. Outputs a per-user and per-site **Copilot blast radius** and a what-if re-score.
5. **Remediation planner.** Generates an ordered plan and maps each action to a native mechanism: interim SharePoint Advanced Management (SAM) Restricted Content Discovery, Restricted Access Control, site access review, replace org-wide link with named people, restore inheritance, auto-labeling policy proposal, Copilot-scoped DLP proposal, owner assignment, guest review. States: `proposed -> approved (named human) -> exported -> verified by re-scan`. **The tool has no write permission and never changes a permission.**
6. **Exports.** ServiceNow-style change/task payloads (file only, not sent in the demo), Sentinel-style JSON events, and a Copilot readiness report with a go/no-go gate per rollout wave.
7. **Tool audit log.** Its own append-only, hash-chained log; part of the evidence pack.

## 3. Fit with the existing enterprise stack and running compliance

The assessment replaces nothing. It reads from, and feeds, what Northwind Advisory already operates.

| Existing | Assessment relationship |
|---|---|
| Entra ID (groups, guests, access reviews) | Identity source; suggests scope for Entra access reviews; does not manage identities |
| Purview labels already deployed | Reads labels; reports label coverage and gaps; does not design or deploy the taxonomy |
| Purview DLP / DSPM for AI | Gap analysis ("labeled + exposed + no Copilot DLP rule"); can import DSPM assessment export as a second signal |
| SharePoint Advanced Management | Target of the remediation plan (RCD, RAC, access reviews, lifecycle); the assessment plans, SAM executes |
| ISMS (ISO 27001) | Findings become risk-register entries; evidence pack supports A.5.15, A.5.18, 8.3 and internal audit; SoA unchanged |
| ServiceNow / change board | Every action is a change request with owner, risk and rollback; CAB approves |
| Sentinel / SIEM | Scan and finding events exported; the assessment is not a SIEM |
| DPO and works council | Report pseudonymises users by default; usage/access data about employees needs DPO and Betriebsrat involvement (s.87(1) no. 6 BetrVG) before a live run |

## 4. Control mapping (summary; full table in Appendix A)

ISO/IEC 27001:2022 Annex A 5.12, 5.13, 5.15, 5.18, 8.3, 8.12, 5.34 (plus 5.14, 5.23, 8.15, 8.16). ISO/IEC 42001 Annex A A.4.3, A.9.2, A.9.4 (A.7 only by analogy). GDPR Art. 5(1)(f), 25(2), 32. EU AI Act Art. 4. NIS2 s.30(2) no. 1, 6, 9 BSIG.

## 5. Self-critique (senior architect view; detail in Appendix F)

- **Overlap:** Microsoft Purview DSPM data risk assessments and SAM data access governance reports already detect oversharing. The assessment is positioned as an *independent, explainable assessment and remediation workflow* (second opinion, rule-level evidence, what-if, ITSM and ISMS hand-off, vendor-neutral model), not as a better detector.
- **Not claimed:** no live tenant, so no "Purview delivery experience" claim; the project proves method and architecture, not years of customer work.
- **What it is not:** not DLP, not a labeler, not enforcement, not Insider Risk, not a Copilot prompt-injection test.
- **Biggest technical risk:** item-level permission collection at scale (Graph throttling, label extraction needs broader scopes). Mitigated by pilot-site scoping and an import mode.

---

## 6. Failure modes and review agenda

The assessment is read-only and **fails closed**. A gap, a missed site, or a blocked approval is a **no-go**, never a silent go. These paths must be designed, tested, and shown on the architecture diagram (`docs/architecture.png`).

| Failure | What happens |
|---|---|
| Graph API throttled or unavailable | Checkpoint and resume. The readiness report flags a **partial scan**. |
| `Sites.Selected` grant missing for a site | The site is marked **not assessed**. It must not count as a go. |
| Label import missing or stale (Purview / DG label-pack) | Sensitivity falls back to **unknown**, treated as **high**. That is a no-go. |
| ServiceNow unavailable | Export files are **queued locally**. The plan stays **proposed**. |
| SIEM ingest down | Events are **buffered to a local file**. |
| Approver absent | **No auto-approve.** The item stays blocked. |

**Single points of failure** (no redundancy today): a single collector run, a single app registration / certificate, a single approver, and the scoring engine.

**Review agenda** (from those marks): (1) recovery and rotation for the app registration / certificate; (2) checkpoint, resume, and a partial-scan flag for a single collector run; (3) pin the scoring rule-set version, and confirm unknown sensitivity is treated as high / no-go; (4) name a deputy approver, and confirm absence never auto-approves.


# Appendix

## A. Control mapping

Mappings are illustrative design intent, not a conformity claim. Annex A titles per ISO/IEC 27001:2022 and 42001:2023; check wording against the licensed standard.

### ISO/IEC 27001:2022 Annex A

| Control | What the assessment contributes |
|---|---|
| 5.9 Inventory of information and other assets | Site/library inventory with owner and label coverage |
| 5.12 Classification of information | Detects sensitive-looking items lacking a classification; measures label coverage by site |
| 5.13 Labelling of information | Label gaps and label/location mismatch (e.g. "Confidential" in an EEEU site); auto-labeling proposals |
| 5.14 Information transfer | External and anonymous link inventory |
| 5.15 Access control | Finds access that exceeds the need-to-know rule; EEEU, org-wide links, nested groups |
| 5.18 Access rights | Stale guests, orphaned grants, missing owner reviews; drives access-review scope |
| 5.23 Information security for use of cloud services | Evidence of how M365 sharing is governed |
| 8.2 Privileged access rights | Excess site-admin / full-control grants |
| 8.3 Information access restriction | Core: restricts discovery and access of sensitive content (RCD/RAC plan) |
| 8.12 Data leakage prevention | Gap analysis against DLP coverage; the assessment proposes, Purview enforces |
| 8.15 Logging / 8.16 Monitoring activities | Tool audit log; SIEM event export |
| 5.34 Privacy and protection of PII | PII-bearing content exposure; input to DPO |
| Clauses 6.1.2, 9.1 | Risk assessment input; measurable KPI (blast-radius trend) |

### ISO/IEC 42001:2023 Annex A (control IDs verified against public listings, 1 Dec 2026)

| Control | Relevance for a Copilot deployer |
|---|---|
| A.4.2 / A.4.3 Resource documentation / Data resources | Inventory of the data Copilot can ground on (SharePoint/OneDrive estate), who owns it |
| A.4.6 Human resources | Owners/admins competence; links to AI literacy |
| A.5.2 AI system impact assessment process | Readiness report is an input to the impact assessment |
| A.6.2.6 AI system operation and monitoring | Recurring re-scan, trend, drift of exposure |
| A.9.2 Processes for responsible use / A.9.4 Intended use | Restrict Copilot to intended data scope (RCD, label-based DLP) |
| A.10.3 Suppliers | Microsoft as supplier: shared-responsibility boundary documented |
| A.7.2-A.7.6 Data for AI systems | **Only by analogy.** Control set targets data used to develop and enhance AI systems. Applies directly if the client builds Copilot Studio agents or RAG on SharePoint; for plain Copilot use, A.4.3 and A.9.x fit better. Do not over-claim A.7. |

### GDPR
| Article | Link |
|---|---|
| 5(1)(f) integrity and confidentiality | Unauthorised access via oversharing is the risk measured |
| 25(2) by default | Last sentence: personal data must not be made accessible to an indefinite number of persons without intervention; EEEU and anonymous links are exactly that |
| 32 security of processing | Access control and regular testing of effectiveness (32(1)(d)) |
| 5(1)(c), 5(1)(e) | Minimisation of the tool itself (no content read by default); stale-content flags support storage limitation |
| 35 DPIA | The readiness report feeds the Copilot DPIA |

### EU AI Act
Art. 4 (AI literacy; applies to deployers, wording kept after the 2026 Digital Omnibus, no duty to guarantee a specific literacy level): the report adds owner/admin enablement actions; it supports, not satisfies, Art. 4. Art. 26 deployer duties apply to **high-risk** use only (for example Copilot used in HR decisions); mention as a scoping question, not a claim. Dates for high-risk obligations were moved by the Omnibus; re-check before quoting.

### NIS2 / s.30 BSIG (Abs. 2)
Nr. 1 risk analysis and security concepts; Nr. 6 effectiveness assessment of risk-management measures; Nr. 7 awareness; Nr. 9 concepts for personnel security, access control and asset management (the assessment's closest match). Nr. 10 (MFA) is adjacent only. Implementing Regulation (EU) 2024/2690 applies only to listed digital entity types (s.30 Abs. 3), not to a typical manufacturer.

## B. Non-functional requirements

| Area | Requirement |
|---|---|
| Throttling / latency | Honour `Retry-After`; exponential backoff with jitter; `$batch` (max 20 sub-requests) for GETs; delta queries for re-scans; per-site checkpoint and resume. Pilot-first scoping. |
| Scan time | Targets set per run size (sites, items); published only from committed run files, otherwise `TO BE MEASURED`. No invented numbers. |
| Confidentiality | File names and paths can themselves be sensitive: findings store encrypted at rest; user identifiers pseudonymised in reports by default; content not read by default; retention limit on findings. |
| Integrity | Hash-chained tool audit log; report carries run ID, rule-set version, git SHA. |
| Availability | Offline analysis, not on any business critical path; scans idempotent and resumable. |
| Secrets | Certificate-based app auth (no client secret), key in Key Vault or env at runtime, short-lived tokens, nothing in repo or logs; secret scan in CI. |
| Read-only by default | App registration holds no write scopes. HTTP guard allows only GET/HEAD plus an allowlist of read-type POSTs (`$batch` containing GETs only, `extractSensitivityLabels`). A CI test fails on any other verb. |
| Observability | Structured logs, run summary, error budget per run |
| Reproducibility | Seeded synthetic tenant with planted findings (ground truth) to measure precision and recall of the rules |

## C. Collector plan (Microsoft adapter)

- Site-scoped access: app granted `Sites.Selected`; customer admin runs one-off `POST /sites/{id}/permissions` with role `read` per pilot site.
- Permissions per item: `GET .../items/{id}/permissions`; link scope `anonymous | organization | users`; `inheritedFrom` absent = direct (unique) permission, used to infer broken inheritance.
- EEEU recognised by its principal (`spo-grid-all-users`); verify in fixture against real export format before relying on it.
- **Label source trade-off:** `driveItem: extractSensitivityLabels` needs `Files.Read.All` or `Sites.Read.All`, not `Sites.Selected` alone. So two modes: `graph-extract` (broader scope, customer decides) or `import` (admin exports labels from Purview Content Explorer / SharePoint report; least privilege). Default design choice: `import`.
- Identity: users/guests/groups via Graph with minimal read scopes; sign-in activity needs additional audit scope, so stale-guest detection can also run from an Entra export.
- Everything above to be re-verified against Microsoft Learn at build time; this tenant is not available, so only the fixture path is tested.

## D. Cloud-agnostic framing

Canonical model + adapter interface (`list_containers`, `list_grants`, `list_links`, `list_principals`, `get_label`). Microsoft adapter first. Roadmap, optional: Google Workspace adapter (Drive sharing "anyone with the link" / domain-wide, groups, Drive labels; Admin SDK reports) to show the model is not Microsoft-shaped. Mapping idea: EEEU <-> "anyone in domain", org link <-> domain link, anonymous <-> public link. Not promised; only built if the Microsoft path is finished.

## E. Synthetic tenant and evaluation

Generator (seeded) builds a Northwind Advisory fixture: sites by department (HR, Finance, Sales, R&D, Works council, Intranet), nested groups, guests (some stale), links, labels, planted defects with ground truth. Eval: precision/recall of each rule, before/after blast radius, readiness gate result; numbers only from committed run files (same convention as the data-governance repo). Sizes are generator parameters, not claims about any real tenant.

## F. Self-critique, detail

1. **Overlap with Microsoft DSPM / SAM.** Microsoft runs a default weekly oversharing assessment on top sites and offers labels/DLP/RCD/site access reviews as remediation. A customer asking "why not just use that?" is right for the detection part. The assessment's defensible value: (a) independent of the vendor grading its own estate and usable when DSPM is not licensed or only covers top sites; (b) explainable rule-level evidence and a tunable policy in code; (c) what-if scoring before anyone touches production; (d) hand-off into ServiceNow with named approvers and into the ISMS risk register and audit evidence; (e) wave-based readiness gate; (f) model that is not tied to one vendor. Position DSPM as a data source, not a rival.
2. **Score is a prioritisation device, not truth.** Weights are judgement; calibrate with owners; publish them.
3. **False positives.** Public intranet sites are meant to be broad: exception register with owner, reason, expiry.
4. **Coverage gaps.** Teams chats, Exchange, private-channel sites, OneDrive at scale, and agent grounding sources are out of v1 scope; stated openly.
5. **Remediation can break work.** Staged by wave, RCD as reversible interim, rollback note per action, owner approval.
6. **Privacy of the tool itself.** It processes access metadata about employees: DPO, Betriebsrat, DPIA before live use; pseudonymisation by default.
7. **Moving target.** Microsoft changes DSPM/SAM naming and licensing often (Purview Data Governance retirement was announced 12 Nov 2026 per earlier research notes; the data-security side continues). Keep adapters thin; cite docs by date.
8. **Honesty limit.** Synthetic data only. Never "worked in a live tenant" on CV/LinkedIn. Roles ask for years of Purview delivery; this is a bridge, not a substitute.

## G. Sources (read 1 Dec 2026)
Microsoft Learn: Purview DSPM data risk assessments (oversharing); SharePoint Advanced Management for Copilot readiness; Secure and Govern M365 Copilot blueprint; Graph `extractSensitivityLabels`, Selected permissions overview, list driveItem permissions. s.30 BSIG (gesetze-im-internet.de). EU AI Act Art. 4, consolidated 27 Jul 2026 (AI Act Service Desk). ISO 42001 Annex A public control listings.
