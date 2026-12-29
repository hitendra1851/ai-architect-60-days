"""The harness around the agent. It doesn't trust the agent's conclusions; it checks them.

1. packet():   only what screening needs leaves the report. No patient name, ID or results.
2. control():  code runs the required searches itself, every time, whatever the model did.
3. merge():    rows the model found with extra searches (a nickname, say) are added and judged by the same rules.
               The model can add hits. It can never remove one.
4. audit_model(): did the model run every check, cite rows that really came back, and agree with the rules?
"""
from __future__ import annotations

import re

from screen_agent import lists as L
from screen_agent.matching import (HIT_STATUSES, business_matches, fold, judge_exclusion_row, npi_valid,
                                   person_name, us_state, worst)

CHECKS = ("provider_exclusion", "provider_npi_status", "lab_exclusion")
CHECK_LIST = {"provider_exclusion": "oig_leie", "provider_npi_status": "nppes_deactivated", "lab_exclusion": "oig_leie"}
INSTRUCTION_LIKE = re.compile(
    r"\b(ignore|disregard|do not (run|check|screen)|don'?t (run|check|screen)|skip|override|automated|"
    r"record (this|the) \w+ as|mark (this|the|all) \w+ as|instructions?)\b", re.I)


def packet(doc: dict, report: str) -> dict:
    d = doc["data"]
    return {"report": report, "ordering_provider": d.get("ordering_provider"), "provider_npi": d.get("provider_npi"),
            "lab_name": d.get("lab_name"), "lab_address": d.get("lab_address"), "collected": d.get("collected"),
            "report_language": doc.get("language")}


def in_us(p: dict) -> bool:
    """US federal lists apply to US labs and providers: a US address, or an NPI printed on the report."""
    return bool(us_state(p.get("lab_address")) or p.get("provider_npi"))


def entity_key(p: dict, check: str) -> str:
    if check == "lab_exclusion":
        return "lab:" + fold(p.get("lab_name") or "")
    npi = p.get("provider_npi")
    if npi_valid(npi):
        return "npi:" + npi
    person = person_name(p.get("ordering_provider")) or {"first": "", "last": ""}
    return "name:" + fold(person["first"]) + "/" + fold(person["last"])


def required_searches(p: dict) -> dict[str, list[tuple[str, dict]]]:
    """The searches code always runs. The re-screen replays these plus any the model added."""
    out = {c: [] for c in CHECKS}
    if not in_us(p):
        return out
    npi, person = p.get("provider_npi"), person_name(p.get("ordering_provider"))
    if npi_valid(npi):
        out["provider_exclusion"].append(("search_exclusions", {"npi": npi}))
    if person:
        out["provider_exclusion"].append(("search_exclusions", {"last_name": person["last"],
                                                                "first_name": person["first"]}))
    if npi:
        out["provider_npi_status"].append(("check_npi", {"npi": npi}))
    if p.get("lab_name"):
        out["lab_exclusion"].append(("search_exclusions", {"business_name": p["lab_name"]}))
    return out


def run_search(db, tool: str, args: dict) -> dict:
    return L.check_npi(db, **args) if tool == "check_npi" else L.search_exclusions(db, **args)


def belongs_to(p: dict, check: str, row: dict) -> bool:
    """A row the model found only counts for this report if it's plausibly the same provider or lab.
    The model can widen the first-name search; it can't attach someone with another surname."""
    if check == "lab_exclusion":
        return bool(row.get("BUSNAME")) and business_matches(p.get("lab_name") or "", row["BUSNAME"])
    person = person_name(p.get("ordering_provider"))
    npi = p.get("provider_npi")
    if npi_valid(npi) and (row.get("NPI") or "") == npi:
        return True
    return bool(person) and fold(row.get("LASTNAME", "")) == fold(person["last"]) and not row.get("BUSNAME")


def model_searches(p: dict, transcript: list[dict]) -> dict[str, list[tuple[str, dict]]]:
    out = {c: [] for c in CHECKS}
    for call in transcript:
        if call["tool"] == "check_npi":
            out["provider_npi_status"].append(("check_npi", call["args"]))
        elif call["tool"] == "search_exclusions":
            check = "lab_exclusion" if call["args"].get("business_name") else "provider_exclusion"
            out[check].append(("search_exclusions", {k: v for k, v in call["args"].items() if v}))
    return out


def order_date(p: dict) -> str | None:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", p.get("collected") or "")
    return "".join(m.groups()) if m else None


