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


CSS = ("body{font:16px/1.5 system-ui,sans-serif;margin:0;background:#fff;color:#111}.wrap{max-width:60rem;margin:0 auto;padding:1rem}"
       ".zone{border:1px solid #999;padding:1rem;margin-bottom:1rem}nav a,.btn{display:inline-block;min-height:44px;margin-right:1rem}"
       ".btn{border:2px solid #111;background:#eee;color:#111;padding:.5rem 1rem}a{color:#111}.skip{position:absolute;left:-999px}.skip:focus{position:static}\n")


def write_specs_and_html(screens: list, flows: list) -> None:
    """One text spec and one greyscale page per screen, both derived from screens.json (gates G10 to G12)."""
    root = "docs/wireframes"
    os.makedirs(f"{root}/specs", exist_ok=True)
    os.makedirs(f"{root}/html", exist_ok=True)
    with open(f"{root}/html/wf.css", "w", encoding="utf-8") as fh:
        fh.write(CSS)
    titles = {s["id"]: s["title"] for s in screens}
    primary = [s for s in screens if s["title"] in PRIMARY]
    for s in screens:
        sid = s["id"]
        entry = sorted({f["steps"][i - 1] for f in flows for i, x in enumerate(f["steps"]) if x == sid and i})
        leave = sorted({f["steps"][i + 1] for f in flows for i, x in enumerate(f["steps"][:-1]) if x == sid})
        if "invoice" in s["primary"].lower() and "P-21" in leave:                   # the action leads to the screen it names
            leave.sort(key=lambda x: x != "P-21")
        zones = sorted(s["zones"], key=lambda z: z["rank"])
        outline = "".join(f"{z['id']} {z['name']} (rank {z['rank']}): {z['content']}\n" for z in zones)
        with open(f"{root}/specs/{sid}.md", "w", encoding="utf-8") as fh:
            fh.write(f"# {sid} {s['title']} ({s['archetype']})\n\nGenerated by `scripts/build_wireframes.py`.\n\nJob: {s['job']}  \nPrimary: {s['primary']} in {s['primary_zone']}  \n"
                     f"Viewports: 390, 1280  \nStates: {', '.join(s['states'])} (see STATE_MATRIX.md)  \nEntry: {', '.join(entry) or 'navigation or link'}  \nExit: {', '.join(leave) or 'navigation'}\n\n"
                     f"## Wireframe 390\n\n```text\n{outline}```\n\n## Delta 1280\n\nSame order; wider columns. None else.\n\n## Content TODOs\n\nNone.\n")
        e = lambda t: t.replace("&", "&amp;").replace("<", "&lt;")
        nav = "".join(f'<a href="{p["id"]}.html">{e(p["title"])}</a>' for p in primary) if int(sid[2:]) >= 9 and int(sid[2:]) <= 24 else ""
        action = (f'<a class="btn" href="{leave[0]}.html">{e(s["primary"])}</a>' if leave else f'<button class="btn" type="button">{e(s["primary"])}</button>')
        links = "".join(f'<li><a href="{x}.html">{e(titles[x])}</a></li>' for x in leave[1:])
        body = "".join(f'<section class="zone" data-zone="{z["id"]} {z["name"]} (rank {z["rank"]})">'
                       + (f'<h1>{e(s["h1"])}</h1>{action}<p>{e(z["content"].split(", ", 2)[-1])}</p>' if z["id"] == "Z2" else f'<p>{e(z["content"])}</p>') + "</section>"
                       for z in s["zones"][1:])
        head = f'<div class="zone" data-zone="Z1 header">' + (f'<nav aria-label="Main">{nav}</nav>' if nav else f"<p>{e(s['zones'][0]['content'])}</p>") + "</div>"
        with open(f"{root}/html/{sid}.html", "w", encoding="utf-8") as fh:
            fh.write(f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{sid} {e(s["title"])}</title><link rel="stylesheet" href="wf.css"></head>\n'
                     f'<body data-screen="{sid}"><a class="skip" href="#main">Skip to content</a><header class="wrap">{head}</header>\n<main id="main" class="wrap">{body}' + (f"<ul>{links}</ul>" if links else "") + "</main></body></html>\n")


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
    inv = "".join(f"| [{s['id']}](specs/{s['id']}.md) | {s['archetype']} | {s['title']} | {s['job']} | {s['primary']} | {', '.join(s['states'][1:]) or '-'} |\n" for s in screens)
    fl = "".join(f"\n## {f['id']} {f['name']}\n\n```mermaid\nflowchart LR\n  {' --> '.join(f['steps'])}\n  {f['unhappy'][0]['at']} -.error.-> {f['unhappy'][0]['to'].replace(':', '_')}\n```\n\nUnhappy: at {f['unhappy'][0]['at']}, {f['unhappy'][0]['why']} -> {f['unhappy'][0]['to']}\n" for f in flows)
    head = "Generated by `scripts/build_wireframes.py`; edit the script, not this file.\n"
    nav = "".join(f"  Main --> {s['id']}[{s['title']}]\n" for s in screens if s["title"] in PRIMARY)
    nav += "".join(f"  More --> {s['id']}[{s['title']}]\n" for s in screens if s["title"] in MORE)
    tree = f"\n```mermaid\nflowchart LR\n  Main[Main navigation] --> More[More]\n{nav}```\n"
    with open("docs/wireframes/SITEMAP.md", "w", encoding="utf-8") as fh:
        fh.write(f"# Screens\n\n{head}\n| ID | Archetype | Screen | Job | Primary action | States required |\n| --- | --- | --- | --- | --- | --- |\n{inv}{tree}")
    with open("docs/wireframes/FLOWS.md", "w", encoding="utf-8") as fh:
        fh.write(f"# Flows\n\n{head}{fl}")
    write_specs_and_html(screens, flows)


if __name__ == "__main__":
    main()
