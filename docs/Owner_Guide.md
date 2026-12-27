# Owner guide

For the business owner or accountant using the web screen (`/app`).

## First day
The **Getting started** banner on Collections (and the page it links to, `/app/start`) ticks off the steps from real state: Tally connected, bills arriving, business profile, a buyer's consent, a first buyer link, then the optional ones (UDYAM date and UPI ID, WhatsApp, a bank statement).
1. Install the Tally connector on the PC that runs TallyPrime (see `Connector_Guide.md`). It reads your bills; it never changes Tally.
2. Sign in at `/app` with the key you were given (shown once; keep it like a password).
3. **Settings > Business profile:** business name, category (micro or small), what you do (manufacturing or services), Udyam registration date, UPI ID, phone, email. These decide whether the payment-law clock applies; the screen previews the effect. If it says "Not covered", read why on any invoice page.
4. After the first sync, **Collections** lists open invoices with due dates, days overdue, interest and badges.

## Reading an invoice page
- **Due date and statutory rule:** 15 days from delivery unless you hold a written agreement for up to 45.
- **Why this rule applies:** plain explanation and what you can change.
- **How this was worked out:** the step-by-step trace. **Calculation certificate** (print or JSON) lets anyone recompute the numbers.
- **Tally shows N-day terms:** Tally's credit period is only a hint. Record the agreement (with its days, 1 to 45) only if you really hold a written one; the clock changes only then.

## Collecting
- **Consent:** reminders go only to buyers you confirm have agreed. Tick the confirmation under *Reminders and terms*; optionally add SMS or email (only if the buyer agreed to those too), an email address and a preferred channel. Withdraw consent any time.
- **Cadence:** five steps (a heads-up before the due date, on the due day, 3 days overdue, 10 days overdue, 30 days overdue), sent between 9:00 and 19:00 IST, at most one message per buyer per day, with a thank-you when the buyer promises a date and a receipt when paid. Pause per invoice or globally; it stops when the invoice is paid or disputed.
- **Buyer link:** the buyer sees the invoice, a UPI pay button and QR code, can confirm the date the goods arrived, promise a date, raise a dispute (and add up to 3 photos or papers to it), or open a statement of all their invoices from you (and tell you if it does not match their records). You see what they did in History.
- **Payments:** *Payments* imports a bank statement (CSV, in the column layouts banks export; only money that came in is read). Each credit gets suggested invoices with reasons; confirm, reject or assign by hand. Confirming stops reminders immediately, before Tally shows the payment. Undo is available.

## Buyers, and each buyer's page
**Buyers** (top menu) lists who owes you, how much is late, and whose consent is still missing. Open a name for their page:
- what they owe and on which bills, a **Call** link for their number, and a **statement to send them** (print it or save it as PDF, or download the CSV; DueClock does not send it);
- **Write down a follow-up:** a call, visit or message, what happened, a note, the date they named (tick the bills it covers: reminders for them wait until then, and a consented buyer gets one confirmation) and a day to call again. Today brings the buyer back on that day. Deleting a note you wrote by mistake also lifts the hold it created;
- their mobile and email. Changing the number removes their consent, because it was given for the old one.

One phone number is one person: two ledgers with the same number get one reminder a day between them, and when that person says stop, it covers both, including a ledger you later rename in Tally. Only a fresh yes starts messages again.

## Today, data checks and the report
- **Today** (top menu, and a short list on Collections): who to chase, in order, with a reason for each: broken promises and overdue balances first, then reminders about to go out; invoices waiting on a promise or a dispute come last.
- **Data checks** (bottom of Insights): things in the Tally data that changed or look unusual (an amount changed, a payment reversed, a likely duplicate, a back-dated entry). Look, then press *Looks fine*.
- **Expected payment** (invoice page) and **Expected collections, next 13 weeks** (Insights): when each buyer is likely to pay, from how late they paid before, and a weekly cash forecast with a range. They are estimates for planning; with little history they lean on the average of all your buyers, and payment dates guessed from Tally balance drops make them less sharp.
- **Interest clock** (invoice page): a chart of interest since the due date, rising at each monthly rest; the dot is today.
- **Report** (top menu): a one-page receivables report for a meeting; use the browser's Print and Save as PDF. Its last section says which rules, rates and reviewer rulings the figures rest on and which legal questions are still open.

## Team and approvals
**Team** (owner only) adds people with a role: owner, manager (everything except people and the business profile), accountant (payments, bank matches, adjustments, evidence) or viewer (read only). People sign in with email and password; the company key still works and counts as owner. **Approvals** can hold the firm reminders (10 and 30 days overdue) until a manager or owner approves them; the person who asked cannot approve their own request. The audit log can be downloaded as CSV from Team.

