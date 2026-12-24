# Design brief (owner and buyer pages)

## Product and people
- Owner or accountant at an Indian micro or small supplier: sees what is owed, chases it, records payments. Desktop and phone.
- Buyer's accounts person: opens one private link on a phone, often on a slow network, in English, Hindi or Kannada. Pays, promises or disputes.

## Jobs, in order
1. Which bill do I act on now? 2. What exactly is owed, and why? 3. Send, record or draft the next step.

## Direction
Plain working tool for money: dense enough to scan, one blue accent, status colours only for status, system fonts. No imagery, icons beyond the app icon, or motion. Tokens and rules: [Design_System.md](Design_System.md).

## Design language
**L6 Trust and clarity** (money, legal dates, older and first-time users): 16 to 17 px body text, 44 px controls, 6 and 8 px radius, visible borders, deep steady blue, no decorative motion. The data tables borrow from **L2 Dense operational** (tabular figures, sticky header, tight rows) as the named secondary.

## Constraints that shape the design
Server-rendered HTML; CSP `default-src 'none'`; buyer pages ship no script and stay under 20 KB; no third-party requests.

## Decision log
| ID | Decision | Why |
| --- | --- | --- |
| D-01 | Restructure, keep the palette | The product already had a recognisable blue; a new language was not asked for |
| D-02 | Dark theme through `light-dark()` | Follows the phone; old browsers get light |
| D-05 | Four primary destinations plus "More" (replaces the scrolling row, D-03) | Eleven equal links gave no priority; the row hid items off screen |
| D-06 | One filled button per task area; the rest outlined | Pay must be the obvious action on the buyer page |
| D-07 | Invoice page: one card per task, section links, "Draft a notice" first | One long card mixed four jobs |
| D-08 | Search and sort on Collections and, past 20 rows, on Payments | Long lists were unusable |
| D-09 | A role sees only the links and forms it may use; a line says what the role can do | Buttons that end in "Not allowed" waste the user's time. The server still enforces the rule |
| D-10 | Collections pages at 200 rows and downloads as CSV | Rows past 200 could not be reached |
| D-11 | Erasing personal details needs the word ERASE typed | It cannot be undone |
| D-12 | Warn two minutes before the idle sign-out; "Stay signed in" opens a new tab | Reloading would lose what was being typed |
| D-13 | `/privacy` and `/terms` say plainly that nothing is published yet; the operator's name, address and support email come from settings | A 404 was worse. The wording and the facts are the owner's, and none were invented |
| D-14 | Card radius 8 px; hover styles only where the device can hover | L6 range; touch screens kept hover styles stuck |

## Tell exceptions (awaiting the owner's acceptance)
| Tell | What | Reason |
| --- | --- | --- |
| CD03 | Raw colour values in rendered pages | The CSP allows only an inline, hashed stylesheet, so tokens are resolved into it; source values live in `theme.py` |
| ST05 | No pending state on buyer forms | Buyer pages ship no script. A repeat post re-records the same answer; a second dispute is ignored |

## Tell score
| When | Raw score | Band | Unexcused |
| --- | --- | --- | --- |
| Before the redesign (`ff89a28~1`, scored 2026-12-24) | about 57 | vibe-coded | 2 Critical, 12 Major, 1 Minor |
| 2026-12-23 | 32 | vibe-coded | 2 Critical, 2 Major |
| 2026-12-24 | 29 | visibly generated (20 of the 29 are the two missing legal texts) | 2 Critical, 1 Major |

The first row was scored after the fact from the old code and rendered pages, by the same person who did the redesign. Detail: [vibe-audit.md](vibe-audit.md).
