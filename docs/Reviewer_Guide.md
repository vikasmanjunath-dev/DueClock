# Reviewer guide

For the domain reviewers (CA or MSME-law specialist, native Hindi and Kannada speakers, a rates checker). Their sign-offs turn flagged behaviour into decided behaviour.

## 1. Statutory reviewer: the pack
1. Take `reviewer_pack/DueClock_Reviewer_Pack.xlsx` (rebuild: `python -m dueclock.core.review_pack build pack.xlsx`). Sheets: *Cases* (24 worked examples with the engine's answer and trace), *Open questions* (Q1 to Q11), *Rates*.
2. In *Cases* fill the yellow columns: verdict Agree, Disagree or Unsure; the correct due date or interest if you disagree; a comment. Put your name and the date in B1 and B2.
3. In *Open questions* give the decision in words and pick the structured ruling in column G where a list is offered.
4. Return the file. Then: `review_pack check signed.xlsx --out tests/core/reviewer_decisions.json` (Agree cases become regression tests; Disagree cases fail the suite until the engine matches you) and `review_pack rulings signed.xlsx --out rulings.json`, then set `DUECLOCK_RULINGS_FILE`. Undecided questions stay flagged; decided ones change the engine and carry `ruling_ref`.
The intake refuses a pack with no reviewer name or date, an invalid pick, or answers issued against a different engine version.

## 2. Rates checker
`python -m dueclock.core.rate_feed check` compares RBI's published Bank Rate with the newest table row and changes nothing. To record a verified row: `rate_feed export rates.json`, then `rate_feed confirm rates.json --date <effective date> --rate <pct> --source "<RBI notice>" --url <link> --by "<name>"`, and `rate_feed verify rates.json --through <date> --by "<name>"` after a check with no change. Set `DUECLOCK_RATES_FILE`. Open: dated RBI sources for every row and the history before 2017.

## 3. Language reviewers
`python -m dueclock.core.language_review sheet hi hi_review.xlsx` lists every string (tax sentences flagged). After review: `sign hi --reviewer "Name" --role native --date YYYY-MM-DD`; a second reviewer can sign `--role tax`. Any later text change voids the sign-off, and in production only reviewed languages reach buyers.

## 4. Settlement and adjustment rules
Q10 (part payments: principal or interest first) and Q11 (credit note timing) decide how the "What if" page and interest with adjustments behave; until ruled both are shown or the default is flagged.
