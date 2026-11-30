"""Builds blueprint/20_Product_Roadmap_Tracker.xlsx (feature backlog, phases, pending items, built list, risks). Re-run after editing the data below."""
import os
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import CellIsRule, FormulaRule

OUT = os.path.join(os.path.dirname(__file__), "..", "blueprint", "20_Product_Roadmap_Tracker.xlsx")
HDR = PatternFill("solid", fgColor="1F3A5F"); HF = Font(bold=True, color="FFFFFF")
EDIT = PatternFill("solid", fgColor="FFF8DC"); thin = Side(style="thin", color="D0D0D0")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

PHASES = [
 ("P0", "Verify and harden", "Everything built so far is proven on real systems and signed off by reviewers; the service stays up.",
  "Reviewer rulings recorded; real-Tally matrix of 5+ setups; always-on host with a restore drill; installer smoke-tested on a PC."),
 ("P1", "Evidence and collections core", "Every rupee claimed is backed by tamper-evident evidence, and reminders reach the buyer through the right channel.",
  "Evidence bundle exports; payments reconcile automatically; 3 channels live; disputes and promises tracked end to end."),
 ("P2", "Intelligence", "The product tells the owner who will pay late, what to chase first and what cash to expect.",
  "Prediction beats a naive baseline on held-out invoices; daily worklist; 13-week forecast with measured error."),
 ("P3", "Integrations and platform", "Works with the accounting tools small manufacturers actually use and scales safely.",
  "3+ non-Tally connectors; public API with sandbox; RBAC and maker-checker; 1,000-tenant load test passes."),
 ("P4", "Reach and experience", "Owners use it from a phone, in their language, with voice.",
  "PWA + WhatsApp owner bot; 6+ reviewed languages; WCAG 2.2 AA audit passes."),
 ("P5", "Network and ecosystem", "Buyers, suppliers and advisers form a network that no single-tenant tool can copy.",
  "Verified-invoice network live with k-anonymity; filing pack accepted in a dry run; buyer-side mode in pilot."),
]