## Terms, explanations and the digest
**Buyer accepts terms online** (invoice page, under Reminders and terms): propose 1 to 45 days; the buyer reads fixed wording, types their name and ticks on their invoice link. It is recorded with the time and fingerprints, and counts as the written agreement for invoices dated on or after that day. Download the evidence as JSON.
**How this was worked out** (invoice page): plain sentences for each step with the rule behind it. It describes what the calculation did; it is not advice.
**Daily digest** (Settings): one email a day after 8 in the morning to your business email; **Download receivables as a spreadsheet** gives a CSV of open invoices.
A mistyped GSTIN in your profile is refused with the reason; a bad buyer GSTIN from Tally shows up under data checks.

## WhatsApp bot and e-way bills
**WhatsApp owner bot** (Settings, owner only): enter your number, get a code, send `PAIR <code>` from that phone. Then send `help`, `today`, `digest`, `approvals`, `pause`, `resume`, `paid INV/12 5000` or a question like "who owes me over 45 days?". Anything that changes records is read back and needs YES within 10 minutes. Only the paired phone is answered; remove it any time.
**E-way bill check**: on an invoice, upload the e-way bill or e-invoice JSON as evidence of kind EWAY_BILL. If Tally's delivery date is before the goods were dispatched, or the invoice date or buyer GSTIN differs, it appears under data checks. It shows dispatch, not delivery.

## TReDS, phone app and larger text
**TReDS** (menu): which open invoices look ready to offer for invoice financing on a TReDS platform, and why the others are not; download a package (neutral CSV and a report). Not checked against any platform, and it cannot know whether your buyer is on one. It is not financial advice.
**On your phone**: open DueClock in the phone's browser and choose Add to Home Screen. Without a connection it shows an offline page; invoices are never stored on the phone.
**Larger text**: the link at the top of every page; remembered on this browser.

## Buyer replies and draft notices
**Buyers can reply** to a WhatsApp reminder: STATUS, PAY, a date ("20 Jan", "kal"), a problem ("goods not received"), "already paid", "call me" or STOP. Dispute, paid and promise show on the invoice like the buyer page does; "call me" appears in the history; STOP ends reminders to that buyer. Only the number the reminder went to is answered.
**Draft a notice** (invoice page): a reminder (polite or firm), a demand notice under Sections 15 and 16, or a draft legal notice for a lawyer. The text uses only the invoice's own numbers and is the same every time for the same day. Edit it, press **Check my text** (it refuses threats, pressure, and amounts, dates or laws that did not come from the invoice), then download it. DueClock never sends it. Every output says DRAFT: no wording has been reviewed by a lawyer.

## Ask and compare
**Ask** answers plain questions such as "Who owes me over 45 days?", "How much does Zenith owe?", "Top 5 buyers by outstanding", "What is due in the next 7 days?". Answers come from fixed queries on your invoices and list the invoices behind them; if it does not recognise a question it says so.
**How you compare** (Insights): choose an industry preset and turn on anonymous sharing. Nothing is shown until at least 10 businesses in your industry share, and then only medians and quartiles, never another business.

## Industry preset
Settings, **Industry preset**: pick auto components, textiles, food, pharma or other manufacturing. It pre-fills what you do and the payment terms you offer buyers, and suggests which proofs to keep. It never changes what you already set, and you still choose micro or small yourself. The legal rules do not change by industry.

## Advisers and privacy
**Advisers** (on the Team page, owner only): your accountant gets an adviser account from the DueClock operator, then you type their email and choose manager, accountant or viewer. They sign in once and see a list of every business that gave them access; opening yours shows a banner and everything they do is recorded under their email. Remove access at any time; it stops at once.
**Privacy** (owner acts, others read): a buyer can withdraw consent, or ask for their data or for erasure, from the link in their message. Requests appear here. Export gives you their data; erase removes contact details and keeps the invoice records the law requires, and says what was kept.

## Insights
**Insights** (top menu) shows ageing (how much is due, 1 to 30, 31 to 60, 61 to 90 and over 90 days overdue), days sales outstanding, who owes the most, a buyer league (overdue amount, worst and average days late; CSV download) and the **year-end position**: which invoices are already past the 15/45-day limit and which will be by 31 March. It is information for a collection call; whether paying after year-end helps the buyer is awaiting a reviewer.

## Tools
- **What if (settlement):** try paying in full with part of the interest waived or an early-payment discount, or a part payment. Part payments show both ways of applying money (interest first, principal first) until a reviewer rules.
- **Payments and adjustments** (invoice page): add a payment, credit note, TDS deduction or advance with its real date; replace the guessed dates that come from Tally balance drops. Interest then follows the balance day by day.
- **Filing pack:** from an invoice with overdue siblings, *Filing pack for this buyer* downloads a zip for a practitioner: calculations, evidence, every reminder and buyer response, and a checklist of what is missing (no proof of delivery, an agreement not attached, open legal questions). It is not the official application form.
- **Evidence:** attach proof of delivery, e-way bill, purchase order, agreement or correspondence (pdf, image, txt, csv, json, eml, xlsx, docx; 5 MB each; 25 per invoice). **Download evidence bundle** gives a zip with the files, hashes and the certificate; anyone can check it offline.
- **Free exposure scan:** the public page `/exposure-scan` scans a payables list for year-end exposure without an account.

