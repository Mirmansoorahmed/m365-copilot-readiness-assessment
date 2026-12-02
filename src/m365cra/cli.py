"""m365cra command line. Read-only: nothing here changes a permission."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from m365cra.collector.errors import AdapterUnavailable


def _adapter(args):
    if args.source == "fixtures":
        from m365cra.collector.fixtures import FixtureAdapter
        return FixtureAdapter(path=args.fixtures, throttle_sites=args.simulate_throttle or ())
    if args.source == "graph":
        from m365cra.collector.graph import load_graph_adapter   # raises AdapterUnavailable if extra missing
        if not args.graph_config:
            raise AdapterUnavailable("--source graph needs --graph-config (tenant, client id, certificate, site ids)")
        return load_graph_adapter(args.graph_config, graph_extract=args.label_source == "graph-extract")
    raise SystemExit(f"unknown source {args.source}")


def cmd_assess(args) -> int:
    from m365cra.collector.fixtures import default_fixture_dir
    from m365cra.pipeline import Options, run
    if args.source == "fixtures" and not args.fixtures:
        args.fixtures = str(default_fixture_dir(Path(args.out) / "fixtures"))
    adapter = _adapter(args)
    labels = args.labels
    if labels is None and args.source == "fixtures" and not args.label_pack:
        labels = Path(args.fixtures) / "labels-purview.json"
    opts = Options(out=Path(args.out), adapter=adapter, labels_path=Path(labels) if labels else None,
                   label_pack=Path(args.label_pack) if args.label_pack else None, label_source=args.label_source,
                   ruleset=args.rule_set, approvals=args.approvals, exceptions=args.exceptions,
                   whatif=not args.no_what_if, run_id=args.run_id,
                   servicenow_available=not args.servicenow_down, siem_available=not args.siem_down,
                   pseudonymise=not args.show_names,
                   checkpoint=Path(args.checkpoint) if args.checkpoint else None,
                   state_dir=Path(args.state_dir) if args.state_dir else None)
    s = run(opts)
    print_summary(s, Path(args.out))
    return 0


def print_summary(s, out: Path):
    m = s["meta"]
    print(f"run {m['run_id']}  rule-set {m['ruleset']}  git {m['git_sha']}  source {m['source']}")
    print(f"scan: {'PARTIAL' if s['partial_scan'] else 'complete'}   label import: {s['label_status']}   "
          f"sites read {len(s['collector']['read'])}, from checkpoint {len(s['collector']['from_checkpoint'])}")
    print("site decisions:")
    for name, d in s["sites"].items():
        print(f"  {name:<14} {d}")
    print("waves: " + ", ".join(f"wave {w} {d}" for w, d in s["waves"].items()))
    f = s["findings"]
    print(f"findings: {f['high']} high, {f['medium']} medium, {f['low']} low"
          + (f" ({s['suppressed']} suppressed by exception)" if s["suppressed"] else ""))
    print("plan: " + ", ".join(f"{k} {v}" for k, v in sorted(s["plan_states"].items())))
    for r in s["refused_decisions"]:
        print(f"  refused: {r}")
    sn = s["servicenow"]
    print(f"servicenow: {sn['records']} change requests, {sn['tasks']} tasks -> "
          f"{'hand-off folder' if sn['delivered'] else 'QUEUED locally (plan not advanced)'}"
          f"; exported {len(sn['advanced'])}"
          + (f"; cleared {len(sn['cleared_from_queue'])} stale queued files" if sn.get("cleared_from_queue") else ""))
    sm = s["siem"]
    print(f"siem: {sm['events']} events -> " + ("delivered" + (f" (+{sm['flushed_from_buffer']} from buffer)"
          if sm.get("flushed_from_buffer") else "") if sm["delivered"] else
          f"BUFFERED locally ({sm['buffered_total']} waiting)"))
    if s["what_if"]:
        w = s["what_if"]
        print(f"what-if (in memory): high findings {w['high_before']} -> {w['high_after']}; "
              + ", ".join(f"{k.removeprefix('site-')} {v}" for k, v in w["after"].items()))
    print(f"report: {out / 'readiness-report.md'}")


def cmd_fixtures(args) -> int:
    from m365cra.fixtures.generator import write
    for p in write(args.out, args.seed):
        print(p)
    return 0


def cmd_eval(args) -> int:
    from m365cra.evaluate import evaluate
    res = evaluate(args.fixtures)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(res, indent=2) + "\n")
    print(f"{'rule':<6}{'expected':>9}{'found':>7}{'tp':>5}{'precision':>11}{'recall':>8}")
    for rid, r in res["per_rule"].items():
        print(f"{rid:<6}{r['expected']:>9}{r['found']:>7}{r['tp']:>5}{r['precision']:>11.2f}{r['recall']:>8.2f}")
    t = res["total"]
    print(f"{'all':<6}{t['expected']:>9}{t['found']:>7}{t['tp']:>5}{t['precision']:>11.2f}{t['recall']:>8.2f}")
    print(f"decoys that fired: {len(res['decoys_fired'])} of {res['decoys']}")
    return 0


def cmd_verify_audit(args) -> int:
    from m365cra.audit import verify_chain
    ok, n, _ = verify_chain(args.path)
    print(f"audit chain {'OK' if ok else 'BROKEN at line'} {n}")
    return 0 if ok else 1


def build_parser():
    p = argparse.ArgumentParser(prog="m365cra", description="Read-only M365 Copilot readiness assessment")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("assess", help="run the assessment")
    a.add_argument("--source", choices=["fixtures", "graph"], default="fixtures")
    a.add_argument("--fixtures", help="fixture folder (default: the committed Northwind tenant)")
    a.add_argument("--graph-config", help="YAML with tenant_id, client_id, certificate path/thumbprint, site_ids")
    a.add_argument("--labels", help="Purview label export (JSON)")
    a.add_argument("--label-pack", help="DG label-pack.json instead of the Purview export")
    a.add_argument("--label-source", choices=["import", "graph-extract"], default="import")
    a.add_argument("--rule-set", default="northwind-v1")
    a.add_argument("--approvals", help="YAML with the approver roster and recorded decisions")
    a.add_argument("--exceptions", help="YAML exception register (owner, reason, expiry)")
    a.add_argument("--no-what-if", action="store_true")
    a.add_argument("--run-id")
    a.add_argument("--out", default="out/latest")
    a.add_argument("--checkpoint", help="collector checkpoint file (default: <out>/checkpoint.json)")
    a.add_argument("--state-dir", help="queue and SIEM buffer folder (default: <out>/state)")
    a.add_argument("--simulate-throttle", nargs="*", metavar="SITE_ID", help="fixtures only")
    a.add_argument("--servicenow-down", action="store_true", help="simulate the ServiceNow hand-off being down")
    a.add_argument("--siem-down", action="store_true", help="simulate SIEM ingest being down")
    a.add_argument("--show-names", action="store_true", help="turn pseudonymisation off (not recommended)")
    a.set_defaults(fn=cmd_assess)
    f = sub.add_parser("fixtures", help="(re)generate the synthetic tenant")
    f.add_argument("--seed", type=int, default=7)
    f.add_argument("--out", default="fixtures/northwind")
    f.set_defaults(fn=cmd_fixtures)
    e = sub.add_parser("eval", help="precision / recall of the rules against the planted ground truth")
    e.add_argument("--fixtures")
    e.add_argument("--out")
    e.set_defaults(fn=cmd_eval)
    v = sub.add_parser("verify-audit", help="verify the hash chain of an audit log")
    v.add_argument("path")
    v.set_defaults(fn=cmd_verify_audit)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except AdapterUnavailable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