# id, phase, theme, feature, scope, domain edge, depends, effort, priority, status, done-when, risk/unknown, external dependency
F = [
 ("F-001","P0","Engine","Reviewer ruling intake","Import the signed reviewer pack; store each ruling (acceptance date, registration date, rate policy while overdue) as versioned config that drives the engine; regenerate expected values.","Rules are decided by named experts, not by the developer.","",
  "S","P0","In progress","All 8 review flags resolve to a stored ruling; every changed expectation is traceable to a pack row.","Built 2026-11-19: rulings file, engine obeys it, pack column G and intake command. Waiting for a signed pack. Reviewers may disagree with each other.","Domain reviewer"),
 ("F-002","P0","Engine","Dated RBI bank-rate feed","Table of RBI notified Bank Rates from Oct 2006 with source link per row; weekly checker proposes changes; a human confirms before activation; stale warning exists.","Interest is only as right as the rate table.","F-001",
  "M","P0","In progress","Rows verified against RBI notifications from 2006 to date; RATE_TABLE_UNCONFIRMED cleared.","Built 2026-11-19: live checker (reads the RBI home page), confirm and verify commands, RATE_BEFORE_TABLE flag. Still open: dated RBI source for each row, history before 2017.","RBI source check"),
 ("F-003","P0","Integrations","Real-Tally matrix","Run tally-check on ERP 9 and TallyPrime 3/4/5/6/7, GST and inventory invoices, multi-company, credit periods; save a fixture per setup.","Parser proven on the field, not on guesses.","",
  "M","P0","In progress","5+ real fixtures replay green. Done: TallyPrime 7.2 Educational (VM).","Needs access to varied real installs.","Customer PCs"),
 ("F-004","P0","Integrations","Read credit periods from Tally","Read bill credit period or the ledger default credit period so agreed days come from Tally; fall back to 0 with a flag.","Removes manual agreement entry for most invoices.","F-003",
  "M","P0","Done","Real TallyPrime 7.2 fixture: a 45-day bill yields agreed_credit_days=45 (BILLDUE minus bill date). Owner screen prefills the agreement with Tally terms and says they are not a written agreement.","Ledger default period set through Tally screens and other releases untested.","Real Tally"),
 ("F-005","P0","Platform","Always-on host, backups, restore drill","Deploy on a host that stays up without a card; automated backups, point-in-time recovery, restore rehearsal, uptime probe.","Reminders must fire on time.","",
  "M","P0","Blocked","Server up 30 days; one restore from backup rehearsed and timed.","Free hosts sleep or restrict commercial use.","Host choice"),
 ("F-006","P0","Quality","Independent interest cross-check","A second, differently-structured implementation of the interest rules plus property-based tests (hypothesis) comparing both on random invoices.","Catches silent rule bugs.","",
  "M","P0","Done","3,000 random cases agree per run (hypothesis); a planted pro-rata mutant is caught.","Both implementations share one reading of the rules; only reviewers can settle that.","None"),
 ("F-007","P0","Platform","Secret hygiene","Secret scanning in CI, per-tenant key scopes and expiry, rotation command, remove secrets from logs and screenshots.","Prior leaks showed the risk.","",
  "S","P0","Done","Built 2026-11-19: scoped keys (connector/read/full) with expiry and revoke, log redaction, secret scanner and CI workflow; all tested. CI workflow not yet run on a hosted runner.","None","None"),
 ("F-008","P0","Experience","Day-1 onboarding wizard","Guided flow: install connector, tally-check, profile, first scan, first buyer link, with live status.","Time to first value under 30 minutes.","F-009",
  "M","P1","In progress","Built 2026-11-19: onboarding.py checklist computed from real state (GET /v1/onboarding, /app/start, dashboard banner). Buyer mobiles and emails can now be loaded from a pasted CSV (preview first; /app/contacts and POST /v1/buyers/contacts/import; 2026-11-29). Still needed: a timed test with a new customer, and the installer (F-009) it points to.","Depends on installer quality.","None"),
 ("F-009","P0","Platform","Windows installer build, sign, smoke test, auto-update","Build on CI, sign, smoke test on a clean PC, update channel with rollback.","SmartScreen and updates decide adoption.","",
  "M","P0","Not started","Clean-PC install, run, update and uninstall pass; SMOKE_TEST.md all green.","Code-signing certificate lead time.","Real PC"),
 ("F-010","P0","Quality","Language and tax-text review workflow","Track native-speaker review per string; block unreviewed hi/kn from production sends.","Wrong tax wording in a regional language harms trust.","",
  "S","P0","In progress","Built 2026-11-19: review ledger tied to a hash of the exact text, production gate for buyer pages and WhatsApp, reviewer sheet export. Needs native and tax sign-offs recorded.","Finding reviewers.","Native reviewers"),
 ("F-011","P1","Evidence","Evidence vault","Attach POD, e-way bill, PO, agreement, correspondence per invoice; SHA-256 per file; timestamps; export a bundle (zip, manifest, index PDF).","Disputes are won on evidence.","",
  "L","P1","Done","Built 2026-11-19: upload (API base64 or owner screen), 5 MB and type limits with magic-byte check, dedupe by hash, audit entries, zip bundle with hashed manifest and certificate verified offline. Not yet: virus scanning, encryption at rest, storage outside the database.","File size and storage limits.","None"),
 ("F-012","P1","Evidence","Delivery-date proof from e-way bill / e-invoice","Read delivery and invoice dates from e-way bill or e-invoice data (upload or official GSP) and flag mismatch with Tally dates.","The statutory clock starts at delivery or acceptance.","F-011",
  "L","P1","In progress","Built 2026-11-22: upload an e-way bill or e-invoice JSON as evidence and DueClock reads the dates, matches the invoice number and flags Tally delivery before dispatch, a different invoice date or buyer GSTIN as data checks; suggests the dispatch date when Tally has no delivery date. It proves a delivery date impossible, never that goods arrived. Printed or PDF e-way bills (text layer) and .txt copies are read by their labels since 2026-11-24, with the same checks as the JSON file; whatever cannot be read is listed, never guessed. Not built: official GSP or portal fetch (needs an account); checking against a real portal export or a real printed e-way bill (field names follow the published NIC schema, label wording is from memory of the printed form); scanned bills (no OCR); transporter tracking.","GSP onboarding.","GSP access"),
 ("F-013","P1","Evidence","Tamper-evident audit log","Hash-chained audit entries; periodic root-hash anchor; verify command.","Court-grade integrity.","",
  "M","P1","Done","Built 2026-11-19: hash-chained audit entries per tenant, verify via API (/v1/audit/verify) and CLI audit-verify, saved anchor detects a cut-back tail. Anchors are not yet saved off-server automatically.","None","None"),
 ("F-014","P1","Engine","Signed calculation certificate","PDF and JSON with inputs, rule trace, rate-table version and hash; CLI verifies it later.","Reproducible numbers buyers cannot wave away.","F-001, F-015",
  "M","P1","Done","Built 2026-11-19: certificate JSON + printable page with the exact rate rows and rulings; verify recomputes offline; edits, forged signatures and engine changes are told apart. PDF export not built (print the page).","None","None"),
 ("F-015","P1","Engine","Rule versioning and time travel","Effective-dated rules and rates; calculate as of any date; report what changed in the owner's receivables when a rule changes.","Law and rates change.","F-002",
  "M","P1","Done","Built 2026-11-19: rules.py (effective-dated rule sets chosen by supply date), ruleset_id on every result, impact.py and POST /v1/impact diff a proposed rate table or ruling against the current one.","None","None"),
 ("F-016","P1","Engine","What-if and settlement calculator","Waive interest, early-pay discount, part-payment allocation (interest first vs principal) under reviewer-approved rules.","Owners negotiate with numbers.","F-001",
  "M","P1","Done","Built 2026-11-19: settlement.py, POST /v1/invoices/{id}/settlement and an owner What-if page: full settlement with interest waiver and early-payment discount, part payment under both allocation rules. Allocation rule awaits ruling Q10 (both shown until then).","Allocation rule needs a ruling.","Domain reviewer"),
 ("F-017","P1","Engine","Part payments, credit notes, advances, TDS","Model adjustments so balances and interest follow the bill history, not just the pending amount.","Real books are messy.","F-004",
  "L","P1","In progress","Built 2026-11-19: owner-screen form to add, replace and remove adjustments with real dates (guessed Tally dates flagged); dated adjustments (bank matches exact, Tally drops approximate, manual API), interest follows the balance day by day, certificate carries them; verified against an independent model on 1,500 random cases. Not yet: real Tally bill-history fixtures, rulings Q10/Q11.","Tally bill history shape unknown.","Real Tally"),
 ("F-018","P1","Collections","Per-invoice UPI payment link and QR","UPI intent and QR with the invoice reference; reconcile when money arrives.","Shortens the last mile.","F-019",
  "M","P1","Done","Built 2026-11-19: upi.py: payment link with reference (DCxxxxxx) in the note and transaction reference, inline QR (decodes back to the link), and the matcher resolves credits by that reference. Real bank-app behaviour with tr/tn not yet checked.","Reference handling differs by bank app.","None"),
 ("F-019","P1","Collections","Bank statement auto-match","Ingest CSV/PDF statements; fuzzy match by amount, reference, buyer; propose mark-paid with confidence.","Removes manual reconciliation.","",
  "L","P1","In progress","Benchmark met on synthetic credits (99% top-1, 0 wrong auto-confirms over 5 seeds). PDF statements with a text layer added 2026-11-30 (running-balance direction, no guessing; unverified on real bank PDFs; no OCR). Still open: real bank statements.","Messy narrations.","None"),
 ("F-020","P1","Collections","Account Aggregator bank feed","Consented bank data via a licensed AA partner for hands-free reconciliation.","No uploads.","F-019",
  "L","P2","Not started","Sandbox feed reconciles a test account.","Partner onboarding.","AA partner"),
 ("F-021","P1","Collections","Multi-channel cadence","WhatsApp, email, SMS and voice IVR with per-buyer preferred channel and fallback.","Reach the buyer where they respond.","",
  "L","P1","In progress","Built 2026-11-19: SMS and email senders, per-buyer preferred channel and channel consent, fallback to the next channel after a permanent failure, one message per step. Delivery receipts: WhatsApp status webhook and a signed SMS receipt webhook update each message; an undeliverable receipt triggers a fallback to the next channel on the next run. Not yet: voice IVR, email receipts, live provider checks (SMS payload and DLT templates are assumptions).","Provider rules per channel.","Providers"),
 ("F-022","P1","Collections","Send-time and tone optimiser","Learn best day and time per buyer; escalation ladder with human approval for firm steps.","Higher response, fewer annoyed buyers.","F-021",
  "M","P2","In progress","Built 2026-11-19: read-time capture from WhatsApp receipts, learned preferred hour per buyer, 50/50 holdout by buyer and a report comparing the two groups. Whether it helps is unknown until real messages accumulate; no tone ladder (firm steps use approvals instead).","Small samples.","None"),
 ("F-023","P1","Collections","Promise-to-pay engine","Capture promises from replies (en/hi/kn), follow up on a broken promise, buyer reliability score.","Turns chasing into commitments.","F-024",
  "M","P1","In progress","Built 2026-11-19: promise reliability per buyer (kept or broken after a 2-day grace, softened toward a neutral 60% start) feeds the cash forecast, the worklist and the invoice page. Reply parsing in en/hi/kn is not built.","Language parsing accuracy.","None"),
 ("F-024","P1","Collections","Inbound WhatsApp assistant for buyers","Intents: invoice status, promise, dispute, pay, talk to human.","Buyers self-serve.","WhatsApp live",
  "L","P1","In progress","Built 2026-11-22: a buyer replying to a reminder gets status, pay link, promise (dates in plain words and Hinglish), dispute with reason, paid-claim, call-me or stop handled with the buyer page's own rules; only the number the reminder went to, replying to that reminder; everything else is silence; stop is never missed. Accuracy 98% on 89 labelled messages, but the sample was written by the developer alongside the rules, so real-world accuracy is unknown. Hindi and Kannada replies and native-script keywords added 2026-11-24 (reply goes in the buyer's language only when that language is offered; in production only after native-speaker review; the wording is an unreviewed draft). Not built: native review of that wording; voice notes and images; free-text understanding beyond the intents; tested on live WhatsApp.","Needs live WhatsApp.","Meta access"),
 ("F-025","P1","Collections","Dispute workflow","Reason taxonomy, evidence from both sides, SLA timers, outcomes, interest hold only if the reviewer rules it.","Disputes are the main stall.","F-011, F-001",
  "L","P1","In progress","Built: buyer raises a dispute with one of five reasons (reminders stop at once, a Tally sync cannot clear it); the owner records how it ended (paid, credit note, part settled, withdrawn, not accepted, other) with a note (2026-11-23); how long it has been open shows on the invoice, raises it in the worklist after a week and again after three, and appears in the daily digest. Interest keeps running: whether a bona fide dispute pauses it is the open reviewer question. The buyer's page now shows when and why they raised it and, after the supplier closes it, that it was closed (2026-11-23). The buyer can add up to 3 small files (PDF, photo, text; 2 MB each; magic bytes checked) while a dispute is open; they land in the evidence vault marked as sent by the buyer. Insights shows a Disputes card (raised, closed, median days to close, how they ended, buyer's reasons) and /v1/disputes/summary gives the same. Not built: the buyer seeing the outcome the supplier chose; a back-and-forth message thread; Hindi and Kannada lines are unreviewed drafts.","Whether bona fide disputes pause interest.","Domain reviewer"),
 ("F-026","P1","Buyer portal","Statement of account","Buyer sees all open invoices from this seller, requests reconciliation, downloads statement.","Buyers pay faster with clarity.","",
  "M","P1","Done","Built 2026-11-19: /p/{token}/statement (open and recently paid invoices of that buyer, total, CSV with formula-injection guard, reconciliation note to the owner), en/hi/kn.","None","None"),
 ("F-027","P1","Buyer portal","E-acceptance of credit terms","Buyer confirms 15 or up to 45 days with OTP consent; stored as evidence and sets the agreement flag.","A written agreement is the legal key to 45 days.","F-011",
  "M","P1","In progress","Built 2026-11-19: owner proposes 1 to 45 days with fixed wording; the buyer types a name and ticks on their invoice link; recorded with time and one-way fingerprints of network address and browser; evidence JSON with the wording hash, consent statement and audit-chain state; counts as the written agreement for invoices dated on or after acceptance (cautious reading of Q6). One-time code to the buyer's phone added 2026-11-23 (6 digits, 10 minutes, one a minute and three an hour, five tries, sent by SMS or a WhatsApp template named dueclock_code that must be approved; acceptance without a phone on file is recorded as unverified). Not built: wording reviewed by a lawyer; a live test of the code delivery; Hindi and Kannada versions; signing by a named authorised person.","Whether electronic consent satisfies 'written agreement'.","Domain reviewer"),
 ("F-028","P1","Buyer portal","Goods-received acknowledgement","One-click receipt confirmation that feeds the acceptance date.","Clock accuracy.","F-001",
  "S","P1","Done","Built 2026-11-19: buyer confirms the receipt date on the invoice page; stored as acceptance date and shown in History; changes the clock only if ruling Q1 is use_acceptance.","None","None"),
 ("F-029","P2","Intelligence","Payment-delay prediction","Per buyer and invoice; priors for cold start; explanations.","Know who pays late before it happens.","F-019",
  "L","P2","In progress","Built 2026-11-19: predict.py (conditioned, portfolio-shrunk empirical delay distribution), GET /v1/predictions, expected-payment line on the invoice page, worklist pattern. On synthetic portfolios it beats the buyer-average baseline (about 6% lower error, much better for invoices already late) and its 14-day probabilities are calibrated. Real payment history still needed to confirm.","Needs history volume.","Data"),
 ("F-030","P2","Intelligence","Daily collection worklist","Rank by expected recovery, interest accruing and relationship risk.","Owners act on a short list.","F-029",
  "M","P2","In progress","Built 2026-11-19 with rules (not prediction): ranked list with a reason per item, on the dashboard, a Today page and GET /v1/worklist. Still needed: an owner judging the top 10 useful; replace the scoring with F-029 predictions later.","None","None"),
 ("F-031","P2","Intelligence","13-week cash forecast","From promises and predictions with confidence bands.","Cash planning.","F-029, F-023",
  "M","P2","In progress","Built 2026-11-19: forecast.py (seeded simulation, weekly expected and 10-90% range, promise handling), GET /v1/forecast, Insights table; calibrated on synthetic data. Weekly error against real collections cannot be measured until history exists.","None","None"),
 ("F-032","P2","Intelligence","DSO, ageing, concentration analytics","Drill-down, buyer league table, exports.","Management view.","",
  "M","P2","Done","Built 2026-11-19: ageing, DSO, concentration, buyer league (API /v1/analytics, owner Insights page, CSV). No time-series trend or drill-down yet.","None","None"),
 ("F-033","P2","Intelligence","Section 43B(h) year-end planner","Supplier view: which buyers risk disallowance and when; buyer mode: payables to MSEs at risk.","Year-end leverage, unique to this law.","F-001",
  "M","P2","Done","Built 2026-11-19: year-end position per invoice and buyer (past limit, crosses by 31 March, within) with countdown, on the Insights page and API. Buyer-side payables mode is F-062; payment-basis timing awaits ruling Q3.","Interpretation needs review.","Tax reviewer"),
 ("F-034","P2","Intelligence","Tally anomaly detection","Duplicates, backdating, vanishing bills, amount drift.","Protects data quality.","",
  "M","P2","Done","Built 2026-11-19: changed amount, reversed payment, changed date/number/buyer, future-dated, late entry, duplicate suspects and reused numbers; deduplicated findings; review and dismiss on Insights and the API. Thresholds untuned on real data.","False positives.","None"),
 ("F-035","P2","Intelligence","Guard-railed message drafting","Template-bounded text generation with tone and language controls and human approval; evaluation set.","Better messages without policy risk.","F-010",
  "M","P3","In progress","Built 2026-11-22: tone-controlled drafting from fixed paragraphs (polite and firm reminders, formal demand and legal draft), no model; safety checks (threats, third-party pressure, false legal claims, pressure deadlines, amounts, dates and sections of law not supplied, missing sender or dispute path) run on every draft and on every human edit; edited text that fails cannot be downloaded. A 27-item red-team set is caught and 300 random invoices across all templates give zero violations. Tone checks added 2026-11-23 (shaming words, guilt or hardship pressure, three capitalised words in a row, repeated exclamation marks, vague threats in reminders). Not built: a language-model drafter; languages other than English; checks for subtle tone problems a person would see (these are word lists, not understanding).","Template policy.","None"),
 ("F-036","P2","Intelligence","Document extraction","OCR and extraction from PO, challan and agreements with confidence and review queue.","Fills fields from paper.","F-011",
  "L","P3","In progress","Built 2026-11-23 (API and invoice screen), text only, no OCR and no model: purchase orders, challans, agreements and proof-of-delivery papers uploaded as text files or PDFs with a text layer are read (document type, invoice, PO and challan numbers, delivery and invoice dates, GSTINs with check-digit validation, totals, credit days, receipt wording), each field with a confidence and the words it came from; compared with Tally as prompts to look (number, amount, buyer GSTIN, delivery date, credit days over 45); results wait in a review queue and the only thing that can be applied is credit days from an agreement, on a person's yes. Scans and images are refused with a plain reason. Not met: OCR, so scanned papers cannot be read; the acceptance test (field accuracy on 100 real documents) has not been run, only developer-written samples; the PDF reader is the pypdf package (degrades to a plain refusal if missing). Review page: a Papers read block on the invoice screen (managers and owners decide).","OCR quality.","None"),
 ("F-037","P2","Intelligence","Natural-language questions","'Who owes me over 45 days?' answered with cited rows via safe read-only queries.","Fast answers.","",
  "M","P3","In progress","Built 2026-11-20: ask in plain words (API and an Ask page); fixed read-only intents (overdue over N days, per-buyer, top buyers, due soon, totals, disputed, promised, interest, largest, counts), every answer cites its invoices, unknown questions refused with examples, no model and no generated SQL. 50+ questions checked against an independent query of the tables. Short follow-ups added 2026-11-24 ('and 30 days?', 'what about Orbit', 'top 2': rewritten into a full question from the previous one, the rewrite is shown as 'Read as', nothing guessed when it finds no match). Common Hindi, Hinglish and Devanagari phrasings added 2026-11-29 (answers stay English; unreviewed wording). Not built: free-form questions beyond the intent list, follow-ups that combine filters, Kannada phrasing, voice.","Injection safety.","None"),
 ("F-038","P2","Intelligence","Plain-language explanation of every calculation","Rule trace turned into reviewed sentences in en/hi/kn.","Trust.","F-010",
  "M","P2","In progress","Built 2026-11-19: plain sentences for every step of the calculation, each tied to its rule, shown on the invoice page and at /v1/invoices/{id}/explanation; every flag the engine can raise has an explanation (tested). Not built: review of the wording by an accountant (acceptance asks for 15 reviewed lines); translations.","Review time.","Native reviewers"),
 ("F-039","P3","Integrations","More accounting connectors","Busy, Marg, Zoho Books, QuickBooks, ERPNext, SAP B1, plus a CSV/Excel mapper.","Reach beyond Tally.","F-040",
  "XL","P2","Not started","3 connectors pass the conformance suite.","API access differs.","Vendor access"),
 ("F-040","P3","Integrations","Connector SDK and conformance suite","Record contract, test kit and sample connector.","Fast, safe new connectors.","",
  "M","P2","In progress","Built 2026-11-19: single-file SDK with the record contract (tested identical to the server's), read-only connector base, CSV and spreadsheet mapper for Indian formats, conformance suite with 8 failing and 5 warning checks, chunked upload, command line, guide. Column detection from headers added 2026-11-28 (the SDK finds invoice, date, party, amount, balance or paid columns in exports styled like other accounting tools; CLI `check export.csv` needs no mapping file; header wording is typical, not copied from any tool's real export). Not built: a second real connector verified against a real export; a connector marketplace; the stated one-day goal is untested with an outside developer.","None","None"),
 ("F-041","P3","Integrations","GST portal checks","GSTIN checksum and status, Udyam number checks via official APIs only.","Cleaner buyer data.","",
  "M","P2","In progress","Built 2026-11-19: offline GSTIN check (pattern, state code, PAN, check character) with a reason for each failure; supplier profile refuses a mistyped number; a bad buyer GSTIN in Tally data becomes one data check; the same GSTIN under two buyer names, and different GSTINs sharing one PAN (branches), become data checks (2026-11-23). Not built: GST portal status lookups (active, cancelled, registration date), PAN check against the buyer.","API availability.","Official access"),
 ("F-042","P3","Integrations","Opt-in Tally write-back","Generate reviewed Tally import XML for interest or notice vouchers; dry run; reversible; separate off-by-default mode.","Closes the loop without breaking the read-only promise.","F-003",
  "L","P3","In progress","Built 2026-11-23, API only and off unless DUECLOCK_TALLY_EXPORT=1: dry-run list of interest vouchers (new interest only, never repeated), a batch recorded and audited only after confirm=true, Journal-voucher XML (debits equal credits, names escaped, stable remote ids) for the accountant to import by hand, and a reversal file that deletes exactly one batch's vouchers. DueClock still never writes to Tally: the connector refuses anything but exports (tested) and the module makes no network call. Not met: the acceptance test (vouchers import and reverse on a real TallyPrime test company); the XML shape is unverified against Tally; no owner-screen page; notice vouchers not built; the accounting treatment of interest is the accountant's call.","Customers may refuse any write.","Real Tally"),
 ("F-043","P3","Integrations","TReDS invoice package","Export and eligibility check for TReDS platforms.","Immediate liquidity route.","F-011",
  "M","P3","In progress","Built 2026-11-22: eligibility check for open invoices (undisputed, not due within 7 days, tenor within 120 days, valid buyer and own GSTIN, Udyam number, proof of delivery or e-way bill, no open e-way bill problem, minimum size) with a reason for each failure, a zip package (neutral CSV, eligibility report, README), owner page and API. Not verified against any TReDS platform: the acceptance test (a platform sandbox accepts the package) is not met; platform formats and onboarding are unknown; whether the buyer is registered is asked, not known.","Platform formats.","Platform access"),
 ("F-044","P3","Platform","Public API v2, webhooks, SDKs, sandbox","OpenAPI, HMAC webhooks, Python and JS SDKs, sandbox tenant.","Partners build on us.","",
  "L","P2","In progress","Built 2026-11-19: signed outbound webhooks with retries and SSRF guards, per-key rate limit, Python and JavaScript SDKs, sandbox tenant, OpenAPI export, Integration_Guide. A third party completing an integration from the docs alone is untested.","None","None"),
 ("F-045","P3","Integrations","Digests and sheets","Email, calendar and Slack digests; Google Sheets sync.","Where owners already work.","",
  "S","P3","In progress","Built 2026-11-19: daily digest email (once a day after 8am IST, owner switch, goes only to the business email on file, no buyer contact details), receivables CSV for spreadsheets (formula-safe) from the owner screen and API. Per-person digests added 2026-11-24 (owner switches it on per team member on the Team page; goes to their own sign-in email, once a day after 8, independent of the business-address switch). Not built: Google Sheets sync, WhatsApp digest. Weekly Monday report added 2026-11-23 (opt-in, compares today's totals with the daily snapshot a week earlier; says so when there is no history).","None","None"),
 ("F-046","P3","Platform","RBAC, multi-user, maker-checker, SSO","Roles, approvals for firm notices, OIDC SSO, audit export.","Teams and auditors.","",
  "L","P2","In progress","Built 2026-11-19: users with email and password, roles owner/manager/accountant/viewer enforced by a request gate, approvals that hold firm reminders until a second person decides, audit export. OpenID Connect single sign-on added 2026-11-23 (code flow with PKCE, RS256 ID token checked for signature, issuer, audience, expiry, nonce and verified email, signs in only people already added as users or advisers, optional switch to require it instead of passwords; every owner-screen edit and every name recorded in a column or ledger is the signed-in person (tested); tested against a mock provider only). Not built: live test against a real provider (Google, Entra, Okta); SAML; automatic account creation from the provider; the notice templates the approvals were meant for (F-060).","None","None"),
 ("F-047","P3","Platform","Accountant console","One login, many client businesses, per-client permissions.","Accountants are the distribution channel.","F-046",
  "L","P2","In progress","Built 2026-11-19: adviser accounts (operator CLI, password asked for, never on the command line), one sign-in for many businesses, owner grants a role (manager, accountant or viewer, never owner) and can remove it at any moment, client list with outstanding, overdue, data checks, approvals waiting and last sync, role re-checked on every request so a revoke or disabled adviser ends access at once, actions recorded under the adviser's email, isolation tests. Firm-wide client list as CSV added 2026-11-22. Combined overdue-invoice sheet across an adviser's clients added 2026-11-23 (only granted clients, each client's audit log records the export). Bulk pause and resume of reminders added 2026-11-24 (tick clients; manager grant needed on each; confirmation box; 25 at most; sends nothing; audited in each client under the adviser's name). Not built: other bulk actions (deliberately: nothing that sends messages or changes money records in bulk).","None","None"),
 ("F-048","P3","Platform","DPDP Act compliance engine","Consent ledger, purpose limits, retention and erasure jobs, breach runbook, data-principal request flow.","Privacy by design.","",
  "L","P2","In progress","Built 2026-11-19: consent ledger (every grant and withdrawal, with source and time), buyer privacy page for withdrawing consent and asking for access or erasure, request queue for the owner, export of a buyer's data, erasure that anonymises while keeping what the Act on tax and accounts requires, retention job, breach report and tenant containment command. Per-business grievance contact added 2026-11-24 (name and email in Settings, shown in the footer of the buyer's invoice page; audited). Phone-code confirmation of access, correction and erasure requests added 2026-11-29 (code to the buyer's phone on file, same limits as the terms code; the owner sees confirmed or not confirmed; Hindi and Kannada lines unreviewed; no phone on file means the request is flagged not confirmed). Not built: lawyer-reviewed notice wording; confirmation by any channel other than the phone on file; escalation steps beyond the overdue flag. Grievance register CSV added 2026-11-24 (every request with deadline, days to close, answered in time, days late now; audited export).","Rules still evolving.","Privacy reviewer"),
 ("F-049","P3","Platform","Observability","Traces, metrics, SLOs, alerts, synthetic checks.","Know before customers do.","",
  "M","P2","In progress","Built 2026-11-19: Prometheus-format metrics (route templates only, no customer data), SLO evaluation with four alerts, Prometheus alert rules generated from the same table, scheduler freshness gauges, synthetic checks command, fault-drill tests where each alert fires and clears. Alert emails added 2026-11-22 (once per alert per 6 hours, cleared on recovery, retried on failure; set DUECLOCK_ALERT_EMAIL). Combined metrics across web workers and the scheduler worker added 2026-11-24 (DUECLOCK_METRICS_MULTIPROC=1: each process publishes a snapshot file; a scrape sums counters, keeps the worst gauge; SLO alerts use the combined view). Not built: distributed traces; a hosted dashboard and paging service (needs an account); SMS or pager delivery; cleanup of snapshot files from long-dead processes beyond a day (they stop counting after a day).","None","None"),
 ("F-050","P3","Platform","Encryption and key management","Field-level encryption for PII, KMS keys, per-tenant keys, encrypted backups, DR test.","Breach blast radius.","",
  "L","P2","In progress","Built 2026-11-19: per-tenant keys derived from a master key ring, AES-256-GCM on buyer and supplier contact details, webhook secrets and evidence, key rotation with re-encryption command, preflight check. Encrypted backups and a disaster-recovery drill added 2026-11-22 (SQLite customers and control database, one sealed file, verify, restore into an empty folder, drill that restores and checks every customer's audit chain and invoice count). Restore rehearsal added 2026-11-23: weekly, the newest backup is restored to a scratch folder and every customer's data opened and audit chain checked; a failure raises RestoreDrillFailing. Scheduled backups added 2026-11-23 (every N hours when the scheduler runs, verified by reading back, newest K kept, optional second folder for an off-site or mounted copy, page-level alert BackupStale if none succeeds within twice the interval). PostgreSQL customers: streaming encrypted pg_dump backup, verify and restore-into-empty added 2026-11-30 (dueclock.core.pgbackup; needs pg_dump/pg_restore on PATH; restore timing on a real host not measured). Not built: cloud key service (KMS); the SQLite archive still loads everything in memory; upload to cloud storage.","None","None"),
 ("F-051","P3","Platform","Scale-out jobs and scheduler","Queue workers, leader election for the scheduler, idempotency keys, rate limits.","Thousands of tenants.","F-005",
  "L","P2","In progress","Built 2026-11-20: scheduler leader lease in the control database (one server runs, others stand by, a crashed leader's lease lapses), customers processed by a thread pool with failures isolated, Idempotency-Key on API writes (replay, mismatch refused, in-flight 409, failures stay retryable, 24 hours), load test script. Measured: 1,000 customers x 5 overdue invoices, one pass 23 s, per-customer p95 0.12 s, SQLite file per customer, mock sender, 4 workers, one laptop. Scheduler worker outside the web process added 2026-11-23 (python -m dueclock.core.worker: loop, --once, --check heartbeat for a container health check). Not built: a job queue for work other than the scheduled passes; connections to PostgreSQL are now bounded (shared set per database, 2026-11-30); load test on PostgreSQL with real hosting; WhatsApp provider rate limits; the 1,000-customer test has not run against a hosted database.","None","None"),
 ("F-052","P3","Platform","Migrations and feature flags","Versioned migrations, zero-downtime changes, flags, canary.","Safe change.","",
  "M","P2","In progress","Built 2026-11-19: versioned additive migrations with a ledger and status endpoint, feature flags with owner override, environment setting and percentage rollout. Not built: canary routing, migration under load test.","None","None"),
 ("F-053","P4","Experience","Owner PWA","Mobile first, offline read, push, voice note to promise or dispute.","Owners live on phones.","",
  "L","P2","In progress","Built 2026-11-22: web app manifest, icons drawn in code, small service worker with an offline page, the owner screen's policy now allows only our own script file; install prompt and standalone display on a phone. Deliberately no offline reading of invoices (a cache on a shared or lost phone would keep buyers' details after sign-out). Not built: offline read (could be opt-in), push notifications, voice note to promise or dispute; installability and 3G behaviour not measured on a real phone or with Lighthouse.","None","None"),
 ("F-054","P4","Experience","WhatsApp owner bot","Daily digest, approve a step, mark paid, voice in Hindi/Kannada.","Zero-install control.","WhatsApp live",
  "L","P3","In progress","Built 2026-11-22: owner pairs one WhatsApp number with a one-time code made while signed in (15 minutes, bound to that number, hashed); from it the owner can ask questions, see who to chase, read the digest, pause or resume reminders, record a payment and approve or reject held reminders, with a YES read-back for every change; other numbers get no reply; 60 messages an hour per number; unpair and incident containment remove the phone. Tested with signed inbound payloads and a mock sender. Not built: voice notes in Hindi or Kannada; tested against live WhatsApp (no live account); WhatsApp's own message templates for owner-initiated alerts outside the 24-hour window; marking an invoice paid beyond a recorded payment.","Policy for business-initiated chats.","Meta access"),
 ("F-055","P4","Experience","More languages","Tamil, Telugu, Marathi, Gujarati, Bengali, Malayalam, Odia, Punjabi, each behind the review gate.","Reach.","F-010",
  "L","P3","Not started","Each language reviewed and snapshot-tested.","Review capacity.","Native reviewers"),
 ("F-056","P4","Experience","Accessibility and low bandwidth","WCAG 2.2 AA, large-font and voice readout, lightweight mode.","Everyone can use it.","",
  "M","P3","In progress","Built 2026-11-19: automated checks over every page (language, title, headings, labels, names, landmarks, skip link, table headers, no scripts, colour contrast of all stylesheet colours), text that scales with the browser setting, visible focus, compressed public pages, page-weight limits. Larger-text switch added 2026-11-22 (owner screen, remembered). Automated keyboard checks added 2026-11-28 (every form has a submit button, nothing interactive is taken out of focus or only reachable by mouse). Not built: a human audit with a screen reader; voice readout; a manual keyboard walk-through; larger text on buyer pages is built (F-055).","None","Accessibility audit"),
 ("F-057","P4","Experience","Interest clock visual and board report","Live counting view per invoice; one-click board-ready PDF.","Makes the cost of delay visible.","F-014",
  "M","P3","Done","Built 2026-11-19: interest-clock chart on the invoice page (inline SVG) and a printable Receivables report (/app/report, GET /v1/report) with the basis block. Saved as PDF through the browser print dialog; no server-side PDF.","None","None"),
 ("F-058","P5","Network","Verified-invoice network","Buyer confirmations shared; opt-in anonymised payment-behaviour index with k-anonymity.","Network effect.","F-026",
  "XL","P3","Not started","k-anonymity test; no buyer identifiable.","Privacy and fairness.","Privacy reviewer"),
 ("F-059","P5","Network","Filing pack for the facilitation council","Dossier of invoices, interest, evidence and notices in the required layout; status tracker.","From reminder to remedy.","F-011, F-014, F-060",
  "L","P3","In progress","Built 2026-11-19: filing pack zip per buyer (GET /v1/buyers/{id}/filing-pack, owner link): invoices, certificates, evidence, reminder and buyer-activity logs, readiness checklist (blockers and checks), hashes, offline verify. It is explicitly NOT the official form; a practitioner must review a dry run and map it to the council format. F-060 notices not built.","Format changes.","Domain reviewer"),
 ("F-060","P5","Network","Reviewed notice generator","Reminder, demand and draft legal notice templates, reviewer-approved, exportable.","Escalation path.","F-001",
  "M","P3","In progress","Built 2026-11-22: reminder, demand (Sections 15 and 16) and draft legal notice for an invoice, reproducible text with a hash, refused when the Act does not apply or nothing is overdue, owner page to read, edit, check and download, an approval-file mechanism that marks a template reviewed only when the reviewer's name, date and exact text hash match. No template is reviewed today: every output says DRAFT. PDF download with letterhead (business name, GSTIN, Udyam, email), page numbers and a draft warning on every page unless the template is reviewed, built 2026-11-23 (English and Latin-1 text only; other scripts need embedded fonts). Not built: lawyer sign-off (the acceptance test); Hindi and Kannada; sending the notice; delivery proof of service.","Review needed.","Domain reviewer"),
 ("F-061","P5","Network","Benchmarks","Anonymised sector DSO and delay benchmarks.","Insight no one else has.","F-058",
  "M","P3","In progress","Built 2026-11-20: opt-in sharing, groups by industry preset, nothing published below 10 businesses, medians and quartiles only, held-back groups not even counted, comparison card on Insights. Tested for leakage. Differencing protection added 2026-11-24: the business count is shown only in bands of 5; in monthly release mode (production default, DUECLOCK_BENCH_RELEASE=live|monthly) figures are frozen per calendar month and a group keeps its previous figures unless membership moved by 2 or more or 3 months passed, so one business joining or leaving changes nothing visible. Not built: any real data (no customers yet, so no benchmark exists today); protection against several colluding joiners (a statistical guarantee such as differential privacy); a legal review of the sharing consent wording.","None","None"),
 ("F-062","P5","Network","Buyer-side mode","Payables to micro and small suppliers, 45-day deadlines, 43B(h) exposure, half-yearly return data.","Second side of the market.","F-033",
  "XL","P3","Not started","Buyer sees every payable with deadline and exposure.","Scope.","Tax reviewer"),
 ("F-063","P5","Network","Industry packs","Presets for auto components, textiles, food, pharma: terms, seasonality.","Faster setup.","",
  "M","P3","In progress","Built 2026-11-19: twelve presets (auto components, textiles, food, pharma, engineering and fabrication, packaging and printing, chemicals and plastics, electrical and electronics, furniture and wood, leather and footwear, agro processing, other manufacturing; seven added 2026-11-24; note that more groups mean smaller benchmark groups, so fewer reach 10 sharing businesses) that pre-fill the activity and the terms days offered and suggest proofs to keep; never overwrites the owner's choice. Contents are general industry practice, not data. Not built: seasonality in the forecast, sector payment benchmarks (need real customers), more sectors.","None","None"),
 ("F-064","P1","Quality","Mutation tests and decision tables","Mutation testing on clock.py; statutory rules as executable decision tables that generate tests.","Rules are testable by non-developers.","F-001",
  "M","P1","Done","Built 2026-11-19: scripts/mutate_clock.py 24 mutants, 100% killed; reviewer-readable decision table (tests/core/decision_table_due_days.csv) drives 46 generated tests.","None","None"),
 ("F-065","P1","Quality","Rules-as-code documentation","Public rule IDs linked to statute sections and tests.","Transparency.","F-064",
  "S","P2","In progress","Built 2026-11-19: 13 rule IDs each with wording, the doc section, the implementing function and the pinning tests; the plain-language explanation of every invoice names the rule IDs it rests on (2026-11-23); a test fails if any link, function or test is missing or a flag has no rule; docs/Rules_Index.md is generated. Not built: reviewer sign-off per rule.","None","None"),
 ("F-066","P1","Engine","Coverage doctor","Explains why an invoice is not covered (trader, medium, registered after supply, wrong activity) and what to fix.","Fewer wrong expectations.","F-001",
  "M","P1","Done","Built 2026-11-19: coverage_doctor explains each reason with a fix; shown on the owner invoice page and in the API (coverage_doctor).","None","Domain reviewer"),
]