## Limits to know
- Interest and due dates follow the rules as implemented; open legal questions show as review flags until a reviewer decides. Do not send a legal demand on a flagged number without checking.
- Hindi and Kannada buyer pages and messages are drafts until reviewed; in production buyers see them only after sign-off.
- Adjustments (part payments, credit notes, TDS) with approximate dates show a flag; enter the real date under *Payments and adjustments* on the invoice.

## Interest vouchers for Tally (accountant, optional)
Off unless the operator sets `DUECLOCK_TALLY_EXPORT=1`. DueClock never writes to Tally. `GET /v1/tally/interest-vouchers/preview` lists the interest vouchers it would propose (only interest not already handed over); `POST /v1/tally/interest-vouchers` with `confirm: true`, your company name and two ledger names records a batch; `GET /v1/tally/batches/{id}/vouchers.xml` downloads the file. Your accountant decides whether interest is booked at all and in which ledgers, imports the file into a TEST company first, and only then the live one. `POST /v1/tally/batches/{id}/reverse` returns a file that deletes exactly that batch's vouchers. The file format has not yet been tried on a real TallyPrime.

## Reading papers you upload (optional)
Shown as a "Papers read" block on the invoice screen, with a button to record the agreement's credit days or dismiss (managers and owners).

API:
Uploading a purchase order, agreement or proof of delivery as a text file or a PDF that has a text layer reads it: numbers, dates, GSTINs, totals and credit days, each with how sure the reader is and the words it came from. Differences from Tally appear as prompts to look at (`GET /v1/invoices/{id}/extractions`). Nothing changes by itself. If an agreement states credit days, `POST /v1/extractions/{id}/decide?apply=true` records them as a written agreement (capped at 45 days): say yes only if the signed agreement exists. Scanned images and PDFs without text are refused: reading them needs OCR, which is not built.

## Weekly report and PDF notices
Under Settings you can switch on a Monday email (after 8 in the morning, to the business email) that says how outstanding, overdue and interest moved since last week and what to chase first. On the notice page, once your text passes the safety checks, "Download as PDF" gives a printable letter with your business name, GSTIN, Udyam number and email at the top; until a lawyer-reviewed template is approved every page says it is a draft. DueClock never sends the notice.

**Disputes card (Insights):** how many disputes were raised, how many closed, the median days to close, how they ended and the reasons buyers gave. Counts only; DueClock does not decide who is right. Files a buyer adds show in the invoice's evidence list as "Buyer".

**Team digest and data contact:** on Team you can switch the daily digest on for any person (it goes to their own sign-in email). In Settings, "Who buyers write to about their data" sets the name and email shown at the bottom of every buyer page.

**Ask follow-ups:** after a question you can type a short follow-up such as "and 30 days?", "what about Orbit" or "top 3"; the page shows how it was read.

**Advisers:** on the client list, tick clients where you are a manager and pause or resume their reminders together (confirmation required; each client's audit log shows it under your name).

## Buyer phone numbers and emails
Tally often has no buyer mobile numbers. Under Settings, "Buyer contacts" takes a pasted CSV (first row: Buyer, Mobile, Email) and shows what would change before anything is saved. Names must match your buyers exactly; two buyers with the same name are skipped, never guessed. A number or email already on file stays unless you tick "replace". Adding a number does not give consent: record consent on the buyer separately, because reminders only go to buyers who agreed.

## Bank statements as PDF
Payments accepts a statement PDF as well as CSV, if its text can be selected (a scan cannot be read). Credits are read from the running balance; any row it cannot classify as a credit or a debit is skipped and never guessed. Check each suggested match as usual before confirming.

## When a buyer asks about their data
Access, correction and erasure requests now send a 6-digit code to the buyer's phone on file. The Privacy page shows "Confirmed by a code sent to the buyer's phone ending …" or "Not confirmed by phone code": check who is asking before releasing or erasing anything that is not confirmed. Stopping reminders needs no code.

## Your data, and staying signed in
- **Download everything:** Settings, "Your data", "Download all my data (zip)" (owners only). The zip holds spreadsheets for invoices, buyers with their phone numbers and emails, adjustments, bank credits and matches, reminders sent, what buyers did on their pages, consent, payment-term agreements, privacy requests, your business details and the audit log, plus the evidence files you uploaded. Amounts are in rupees. The file contains buyer contact details, so keep it somewhere private. Each download is recorded in the audit log.
- **Signing out by itself:** after 2 hours without opening or sending anything on the owner screen you are asked to sign in again; if you keep working you stay signed in, for at most 12 hours in a row. Whoever runs your server can change the 2 hours (`DUECLOCK_SESSION_IDLE_MINUTES`).
- **Very large amounts:** an invoice or payment above ₹10,000 crore is refused as a probable typing mistake.
