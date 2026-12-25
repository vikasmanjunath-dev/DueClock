# Vibe audit
Last updated: 2026-12-25 · Current raw score: 29

## 2026-12-25
Score unchanged (29, gate FAIL on TR05, TR06, TR07). Wording now checked against [content-rules.md](content-rules.md): seven sentences over 25 words split and one "unlocked" removed. Coverage: main pages with sample data, not reminder templates or notices.

## 2026-12-24
Raw score 29, band "visibly generated". Ship gate: **FAIL**: TR05 and TR06 (Critical) and TR07 (Major) wait for the owner's wording and company facts.

Since the last audit: TR14 closed (`/privacy` and `/terms` answer and say the text is not published yet, which does not count as having either). TR07 half done: name, address and support email now show on public pages once set, and are still unset. CD11 checked for direct dependencies ([licences.md](licences.md)). CD12 measured locally only.

**Before the redesign** (commit before `theme.py` existed), scored the same way: about 57. Present then: TR05, TR06 (Critical); TR07, TR14, CD03, ST05, CP06, CP08, CW03, CW08, ST06, ST08, UX11, CD06 (Major); CD08 (Minor). The greppable scan alone scores both versions 3: it cannot see any of the others, so do not read it as a pass.

Screenshots at 390 px, sample data: [Collections before](evidence/before-collections-390.jpg) and [after](evidence/after-collections-390.jpg); [invoice before](evidence/before-invoice-390.jpg) and [after](evidence/after-invoice-390.jpg); [buyer page before](evidence/before-buyer-390.jpg) and [after](evidence/after-buyer-390.jpg).

## 2026-12-23 (`build/autonomous-loop`)
Raw score 32, band "vibe-coded". Critical 2 (20 points), Major 4 (12 points). Ship gate: **FAIL** until the open items below are closed.

Coverage: greppable scan of 25 rendered pages, a manual pass of the catalogue against the templates, and browser checks at 375 px and desktop, light and dark. Not covered: real devices, screen readers, field performance. A scan of the whole repository also reports `index.html`, `dueclock/app.py` and `static/` (old prototypes, not in the server image); they are not in this score.

### Tells present
| ID | Weight | Where | Status |
| --- | --- | --- | --- |
| TR05 | C | No Terms of Service page or link | Open: owner supplies the wording |
| TR06 | C | No Privacy Policy; `/privacy` is linked but not served | Open: owner publishes it and sets `DUECLOCK_PRIVACY_URL` |
| TR07 | M | No company name, address or support contact on public pages | Open: owner supplies the facts |
| TR14 | M | The `/privacy` link above returns 404 | Open: same fix as TR06 |
| CD03 | M | Inlined colour values | Excused, see the brief |
| ST05 | M | Buyer forms have no pending state | Excused, see the brief |

### Catalogue pass
| Group | Result | Notes |
| --- | --- | --- |
| Colour CL01-CL13 | clear | One accent, no gradients; dark theme designed; contrast tested; greyscale checked on the buyer page. CL06: page background is off-white, cards white. |
| Type TY01-TY12 | clear | System stack chosen for speed and Indic scripts; five-step scale `--t1..--t5`; tabular figures; balanced headings. No web fonts, so no TY10. |
| Icons and imagery IC01-IC11 | clear | No icon set, stock imagery or emoji in pages. Getting started uses words, not symbols. |
| Surfaces SD01-SD15 | clear | Radius 6 and 10 px; no shadows, glows, stripes or patterns. |
| Layout LY01-LY13 | clear | Today list leads Collections; no template sections; no overflow at 320 px on the six owner pages and buyer page rechecked. |
| Components CP01-CP15 | fixed | CP06: labels added to password, outcome, assign and amount fields. CP08: search, sort, sticky header on wide screens. |
| Copy CW01-CW12 | fixed | CW03 "Unlock" removed. CW07 verb-plus-object buttons. CW08 500 page says what to do and gives a reference. |
| Motion MO01-MO10 | clear | No animation or hover movement. |
| States ST01-ST11 | fixed | Empty states say what to do; destructive actions take two presses; next-reminder text matches the sender. ST01, ST11 n/a (no client fetching). |
| Use UX01-UX14 | fixed | Focus ring 3 px; input kept after an owner form error and a refused terms acceptance; codes and UTC times replaced on screen. |
| Trust TR01-TR04, TR08-TR13 | clear | No testimonials, logos, metrics, urgency or AI claims. |
| Code CD01-CD09 | fixed | Favicon, preview text on the public scan, 404 and 500 pages, robots.txt; browser console clean on pages visited. |
| Code CD10-CD12 | part checked | Tests, secret scan and dependency audit run in CI; no lint step. Dependency licences not reviewed. Performance not measured on a device. |
