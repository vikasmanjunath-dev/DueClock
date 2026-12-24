# Design system (owner and buyer pages)

Source of truth: `dueclock/core/theme.py`. Server-rendered HTML, one inline stylesheet per page type, hashed into the CSP. No fonts, libraries or images.

## Tokens
- Colour: `COLORS` (light, dark). Light values are the ones the product already used. Dark values were derived on 2026-12-23 and await the owner's acceptance.
- Type `--t1..--t5` (12, 14, 16, 20, 30 px); line height 1.2 on headings.
- Space `--s1..--s5` (4, 8, 12, 16, 24 px), radius `--r1` 6, `--r2` 8, tap height `--tap` 44 px. Hover styles sit inside `@media (hover:hover)`.

## Rules
- Components use `var(--…)`, never a hex value. Exception: the QR box stays white so it scans, and print is black on white.
- A new colour goes into `COLORS` with both values; `test_accessibility.py` checks text at 4.5:1 and control edges and focus ring at 3:1, in both themes.
- Theme follows the phone's setting. Browsers without `light-dark()` get the light theme.
- Money on screen: `inr()` (₹, Indian grouping). Dates: `fmt_date()`. Messages sent by SMS or bot keep "Rs".
- Numeric table columns align right (automatic when every cell is an amount or a number).
- One transition (button brightness, 150 ms), off under reduced motion.
- Wording someone signs or typed (terms text, bank narration) carries `translate="no"`, so `polish.py` shows it exactly as stored. Machine timestamps (`2027-01-05T09:30`) are shown in IST.
- One filled button per task area; others use `.alt`, destructive ones `.alt.red`.
- Under forced colours, buttons and summaries keep a visible border.

## Decisions
- D-01: Restructure level, same palette; no second design language.
- D-02: Dark theme added through `light-dark()`, screens only.
- D-03 (replaced by D-05): the scrolling navigation row.
- D-05 to D-08: see [design-brief.md](design-brief.md#decision-log).
- D-04: `polish.py` gives every owner page readable dates and a second press on destructive buttons.

## Accepted exceptions to the prompts
- CD03: the tell scan counts the inlined token values in rendered pages; source colours live only in `theme.py` (charts and the printed filing pack keep fallbacks).
- CL06: white is used for cards; the page background is not white.