PENDING = [
 ("P-01","Customer-PC real Tally check","Run RUN_TALLY_CHECK.bat on a customer PC.","Owner","Open"),
 ("P-02","Native and CA review","Hindi and Kannada text; tax and MSMED sentences; sign the reviewer pack.","Owner","Open"),
 ("P-03","WhatsApp go-live","Meta credentials, webhook, template approvals.","Owner","Open"),
 ("P-04","Always-on host","Pick a no-card host and deploy; see F-005.","Owner","Blocked"),
 ("P-05","Windows installer test","Build, install and smoke on a real PC; see F-009.","Owner","Open"),
 ("P-06","Rotate exposed database password","If not done.","Owner","Open"),
 ("P-07","Set live customer's supplier profile","In Settings.","Owner","Open"),
 ("P-08","Clean local data and old app","Remove data/tenants/3d793795566e4639.db; optional fly apps destroy dueclock.","Owner","Open"),
 ("P-09","Delete Windows test VM","64 GB in UTM, blank-password account tester.","Owner","Open"),
 ("P-10","save-profile message","Say 'run setup first' when no config exists. Done 2026-11-23: tally-check --save-profile with no config prints 'Nothing saved ... Run setup first'.","Engineering","Done"),
 ("P-12","Upgrade web framework pins","fastapi is pinned below 0.116, which keeps Starlette below 0.42; advisories (from memory, verify with pip-audit) say Starlette before 0.40 has a multipart parsing DoS and before 0.47.2/0.49.1 has upload and Range-header DoS issues. Installed: fastapi 0.115.0, starlette 0.38.6. Needs permission to download newer packages, then the full suites. Mitigation already in: body size limits on /p/ and /app/.","Engineering","Blocked: needs a package download"),
 ("P-11","Credit period in Tally import test","Find the import field so the VM test covers credit days; see F-004.","Engineering","Open"),
 ("P-12","Bank-rate history","Verify all rows; see F-002.","Engineering","In progress"),
]

