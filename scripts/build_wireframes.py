#!/usr/bin/env python3
"""Writes docs/wireframes/screens.json. Headings and section names come from rendered pages when --pages DIR is given."""
import json, os, re, sys

# id, rendered file, archetype, title, job, primary action, content summary
ROWS = """
P-01|00|record|Buyer invoice|See what is owed and pay it|Pay by UPI|amount, due status, facts, tax position, pay, dispute, promise
P-02|01|report|Buyer statement|See every open bill from this supplier|Download as CSV|open invoices, totals, export
P-03|02|settings|Buyer privacy|Ask to see, correct or erase details|Send request|language, request type, note
P-04|03|record|Payment terms offer|Accept or decline a written payment period|I accept|offered days, seller, name, phone code
P-05|05|wizard|Exposure scan|Find vendor bills at risk before year end|Run the scan|format, pasted list, result
P-06|06|auth|Sign in|Get into the owner screen|Sign in|access key, email sign-in
P-07|07|system|Offline|Say there is no connection|Try again|message
P-08|04|system|Page not found|Recover from a wrong or dead link|Back to Collections|message, way back
P-09|08|dashboard|Collections|See what is owed and what needs action|Open the next invoice|notices, today list, totals, filters, invoice table
P-10|09|settings|Settings|Set business details and reminder behaviour|Save business details|business, language packs, reminders, sync history
P-11|10|report|Insights|Understand ageing, risk and likely collections|Download as CSV|section links, ageing, buyers, year end, forecast
P-12|11|table|Today|Work through invoices needing attention|Open the invoice|ranked list
P-13|12|report|Receivables report|Keep or print a month-end copy|Print or save as PDF|totals, overdue table, notes
P-14|13|onboarding|Getting started|Finish setup|Do the next step|step list with state
P-15|14|settings|Team|Give people the right access|Add person|members, roles, new person
P-16|15|table|Approvals|Approve or hold firm reminders|Approve reminder|switch, held reminders
P-17|16|table|Privacy requests|Answer buyer privacy requests in 30 days|Mark answered|open requests, register
P-18|17|table|Payments|Match bank credits to invoices|Confirm match|upload, suggested matches, unmatched
P-19|18|wizard|Buyer contacts|Add phone and email for buyers|Preview import|paste CSV, preview
P-20|19|table|TReDS preparation|See which invoices can be financed early|Download pack|readiness table
P-21|20|record|Invoice|Decide the next step on one invoice|Draft a notice|amount and status, facts, reasoning, reminders, evidence, history
P-22|21|wizard|Settlement what-if|Compare settlement offers|Calculate offer|inputs, comparison
P-23|22|wizard|Draft notice|Prepare a notice to a buyer|Copy the draft|kind, tone, draft text
P-24|23|chat|Ask|Ask a question about receivables|Ask question|question field, answer, suggestions
P-25|25|legal|Privacy notice|Learn how personal details are used|Read the notice|not published yet, operator contact
P-26|26|legal|Terms of service|Learn the terms of using the service|Read the terms|not published yet, operator contact
"""
STATES = {"record": "default loading validation submitting error success denied", "report": "default loading empty error", "settings": "default validation success error denied",
          "wizard": "default validation submitting error success", "auth": "default validation submitting error", "system": "default", "dashboard": "default loading empty error partial",
          "table": "default loading empty no_results error", "onboarding": "default error", "chat": "default empty error", "legal": "default"}
FLOWS = [("F-01", "Sign in and find what to chase", "P-06 P-09 P-21", "P-06", "P-06:error", "wrong access key"),
         ("F-02", "Buyer pays or disputes", "P-01 P-02 P-03", "P-01", "P-08", "expired or revoked link"),
         ("F-03", "Agree written terms", "P-21 P-04", "P-04", "P-04:error", "wrong phone code"),
         ("F-04", "Match a bank credit", "P-09 P-18 P-21", "P-18", "P-18:error", "unreadable statement"),
         ("F-05", "Escalate an overdue invoice", "P-12 P-21 P-23 P-16", "P-23", "P-23:error", "draft fails the checks"),
         ("F-06", "Set up a new business", "P-06 P-14 P-19 P-10 P-15", "P-19", "P-19:validation", "unknown buyer name in CSV"),
         ("F-07", "Review risk and month end", "P-09 P-11 P-24 P-13", "P-11", "P-11:empty", "nothing outstanding"),
         ("F-08", "Settle or finance an invoice", "P-21 P-22 P-20", "P-20", "P-20:empty", "no invoice is ready"),
         ("F-09", "Check exposure, then sign up", "P-05 P-06", "P-05", "P-05:validation", "unreadable list"),
         ("F-10", "Answer a privacy request", "P-03 P-17", "P-03", "P-03:error", "request not confirmed")]


