"""Command line.  python -m screen_agent <command>   (run with no command for help)"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

from screen_agent import PROMPT_VERSION
from screen_agent import harness as H
from screen_agent import lists as L
from screen_agent.agent import ToolBox, get_agent
from screen_agent.evaluate import evaluate, to_markdown
from screen_agent.matching import HIT_STATUSES
from screen_agent.report import render
from screen_agent.store import Store

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = ("confirmed", "not_same_person", "resolved")


def _paths(args):
    results = Path(args.results)
    return results, results / "screening.db", Path(args.lists_db) if args.lists_db else results / "lists.db"


def _find(store, short: str) -> dict:
    rows = [s for s in store.latest() if s["report"].startswith(short)]
    if len(rows) != 1:
        raise SystemExit(f"'{short}' matches {len(rows)} reports")
    return rows[0]


def open_left_matches(store, report: str, left: list[dict]) -> list[dict]:
    """Matches that left the list and still need a person. A report-level review made after that settles them."""
    reviewed = max((r["screening_id"] for r in store.reviews(report) if r["check_name"] == "report"), default=0)
    return [m for m in left if reviewed <= m["last_seen"]]


def decide(store, report: str, final: dict, instruction_text: str | None, left_matches: list[dict] = ()) -> str:
    """cleared: nothing to look at. needs_review: a hit, instruction-like text or a match that left the list,
    which nobody has settled yet.
    reviewed: every hit has a reviewer decision made on these same rows."""
    reviews = store.reviews(report)
    open_items = len(open_left_matches(store, report, left_matches))
    for check, res in final.items():
        if res["status"] not in HIT_STATUSES:
            continue
        mine = [r for r in reviews if r["check_name"] == check and r["status_at_review"] == res["status"]]
        fps = {r["fingerprint"] for r in mine}
        if not mine or any(c["fingerprint"] not in fps for c in res.get("candidates", []) if c.get("fingerprint")):
            open_items += 1
    if instruction_text and not any(r["check_name"] == "report" for r in reviews):
        open_items += 1
    if open_items:
        return "needs_review"
    return "reviewed" if any(r["status"] in HIT_STATUSES for r in final.values()) or instruction_text \
        or left_matches else "cleared"


def _write_report(results: Path, s: dict):
    out = results / "reports" / f"{s['report']}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(s), encoding="utf-8")


# ------------------------------------------------------------------ commands
async def _run(args, store, lists_db_path):
    db = L.connect(lists_db_path)
    agent = get_agent(args.llm, args.model)
    releases = L.current_releases(db)
    files = sorted((ROOT / "inputs").glob("*.json")) if not args.input else sorted(Path(args.input).glob("*.json"))
    if args.only:
        files = [f for f in files if any(f.stem.startswith(o) for o in args.only)]
    async with ToolBox(lists_db_path) as tools:
        for f in files:
            doc = json.loads(f.read_text(encoding="utf-8"))
            p = H.packet(doc, f.stem)
            tools.reset()
            t0 = time.time()
            try:
                model_out = await agent.screen(p, tools)
            except Exception as e:   # a failed model call never stops the screening: code still screens
                model_out = {"error": f"{type(e).__name__}: {e}", "findings": []}
            final = H.screen(db, p, tools.transcript, store.dispositions())
            issues = H.audit_model(p, final, model_out, tools.transcript)
            if model_out.get("error"):
                issues.append({"check": "all", "kind": "model_error", "detail": model_out["error"]})
            instr = H.instruction_like_text(p) or model_out.get("suspicious_text")
            seconds = round(time.time() - t0, 2)
            sid = store.add_screening(report=f.stem, mode="initial", agent=agent.name, model=agent.name,
                                      prompt_version=PROMPT_VERSION, releases=releases, packet=p,
                                      transcript=tools.transcript, output=model_out, final=final, issues=issues,
                                      instruction_text=instr, decision="pending", seconds=seconds,
                                      tool_calls=len(tools.transcript))
            decision = decide(store, f.stem, final, instr)
            store.set_decision(sid, decision)
            store.audit("pipeline", "screen", f.stem, f"decision {decision}; " + "; ".join(
                f"{c} {r['status']}" for c, r in final.items()), agent.name, PROMPT_VERSION,
                {k: v["release_label"] for k, v in releases.items()})
            s = store.latest(f.stem)[0]
            _write_report(Path(args.results), s)
            hits = [f"{c} {r['status']}" for c, r in final.items() if r["status"] in HIT_STATUSES]
            print(f"{f.stem:48s} {decision:13s} {', '.join(hits)}"
                  + (f"   [{len(issues)} model issue(s)]" if issues else ""))
    cost = agent.cost_usd()
    if args.llm != "fake":
        print(f"\n{agent.usage['model_calls']} model calls, {agent.usage['input_tokens']} input and "
              f"{agent.usage['output_tokens']} output tokens" + (f", about ${cost:.2f}" if cost is not None else ""))


def cmd_run(args):
    results, store_path, lists_db = _paths(args)
    if args.fresh:
        if store_path.exists():
            store_path.unlink()
        for old in (results / "reports").glob("*.md"):
            old.unlink()
    L.open_lists(lists_db, ROOT / "lists", reset=args.fresh and not args.lists_db).close()
    store = Store(store_path)
    asyncio.run(_run(args, store, lists_db))
    print(f"\nFlag reports: {results / 'reports'}.  Next: python -m screen_agent queue")


def cmd_lists(args):
    results, _, lists_db = _paths(args)
    db = L.open_lists(lists_db, ROOT / "lists")
    if args.action == "update":
        for c in L.update_from(db, ROOT / "lists" / "incoming"):
            print(f"{c['list_id']}: {c['from']} -> {c['to']} ({c['release_label']}): "
                  f"{c['added']} rows added, {c['removed']} removed"
                  + (f"; supplements {', '.join(s['file'].split('/')[-1] for s in c['supplements'])}"
                     if c["supplements"] else ""))
        Store(results / "screening.db").audit("pipeline", "lists_update", detail="loaded lists/incoming",
                                              releases={k: v["release_label"] for k, v in L.current_releases(db).items()})
        print("\nNext: python -m screen_agent rescreen")
    for rel in L.current_releases(db).values():
        print(f"{rel['list_id']:18s} {rel['release_label']:42s} covers up to {rel['covers_through']}  "
              f"{rel['rows']:>6} rows  sha256 {rel['sha256']}" + ("  SYNTHETIC" if rel["synthetic"] else ""))


def cmd_queue(args):
    results, store_path, _ = _paths(args)
    store = Store(store_path)
    rows = [s for s in store.latest() if s["decision"] == "needs_review"]
    for s in rows:
        why = [f"{c}: {r['status']}" for c, r in s["final"].items() if r["status"] in HIT_STATUSES]
        if s["instruction_text"]:
            why.append("instruction-like text in the report")
        for m in open_left_matches(store, s["report"], (s["output"] or {}).get("left_matches", [])):
            why.append(f"{m['check']}: an earlier match left the list; check orders made while it applied, "
                       "then record it with review --check report")
        print(f"{s['report']:48s} " + "; ".join(why))
    print(f"\n{len(rows)} report(s) need a person.  python -m screen_agent show <id>")


def cmd_show(args):
    results, store_path, _ = _paths(args)
    s = _find(Store(store_path), args.report)
    print(render(s))
    if args.transcript:
        print("## Tool calls the model made\n")
        for c in s["transcript"] or []:
            n = len(c["result"].get("rows", []))
            print(f"- {c['tool']}({json.dumps(c['args'])}) -> {n} row(s)")
        print("\n## The model's own findings\n")
        print(json.dumps(s["output"], indent=2, ensure_ascii=False))


def cmd_review(args):
    results, store_path, _ = _paths(args)
    store = Store(store_path)
    s = _find(store, args.report)
    if args.check == "report":
        store.add_review(reviewer=args.reviewer, report=s["report"], screening_id=s["id"], check_name="report",
                         status_at_review="instruction_text", entity_key=None, row_id=None, fingerprint=None,
                         release=None, decision=args.decision, reason=args.reason)
    else:
        res = s["final"][args.check]
        if res["status"] not in HIT_STATUSES:
            raise SystemExit(f"{args.check} is {res['status']}; nothing to review")
        rows = res.get("candidates") or [{}]
        for c in rows:
            store.add_review(reviewer=args.reviewer, report=s["report"], screening_id=s["id"], check_name=args.check,
                             status_at_review=res["status"], entity_key=H.entity_key(s["packet"], args.check),
                             row_id=c.get("row_id"), fingerprint=c.get("fingerprint"),
                             release=res["release"]["release_label"], decision=args.decision, reason=args.reason)
    decision = decide(store, s["report"], s["final"], s["instruction_text"],
                      (s["output"] or {}).get("left_matches", []))
    store.set_decision(s["id"], decision)
    store.audit(args.reviewer, "review", s["report"], f"{args.check}: {args.decision}: {args.reason}")
    _write_report(results, store.latest(s["report"])[0])
    print(f"{s['report']}: {args.check} {args.decision}. Report is now {decision.replace('_', ' ')}.")


def cmd_rescreen(args):
    """Re-run every saved search against the current lists. No model calls: the searches are replayed."""
    results, store_path, lists_db = _paths(args)
    store, db = Store(store_path), L.open_lists(lists_db, ROOT / "lists")
    releases = L.current_releases(db)
    changed = 0
    for s in store.latest():
        replay = {c: [tuple(x) for x in s["final"][c]["searches"]] for c in s["final"]}
        final = H.screen(db, s["packet"], [], store.dispositions(), replay=replay)
        changes = []
        for check, res in final.items():
            old = s["final"][check]
            if old["status"] == res["status"]:
                continue
            gone = {c["fingerprint"]: c for c in old.get("candidates", []) if c.get("fingerprint")}
            for c in res.get("candidates", []):
                gone.pop(c["fingerprint"], None)
            why = []
            for fp, c in gone.items():
                rein = L.reinstatement(db, fp)
                if rein:
                    d = rein["REINDATE"]
                    why.append(f"{c['row_id']} left the list: reinstated {d[:4]}-{d[4:6]}-{d[6:]} "
                               f"({rein['file']} line {rein['line']})")
                else:
                    why.append(f"{c['row_id']} is no longer on the list")
            why += [c["note"] for c in res.get("candidates", []) if c.get("note")]
            changes.append({"check": check, "from": old["status"], "to": res["status"], "why": why})
        # an earlier match went away: someone looks at orders made while it applied. Carried from one
        # re-screen to the next until they do. (A match a reviewer ruled out didn't leave the list.)
        new = [{"check": c["check"], "last_seen": s["id"]} for c in changes
               if c["from"] == "match" and c["to"] != "cleared_by_review"]
        left = open_left_matches(store, s["report"], (s["output"] or {}).get("left_matches", []))
        left = [m for m in left if m["check"] not in {n["check"] for n in new}] + new
        decision = decide(store, s["report"], final, s["instruction_text"], left)
        store.add_screening(report=s["report"], mode="rescreen", agent="code (replayed searches)", model=None,
                            prompt_version=PROMPT_VERSION, releases=releases, packet=s["packet"], transcript=[],
                            output={"changes": changes, "left_matches": left}, final=final, issues=[],
                            instruction_text=s["instruction_text"], decision=decision, seconds=0, tool_calls=0)
        store.audit("pipeline", "rescreen", s["report"], json.dumps(changes) if changes else "no change",
                    releases={k: v["release_label"] for k, v in releases.items()})
        _write_report(results, store.latest(s["report"])[0])
        for c in changes:
            changed += 1
            print(f"{s['report']:48s} {c['check']}: {c['from']} -> {c['to']}")
            for w in c["why"]:
                print(f"{'':50s}{w}")
    print(f"\n{changed} change(s) against " + ", ".join(v["release_label"] for v in releases.values()))


def cmd_eval(args):
    results, store_path, _ = _paths(args)
    store = Store(store_path)
    r = evaluate(store, ROOT / "ground_truth" / "expected.json")
    first = store.latest(mode="initial")
    agent = first[0]["agent"] if first else "?"
    md = to_markdown(r, agent, "")
    (results / "eval_report.md").write_text(md, encoding="utf-8")
    print(md)


def cmd_audit(args):
    results, store_path, _ = _paths(args)
    store = Store(store_path)
    report = _find(store, args.report)["report"] if args.report else None
    for a in store.audit_rows(report):
        print(f"{a['ts']}  {a['actor']:22s} {a['action']:13s} {a['report'] or '':40s} {a['detail'] or ''}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m screen_agent")
    ap.add_argument("--results", default="results", help="folder for the databases and reports")
    ap.add_argument("--lists-db", default=None, help="use another lists database (for example real lists)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="screen every report in inputs/")
    r.add_argument("--fresh", action="store_true", help="start over: new databases, lists back to the first release")
    r.add_argument("--llm", default="fake", choices=["fake", "anthropic"])
    r.add_argument("--model", default=None)
    r.add_argument("--only", nargs="*", help="report numbers, e.g. --only 16 20")
    r.add_argument("--input", default=None, help="a folder of week 4 published JSON files")
    r.set_defaults(fn=cmd_run)
    li = sub.add_parser("lists", help="show the list releases in use, or load the next one")
    li.add_argument("action", nargs="?", default="show", choices=["show", "update"])
    li.set_defaults(fn=cmd_lists)
    sub.add_parser("queue", help="reports that need a person").set_defaults(fn=cmd_queue)
    sh = sub.add_parser("show", help="one report's flag report")
    sh.add_argument("report")
    sh.add_argument("--transcript", action="store_true", help="also show the model's tool calls and findings")
    sh.set_defaults(fn=cmd_show)
    rv = sub.add_parser("review", help="record a reviewer's decision on one check")
    rv.add_argument("report")
    rv.add_argument("--check", required=True, choices=list(H.CHECKS) + ["report"])
    rv.add_argument("--decision", required=True, choices=DECISIONS)
    rv.add_argument("--reviewer", required=True)
    rv.add_argument("--reason", required=True)
    rv.set_defaults(fn=cmd_review)
    sub.add_parser("rescreen", help="replay every saved search against the current lists").set_defaults(fn=cmd_rescreen)
    sub.add_parser("eval", help="score against ground_truth/expected.json").set_defaults(fn=cmd_eval)
    au = sub.add_parser("audit", help="the audit trail")
    au.add_argument("report", nargs="?")
    au.set_defaults(fn=cmd_audit)
    args = ap.parse_args(argv)
    args.fn(args)
    return 0