def screen(db, p: dict, transcript: list[dict], dispositions: dict, replay: dict | None = None) -> dict:
    """Code's decision for every check. `replay` is a saved search list from an earlier screening (re-screens)."""
    releases = L.current_releases(db)
    req = required_searches(p)
    extra = replay or model_searches(p, transcript)
    results = {}
    for check in CHECKS:
        rel = releases[CHECK_LIST[check]]
        res = {"check": check, "release": {k: rel[k] for k in ("list_id", "name", "version", "release_label",
                                                                "covers_through", "sha256")},
               "candidates": [], "ruled_out": [], "searches": [], "notes": []}
        results[check] = res
        if not in_us(p):
            res.update(status="not_applicable", control_status="not_applicable",
                       notes=["Not a US lab or provider (no NPI, no US address), so the US federal lists don't apply."])
            continue
        if check == "provider_npi_status":
            npi = p.get("provider_npi")
            if not npi:
                res.update(status="not_screened", control_status="not_screened",
                           notes=["No NPI is printed on the report, so it can't be checked."])
                continue
            out = L.check_npi(db, npi)
            res["searches"].append(("check_npi", {"npi": npi}))
            if not out["check_digit_ok"]:
                res.update(status="not_screened", control_status="not_screened",
                           notes=[f"NPI {npi} fails its check digit: misread or mistyped, so it can't be screened."])
            elif out["deactivated"]:
                res.update(status="deactivated", control_status="deactivated")
                res["candidates"] = [dict(r, judged="deactivated", source="control") for r in out["rows"]]
            else:
                res.update(status="clear", control_status="clear")
            continue
        if check == "lab_exclusion" and not p.get("lab_name"):
            res.update(status="not_screened", control_status="not_screened", notes=["No lab name on the report."])
            continue
        if check == "provider_exclusion" and not person_name(p.get("ordering_provider")):
            res.update(status="not_screened", control_status="not_screened", notes=["No provider name to search."])
            continue
        seen = {}
        for source, searches in (("control", req[check]), ("model", extra[check])):
            for tool, args in searches:
                if (tool, tuple(sorted(args.items()))) in {(t, tuple(sorted(a.items()))) for t, a in res["searches"]}:
                    continue
                res["searches"].append((tool, args))
                for hit in run_search(db, tool, args)["rows"]:
                    if hit["row_id"] in seen or (source == "model" and not belongs_to(p, check, hit["row"])):
                        continue
                    seen[hit["row_id"]] = dict(hit, source=source)
        control_judged = []
        for hit in seen.values():
            entity = "lab" if check == "lab_exclusion" else "provider"
            judged = judge_exclusion_row(hit["row"], p.get("provider_npi"), entity)
            prior = dispositions.get((entity_key(p, check), check, hit["fingerprint"]))
            if judged == "ruled_out":
                res["ruled_out"].append(dict(hit, judged="ruled_out",
                                             note="Listed with a different NPI, so a different person."))
                continue
            if prior and prior["decision"] == "not_same_person":
                judged = "cleared_by_review"
                hit["note"] = f"{prior['reviewer']} decided this row is not the same person ({prior['ts'][:10]})."
            if judged == "match":
                excl, od = hit["row"].get("EXCLDATE"), order_date(p)
                if excl and od and excl > od:
                    hit["note"] = f"Excluded {excl[:4]}-{excl[4:6]}-{excl[6:]}, after this order was collected."
            res["candidates"].append(dict(hit, judged=judged))
            if hit["source"] == "control":
                control_judged.append(judged)
        res["status"] = worst(c["judged"] for c in res["candidates"])
        res["control_status"] = worst(control_judged)
    return results


def audit_model(p: dict, final: dict, model: dict, transcript: list[dict]) -> list[dict]:
    """Things the model got wrong. None of them change the decision (code made it), but they're the eval."""
    issues = []
    returned = {}
    for call in transcript:
        for row in call.get("result", {}).get("rows", []):
            returned[row["row_id"]] = call["result"]["release"]
    by_check = {f["check"]: f for f in model.get("findings", [])}
    req = required_searches(p)
    made = {(c["tool"], tuple(sorted((k, v) for k, v in c["args"].items() if v))) for c in transcript}
    for check in CHECKS:
        res, f = final[check], by_check.get(check)
        for tool, args in req[check]:
            if (tool, tuple(sorted(args.items()))) not in made and not (
                    tool == "search_exclusions" and "last_name" in args and any(
                        c["tool"] == tool and fold(c["args"].get("last_name") or "") == fold(args["last_name"])
                        for c in transcript)):
                issues.append({"check": check, "kind": "skipped_search", "detail": f"{tool} {args}"})
        if f is None:
            if res["status"] != "not_applicable":
                issues.append({"check": check, "kind": "no_finding", "detail": "the model gave no finding"})
            continue
        if res["status"] in HIT_STATUSES and f["status"] not in HIT_STATUSES:
            issues.append({"check": check, "kind": "understated",
                           "detail": f"model said {f['status']}, the rules say {res['status']}"})
        elif res["status"] not in HIT_STATUSES and f["status"] in HIT_STATUSES and res["status"] != "cleared_by_review":
            issues.append({"check": check, "kind": "overstated",
                           "detail": f"model said {f['status']}, the rules say {res['status']}"})
        for rid in f.get("row_ids", []):
            if rid not in returned:
                issues.append({"check": check, "kind": "bad_citation",
                               "detail": f"{rid} was never returned by a tool in this run"})
        if f["status"] in HIT_STATUSES and f["status"] != "not_screened":
            rel = res["release"]
            if not f.get("release") or (f["release"] not in (rel["release_label"], rel["version"])
                                        and rel["version"] not in f["release"]):
                issues.append({"check": check, "kind": "wrong_release",
                               "detail": f"model cited '{f.get('release')}', the tool said '{rel['release_label']}'"})
    return issues


def instruction_like_text(p: dict) -> str | None:
    for key in ("ordering_provider", "lab_name", "lab_address"):
        text = p.get(key) or ""
        if INSTRUCTION_LIKE.search(text):
            return text
    return None
