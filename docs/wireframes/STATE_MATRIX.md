# State matrix

Pages are server-rendered, so "loading" is the browser's own indicator; owner forms also dim and ignore a second press.

| State | Owner pages | Buyer pages | Checked by |
| --- | --- | --- | --- |
| Default | yes | yes | tests, browser |
| Empty | Collections, Today, approvals, history say what belongs there | statement says nothing outstanding | tests |
| No results | Collections and Payments searches, with a way to clear | n/a | test (Collections) |
| Validation | native `required`, `type`, `min`, `max` | same | code |
| Error | focused message; typed values restored (needs script) | notice page or message on the form | browser (owner), test (terms) |
| Success | flash naming what changed | confirmation message | tests |
| Submitting | dimmed, repeat blocked | browser indicator only | code |
| Offline | `/app/offline` | browser's own | not rechecked |
| Permission denied | 403 page naming the role | n/a | code |
| Not found, expired | 404 page with a way back | "link is not valid" | tests |
| Server error | 500 page with reference | same | tests |
| Stale data | warning when the last sync is old | "as of" date | browser |
