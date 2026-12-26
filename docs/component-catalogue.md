# Component catalogue
Last updated: 2026-12-25

All components are written in this repository (`dueclock/core`); none is third-party, so none carries its own licence. Colours and sizes come from `theme.py`. Buyer pages use no script.

| Component | Where | States covered | Accessibility | Used on |
| --- | --- | --- | --- | --- |
| Header and More menu | `owner_pages.layout` | current page, open, focus | `nav` landmark, `aria-current`, native `details` | owner pages |
| Card `.c` | both shells | default, empty card removed per role | `h2` per card | all |
| Figure tiles `.tiles` | `dashboard_page` | default, warning | meanings in a `details` under them | Collections |
| Table, stacked on phones `.stack` | `owner_pages` | default, empty, no results | `th` headings, cell labels on phones | lists |
| Badge | `_badge` | neutral, warning, danger | says it in words | lists, invoice |
| Button: filled, `.alt`, `.alt.red` | `theme.BASE_CSS` | hover, active, focus, disabled | 44 px, border in forced colours | all |
| Confirm step `details.confirm` | `polish.confirm_destructive` | closed, open | says what will happen | destructive forms |
| Form field | `_field` and page forms | default, invalid, required | visible label, message tied by `aria-describedby` | forms |
| Message `.flash` | `layout`, `pwa.js` | success, error, sign-out warning | `role=status` or `alert` | owner pages |
| Section links | `polish.section_links` | default | labelled `nav` | invoice, Insights |
| Language and size bar `.lg` | `buyer_page.lang_bar` | current | labelled `nav` | buyer pages |

Not covered by any component: a loading state on buttons (exception ST05 in [design-brief.md](design-brief.md)).
