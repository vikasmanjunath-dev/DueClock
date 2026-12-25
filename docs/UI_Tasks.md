# UI/UX tasks

From the two design prompts, applied to the owner and buyer pages. `[x]` done, `[ ]` open.

## Foundation
- [x] U01 One token module for colour, space, radius, target size
- [x] U02 Dark theme on every owner and buyer page; offline and error pages
- [x] U03 Contrast test covers both themes, control edges and focus ring
- [x] U04 Print stays black on white from a dark phone
- [x] U05 Charts follow the theme

## Components and states
- [x] U06 44 px buttons and fields
- [x] U07 Hover, active, disabled and invalid states
- [x] U08 Reduced motion and forced colours
- [x] U09 Current page marked for screen readers; four links plus More
- [x] U10 Quiet sign-out button, business name hidden on narrow screens

## Hierarchy and consistency
- [x] U11 Invoice page leads with the outstanding amount and days overdue
- [x] U12 One money and date format on Insights, Today, report and client list
- [x] U13 Numeric columns align right

## Open
- [x] U14 No sideways overflow at 320 px on 11 owner pages (dark); other widths and light theme are spot checks only
- [x] U15 Invoice page: one card per task, one primary action
- [x] U16 Collections table as stacked rows under 480 px
- [x] U17 Insights: in-page links to Ageing, Buyers, Year-end, Forecast
- [x] U18 Typed input kept after an owner form error; the message is focused
- [x] U19 Confirmation step for Revoke links and other destructive actions
- [x] U20 Repeat submits blocked and button dimmed while posting (owner pages)
- [x] U21 ISO dates left on other pages (history, approvals, privacy)
- [x] U22 Hindi and Kannada buyer pages wrap without overflow (dark, 320 px for Kannada, 375 px for Hindi)
- [x] U23 Keyboard spot check: buyer page order and focus ring, owner More menu (not every page)
- [ ] U24 Screen-reader spot check (needs a person with VoiceOver or TalkBack)
- [ ] U25 Lighthouse run on the buyer page (local first paint and layout shift measured 2026-12-24; no throttled-phone run)
- [ ] U26 `static/`, `index.html` and `dueclock/app.py` (old prototypes): keep or archive. The Google font request in `static/sw.js` is removed; `app.py` still asks for it
- [x] U27 HTML "not found" page for wrong owner and buyer addresses
- [x] U28 Dark background no longer pure black; controls use 6 px corners instead of pills
- [x] U29 Wireframe source, sitemap and flows in docs/wireframes/, gates G1 to G9 pass
- [ ] U30 Terms of Service and Privacy Policy pages (tells TR05, TR06): wording is the owner's to supply
- [x] U31 Buyer repeat submits: accepted exception (design-brief.md)
- [ ] U32 Company name, address and support contact on public pages (tell TR07): owner supplies them
- [x] U33 An error about one field marks that field, moves focus to it and ties the message to it; errors about several fields stay at the top
- [x] U34 Roles see only what they can use; adviser console can change text size
- [x] U35 Collections purpose line, as-of date, meaning of each figure, pages past 200, CSV download
- [x] U36 Typed confirmation for erasure; warning before idle sign-out
- [x] U37 `/privacy` and `/terms` placeholders; operator name, address and email settings
- [x] U38 Baseline score, before and after screenshots, direct dependency licences
- [x] U34 Search and sort on Collections; search on Payments past 20 credits
- [x] U35 Next reminder on Collections matches the sender's choice
- [x] U39 Wording rules written and tested; component catalogue; wireframe specs and pages; unused `--s5` token removed