BUILT = [
 ("Statutory clock engine","Due date, interest 3x bank rate monthly rests, coverage, flags, trace","392+ tests"),
 ("Dated bank-rate table with stale warning","Two verified 2020 rows only","tests"),
 ("Reviewer test pack (xlsx)","Unsigned; now has a structured-ruling column (Q1-Q9)","tests"),
  ("Per-tenant API key scopes, expiry, revoke; log redaction; secret scanner (F-007)","connector/read/full keys; CLI create-key, list-keys, revoke-key; scan_secrets.py in CI","tests"),
 ("Language review ledger and production gate (F-010)","hi/kn stay draft until signed; sign-off invalidated by any text change","tests"),
 ("Reviewer rulings that drive the engine (F-001)","Undecided keeps old behaviour; ruling_ref on every result; intake from signed pack","tests"),
 ("Rate checker and confirm workflow (F-002)","Live RBI home page read: 5.75% matches; confirm needs source and name; RATE_BEFORE_TABLE flag","tests"),
 ("Independent interest cross-check (F-006)","Second calculator plus hypothesis tests","tests"),
 ("Tally connector, read-only by construction","Queue, hashes, vanish guard","tests"),
 ("tally-check and fixtures","PASS on TallyPrime 7.2 Educational in a Windows VM; fixture real_prime-7.2.xml","tests"),
 ("Roles and approvals, webhooks and SDKs, send-time optimiser (F-046, F-044, F-022)","rbac.py, webhooks.py, sandbox.py, sendtime.py, sdk/","tests"),
 ("Encryption, privacy, migrations and flags, adviser console (F-050, F-048, F-052, F-047)","vault.py, privacy.py, breach.py, migrations.py, flags.py, advisers in store.py","tests"),
 ("Online terms acceptance, plain explanations, GSTIN checks, digest, rules index (F-027, F-038, F-041, F-045, F-065)","gstin.py, explain.py, digest.py, rule_index.py, terms in store.py","tests"),
 ("Observability, connector SDK, industry packs, accessibility (F-049, F-040, F-063, F-056)","metrics.py, synthetic.py, sdk/python/dueclock_connector.py, packs.py, a11y.py","tests"),
 ("Scale-out, plain-language questions, sector benchmarks (F-051, F-037, F-061)","leases and idempotency in store.py, scheduler.py, questions.py, benchmarks.py, scripts/load_test.py","tests"),
 ("WhatsApp owner bot, e-way bill delivery proof (F-054, F-012)","owner_bot.py, ewaybill.py, owner_bot table in store.py","tests"),
 ("Buyer WhatsApp assistant, notice generator and drafting guard-rails (F-024, F-060, F-035)","buyer_assistant.py, notices.py, policy.py","tests"),
 ("TReDS package, installable owner app, larger text (F-043, F-053, F-056)","treds.py, pwa.py, text size in owner_pages.py","tests"),
 ("Encrypted backups and recovery drill, alert emails, firm-wide adviser CSV (F-050, F-049, F-047)","backup.py, alerting.py, clients.csv","tests"),
 ("Scheduled backups, OpenID Connect sign-in, larger text on buyer pages (F-050, F-046, F-055)","backup.run_scheduled, oidc.py, buyer_page.py","tests"),
 ("Tally interest-voucher files with dry run and reversal (F-042)","tally_vouchers.py, tally_batches in store.py","tests"),
 ("Document reading with review queue (F-036)","extract.py, extractions in store.py","tests"),
 ("Dispute outcomes and timers (F-025), privacy requests in the digest (F-048)","disputes.py, worklist.py, digest.py","tests"),
 ("Weekly report with daily snapshots (F-045), PDF notices (F-060)","digest.snapshot_and_weekly, pdfwrite.py","tests"),
 ("Phone code for terms acceptance, restore rehearsal, rule IDs in explanations, cross-client overdue sheet, buyer-overlap data checks (F-027, F-050, F-065, F-047, F-041)","terms_otps in store.py, scheduler._rehearse, explain.py, clients/invoices.csv, anomalies.find_buyer_overlaps","tests"),
 ("Adjustment form, delivery receipts, promise reliability, filing pack (F-017, F-021, F-023, F-059)","Owner form; SMS and WhatsApp receipts with fallback; promises.py; filing_pack.py","tests"),
 ("Payment prediction, cash forecast, onboarding checklist (F-029, F-031, F-008)","predict.py, forecast.py, onboarding.py","tests"),
 ("Worklist, data checks, interest clock, board report (F-030, F-034, F-057)","Today page, Data checks on Insights, invoice chart, /app/report","tests"),
 ("Buyer statement, goods received, insights, year-end planner (F-026, F-028, F-032, F-033)","Buyer pages and owner Insights","tests"),
 ("Settlement what-if (F-016)","Waiver, discount, part payment under both allocation rules","tests"),
 ("Adjustments in interest (F-017)","Dated payments, credit notes, TDS; independent model check","tests"),
 ("Multi-channel reminders (F-021)","SMS, email, preference, consent, fallback","tests"),
 ("UPI link, QR, payment reference (F-018)","QR decodes; matcher uses reference","tests"),
 ("Rule sets, impact report (F-015)","Effective-dated parameters; POST /v1/impact","tests"),
 ("Mutation score and decision table (F-064)","100% of 24 clock mutants killed","script"),
 ("Evidence vault and bundle (F-011)","Files per invoice, hashed bundle, owner screen","tests"),
 ("Matching benchmark (F-019)","Synthetic labelled credits; truncated-name and cheque-narration fixes","tests"),
 ("Tamper-evident audit log (F-013)","Hash chain, verify API and CLI, anchors","tests"),
 ("Coverage doctor (F-066)","Reasons and fixes on invoice page and API","tests"),
 ("Signed calculation certificate (F-014)","Recomputable JSON and printable page","tests"),
 ("Credit periods from Tally (F-004)","BILLDUE minus bill date, proven on TallyPrime 7.2; owner screen hint","tests"),
 ("Company-list TDL request","Real reply shape handled","tests"),
 ("Windows packaging","PyInstaller, Inno Setup, DPAPI key, Task Scheduler; untested on a PC","tests"),
 ("Shared database layer","SQLite and PostgreSQL schema, RLS lock-down, savepoints","3 Postgres passes"),
 ("Control plane in PostgreSQL","Keys, tenants, scans; isolation guarded by tests","tests"),
 ("Supabase connection","Both schemas pass db-check","manual"),
 ("Production guard and scheduler","Preflight, health and ready, cron route","tests"),
 ("Buyer pages en/hi/kn","hi/kn machine-drafted, unreviewed","tests"),
 ("Supplier profile validation and settings form","GSTIN, Udyam, VPA, dates","tests"),
 ("Reminder cadence with one-step idempotency","Unique index per invoice and step","tests"),
 ("WhatsApp templates S1-S7, P1","Drafts; not live","tests"),
 ("Owner screens and dashboard","CSRF, audit","tests"),
 ("Deploy files","Docker, Fly, Render, Vercel; only Fly was run","manual"),
]

