# Copilot readiness report: Northwind Advisory (synthetic)

| Run | Generated (UTC) | Rule-set | Git SHA | Source | Labels |
|---|---|---|---|---|---|
| drill-retry-2026-12-02 | 2026-12-02T16:28:55Z | northwind@1.0.0 | f1b7f4c46dee | fixtures | import (fresh) |

Data as of 2026-11-30. People pseudonymised: yes.

The score ranks remediation work. It is a prioritisation device, not ground truth. The tool is read-only and changed nothing; every action below is a proposal.

## Decision per site

| Wave | Site | Decision | Why |
|---|---|---|---|
| 1 | Intranet | **GO** | - |
| 1 | Sales | **GO** | conditions: R002 medium (5.76) on it-sales-partner-faq |
| 2 | Finance | **NO-GO** | R003 high (15.36) on it-finance-payment-run; R006 high (10.8) on it-finance-supplier-bank |
| 2 | Research | **NO-GO** | R004 high (21.86) on it-research-nda-results; R005 high (21.86) on it-research-nda-results; R007 high (10.56) on site-research; R008 high (10.56) on it-research-scratch; R002 high (9.5) on it-research-prototype |
| 3 | HR | **NO-GO** | R001 high (13.8) on it-hr-salary-bands; R004 high (13.8) on it-hr-salary-bands |
| 3 | Works council | **NOT ASSESSED** | no read grant for this site: it was not assessed and cannot be a go |

## Wave summary

| Wave | Go | No-go | Not assessed | Wave decision |
|---|---|---|---|---|
| 1 | 2 | 0 | 0 | **GO** |
| 2 | 0 | 2 | 0 | **NO-GO** |
| 3 | 0 | 1 | 1 | **NO-GO** |

## Findings (9 high, 2 medium, 0 low)

| Finding | Rule | Site | Target | Severity | Score | Evidence |
|---|---|---|---|---|---|---|
| F-134679fd | R004 | site-research | it-research-nda-results | high | 21.86 | unique permissions; outside the site audience: guest-29609b87; people outside the intended audience: 1 |
| F-3de5ecf0 | R005 | site-research | it-research-nda-results | high | 21.86 | guest guest-29609b87 last sign-in 2026-04-02 (242 days); unique permission for guest-29609b87 (read) |
| F-4091fcda | R003 | site-finance | it-finance-payment-run | high | 15.36 | anonymous link lnk-04; label: Highly Confidential [import] |
| F-7717df4a | R001 | site-hr | it-hr-salary-bands | high | 13.8 | unique permission for eeeu (read); label: Highly Confidential [import] |
| F-75333706 | R004 | site-hr | it-hr-salary-bands | high | 13.8 | unique permissions; outside the site audience: eeeu; people outside the intended audience: 44 |
| F-0f3c0605 | R006 | site-finance | it-finance-supplier-bank | high | 10.8 | IBAN (DE) checksum-valid: DE29…24; explicit label: none |
| F-af6fb0da | R007 | site-research | site-research | high | 10.56 | no site owner recorded; last activity 2025-10-10 (> 180 days before 2026-11-30) |
| F-d833d35f | R008 | site-research | it-research-scratch | high | 10.56 | no item label, no site default label, no SIT hint; /Research/Shared Documents/scratch_notes.txt |
| F-c9a02202 | R002 | site-research | it-research-prototype | high | 9.5 | organization-wide link lnk-05; label: Confidential [import] |
| F-0087cb7a | R004 | site-finance | it-finance-budget-sales | medium | 6.9 | unique permissions; outside the site audience: grp-sales; people outside the intended audience: 16 |
| F-18296896 | R002 | site-sales | it-sales-partner-faq | medium | 5.76 | organization-wide link lnk-02; label: General [import] |

## Copilot blast radius (people outside the site's audience who can reach sensitive items)

| Site | Sensitive items | Internal outside audience | Guests outside audience | Anyone link |
|---|---|---|---|---|
| site-intranet | 0 | 0 | 0 | no |
| site-sales | 7 | 0 | 1 | no |
| site-finance | 11 | 40 | 1 | yes |
| site-research | 10 | 36 | 1 | no |
| site-hr | 10 | 44 | 0 | no |

Widest individual reach (pseudonymised): guest-475e2659 (9), guest-a308a3bf (7), user-e1c81bcf (4), user-bd6796a6 (4), user-2bd720f4 (4)

## Remediation plan (proposals only)

States: exported 4, proposed 7

| # | Action | Site | Target | Mechanism | Owner | State | Approved by |
|---|---|---|---|---|---|---|---|
| 1 | A-01 | Research | it-research-nda-results | Restore permission inheritance on the item (site access review first) | IT workplace team (site has no owner) | exported | CISO, Northwind Advisory (role) |
| 2 | A-02 | Research | it-research-nda-results | Entra ID access review for guest users; remove the stale guest's access | guest sponsor / IAM team | exported | Head of IT Workplace (role) |
| 3 | A-03 | Finance | it-finance-payment-run | Remove the anonymous link; set site sharing to 'existing guests' or stricter | site owner (Finance) | exported | CISO, Northwind Advisory (role) |
| 4 | A-04 | HR | it-hr-salary-bands | SharePoint Advanced Management: Restricted Content Discovery on the site, then remove the 'Everyone except external users' grant | site owner (HR) | exported | CISO, Northwind Advisory (role) |
| 5 | A-05 | HR | it-hr-salary-bands | Restore permission inheritance on the item (site access review first) | site owner (HR) | proposed | - |
| 6 | A-06 | Finance | it-finance-supplier-bank | Purview auto-labeling policy proposal (simulation mode first); Copilot-scoped DLP proposal for the label | data owner | proposed | - |
| 7 | A-07 | Research | site-research | Assign a site owner; SAM site ownership and inactive-site policies | IT workplace team (interim) | proposed | - |
| 8 | A-08 | Research | it-research-scratch | Owner classifies the item; Purview default label for the library | data owner | proposed | - |
| 9 | A-09 | Research | it-research-prototype | Replace the organization-wide link with a link for named people | IT workplace team (site has no owner) | proposed | - |
| 10 | A-10 | Finance | it-finance-budget-sales | Restore permission inheritance on the item (site access review first) | site owner (Finance) | proposed | - |
| 11 | A-11 | Sales | it-sales-partner-faq | Replace the organization-wide link with a link for named people | site owner (Sales) | proposed | - |

## What-if (all proposed actions applied in memory; nothing was changed)

| Site | Before | After |
|---|---|---|
| site-intranet | go | go |
| site-sales | go | go |
| site-finance | no-go | go |
| site-research | no-go | go |
| site-hr | no-go | go |
| site-works-council | not assessed | not assessed |

High findings 9 -> 0; medium 2 -> 0.

## Gaps

- Works council: not_assessed (no Sites.Selected read grant for site-works-council)
