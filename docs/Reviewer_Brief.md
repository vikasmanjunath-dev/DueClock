# DueClock: brief for the reviewing CA / lawyer (prepared 27 Dec 2026)

> Prepared by an AI drafter. **Nothing here is approved.** A named CA or lawyer decides each question and records it in the rulings.
> Code line references are as of the morning of 27 December 2026. Fixed since then: A1 (rate row added, still unconfirmed), A3, A4 (for bills whose limit ended before 31 March), A5, and the prototype wording in A6. The prototype's fixed 19.5% and everything in part B are unchanged.

Nothing here is a ruling. "Tentative view" is an AI drafter's opinion to be checked. Code references are to the tree as read on 27 Dec 2026. No files in the repo were changed.

Worked example unless stated: Rs 1,00,000; delivery 1 Apr 2026; registered Micro manufacturer; no written agreement; unpaid at 30 Jun 2026; code default = due 16 Apr, 75 days overdue, 16.5% a year, interest Rs 3,475.44. Figures were computed by running the engine, except where marked "hand calculation".

## A. Urgent items (not open questions)

1. **Bank Rate table is out of date.** rbi.org.in/home.aspx showed Bank Rate **6.25%** on 27 Dec 2026. A secondary report of RBI circular RBI/2026-27/322 (https://taxguru.in/rbi/rbi-hikes-repo-rate-6-percent-sdf-5-75-percent-msf-6-25-percent.html) dates the 50 bp rise 4 Dec 2026, effective immediately (the circular itself was not read). The table ends at 5.75% (`dueclock/core/rates.py:41`) and `HISTORY_VERIFIED_THROUGH` is 19 Nov (`rates.py:43`), so no stale flag fires until 18 Jan 2027. Example: delivery 1 Dec 2026, due 16 Dec, as of 15 Jan 2027: code Rs 1,437.50 (17.25%), with a 6.25% row Rs 1,562.50 (18.75%).
2. **Income-tax Act 1961 is repealed from 1 April 2026.** See part C.
3. **Year of the 43B(h) effect is wrong in one screen.** `core/explain.py:75` prints the financial year of the **as-of date** (`clock.py:297`). For a bill of FY 2025-26 viewed today it says FY 2026-27. `core/buyer_routes.py:81-86` uses the year of the **due date**. Both differ from the year the expense was incurred.
4. **A late-paid bill loses its year-end flag.** Exposure is computed only from the balance still unpaid (`clock.py:289`, `core/analytics.py:88`, `core/scan.py:155`). A bill paid late in April, after 31 March, shows no exposure for the earlier year, although s.37(2)(g) / 43B(h) moves the deduction to the year of payment.
5. **Scanner treats a 60-day agreement as no agreement.** `core/scan.py:152` falls back to the default (15 days); the engine caps at 45 (`clock.py`, `AGREEMENT_CAPPED`). The two give different due dates for the same bill.
6. **The legacy app is still runnable** (`run_server.py` starts `dueclock.app:app`) and hard-codes 6.5% bank rate / 19.5% (`dueclock/engine.py:18-20`, `app.py:507,860`), with no rulings. `samadhaan_drafter.py:72-73` asserts in a petition that goods were accepted without dispute, with no check of any fact. `samadhaan_drafter.py:87-89` attributes the non-deductibility of interest to s.23 "read with s.43B(h)"; s.23 does that alone. `cadence.py:85` states that the claim "is scheduled for automated submission" to Samadhaan.

## Primary sources read

- **MSMED Act 2006**, Gazette scan: https://samadhaan.msme.gov.in/WriteReadData/DocumentFile/MSMED2006act.pdf (quotations below transcribed by eye from page images; original text, later amendments as noted).
- **MSMED (Amendment) Act 2026** (No. 16 of 2026, assent 13 Aug 2026): https://www.msme.gov.in/static/uploads/2026/09/96a576af2b06519ec2f248c310fcfdfb.pdf
- **Income-tax Act 2025**, Gazette reproduction on ICAI's server: https://resource.cdn.icai.org/87647dtc-aps2139-inceome-tax-act-2025.pdf (as enacted; Finance Act 2026 changes to s.37 not checked; incometaxindia.gov.in refused the request).

## B. The open questions

### Q1. Does the period run from acceptance rather than delivery?
**Words.** s.2(b): "appointed day" is "the day following immediately after the expiry of the period of fifteen days from the day of acceptance or the day of deemed acceptance". Day of acceptance means "(a) the day of the actual delivery of goods or the rendering of services; or (b) where any objection is made in writing by the buyer regarding acceptance of goods or services within fifteen days from the day of the delivery of goods or the rendering of services, the day on which such objection is removed by the supplier". Deemed acceptance (no written objection in 15 days) is the day of actual delivery.
**Readings.** The text largely answers this: the start is delivery, and moves only if a written objection is made within 15 days, in which case it is the day the objection is removed. The reading "any recorded acceptance / GRN date" has no support in s.2(b). What remains for judgement: what counts as an objection (a Bombay HC decision reportedly treated observations for improvement as not an objection; secondary summary only, not read).
**Code.** `clock.py:171-179`: ignores `acceptance_date` by default. Ruling `use_acceptance` (`rulings.py:22`) applies **any** differing date, with or without an objection, even one months later.
**Effect.** Recorded date 11 Apr. No objection: statute due 16 Apr, Rs 3,475.44 (default is right). Timely objection removed 11 Apr: statute due 26 Apr, Rs 3,004.42 (default over-states by Rs 471.02).
**Tentative view (high).** Neither offered option is correct. Model "written objection date within 15 days" and "removal date"; use the removal date only then. Do not select `use_acceptance` as built.

### Q2. Covered if the supply pre-dates Udyam registration?
**Words.** s.2(n): "'supplier' means a micro or small enterprise, which has filed a memorandum with the authority referred to in sub-section (1) of section 8, and includes...". ss.15-16 impose duties toward a "supplier". s.37(2)(g) of the 2025 Act says "micro or small enterprise", not "supplier".
**Amendment 2026.** New s.8(1) (in force 15 Oct 2026 per secondary reports of S.O. 5575(E)) provides for "free and voluntary filing of memorandum". ss.2(n), 15 and 16 are not amended.
**Readings.** (i) Not covered: Gujarat State Civil Supplies v Mahakali Foods, (2023) 6 SCC 401, https://indiankanoon.org/doc/78592269/ : registration obtained after the contract operates "prospectively and would apply to the supply of goods and rendering services subsequent to the registration" (short excerpt as returned by the fetch tool; check the paragraph), following Silpi Industries. (ii) Open: NBCC (India) v State of West Bengal, 10 Jan 2025, https://api.sci.gov.in/supremecourt/2022/24558/24558_2022_12_1501_58501_Judgement_10-Jan-2025.pdf : a two-judge bench held the view that registration before the contract is not a precondition to a s.18 reference, considered that Silpi and Mahakali did not decide that point, and referred the appeal to three judges. I found no three-judge decision (search not exhaustive). NBCC is about access to the Council, not directly about entitlement to s.16 interest.
**Code.** `clock.py:194-206`: covered, flag `REGISTERED_AFTER_SUPPLY`. It compares registration with the **delivery** date; the cases speak of the date of the **contract**. Neither ruling option captures that.
**Effect.** Registered 1 May 2026: covered Rs 3,475.44 and exposed; not covered Rs 0.
**Tentative view (medium).** For interest, treat as not covered (Mahakali remains the statement usually applied), and label it contested pending the larger bench. The tax limb needs its own answer.

### Q3. When is a payable a year-end exposure?
**Words.** 2025 Act s.37(1): the listed sums are allowed "only in the tax year in which such sums are actually paid". s.37(2)(g): "amount payable by the assessee to a micro or small enterprise beyond the time limit specified in section 15 of the Micro, Small and Medium Enterprises Development Act, 2006." s.37(3): "In case the amounts specified in sub-section (2), except the sum referred to in clause (g) thereof, are paid after the end of the tax year... but on or before the due date of filing of return..., the deduction... shall be allowed in such tax year."
**Readings.** Settled by the text: payment before the return date does **not** cure clause (g). (1961 Act position is the same through the proviso to s.43B; I saw it only in secondary sources, e.g. https://cajournal.icai.org/article-details/demystifying-section-43bh-a-deep-dive-into-micro-and-small-enterprises-payment-compliance .) Also: paid late but within the same year means no shift. **Open:** bill incurred before 31 March whose limit expires after it, then paid late. (a) Disallowed in the year incurred, because the sum ends up paid beyond the limit and is deductible only when paid. (b) No exposure, because on 31 March nothing was yet beyond the limit (the code's view, pack case R19).
**Code.** `clock.py:289` (`exposure = covered and is_overdue`); `core/analytics.py:90-97`; ruling offers only `as_implemented` and is not enforced (`rulings.py:25`).
**Effect.** Delivery 25 Mar 2026, due 9 Apr, paid after June. Code at 31 Mar: no exposure. Reading (a): Rs 1,00,000 not deductible in FY 2025-26, deductible in 2026-27.
**Tentative view.** Return date does not cure: high. Reading (a) for the straddling bill: low to medium; many practitioners apply (b). Please decide. Also confirm the fix for A4.

### Q4. Bank rate on the due date, or month by month?
**Words.** s.16: "...be liable to pay compound interest with monthly rests to the supplier on that amount from the appointed day or, as the case may be, from the date immediately following the date agreed upon, at three times of the bank rate notified by the Reserve Bank."
**Readings.** (a) Fixed at default. (b) Floating: each rest uses the rate then notified. The text fixes no date. I found no judgment deciding it (not searched exhaustively).
**Code.** `clock.py:157-167` (through period), `:159,268-276` (default at due date).
**Effect.** Delivery 1 Sep 2026, due 16 Sep, as of 15 Jan 2027: at due date Rs 5,662.89; floating with the current table Rs 5,860.64; floating with the missing 6.25% row Rs 5,995.51. The floating code takes the rate at the start of each 30-day rest, so a mid-rest change takes effect late.
**Tentative view (medium-low).** Floating fits "the bank rate notified" for a continuing liability; if so, apply changes from their effective date.

### Q5. Interest method (confirmation)
**Words.** s.16 above. It does not define the rest or the day count.
**Readings.** 30-day rests with pro-rata remainder (code); calendar-month rests from the appointed day; also whether interest is on the GST-inclusive invoice amount.
**Code.** `clock.py:128-139`, `core/adjustments.py:183-189`. Also: the engine counts interest from the day after the due date, which matches "from the appointed day" when there is no agreement.
**Effect.** 365 days after a 16 Apr 2026 due date: code (12 rests of 30 days plus 5 days) Rs 18,076.79; 12 calendar-month rests Rs 17,806.81 (hand calculation). The 30-day method charges Rs 269.98 more.
**Tentative view (medium).** Calendar-month rests are the more natural reading of "monthly rests". Please check the figures on your own sheet. The structured ruling offers no alternative (`rulings.py:27`).

### Q6. Must the written agreement pre-date the supply, and what proof?
**Words.** s.15: "the buyer shall make payment therefor on or before the date agreed upon between him and the supplier in writing or, where there is no agreement in this behalf, before the appointed day: Provided that in no case the period agreed upon between the supplier and the buyer in writing shall exceed forty-five days from the day of acceptance or the day of deemed acceptance."
**Readings.** The text does not say when the writing must be made. (a) Must exist at supply, or a later paper could move a date already passed (and s.16 applies "notwithstanding anything contained in any agreement"). (b) A later writing made before the appointed day counts. Proof: purchase order, signed terms, e-mail exchange.
**Code.** Engine takes the owner's flag (`clock.py:212-227`); online acceptance applies only to invoices dated on or after acceptance (`core/store.py:1214`). Days always run from delivery, even if the contract counts from invoice date; the contract date then differs and the code date may be later than agreed. Ruling not enforced.
**Effect.** At 30 Sep 2026: 15-day rule Rs 7,900.91; 45-day agreement Rs 6,437.39.
**Tentative view (medium).** Require the writing by the time of supply; let the reviewer allow an agreed date counted from a different start, subject to the 45-day ceiling from acceptance.

### Q7. Verify the bank-rate rows
**Words.** s.16, "bank rate notified by the Reserve Bank". **Code.** `rates.py:32-42`; only two 2020 rows are confirmed. **Effect.** See A1.
**Tentative view (high on the need).** Add 4 Dec 2026 = 6.25% after reading the circular; check 7 Oct 2026 = 5.75% (effective date seen only in secondary sources); check the rest against RBI Table 46. I did not verify the historic rows.

### Q8. Registration date not recorded
**Words.** s.2(n) as in Q2. **Readings.** A missing date in the software is a data gap, not proof of no registration. Coverage needs a memorandum in fact.
**Code.** `clock.py:195`: covered, flag `REGISTRATION_DATE_MISSING`. **Effect.** Rs 3,475.44 or Rs 0. Pack case R22 is tagged Q2 though it is Q8 (`review_pack.py:72`).
**Tentative view (medium-high).** Require the Udyam number and date before asserting interest or exposure; show the figure as provisional until then. Notices already block on this flag (`core/notices.py`, `BLOCKING_FLAGS`).

### Q9. Does a dispute suspend interest?
**Words.** s.2(b)(b) (Q1) and s.16 "notwithstanding anything contained in any agreement between the buyer and the supplier or in any law for the time being in force". s.17: the buyer "shall be liable to pay the amount with interest thereon as provided under section 16".
**Readings.** (a) A written objection within 15 days of delivery postpones acceptance until removed. (b) A later dispute does not suspend s.16; the Council decides what is due. (c) A bona fide dispute suspends: I found nothing in the text for it.
**Code.** `clock.py` has no dispute input; ruling recorded, not enforced (`rulings.py:30`). The buyer page records dispute dates, which are not used for (a).
**Effect.** Objection on day 10, removed 1 May: due 16 May, about Rs 2,071.95 at 30 Jun (hand calculation) against Rs 3,475.44 today.
**Tentative view.** No suspension for late disputes: medium-high. Timely written objection moves the date: high.

### Q10. Part payment: principal first or interest first?
**Words.** The MSMED Act says nothing. Indian Contract Act ss.59-61 govern appropriation; **I could not read their text** (India Code returned a web page, not the Act).
**Readings.** (a) Interest first: Gurpreet Singh v Union of India (2006) 8 SCC 457 (https://indiankanoon.org/doc/1736128/), "first towards interest, then towards costs and then towards the principal" (excerpt via fetch tool), a rule about deposits under decrees/awards that yields to the debtor's stated appropriation; its transfer to an undecreed MSMED bill is an argument. (b) Principal first: what the debtor's remittance advice or Tally bill-wise entry states; s.59 lets a debtor appropriate between distinct debts (from general knowledge, unverified).
**Code.** `core/adjustments.py:197`; default principal first (`clock.py:246`).
**Effect.** Pay Rs 60,000 on 15 Jun, as of 30 Sep: principal first: principal Rs 40,000 + interest Rs 4,904.67. Interest first: principal Rs 42,768.91 + interest Rs 2,135.76 (after Rs 2,768.91 paid). The total, Rs 44,904.67, is the same here because unpaid interest itself compounds; the split differs, which matters for the 43B(h)/37(2)(g) principal and the s.22 accounts disclosure.
**Tentative view (low-medium).** Follow the buyer's written appropriation where there is one; otherwise interest first.

### Q11. Credit notes: from their date or retroactive?
**Words.** s.16 charges interest on "that amount", the amount payable under s.15. No express rule on later credit notes.
**Readings.** (a) Returns/defects or price correction: the amount was never payable, so retroactive. (b) Commercial discount agreed later: from its date.
**Code.** `core/adjustments.py:177,194-195`; default from date.
**Effect.** Rs 20,000 note on 15 Jun, as of 30 Sep: from date Rs 6,902.16; retroactive Rs 6,320.73.
**Tentative view (low-medium).** Depends on the reason for the note; a single global switch is too coarse.

## C. Changes in law and outdated citations

**Income-tax.** 2025 Act s.536(1): "The Income-tax Act, 1961 is hereby repealed." s.536(2)(c) keeps the 1961 Act for proceedings on tax years beginning before 1 April 2026. So: FY 2025-26 and earlier use **s.43B(h), 1961 Act**; tax year 2026-27 onward uses **s.37(2)(g), 2025 Act**. Text must pick by year, not replace one with the other. MSMED s.23 still names the 1961 Act ("shall not, for the purposes of computation of income under the Income-tax Act, 1961, be allowed as deduction"); how that reference is now read is for the reviewer.
**Tax audit forms.** Secondary sources say Form 26 replaces Forms 3CA/3CB/3CD from tax year 2026-27; not verified against the Rules, and I do not rely on any clause number in them. Check "Form 3CD Clause 22" labels in the legacy files.
**MSMED Amendment 2026.** Does not amend ss.15, 16, 17, 22, 23 or 2(b)/2(n) (read in the Act). Changes: s.8 (registration), new s.15A (TReDS for CPSEs), s.18 timelines and jurisdiction, new s.18A, s.19, ss.20-21, new s.22A, ss.27/27A penalties (s.27(2) buyer penalties for s.22 defaults). Commencement per secondary reports of S.O. 5575(E) of 12 Oct 2026 (https://taxguru.in/corporate-law/msme-amendment-act-2026-sections-effective-15-october-15-december.html): most on 15 Oct 2026, Council composition 15 Dec 2026, the s.18/18A/19 changes (amending clauses 8-10) **not yet in force**. The notification itself was not read.

**Citations of s.43B(h) / the 1961 Act (wrong for tax year 2026-27 onward):**
- Core, user-facing: `core/explain.py:75`; `core/scan_ui.py:57` (and `:96` wording); `core/packs.py:49`; `core/owner_pages.py:201,257,195,599`; `core/owner_ui.py:90`; `core/analytics.py:5`, `core/api.py:847` (also the planner note at the end of `year_end_plan` in analytics.py, and `analytics.py:5-6`, which say return-date payment is unsettled; s.37(3) settles it for clause (g)); `core/validate.py:87,89`; `core/i18n.py:74-82` uses no section number (fine).
- Core, internal/docs: `core/clock.py:3,291`; `core/scan.py:1`; `core/rule_index.py:36`; `core/review_pack.py:80` (**the question put to you**); `core/policy.py:10` (the allowed-section list has 43B(h) but not 37(2)(g), so a corrected citation may be blocked); `docs/Statutory_Rules.md:23`; `docs/Rules_Index.md:16`; `README.md:3`; `README_CORE.md:68,75,81`.
- Legacy: `engine.py:3,146,151,158,161,164`; `scanner.py:2,52`; `samadhaan_drafter.py:88`; `cadence.py:52,61,74,77,95,102,115,118,143,159` (`:77` and `:118` also say the whole expense "will be DISALLOWED" with about 30% extra tax; it is a deferral to the year of payment, the rate depends on the buyer, and coverage is not certain); `app.py:59,323,489,588,640,857-859` (also "Assessment Year", a term the 2025 Act replaces with "tax year"); `dpdp.py:16,66`; `whatsapp_webhook.py:164`.
- Line lists come from a text search; screens that build the string another way may be missed.

## D. Not verified
Commencement notification S.O. 5575(E); RBI circular of 4 Dec 2026; 1961 Act s.43B official text; Contract Act ss.59-61; full judgments of Mahakali and Silpi; any 2026 three-judge ruling after NBCC; MSME-1 (Companies Act) deadlines and penalties stated in `msme1_generator.py`; whether traders' exclusion (`clock.py:110-112`) needs revisiting.
