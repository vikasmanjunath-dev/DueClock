# BUGS

Format: ID | repro | root cause | fix | regression test

B-001 | explain steps returned 3-tuples after rule IDs were added; callers unpacked 2 | `_step` signature change | callers updated | tests/core/test_terms_digest_explain.py
B-002 | backup drill passed when archive held more tenants than the source | count check was `==` on a moving set | restored count must be <= source | tests/core/test_backup.py
B-003 | gauges leaked between tests (RestoreDrillFailing fired in unrelated tests) | process-wide registry | tests reset REGISTRY; autouse fixture in test_observability | tests/core/test_observability.py
B-004 | PDF notice footer asserted on wrapped text | wrap split the sentence | assertion on joined text | tests/core/test_pdfwrite.py
B-005 | dispute age off by one day in test | whole-day arithmetic (Jan 10 10:00 to Feb 1 00:00 is 21 days) | expected value corrected | tests/core/test_disputes.py
B-006 | disputed buyer page test failed after file form was added | test asserted no form on a disputed page | asserts the only form is the file form | tests/core/test_buyer_page.py
B-007 | wait loop matched itself via pgrep -f and never ended | self-match in process search | wait on the output file, not on pgrep | n/a (tooling)
B-008 | make_roadmap_tracker.py broke on nested double quotes in new text | unescaped quotes inside a string | single quotes used | script runs in every batch
B-009 | e-way bill generated date unread when printed time had no seconds | date formats required seconds | formats for hh:mm added | tests/core/test_ewaybill.py
B-010 | chunked POST to /p/{token}/dispute/file (no Content-Length) was spooled to disk unbounded; any large POST to /p/ or /app/ was read fully into memory by `request.body()` | no body-size cap anywhere on public routes | `body_size_limit` middleware: 413 over 3 MB on /p/ and 12 MB on /app/, 411 for undeclared-size bodies; file route also needs a digit Content-Length | tests/core/test_disputes.py (undeclared size, oversized)
B-011 | webhook delivery: a receiver that times out held up a customer's whole pass (10 s x up to 50 rows); a non-HTTPError exception (e.g. httpx.InvalidURL) aborted the loop and left the row due forever; the default httpx client was never closed | no per-endpoint skip, no time budget, narrow except, no close | `deliver_due`: skip an endpoint after one timeout/connect failure per pass, 90 s budget, broad except, client closed when created here | tests/core/test_webhooks_api.py (two tests)
B-012 | API JSON, CSV downloads and redirects carried no X-Content-Type-Options, Referrer-Policy, Permissions-Policy; no HSTS on https | headers were set only on HTML pages | `baseline_headers` middleware (setdefault, so page headers are kept; HSTS when public URL or request is https) | tests/core/test_security_headers.py
B-013 | server logs (access lines, errors) could contain buyer-link tokens (bearer credentials), emails, mobile numbers and GSTINs | redaction covered only secrets | redact.py patterns for /p/<token>, email, Indian mobile, GSTIN | tests/core/test_key_scopes.py
B-014 | no limit on form posts per address on public buyer pages (only per link); scripted code-sending or form floods across many links were unthrottled | only per-link limiter | `public_post_limit` middleware: 60 POSTs per 10 min per address, 429 with Retry-After | tests/core/test_security_headers.py
