"""One way to write rupees, with Indian digit grouping (12,34,567.50). Screens use the ₹ sign (``rupees_sign``); PDFs, spreadsheets and messages, whose fonts or approved
templates may not carry it, use "Rs " (``rs``)."""
from __future__ import annotations


def grouped(x: float, decimals: int = 2) -> str:
    text = f"{abs(x):.{decimals}f}"
    whole, _, frac = text.partition(".")
    if len(whole) > 3:
        head, tail, groups = whole[:-3], whole[-3:], []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    sign = "-" if x < 0 and text.strip("0.") else ""
    return sign + whole + ("." + frac if frac else "")


def rupees_sign(x: float, decimals: int = 2) -> str:
    g = grouped(x, decimals)
    return "-₹" + g[1:] if g.startswith("-") else "₹" + g


def rs(x: float, decimals: int = 2) -> str:
    return "Rs " + grouped(x, decimals)


def counted(n: int, one: str, many: str = "") -> str:
    """"1 invoice", "2 invoices": no "(s)" on the screens people read every day."""
    return f"{n} {one if n == 1 else (many or one + 's')}"
