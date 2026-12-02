# Operations: failure modes, single points of failure and runbook

The tool is read-only and fails closed: a gap, a missed site or a blocked approval is a **no-go**, never a silent go. This page is the operating view of `DESIGN.md` §6.

## Failure modes (all tested in `tests/test_failure_modes.py`, `tests/test_exports.py`, `tests/test_plan.py`)

| Failure | What the tool does | Report effect |
|---|---|---|
| Source throttled or unavailable | Retries with `Retry-After` and backoff (Graph adapter); after the budget the site is marked `partial`; the checkpoint lets a later run re-read only that site | **PARTIAL SCAN** banner; the site is no-go |
| `Sites.Selected` grant missing for a site | Site is `not_assessed` | Shown as NOT ASSESSED; its wave cannot be a go |
| Label import missing or older than 30 days | Every item resolves to `unknown` = high | Every assessed site is no-go (R008) |
| ServiceNow hand-off unavailable | Files are written to the local queue | Approved actions stay `approved`; nothing moves to `exported` |
| SIEM ingest down | Events are appended to `state/siem-buffer.jsonl` | Delivered together with the next run's events |
| Approver absent | Nothing is auto-approved | Actions are `blocked`; decisions by anyone not on the roster are refused and logged |

## Single points of failure (no redundancy today)

These four are named on purpose. They are the architecture review agenda.

1. **Single app registration / certificate.** One Entra app with `Sites.Selected` and one certificate. If it is lost, expired or revoked, no Graph collection runs. See the runbook below.
2. **Single collector run.** One process collects all sites. Mitigation in code: per-site checkpoint, resume, partial-scan flag.
3. **Scoring engine.** One rule-set decides severity. Mitigation: the rule-set version is pinned and stamped on every report, SIEM event and change record; unknown sensitivity is treated as high.
4. **Single approver.** One named approver gates every change. Mitigation: a deputy can be named in the roster; absence of both never auto-approves.

## Runbook: app registration and certificate

Applies only to the optional Graph adapter. The default fixture path needs no credential.

**Set-up (customer admin, not the tool)**
1. Create an app registration with the application permission `Sites.Selected` only. No `Sites.Read.All`, no write scope. Admin consent.
2. For each in-scope site, the SharePoint admin grants the app the `read` role on that site. The tool never grants itself anything.
3. Upload the public certificate (`.cer`) to the app. Keep the private key in Key Vault (or the engagement's secret store); never in the repo, a ticket or a log.

**Rotation (before expiry; recommended every 6 months)**
1. Create a new certificate in Key Vault; upload its public part to the same app registration. Both certificates are valid in parallel.
2. Update the `certificate_thumbprint` in the run configuration; run a fixture-free smoke test against one granted site.
3. Remove the old certificate from the app registration. Record the rotation in the tool audit log (`kind: config`).

**Recovery (certificate lost, leaked or revoked)**
1. Remove the affected certificate from the app registration at once; review the app's sign-in logs for use after the suspected leak.
2. Issue a new certificate as in rotation step 1.
3. Re-run collection from the last checkpoint. Sites that could not be read in the meantime stay `partial` or `not_assessed`, so no go decision was made on missing data.
4. If the app registration itself is deleted, re-create it and ask the SharePoint admin to re-grant `read` per site; until then those sites are `not_assessed`.

**Review questions**
- Who is the deputy owner of the app registration?
- Where is the expiry alert (Key Vault event or calendar)?
- Is the per-site grant list itself reviewed when the scope changes?
