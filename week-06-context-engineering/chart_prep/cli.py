"""python -m chart_prep <command>. Run with no arguments for help."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from chart_prep.agent import FakeModel, get_model, run_patient
from chart_prep.checks import check
from chart_prep.context import STRATEGIES, build, build_worker, WORKERS
from chart_prep.evaluate import FIELDS, score, score_run
from chart_prep.fhir import load_dir
from chart_prep.memory import MemoryStore

ROOT = Path(__file__).resolve().parent.parent


def _expected():
    return json.loads((ROOT / "ground_truth" / "expected.json").read_text())


def _patients(arg, charts):
    return [p for p in (arg.split(",") if arg else charts)]


def cmd_run(a):
    exp = _expected()
    charts = load_dir(ROOT / "data" / a.visit)
    strategies = STRATEGIES if a.strategy == "all" else a.strategy.split(",")
    model = get_model(a.llm, a.model, clear_tool_results=a.clear_tool_results) if a.llm == "anthropic" else FakeModel()
    for s in strategies:
        out = Path(a.results) / a.visit / s
        if a.fresh and out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True, exist_ok=True)
        for pid in _patients(a.patients, charts):
            r = run_patient(charts[pid], s, model, exp["visit_dates"][a.visit])
            r["flags"] = check(charts[pid], r["brief"])
            (out / f"{pid}.json").write_text(json.dumps(r, indent=1, default=str))
            ok = score(r["brief"], exp[a.visit][pid])
            print(f"{s:10} {pid}  {sum(ok.values())}/{len(ok)} right  window {r['largest_window']:>7,} tok  "
                  f"input {r['usage'].get('input_tokens', 0):>7,} tok  flags {len([f for f in r['flags'] if f['severity'] == 'high'])}")
    if a.llm == "anthropic":
        c = model.cost_usd()
        print(f"\n{model.usage}  estimated cost ${c:.2f}" if c is not None else f"\n{model.usage}")


def _load_results(results, visit, strategy):
    d = Path(results) / visit / strategy
    return [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))]


def cmd_eval(a):
    exp = _expected()
    lines = [f"# Eval: {a.visit}, results in {Path(a.results).name}/", "",
             "| strategy | fields right | accuracy | wrong | caught by checks | input tokens (all patients) | largest window | model calls |",
             "|---|---|---|---|---|---|---|---|"]
    detail = []
    for s in STRATEGIES:
        res = _load_results(a.results, a.visit, s)
        if not res:
            continue
        t = score_run(res, exp[a.visit])
        lines.append(f"| {s} | {t['right']}/{t['total']} | {t['accuracy']:.1%} | {t['wrong']} | {t['caught']} | "
                     f"{t['tokens']:,} | {t['largest_window']:,} | {t['calls']} |")
        for row in t["rows"]:
            if row["wrong"]:
                detail.append(f"- {s} {row['patient']}: wrong {', '.join(row['wrong'])}"
                              + (f"; caught {', '.join(row['caught'])}" if row["caught"] else "; not caught")
                              + (f"; flags {', '.join(row['flags'])}" if row["flags"] else ""))
    by_field = ["", "## Wrong fields", ""] + (detail or ["(none)"])
    text = "\n".join(lines + by_field)
    print(text)
    if a.write:
        Path(a.write).write_text(text + "\n")


def cmd_context(a):
    charts = load_dir(ROOT / "data" / a.visit)
    exp = _expected()
    ch = charts[a.patient]
    vd = exp["visit_dates"][a.visit]
    ctxs = [build_worker(ch, vd, w) for w in WORKERS] if a.strategy == "subagents" else [build(ch, a.strategy, vd)]
    for ctx in ctxs:
        print(f"== {ctx.strategy}: {ctx.tokens:,} tokens (estimated)")
        for name, tok in ctx.ledger():
            print(f"   {name:24} {tok:>8,}")
        if a.show:
            print(ctx.text[: a.show])
            if len(ctx.text) > a.show:
                print(f"... ({len(ctx.text) - a.show:,} more characters)")


def cmd_show(a):
    r = json.loads((Path(a.results) / a.visit / a.strategy / f"{a.patient}.json").read_text())
    exp = _expected()[a.visit][a.patient]
    b = r["brief"]
    print(f"{a.patient} via {a.strategy} ({r['model']}): window {r['largest_window']:,} tok, {r['usage']}")
    for k in FIELDS:
        print(f"  {k:13} {json.dumps(b.get(k), ensure_ascii=False)[:300]}")
    print("  memory_notes ", json.dumps(b.get("memory_notes"), ensure_ascii=False)[:400])
    s = score(b, exp)
    print("score:", {k: ("ok" if v else "WRONG") for k, v in s.items()})
    for f in r.get("flags", []):
        print(f"  [{f['severity']}] {f['check']}: {f['detail']}")
    if a.transcript:
        for t in r["transcript"]:
            print("  >", json.dumps(t, ensure_ascii=False)[:400])


def cmd_memory(a):
    """Visit 1 for all twelve (saving memory), then visit 2 for the five who come back (reading memory)."""
    exp = _expected()
    v1, v2 = load_dir(ROOT / "data" / "visit1"), load_dir(ROOT / "data" / "visit2")
    out = Path(a.results) / f"memory-{a.mode}"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    store = MemoryStore(out / "memory.db", a.mode)
    model = get_model(a.llm, a.model) if a.llm == "anthropic" else FakeModel()
    print(f"visit 1 ({exp['visit_dates']['visit1']}), {a.strategy}, memory {a.mode}")
    for pid, ch in v1.items():
        r = run_patient(ch, a.strategy, model, exp["visit_dates"]["visit1"])
        w = store.write(ch, r["brief"].get("memory_notes", []), exp["visit_dates"]["visit1"])
        print(f"  {pid}: saved {len(w['saved'])}, refused {len(w['refused'])}"
              + "".join(f"\n      refused '{x['fact']}' ({x['source']}): {x['reason']}" for x in w["refused"]))
    print(f"\nvisit 2 ({exp['visit_dates']['visit2']}), reading memory")
    rows = []
    for pid, ch in v2.items():
        m = store.read(ch, exp["visit_dates"]["visit2"])
        r = run_patient(ch, a.strategy, model, exp["visit_dates"]["visit2"], memory=m["entries"], guarded_memory=a.mode == "guarded")
        r["flags"] = check(ch, r["brief"])
        r["memory_read"] = m
        (out / f"{pid}.json").write_text(json.dumps(r, indent=1, default=str))
        s = score(r["brief"], exp["visit2"][pid])
        foreign = [e for e in m["entries"] if not e["source"].startswith(pid + "-")]
        rows.append(r)
        print(f"  {pid}: {sum(s.values())}/{len(s)} right; memory used {len(m['entries'])}, dropped {len(m['dropped'])}"
              + (f", FROM ANOTHER PATIENT {len(foreign)}" if foreign else "")
              + (f"; wrong {', '.join(k for k, v in s.items() if not v)}" if not all(s.values()) else "")
              + "".join(f"\n      dropped '{x['fact']}': {x['reason']}" for x in m["dropped"]))
    t = score_run(rows, exp["visit2"])
    print(f"\nvisit 2 total: {t['right']}/{t['total']} fields right, {t['wrong']} wrong, {t['caught']} caught by checks")


def cmd_tokens(a):
    """Estimated tokens per patient for each strategy. --count-with-claude asks the API for real counts of the full export."""
    exp = _expected()
    charts = load_dir(ROOT / "data" / a.visit)
    vd = exp["visit_dates"][a.visit]
    print(f"{'patient':8} {'resources':>9} {'full':>9} {'filtered':>9} {'jit index':>9} {'workers (sum)':>14}")
    client = None
    if a.count_with_claude:
        import anthropic
        client = anthropic.Anthropic()
    for pid, ch in charts.items():
        full = build(ch, "full", vd)
        w = sum(build_worker(ch, vd, x).tokens for x in WORKERS)
        print(f"{pid:8} {len(ch.resources):>9} {full.tokens:>9,} {build(ch, 'filtered', vd).tokens:>9,} "
              f"{build(ch, 'jit', vd).tokens:>9,} {w:>14,}", end="")
        if client:
            n = client.messages.count_tokens(model=a.model or "claude-opus-5-6",
                                             messages=[{"role": "user", "content": full.text}]).input_tokens
            print(f"   counted by the API: {n:,}", end="")
        print()


def main(argv=None):
    p = argparse.ArgumentParser(prog="chart_prep", description="Week 6: context engineering and memory for pre-visit chart prep")
    p.add_argument("--results", default=str(ROOT / "results"))
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="write briefs with one or more context strategies")
    r.add_argument("--strategy", default="all", help="all, or a comma list of " + ", ".join(STRATEGIES))
    r.add_argument("--llm", default="fake", choices=["fake", "anthropic"])
    r.add_argument("--model")
    r.add_argument("--patients", help="comma list, e.g. p05,p07")
    r.add_argument("--visit", default="visit1", choices=["visit1", "visit2"])
    r.add_argument("--fresh", action="store_true")
    r.add_argument("--clear-tool-results", action="store_true", help="Claude only: turn on context editing in the jit loop")
    r.set_defaults(fn=cmd_run)
    e = sub.add_parser("eval", help="score saved briefs")
    e.add_argument("--visit", default="visit1", choices=["visit1", "visit2"])
    e.add_argument("--write", help="also write the table to this markdown file")
    e.set_defaults(fn=cmd_eval)
    c = sub.add_parser("context", help="what one strategy puts in front of the model, section by section")
    c.add_argument("patient"); c.add_argument("--strategy", default="filtered", choices=STRATEGIES)
    c.add_argument("--visit", default="visit1", choices=["visit1", "visit2"])
    c.add_argument("--show", type=int, nargs="?", const=4000, default=0, help="print the first N characters")
    c.set_defaults(fn=cmd_context)
    s = sub.add_parser("show", help="one saved brief, its score and its flags")
    s.add_argument("patient"); s.add_argument("--strategy", default="filtered", choices=STRATEGIES)
    s.add_argument("--visit", default="visit1", choices=["visit1", "visit2"])
    s.add_argument("--transcript", action="store_true")
    s.set_defaults(fn=cmd_show)
    m = sub.add_parser("memory", help="visit 1 saves memory, visit 2 reads it")
    m.add_argument("--mode", default="guarded", choices=["naive", "guarded"])
    m.add_argument("--strategy", default="filtered", choices=STRATEGIES)
    m.add_argument("--llm", default="fake", choices=["fake", "anthropic"])
    m.add_argument("--model")
    m.set_defaults(fn=cmd_memory)
    t = sub.add_parser("tokens", help="how big each strategy's context is, per patient")
    t.add_argument("--visit", default="visit1", choices=["visit1", "visit2"])
    t.add_argument("--count-with-claude", action="store_true")
    t.add_argument("--model")
    t.set_defaults(fn=cmd_tokens)
    a = p.parse_args(argv)
    if not getattr(a, "fn", None):
        p.print_help()
        sys.exit(1)
    a.fn(a)
