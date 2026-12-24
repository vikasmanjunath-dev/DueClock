# Design brief (owner and buyer pages)

## Product and people
- Owner or accountant at an Indian micro or small supplier: sees what is owed, chases it, records payments. Desktop and phone.
- Buyer's accounts person: opens one private link on a phone, often on a slow network, in English, Hindi or Kannada. Pays, promises or disputes.

## Jobs, in order
1. Which bill do I act on now? 2. What exactly is owed, and why? 3. Send, record or draft the next step.

## Direction
Plain working tool for money: dense enough to scan, one blue accent, status colours only for status, system fonts. No imagery, icons beyond the app icon, or motion. Tokens and rules: [Design_System.md](Design_System.md).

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

## Tell exceptions (awaiting the owner's acceptance)
| Tell | What | Reason |
| --- | --- | --- |
| CD03 | Raw colour values in rendered pages | The CSP allows only an inline, hashed stylesheet, so tokens are resolved into it; source values live in `theme.py` |
| ST05 | No pending state on buyer forms | Buyer pages ship no script. A repeat post re-records the same answer; a second dispute is ignored |

## Tell score
| When | Raw score | Band | Unexcused |
| --- | --- | --- | --- |
| 2026-12-23, this audit | 32 | vibe-coded (20 of the 32 are the two missing legal pages) | 2 Critical, 2 Major |

No baseline score was taken before the redesign started. Detail: [vibe-audit.md](vibe-audit.md).
