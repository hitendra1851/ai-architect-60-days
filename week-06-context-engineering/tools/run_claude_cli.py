"""Run the briefs with Claude through the signed-in `claude` CLI, for when there is no Console API key.

Same system prompt, contexts, tools, checks and scoring as `--llm anthropic`. What differs: the CLI adds a
little text of its own to each request, uses its own structured-output step instead of our strict submit tool,
and can't turn on context editing. Usage goes to the signed-in Claude account.

  python tools/run_claude_cli.py overhead
  python tools/run_claude_cli.py run filtered,jit,subagents
  python tools/run_claude_cli.py run full p01,p04,p05,p07
  python tools/run_claude_cli.py memory            # reuses the filtered visit 1 briefs
  python -m chart_prep --results results-claude eval

Finished briefs are kept and skipped on the next run. Delete a file to run it again.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from chart_prep.agent import SYSTEM_PROMPT, run_patient  # noqa: E402
from chart_prep.checks import check  # noqa: E402
from chart_prep.evaluate import score, score_run  # noqa: E402
from chart_prep.fhir import load_dir  # noqa: E402
from chart_prep.memory import MemoryStore  # noqa: E402
from chart_prep.schema import submit_tool  # noqa: E402
from chart_prep.tools import TOOL_DEFS, ChartTools  # noqa: E402

MODEL = os.environ.get("CHART_MODEL", "claude-opus-5-6")
EFFORT = os.environ.get("CHART_EFFORT", "medium")
OUT = ROOT / "results-claude"
WORKERS = int(os.environ.get("CHART_WORKERS", "3"))


def call_cli(prompt: str, schema: dict | None, mcp: dict | None = None) -> dict:
    cmd = ["claude", "-p", "--model", MODEL, "--effort", EFFORT, "--system-prompt", SYSTEM_PROMPT, "--tools", "",
           "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
           "--output-format", "json"]
    if schema:
        cmd += ["--json-schema", json.dumps(schema)]
    if mcp:
        cmd += ["--mcp-config", json.dumps(mcp), "--allowedTools", "mcp__chart"]
    with tempfile.TemporaryDirectory() as cwd:       # an empty folder, so no project files or CLAUDE.md are picked up
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", cwd=cwd, timeout=540)
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"is_error": True, "result": (p.stdout + p.stderr)[-500:]}


class CLIModel:
    """The same `ask` as ClaudeModel. One instance per patient, so usage never mixes between threads."""

    def __init__(self):
        self.name = MODEL + " (claude CLI)"
        self.usage = {"model_calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cost_usd": 0.0}
        self.served_by = set()

    def ask(self, user_text, fields, tools, transcript, task=""):
        schema = submit_tool(fields)["input_schema"]
        mcp, log = None, None
        if tools:
            fd, name = tempfile.mkstemp(suffix=".jsonl")
            os.close(fd)
            log = Path(name)
            mcp = {"mcpServers": {"chart": {"command": sys.executable, "args": [
                str(Path(__file__).resolve()), "serve", tools.chart.pid, tools.visit_date, str(log)]}}}
        out = call_cli((task + "\n\n" if task else "") + user_text, schema, mcp)
        if log:
            transcript += [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
            log.unlink()
        u = out.get("usage") or {}
        # input_tokens here = everything the model read, cached or not
        self.usage["input_tokens"] += sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        self.usage["cache_read_input_tokens"] += u.get("cache_read_input_tokens", 0) or 0
        self.usage["output_tokens"] += u.get("output_tokens", 0) or 0
        self.usage["model_calls"] += out.get("num_turns", 1)
        self.usage["cost_usd"] += out.get("total_cost_usd", 0) or 0
        self.served_by |= set(out.get("modelUsage") or {})
        if out.get("is_error") or not out.get("structured_output"):
            return {"error": str(out.get("result") or out.get("subtype"))[:400]}
        return out["structured_output"]


def serve(pid, visit_date, log):
    """The six chart tools as a minimal stdio MCP server for one patient, logging every call."""
    visit = "visit1" if visit_date.startswith("2026") else "visit2"
    tools = ChartTools(load_dir(ROOT / "data" / visit)[pid], visit_date)
    for raw in sys.stdin:
        m = json.loads(raw)
        if "id" not in m:
            continue
        method, params = m.get("method"), m.get("params") or {}
        if method == "initialize":
            res = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "chart", "version": "1"}}
        elif method == "tools/list":
            res = {"tools": [{"name": t["name"], "description": t["description"], "inputSchema": t["input_schema"]} for t in TOOL_DEFS]}
        elif method == "tools/call":
            out = tools.call(params["name"], params.get("arguments") or {})
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"tool": params["name"], "args": params.get("arguments") or {}, "result": out}) + "\n")
            res = {"content": [{"type": "text", "text": json.dumps(out)}], "isError": "error" in out}
        else:
            res = {}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}), flush=True)


def one(chart, strategy, vd, path, memory=None, guarded=True, extra=None):
    if path.exists():
        return json.loads(path.read_text())
    model = CLIModel()
    r = run_patient(chart, strategy, model, vd, memory=memory, guarded_memory=guarded)
    r["flags"] = check(chart, r["brief"])
    r["served_by"] = sorted(model.served_by)
    r.update(extra or {})
    if "error" not in r["brief"]:                    # a failed call is reported, not saved as a wrong brief
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(r, indent=1, default=str))
    return r


def report(label, r, exp):
    s, u = score(r["brief"], exp), r["usage"]
    wrong = [k for k, v in s.items() if not v]
    print(f"{label:16} {r['patient']}  {sum(s.values())}/8  in {u['input_tokens']:>8,}  out {u['output_tokens']:>6,}  calls {u['model_calls']}  "
          f"${u['cost_usd']:.3f}" + (f"  WRONG {wrong}" if wrong else "")
          + (f"  ERROR {r['brief']['error']}" if "error" in r["brief"] else ""), flush=True)


def main():
    exp = json.loads((ROOT / "ground_truth" / "expected.json").read_text())
    cmd = sys.argv[1]
    if cmd == "serve":
        return serve(*sys.argv[2:5])
    if cmd == "overhead":
        o = call_cli("Reply with the word ok.", None)
        return print(json.dumps({k: o.get(k) for k in ("usage", "num_turns", "total_cost_usd", "result", "is_error")}, indent=1))
    if cmd == "run":
        charts, vd = load_dir(ROOT / "data" / "visit1"), exp["visit_dates"]["visit1"]
        pids = sys.argv[3].split(",") if len(sys.argv) > 3 else list(charts)
        jobs = [(s, p) for s in sys.argv[2].split(",") for p in pids]
        with ThreadPoolExecutor(WORKERS) as ex:
            list(ex.map(lambda j: report(j[0], one(charts[j[1]], j[0], vd, OUT / "visit1" / j[0] / f"{j[1]}.json"), exp["visit1"][j[1]]), jobs))
    if cmd == "memory":
        v1, v2 = load_dir(ROOT / "data" / "visit1"), load_dir(ROOT / "data" / "visit2")
        d1, d2 = exp["visit_dates"]["visit1"], exp["visit_dates"]["visit2"]
        for mode in ("naive", "guarded"):
            out = OUT / f"memory-{mode}"
            out.mkdir(parents=True, exist_ok=True)
            (out / "memory.db").unlink(missing_ok=True)
            store = MemoryStore(out / "memory.db", mode)
            log = []
            for pid, ch in v1.items():
                notes = json.loads((OUT / "visit1" / "filtered" / f"{pid}.json").read_text())["brief"]["memory_notes"]
                log.append({"patient": pid, **store.write(ch, notes, d1)})
            store.db.commit()
            reads = {pid: store.read(ch, d2) for pid, ch in v2.items()}
            (out / "writes.log.json").write_text(json.dumps({"writes": log, "reads": reads}, indent=1))
            for w in log:
                for x in w["refused"]:
                    print(f"{mode} refused {w['patient']}: {x['fact']} ({x['reason']})")
            for pid, m in reads.items():
                foreign = [e for e in m["entries"] if not e["source"].startswith(pid + "-")]
                print(f"{mode} {pid}: shown {len(m['entries'])}, from another patient {len(foreign)}, dropped {[(x['fact'], x['reason']) for x in m['dropped']]}")
            with ThreadPoolExecutor(WORKERS) as ex:
                rows = list(ex.map(lambda p: one(v2[p], "filtered", d2, out / f"{p}.json", reads[p]["entries"], mode == "guarded",
                                                 {"memory_read": reads[p]}), v2))
            for r in rows:
                report("memory " + mode, r, exp["visit2"][r["patient"]])
            t = score_run(rows, exp["visit2"])
            print(f"{mode} visit 2: {t['right']}/{t['total']} right, {t['caught']} of {t['wrong']} wrong caught by checks")


if __name__ == "__main__":
    main()