RISKS = [
 ("R-01","Statutory interpretation (acceptance date, rate policy, dispute pause, e-consent as written agreement)","Engine rulings wrong","Reviewer pack and F-001; flags stay visible until ruled","Open"),
 ("R-02","Real Tally variation across releases and setups","Parser fails in the field","F-003 matrix; custom request template; diagnostic folder","Open"),
 ("R-03","Reminders fail when the host sleeps","Missed reminders","F-005; health probe","Open"),
 ("R-04","WhatsApp template rejection or policy change","Reminder channel lost","F-021 multi-channel; template tracker","Open"),
 ("R-05","Unreviewed regional text","Wrong wording to buyers","F-010 send gate","Mitigated"),
 ("R-06","Secrets in screenshots or logs","Key compromise","F-007; rotation","Open"),
 ("R-07","Buyer privacy in network features","Harm and legal exposure","k-anonymity tests; opt-in; privacy review","Open"),
 ("R-08","Write-back breaks the read-only promise","Customer trust","Opt-in, off by default, dry run, reversal","Open"),
]


def style_header(ws, row=1):
    for c in ws[row]:
        c.fill, c.font, c.border = HDR, HF, BORDER
        c.alignment = Alignment(wrap_text=True, vertical="center")


def table(ws, headers, rows, widths, edit_cols=()):
    ws.append(headers)
    style_header(ws)
    for r in rows:
        ws.append(list(r))
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = BORDER
            if c.column in edit_cols:
                c.fill = EDIT
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


