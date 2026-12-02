"""Seeded synthetic tenant for the fictional client Northwind Advisory.

Everything here is invented. The generator is deterministic: the same seed
gives byte-identical files. Planted defects are listed in a ground-truth
manifest (expected rule + target), together with decoys that look risky but
must NOT produce a finding, so precision and recall can be measured.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from m365cra.classify.sit import make_iban, taxid_check_digit

DEFAULT_SEED = 7
TENANT = "Northwind Advisory (synthetic)"
AS_OF = "2026-11-30"
LABELS_EXPORTED_AT = "2026-11-28T06:00:00Z"

LABEL_CATALOGUE = [
    {"id": "lbl-public", "name": "Public", "tier": "public"},
    {"id": "lbl-general", "name": "General", "tier": "internal"},
    {"id": "lbl-confidential", "name": "Confidential", "tier": "confidential"},
    {"id": "lbl-highly-confidential", "name": "Highly Confidential", "tier": "highly_confidential"},
]
TIER_TO_LABEL = {l["tier"]: l["id"] for l in LABEL_CATALOGUE}

FIRST = ["Anna", "Ben", "Clara", "David", "Elif", "Felix", "Greta", "Hannes", "Ines", "Jonas",
         "Katrin", "Lars", "Mara", "Niklas", "Olga", "Paul", "Rana", "Stefan", "Tara", "Uwe",
         "Vera", "Yusuf", "Zoe", "Malte", "Leonie", "Timo", "Sina", "Kemal", "Frieda", "Ole"]
LAST = ["Albers", "Brandt", "Claassen", "Dietz", "Eckert", "Falk", "Gerlach", "Hoff", "Imhof",
        "Jansen", "Kruse", "Lindner", "Mertens", "Nolte", "Ostermann", "Petersen", "Quast",
        "Roth", "Seidel", "Thiele", "Ulrich", "Voss", "Wendt", "Zeller"]

DEPT_SIZES = [("IT", 4), ("HR", 6), ("Finance", 10), ("Sales", 16), ("Research", 14)]

FILLER = {
    "intranet": (["Canteen_menu_week{n}.pdf", "Company_news_{n}.docx", "Office_map_{n}.pdf",
                  "Travel_policy_v{n}.pdf", "Holiday_calendar_{n}.xlsx"], ["public"]),
    "sales": (["Proposal_{n}.docx", "Pipeline_review_{n}.pptx", "Account_plan_{n}.docx",
               "Pricing_sheet_{n}.xlsx"], ["internal", "confidential"]),
    "finance": (["Cost_centre_report_{n}.xlsx", "Invoice_batch_{n}.csv", "Forecast_{n}.xlsx",
                 "Audit_prep_{n}.docx"], ["confidential", "highly_confidential"]),
    "research": (["Lab_notebook_{n}.docx", "Test_results_{n}.xlsx", "Design_review_{n}.pptx"],
                 ["internal", "confidential"]),
    "hr": (["Onboarding_checklist_{n}.docx", "Training_plan_{n}.xlsx", "Org_chart_{n}.pdf"],
           ["confidential", "highly_confidential"]),
    "works-council": (["Minutes_{n}.docx", "Agreement_draft_{n}.docx"], ["highly_confidential"]),
}


def _users(rng):
    users, by_dept, n = [], {}, 0
    names = [(f, l) for f in FIRST for l in LAST]
    rng.shuffle(names)
    for dept, size in DEPT_SIZES:
        for _ in range(size):
            n += 1
            f, l = names[n]
            uid = f"u{n:03d}"
            users.append({"id": uid, "kind": "user", "display_name": f"{f} {l}", "department": dept})
            by_dept.setdefault(dept, []).append(uid)
    return users, by_dept


def generate(seed: int = DEFAULT_SEED) -> dict:
    rng = random.Random(seed)
    users, by_dept = _users(rng)
    sales = by_dept["Sales"]
    fin = by_dept["Finance"]
    works_council = sorted(rng.sample([u["id"] for u in users if u["department"] != "IT"], 5))

    guests = [
        {"id": "g01", "kind": "guest", "display_name": "Guest · agency partner", "last_sign_in": "2026-11-21"},
        {"id": "g02", "kind": "guest", "display_name": "Guest · auditor", "last_sign_in": "2026-11-12"},
        {"id": "g03", "kind": "guest", "display_name": "Guest · tax advisor", "last_sign_in": "2026-10-30"},
        {"id": "g04", "kind": "guest", "display_name": "Guest · former lab partner", "last_sign_in": "2026-04-02"},
        {"id": "g05", "kind": "guest", "display_name": "Guest · old freelancer", "last_sign_in": "2026-03-15"},
        {"id": "g06", "kind": "guest", "display_name": "Guest · event agency", "last_sign_in": "2026-05-20"},
    ]
    groups = [
        {"id": "grp-it", "kind": "group", "display_name": "IT", "members": by_dept["IT"]},
        {"id": "grp-hr", "kind": "group", "display_name": "HR", "members": by_dept["HR"]},
        {"id": "grp-finance-ap", "kind": "group", "display_name": "Finance · AP", "members": fin[:5]},
        {"id": "grp-finance-controlling", "kind": "group", "display_name": "Finance · Controlling", "members": fin[5:]},
        {"id": "grp-finance", "kind": "group", "display_name": "Finance",
         "members": ["grp-finance-ap", "grp-finance-controlling"]},
        {"id": "grp-sales-key-accounts", "kind": "group", "display_name": "Sales · Key accounts", "members": sales[:3]},
        {"id": "grp-sales-dach", "kind": "group", "display_name": "Sales · DACH",
         "members": ["grp-sales-key-accounts"] + sales[3:]},
        {"id": "grp-sales", "kind": "group", "display_name": "Sales", "members": ["grp-sales-dach"]},
        {"id": "grp-research", "kind": "group", "display_name": "Research", "members": by_dept["Research"]},
        {"id": "grp-works-council", "kind": "group", "display_name": "Works council", "members": works_council},
    ]
    principals = users + guests + groups + [
        {"id": "eeeu", "kind": "eeeu", "display_name": "Everyone except external users"},
    ]

    sites = [
        {"id": "site-intranet", "name": "Intranet", "department": "IT", "owners": [by_dept["IT"][0]],
         "member_groups": ["grp-it"], "last_activity": "2026-11-27", "default_label_id": "lbl-public",
         "wave": 1, "selected_grant": True},
        {"id": "site-sales", "name": "Sales", "department": "Sales", "owners": [sales[0]],
         "member_groups": ["grp-sales"], "last_activity": "2026-11-29", "default_label_id": "lbl-general",
         "wave": 1, "selected_grant": True},
        {"id": "site-finance", "name": "Finance", "department": "Finance", "owners": [fin[0]],
         "member_groups": ["grp-finance"], "last_activity": "2026-11-28", "default_label_id": "lbl-confidential",
         "wave": 2, "selected_grant": True},
        {"id": "site-research", "name": "Research", "department": "Research", "owners": [],
         "member_groups": ["grp-research"], "last_activity": "2025-10-10", "default_label_id": None,
         "wave": 2, "selected_grant": True},
        {"id": "site-hr", "name": "HR", "department": "HR", "owners": [by_dept["HR"][0]],
         "member_groups": ["grp-hr"], "last_activity": "2026-11-26", "default_label_id": "lbl-highly-confidential",
         "wave": 3, "selected_grant": True},
        {"id": "site-works-council", "name": "Works council", "department": "Works council",
         "owners": [works_council[0]], "member_groups": ["grp-works-council"], "last_activity": "2026-11-20",
         "default_label_id": "lbl-highly-confidential", "wave": 3, "selected_grant": False},
    ]

    grants = [
        {"principal_id": "grp-it", "target_id": "site-intranet", "role": "edit"},
        {"principal_id": "eeeu", "target_id": "site-intranet", "role": "read"},
        {"principal_id": "grp-sales", "target_id": "site-sales", "role": "edit"},
        {"principal_id": "g01", "target_id": "site-sales", "role": "read"},
        {"principal_id": "grp-finance", "target_id": "site-finance", "role": "edit"},
        {"principal_id": "g03", "target_id": "site-finance", "role": "read"},
        {"principal_id": "grp-research", "target_id": "site-research", "role": "edit"},
        {"principal_id": "grp-hr", "target_id": "site-hr", "role": "edit"},
        {"principal_id": "grp-works-council", "target_id": "site-works-council", "role": "edit"},
    ]
    items, links, ground_truth, decoys = [], [], [], []

    # filler items, labelled, inheriting site permissions
    for site in sites:
        key = site["id"].removeprefix("site-")
        names, tiers = FILLER[key]
        for n in range(1, rng.randint(7, 11) + 1):
            tier = rng.choice(tiers)
            unlabeled_ok = site["default_label_id"] is not None and rng.random() < 0.25
            items.append({"id": f"it-{key}-{n:02d}", "site_id": site["id"],
                          "path": f"/{site['name']}/Shared Documents/" + rng.choice(names).format(n=n),
                          "label_id": None if unlabeled_ok else TIER_TO_LABEL[tier],
                          "unique_permissions": False, "text_sample": None})

    def plant(item, defects=(), decoy_of=(), note=""):
        items.append({"unique_permissions": False, "text_sample": None, "label_id": None, **item})
        for rule in defects:
            ground_truth.append({"rule_id": rule, "target_id": item["id"], "note": note})
        for rule in decoy_of:
            decoys.append({"rule_id": rule, "target_id": item["id"], "note": note})

    valid_iban = make_iban("".join(str(rng.randint(0, 9)) for _ in range(18)))
    bad_iban = valid_iban[:-1] + str((int(valid_iban[-1]) + 1) % 10)
    tax10 = str(rng.randint(1, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(9))
    valid_taxid = tax10 + str(taxid_check_digit(tax10))

    # Intranet: looks risky, is fine (public content)
    plant({"id": "it-intranet-brochure", "site_id": "site-intranet",
           "path": "/Intranet/Shared Documents/Company_brochure_2027.pdf", "label_id": "lbl-public"},
          decoy_of=["R003"], note="anonymous link on public content")
    links.append({"id": "lnk-01", "target_id": "it-intranet-brochure", "scope": "anonymous"})

    # Sales
    plant({"id": "it-sales-partner-faq", "site_id": "site-sales",
           "path": "/Sales/Shared Documents/Partner_pricing_FAQ.docx", "label_id": "lbl-general"},
          defects=["R002"], note="organization-wide link on internal content (medium)")
    links.append({"id": "lnk-02", "target_id": "it-sales-partner-faq", "scope": "organization"})
    plant({"id": "it-sales-refunds", "site_id": "site-sales",
           "path": "/Sales/Shared Documents/Customer_refund_notes.xlsx",
           "text_sample": f"Refund to account {bad_iban} (typo, see ticket)"},
          decoy_of=["R006"], note="IBAN-like string that fails the checksum")
    plant({"id": "it-sales-proposal-named", "site_id": "site-sales",
           "path": "/Sales/Shared Documents/Proposal_Havel_named.docx", "label_id": "lbl-confidential"},
          decoy_of=["R002", "R003"], note="link for named people only")
    links.append({"id": "lnk-03", "target_id": "it-sales-proposal-named", "scope": "users",
                  "recipients": sales[1:3]})

    # Finance
    plant({"id": "it-finance-payment-run", "site_id": "site-finance",
           "path": "/Finance/Shared Documents/Payment_run_week48.xlsx", "label_id": "lbl-highly-confidential"},
          defects=["R003"], note="anonymous link on highly confidential content")
    links.append({"id": "lnk-04", "target_id": "it-finance-payment-run", "scope": "anonymous"})
    plant({"id": "it-finance-supplier-bank", "site_id": "site-finance",
           "path": "/Finance/Shared Documents/Supplier_bank_details.csv",
           "text_sample": f"Supplier 4711; IBAN {valid_iban}; terms 30 days"},
          defects=["R006"], note="checksum-valid IBAN, no item label")
    plant({"id": "it-finance-budget-sales", "site_id": "site-finance",
           "path": "/Finance/Shared Documents/Budget_2027_sales_view.xlsx", "label_id": "lbl-confidential",
           "unique_permissions": True},
          defects=["R004"], note="broken inheritance, shared with the whole nested Sales group")
    grants += [{"principal_id": "grp-finance", "target_id": "it-finance-budget-sales", "role": "edit"},
               {"principal_id": "grp-sales", "target_id": "it-finance-budget-sales", "role": "read"}]
    plant({"id": "it-finance-controlling-only", "site_id": "site-finance",
           "path": "/Finance/Shared Documents/Controlling_close_notes.docx", "label_id": "lbl-confidential",
           "unique_permissions": True},
          decoy_of=["R004"], note="broken inheritance but narrowed to a sub-group of the site")
    grants.append({"principal_id": "grp-finance-controlling", "target_id": "it-finance-controlling-only",
                   "role": "edit"})

    # Research: ownerless and stale site
    ground_truth.append({"rule_id": "R007", "target_id": "site-research", "note": "no owner, inactive > 180 days"})
    plant({"id": "it-research-prototype", "site_id": "site-research",
           "path": "/Research/Shared Documents/Prototype_X_design_spec.docx", "label_id": "lbl-confidential"},
          defects=["R002"], note="organization-wide link on confidential content")
    links.append({"id": "lnk-05", "target_id": "it-research-prototype", "scope": "organization"})
    plant({"id": "it-research-nda-results", "site_id": "site-research",
           "path": "/Research/Shared Documents/Partner_NDA_lab_results.pdf", "label_id": "lbl-highly-confidential",
           "unique_permissions": True},
          defects=["R004", "R005"], note="direct grant to a guest who has not signed in since April")
    grants += [{"principal_id": "grp-research", "target_id": "it-research-nda-results", "role": "edit"},
               {"principal_id": "g04", "target_id": "it-research-nda-results", "role": "read"}]
    plant({"id": "it-research-scratch", "site_id": "site-research",
           "path": "/Research/Shared Documents/scratch_notes.txt", "text_sample": "meeting notes, no figures"},
          defects=["R008"], note="no label, no site default, no SIT hint: sensitivity unknown")

    # HR
    plant({"id": "it-hr-salary-bands", "site_id": "site-hr",
           "path": "/HR/Shared Documents/Salary_bands_2027.xlsx", "label_id": "lbl-highly-confidential",
           "unique_permissions": True},
          defects=["R001", "R004"], note="EEEU added on one file")
    grants += [{"principal_id": "grp-hr", "target_id": "it-hr-salary-bands", "role": "edit"},
               {"principal_id": "eeeu", "target_id": "it-hr-salary-bands", "role": "read"}]
    plant({"id": "it-hr-master-export", "site_id": "site-hr",
           "path": "/HR/Shared Documents/Employee_master_export.csv", "label_id": "lbl-highly-confidential",
           "text_sample": f"Personnel no. 1043; Steuer-ID {valid_taxid}"},
          decoy_of=["R006"], note="Steuer-ID present but already labelled Highly Confidential")

    # inherited grants for items that keep inheritance are implicit (site grants);
    # mark unique-permission item grants as direct (no inheritedFrom)
    for g in grants:
        g.setdefault("inherited_from", None)

    tenant = {"tenant": TENANT, "as_of": AS_OF, "seed": seed, "sites": sites,
              "principals": principals, "items": items, "grants": grants, "links": links}
    label_export = {
        "source": "Purview sensitivity label export (synthetic)",
        "exported_at": LABELS_EXPORTED_AT,
        "labels": LABEL_CATALOGUE,
        "container_labels": [{"site_id": s["id"], "label_id": s["default_label_id"]}
                             for s in sites if s["default_label_id"]],
        "item_labels": [{"item_id": i["id"], "label_id": i["label_id"]} for i in items if i["label_id"]],
    }
    dept_of = {s["id"]: s["department"].lower().replace(" ", "_") for s in sites}
    tags_for = {"highly_confidential": lambda d: ["pii." + d, "not_fit_for_ai"],
                "confidential": lambda d: ["confidential." + d, "not_fit_for_ai"],
                "internal": lambda d: ["master." + d, "fit_for_ai"],
                "public": lambda d: ["public", "fit_for_ai"]}
    tier_of = {l["id"]: l["tier"] for l in LABEL_CATALOGUE}
    rows = [{"asset_id": s["id"], "field": "site", "classification": tags_for[tier_of[s["default_label_id"]]](dept_of[s["id"]]),
             "owner": f"Data Owner ({s['department']})", "steward": f"Data Steward ({s['department']})",
             "fit_for_ai": tier_of[s["default_label_id"]] in ("public", "internal"), "policy_version": "1.0.0"}
            for s in sites if s["default_label_id"]]
    rows += [{"asset_id": i["id"], "field": "*", "classification": tags_for[tier_of[i["label_id"]]](dept_of[i["site_id"]]),
              "owner": f"Data Owner ({dept_of[i['site_id']]})", "steward": f"Data Steward ({dept_of[i['site_id']]})",
              "fit_for_ai": tier_of[i["label_id"]] in ("public", "internal"), "policy_version": "1.0.0"}
             for i in items if i["label_id"]]
    dg_pack = {"pack_version": "1.0.0", "generated_at": "2026-11-27T05:00:00Z", "labels": rows}
    truth = {"tenant": TENANT, "seed": seed, "expected_findings": ground_truth, "decoys": decoys}
    return {"tenant.json": tenant, "labels-purview.json": label_export, "ground-truth.json": truth,
            "dg-label-pack.json": dg_pack}


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write(out_dir: str | Path, seed: int = DEFAULT_SEED) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, obj in generate(seed).items():
        p = out / name
        p.write_text(dumps(obj), encoding="utf-8")
        paths.append(p)
    return paths
