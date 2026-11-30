"""Labelled synthetic bank credits for measuring the payment matcher (F-019). Deterministic. Not real data: narrations imitate common Indian
bank formats (UPI, NEFT, IMPS, RTGS, cheque) with the variations that break matchers: short names, TDS deductions, lump sums, decoys."""
import random
from datetime import date, timedelta

BUYERS = ["Zenith Tooling Systems Pvt Ltd", "Kaveri Hydraulics LLP", "Sri Lakshmi Auto Components", "Mahalaxmi Engineering Works", "Bharat Forge Fasteners Ltd",
          "Delta Precision Castings", "Anand Industrial Supplies", "Orion Machine Tools Pvt Ltd", "Patel Brothers Metals", "Southern Pumps and Motors"]


def short(name, r):
    words = [w for w in name.upper().replace("PVT", "").replace("LTD", "").replace("LLP", "").split() if w]
    return r.choice([" ".join(words), " ".join(words[:2]), " ".join(words[:1] + [words[-1][:4]]), name.upper()])


def narration(r, channel, payer, ref, utr):
    ref_txt = r.choice([f"INV {ref}", f"INV/{ref}", f"{ref}", "PAYMENT", "SETTLEMENT", ""]) if ref else r.choice(["PAYMENT", "SETTLEMENT", "AGAINST BILL", ""])
    if channel == "UPI":
        return f"UPI/{utr}/{payer}/{payer.split()[0].lower()}@icici/{ref_txt}".strip("/")
    if channel == "NEFT":
        return f"NEFT-HDFCN5{utr[:11]}-{payer}-{ref_txt}".strip("-")
    if channel == "IMPS":
        return f"IMPS/P2A/{utr}/{payer}/{ref_txt}".strip("/")
    if channel == "RTGS":
        return f"RTGS CR-KKBK0001234-{payer}-{ref_txt}".strip("-")
    return f"CHQ DEP {utr[:6]} {payer} {ref_txt}".strip()


def generate(n=300, seed=7):
    """Returns [(credit, invoices, label)] label = {"kind": "single|lump|tds|noref|ambiguous|unknown_payer", "invoice_ids": set|None}."""
    r = random.Random(seed)
    cases = []
    for k in range(n):
        base = date(2027, 1, 1) + timedelta(days=r.randint(0, 40))
        invs, idx = [], 0
        for b_i, b in enumerate(r.sample(BUYERS, 4)):
            for _ in range(r.randint(1, 3)):
                idx += 1
                invs.append({"id": f"i{idx}", "invoice_number": f"INV/{r.randint(100, 999)}", "invoice_date": (base - timedelta(days=r.randint(3, 50))).isoformat(),
                             "buyer_id": f"b{b_i}", "buyer_name": b, "effective_paise": r.randint(5, 900) * 10000 + r.choice([0, 0, 5000, 2500])})
        target = r.choice(invs)
        same = [i for i in invs if i["buyer_id"] == target["buyer_id"]]
        kind = r.choices(["single", "tds", "lump", "noref", "ambiguous", "unknown_payer"], [30, 18, 14, 20, 8, 10])[0]
        channel, utr = r.choice(["UPI", "NEFT", "IMPS", "RTGS", "CHQ"]), "".join(r.choice("0123456789") for _ in range(12))
        payer, ref_no = short(target["buyer_name"], r), target["invoice_number"].split("/")[1]
        amount, ids, ref = target["effective_paise"], {target["id"]}, ref_no
        if kind == "tds":
            amount, ref = int(target["effective_paise"] * (1 - r.choice([0.01, 0.02]))), (ref_no if r.random() < 0.5 else "")
        elif kind == "lump" and len(same) >= 2:
            pick = r.sample(same, 2)
            amount, ids, ref = sum(i["effective_paise"] for i in pick), {i["id"] for i in pick}, (pick[0]["invoice_number"].split("/")[1] if r.random() < 0.4 else "")
        elif kind == "noref":
            ref = ""
        elif kind == "ambiguous":
            twin = dict(target, id=f"i{idx + 1}", invoice_number=f"INV/{r.randint(100, 999)}", invoice_date=(date.fromisoformat(target["invoice_date"]) - timedelta(days=2)).isoformat())
            invs.append(twin); ref, ids = "", None
        elif kind == "unknown_payer":
            payer, ref, ids = r.choice(["ABC TRADERS", "RAMESH KUMAR", "GLOBAL ENTERPRISES", "M S TRADING CO"]), "", None
            amount = r.randint(5, 900) * 10000 + 777
        cases.append(({"txn_date": (base).isoformat(), "amount_paise": amount, "narration": narration(r, channel, payer, ref, utr), "payer_name": None},
                      invs, {"kind": kind if ids is not None or kind in ("ambiguous", "unknown_payer") else "single", "invoice_ids": ids}))
    return cases


def evaluate(suggest, auto_at=0.85, **kw):
    """Runs a suggest(credit, invoices) function over the cases. Returns metrics and failures."""
    total = correct = auto = wrong_auto = amb_auto = 0
    fails = []
    for credit, invs, label in generate(**kw):
        s = suggest(credit, invs)
        top = s[0] if s else None
        is_auto = bool(top and top.score >= auto_at and len(s) == 1)
        got = {a["invoice_id"] for a in top.allocations} if top else set()
        if label["invoice_ids"] is None:
            if is_auto:
                amb_auto += 1
                fails.append(("AUTO-CONFIRMED-AN-UNMATCHABLE", label["kind"], credit["narration"], top.score if top else 0))
            continue
        total += 1
        ok = got == label["invoice_ids"]
        correct += ok
        if is_auto:
            auto += 1
            wrong_auto += (not ok)
        if not ok:
            fails.append(("WRONG" if top else "NO-SUGGESTION", label["kind"], credit["narration"], top.score if top else 0))
    return {"matchable": total, "top1_accuracy": correct / total, "auto_confirmed": auto, "wrong_auto_confirms": wrong_auto + amb_auto, "failures": fails}