wb = Workbook()
ws = wb.active; ws.title = "Start Here"
for r in [
 ("DueClock: Product Roadmap Tracker (v1, 19 Nov 2026)", ""),
 ("Purpose", "One place for what is built, what is pending, and the feature plan to make DueClock the most capable receivables product for micro and small manufacturers on Tally."),
 ("Scope", "Technical product plan only. Each feature has a testable 'Done when'. Statutory rulings need a named reviewer; those rows say so in 'External'."),
 ("Sheets", "Dashboard (formulas) | Roadmap (phases and exit criteria) | Features (backlog, yellow = edit) | Pending (open items) | Built (what exists) | Risks."),
 ("Principles", "1 Read-only on the customer's books. 2 Every number carries its rule trace. 3 No rule is decided by the developer alone. 4 Nothing ships to buyers unreviewed. 5 Every feature has a measurable acceptance test."),
 ("Status values", "Not started | In progress | Blocked | Done | Dropped"),
 ("Priority", "P0 do now | P1 next | P2 later | P3 option. Effort: S under 3 days, M under 2 weeks, L under 6 weeks, XL longer."),
 ("Update routine", "Edit the yellow cells in Features and Pending. To regenerate from code, edit scripts/make_roadmap_tracker.py and run it."),
]:
    ws.append(list(r))
