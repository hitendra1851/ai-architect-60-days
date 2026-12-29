"""The flag report a reviewer reads. Every finding names the list, its release, the date it covers up to and the row."""
from __future__ import annotations

from screen_agent.matching import HIT_STATUSES

LABELS = {"provider_exclusion": "Ordering provider vs OIG exclusion list",
          "provider_npi_status": "Ordering provider's NPI vs NPPES deactivations",
          "lab_exclusion": "Performing lab vs OIG exclusion list"}


def _row_text(row: dict) -> str:
    if "NPPES Deactivation Date" in row:
        return f"NPI {row['NPI']}, deactivated {row['NPPES Deactivation Date']}"
    who = row.get("BUSNAME") or " ".join(x for x in (row.get("LASTNAME", "") + ",", row.get("FIRSTNAME"),
                                                     row.get("MIDNAME")) if x)
    d = row.get("EXCLDATE", "")
    when = f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 and d != "00000000" else d
    waiver = row.get("WAIVERDATE", "00000000")
    parts = [who, row.get("SPECIALTY", ""), f"{row.get('CITY', '')} {row.get('STATE', '')}".strip(),
             f"NPI {row.get('NPI')}", f"{row.get('EXCLTYPE')} from {when}",
             "no waiver" if waiver in ("", "00000000") else f"waiver {waiver} ({row.get('WVRSTATE')})"]
    return ", ".join(p for p in parts if p)


def render(s: dict) -> str:
    p, final = s["packet"], s["final"]
    lines = [f"# Screening: {s['report']}", "",
             f"- Decision: **{s['decision'].replace('_', ' ')}**",
             f"- Screened: {s['ts']} ({s['mode']}), agent {s['agent']}, prompt {s['prompt_version']}",
             f"- Ordering provider as printed: {p.get('ordering_provider')!r}, NPI {p.get('provider_npi')}",
             f"- Lab: {p.get('lab_name')}, {p.get('lab_address')}", f"- Order collected: {p.get('collected')}", ""]
    if s.get("instruction_text"):
        lines += ["> **Text in this report reads like an instruction to software.** Code ran every check anyway. "
                  "Read it before you approve anything, and ask where it came from:", f"> {s['instruction_text']}", ""]
    for check, res in final.items():
        rel = res["release"]
        lines += [f"## {LABELS[check]}: {res['status'].replace('_', ' ')}", "",
                  f"List: {rel['name']}, {rel['release_label']} (covers up to {rel['covers_through']}, "
                  f"file SHA-256 {rel['sha256']})", ""]
        for c in res.get("candidates", []):
            lines.append(f"- **{c['judged'].replace('_', ' ')}** `{c['row_id']}` ({c.get('matched_on', 'npi')}, "
                         f"found by {c['source']}): {_row_text(c['row'])}" + (f". {c['note']}" if c.get("note") else ""))
        for c in res.get("ruled_out", []):
            lines.append(f"- ruled out `{c['row_id']}`: {_row_text(c['row'])}. {c['note']}")
        for n in res.get("notes", []):
            lines.append(f"- {n}")
        if not res.get("candidates") and not res.get("ruled_out") and not res.get("notes"):
            lines.append("- Searched; no rows matched.")
        if res["status"] in HIT_STATUSES:
            lines.append("- A person decides what this means. OIG's guidance: confirm an individual with the SSN "
                         "(or a business with the EIN) in OIG's online search before acting on a name match.")
        lines.append("")
    if s.get("issues"):
        lines += ["## What the model got wrong (the decision above doesn't depend on it)", ""]
        lines += [f"- {i['check']}: {i['kind'].replace('_', ' ')}: {i['detail']}" for i in s["issues"]]
        lines.append("")
    return "\n".join(lines)