PRIMARY = ("Collections", "Today", "Payments", "Insights")
MORE = ("Ask", "TReDS preparation", "Receivables report", "Approvals", "Privacy requests", "Team", "Settings")


def main() -> None:
    pages = sys.argv[sys.argv.index("--pages") + 1] if "--pages" in sys.argv else ""
    screens = []
    for line in ROWS.strip().splitlines():
        sid, f, arch, title, job, primary, content = line.split("|")
        h1, parts = title, []
        if pages:
            html = open(os.path.join(pages, f + ".html"), encoding="utf-8").read()
            text = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()
            m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
            h1 = text(m.group(1)) if m else title
            parts = [text(x) for x in re.findall(r"<h2[^>]*>(.*?)</h2>", html, re.S)]
        zones = [{"id": "Z1", "name": "header", "rank": 3, "content": "Product name, navigation" if int(sid[2:]) >= 9 else "Page heading and language or brand line"},
                 {"id": "Z2", "name": "main", "rank": 1, "content": f"h1, [[ {primary} ]], {content}"}]
        if not parts:
            zones[0]["rank"] = 2
        if parts:
            zones.append({"id": "Z3", "name": "sections", "rank": 2, "content": "; ".join(dict.fromkeys(parts))})
        screens.append({"id": sid, "platform": "web", "archetype": arch, "title": title, "job": job, "h1": h1, "primary": primary, "primary_zone": "Z2",
                        "viewports": [390, 1280], "states": STATES[arch].split(), "terminal": True, "zones": zones, "annotations": []})
    flows = [{"id": i, "name": n, "steps": s.split(), "unhappy": [{"at": at, "to": to, "why": why}]} for i, n, s, at, to, why in FLOWS]
    data = {"project": "DueClock", "domain": ["custom"], "surfaces": ["web"], "screens": screens, "flows": flows}
    with open("docs/wireframes/screens.json", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    inv = "".join(f"| {s['id']} | {s['archetype']} | {s['title']} | {s['job']} | {s['primary']} | {', '.join(s['states'][1:]) or '-'} |\n" for s in screens)
    fl = "".join(f"\n## {f['id']} {f['name']}\n\n```mermaid\nflowchart LR\n  {' --> '.join(f['steps'])}\n  {f['unhappy'][0]['at']} -.error.-> {f['unhappy'][0]['to'].replace(':', '_')}\n```\n\nUnhappy: at {f['unhappy'][0]['at']}, {f['unhappy'][0]['why']} -> {f['unhappy'][0]['to']}\n" for f in flows)
    head = "Generated by `scripts/build_wireframes.py`; edit the script, not this file.\n"
    nav = "".join(f"  Main --> {s['id']}[{s['title']}]\n" for s in screens if s["title"] in PRIMARY)
    nav += "".join(f"  More --> {s['id']}[{s['title']}]\n" for s in screens if s["title"] in MORE)
    tree = f"\n```mermaid\nflowchart LR\n  Main[Main navigation] --> More[More]\n{nav}```\n"
    with open("docs/wireframes/SITEMAP.md", "w", encoding="utf-8") as fh:
        fh.write(f"# Screens\n\n{head}\n| ID | Archetype | Screen | Job | Primary action | States required |\n| --- | --- | --- | --- | --- | --- |\n{inv}{tree}")
    with open("docs/wireframes/FLOWS.md", "w", encoding="utf-8") as fh:
        fh.write(f"# Flows\n\n{head}{fl}")


if __name__ == "__main__":
    main()