ws.column_dimensions["A"].width = 22; ws.column_dimensions["B"].width = 120
ws["A1"].font = Font(bold=True, size=14)
for row in ws.iter_rows(min_row=2):
    row[0].font = Font(bold=True)
    for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")

dash = wb.create_sheet("Dashboard")
rm = wb.create_sheet("Roadmap")
ft = wb.create_sheet("Features")
pd_ = wb.create_sheet("Pending")
bt = wb.create_sheet("Built")
rk = wb.create_sheet("Risks")

table(rm, ["Phase", "Name", "Goal", "Exit criteria", "Features", "Done", "% done"],
      [(p, n, g, e, f'=COUNTIF(Features!B:B,A{i})', f'=COUNTIFS(Features!B:B,A{i},Features!J:J,"Done")', f'=IF(E{i}=0,0,F{i}/E{i})')
       for i, (p, n, g, e) in enumerate(PHASES, 2)], [8, 28, 60, 60, 10, 8, 9])
for r in range(2, 2 + len(PHASES)): rm.cell(r, 7).number_format = "0%"

table(ft, ["ID", "Phase", "Theme", "Feature", "What it does", "Why it wins", "Depends on", "Effort", "Priority", "Status", "Done when", "Risk or unknown", "External"],
      F, [7, 7, 13, 30, 60, 38, 14, 7, 8, 12, 46, 36, 18], edit_cols=(8, 9, 10))
