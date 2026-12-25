# Interface work: report and gates (2026-12-23)

State: committed on `build/autonomous-loop`; not pushed.

## Gates
| Gate | Result |
| --- | --- |
| Automated tests | On the committed files alone: 933 passed, 25 skipped, 0 failed |
| Contrast, both themes | pass (in the tests) |
| Wireframe gates G1 to G12 | pass (2026-12-25) |
| Links on rendered pages | 58 checked, 1 broken: `/privacy` |
| Tell audit ship gate | **FAIL**: see [vibe-audit.md](vibe-audit.md) |
| Browser | 375 px and desktop, light and dark, on a seeded local server: Collections, invoice, Settings, Insights, buyer page (English and Hindi) |

## Checked 2026-12-24

Full test suite on the working tree: 946 passed, 25 skipped, none failed.
On a local server with sample data, in the built-in browser:
- 320 px and 640 px (200% of 1280) with WCAG text-spacing overrides: no sideways scroll and no backward jump in focus order on Collections, invoice, Payments, Settings, Team, Insights, Today, exposure scan and the Kannada buyer page (not all at both widths).
- Layout shift 0; first contentful paint 250 to 400 ms; pages 7 to 22 KB. A local machine, not a phone on a slow network.
- Offline page appears with the server stopped. Sign-out warning appears two minutes before the idle limit.
- Viewer and accountant pages render no form they cannot send (also a test).

## Checked 2026-12-25
- MEASURED: page wording against the content rules (test); wireframe gates G1 to G12.
- MEASURED: full test suite, 957 passed, 25 skipped, none failed; the affected tests were rerun after the last edits.
- OBSERVED: an error about one field focuses that field and repeats the reason beside it.
- OBSERVED (read in the stylesheet, not seen): forced-colours rules give buttons a border and underline the current page.

## Not verified
- Screen readers (VoiceOver, TalkBack), real phones, Lighthouse, a throttled network, forced-colours mode.
- Licences of indirect dependencies. Nobody else reviewed the changes.
- Tests here ran on older library versions than `requirements-server.txt` asks for (FastAPI 0.115 against 0.165 or later); CI installs the declared ones and has not run on these changes.

## Needs the owner
Terms of Service, Privacy Policy and its address, company contact details, acceptance of the dark palette and the two exceptions, and what to do with the old prototypes.