n = len(F) + 1
for col, lst in (("J", '"Not started,In progress,Blocked,Done,Dropped"'), ("I", '"P0,P1,P2,P3"'), ("H", '"S,M,L,XL"')):
    dv = DataValidation(type="list", formula1=lst, allow_blank=False); ft.add_data_validation(dv); dv.add(f"{col}2:{col}{n + 100}")
ft.conditional_formatting.add(f"J2:J{n+100}", CellIsRule(operator="equal", formula=['"Done"'], fill=PatternFill("solid", bgColor="C6EFCE")))
ft.conditional_formatting.add(f"J2:J{n+100}", CellIsRule(operator="equal", formula=['"Blocked"'], fill=PatternFill("solid", bgColor="FFC7CE")))
ft.conditional_formatting.add(f"J2:J{n+100}", CellIsRule(operator="equal", formula=['"In progress"'], fill=PatternFill("solid", bgColor="FFEB9C")))

table(pd_, ["ID", "Item", "Detail", "Owner", "Status"], PENDING, [7, 38, 70, 14, 12], edit_cols=(4, 5))
dv = DataValidation(type="list", formula1='"Open,In progress,Blocked,Done"'); pd_.add_data_validation(dv); dv.add("E2:E200")
table(bt, ["Capability", "State and caveat", "Evidence"], BUILT, [44, 80, 18])
table(rk, ["ID", "Risk", "Impact", "Mitigation", "Status"], RISKS, [7, 70, 30, 50, 12], edit_cols=(5,))

dash.append(["Dashboard", ""]); dash["A1"].font = Font(bold=True, size=14)
rows = [
 ("Features in backlog", "=COUNTA(Features!A2:A500)"),
 ("Done", '=COUNTIF(Features!J2:J500,"Done")'),
 ("In progress", '=COUNTIF(Features!J2:J500,"In progress")'),
 ("Blocked", '=COUNTIF(Features!J2:J500,"Blocked")'),
 ("Not started", '=COUNTIF(Features!J2:J500,"Not started")'),
 ("% done", "=IF(B2=0,0,B3/B2)"),
 ("P0 not done", '=COUNTIFS(Features!I2:I500,"P0",Features!J2:J500,"<>Done")'),
 ("External dependency still open", '=SUMPRODUCT((Features!M2:M500<>"None")*(Features!M2:M500<>"")*(Features!J2:J500<>"Done"))'),
 ("Pending items open", '=COUNTIFS(Pending!E2:E200,"<>Done",Pending!E2:E200,"<>")'),
 ("Open risks", '=COUNTIF(Risks!E2:E200,"Open")'),
]
for r in rows: dash.append(list(r))
dash["B7"].number_format = "0%"
dash.append([]); dash.append(["By theme", "Features", "Done"])
for c in dash[dash.max_row]: c.font = Font(bold=True)
for t in sorted({f[2] for f in F}):
    r = dash.max_row + 1
    dash.append([t, f'=COUNTIF(Features!C:C,A{r})', f'=COUNTIFS(Features!C:C,A{r},Features!J:J,"Done")'])
dash.column_dimensions["A"].width = 36; dash.column_dimensions["B"].width = 14; dash.column_dimensions["C"].width = 10

wb.save(OUT)
print("saved", os.path.abspath(OUT), len(F), "features")
