"""Inline SVG charts (no scripts, no external files, so the strict Content-Security-Policy stays intact). Styling uses attributes only."""
from __future__ import annotations
from .money import rupees_sign

from html import escape as e
from typing import List, Sequence, Tuple


def trend_svg(days: Sequence[int], outstanding: Sequence[float], overdue: Sequence[float], first_label: str, last_label: str, title: str) -> str:
    """Two lines over time: everything owed (solid) and the part that is late (dashed). ``days`` are day numbers, oldest first."""
    if len(days) < 2:
        return ""
    W, H, L, R, T, B = 400, 220, 90, 12, 18, 30
    x0, x1, y1 = days[0], days[-1], max(max(outstanding), max(overdue)) or 1.0
    sx = lambda x: L + (x - x0) / max(1, x1 - x0) * (W - L - R)
    sy = lambda y: H - B - y / y1 * (H - T - B)
    path = lambda ys: " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(days, ys))
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" class="chart" role="img" aria-label="{e(title)}" xmlns="http://www.w3.org/2000/svg">'
            f'<title>{e(title)}</title><rect x="0" y="0" width="{W}" height="{H}" class="plot" fill="#fff"/>'
            f'<line x1="{L}" y1="{H - B}" x2="{W - R}" y2="{H - B}" class="axis-line" stroke="#888"/><line x1="{L}" y1="{T}" x2="{L}" y2="{H - B}" class="axis-line" stroke="#888"/>'
            f'<text x="{L - 6}" y="{T + 4}" font-size="13" text-anchor="end" class="axis" fill="#555">{e(rupees_sign(y1, 0))}</text><text x="{L - 6}" y="{H - B}" font-size="13" text-anchor="end" class="axis" fill="#555">0</text>'
            f'<polyline points="{path(outstanding)}" fill="none" class="curve" stroke="#0b5cad" stroke-width="2.5"/>'
            f'<polyline points="{path(overdue)}" fill="none" class="curve2" stroke="#c62828" stroke-width="2.5" stroke-dasharray="6 4"/>'
            f'<text x="{L}" y="{H - 8}" font-size="13" class="axis" fill="#555">{e(first_label)}</text><text x="{W - R}" y="{H - 8}" font-size="13" text-anchor="end" class="axis" fill="#555">{e(last_label)}</text></svg>')


def interest_clock_svg(points: Sequence[Tuple[int, float]], today_offset: int, rest_offsets: Sequence[int], title: str = "Interest since the due date") -> str:
    """points: (days after the due date, interest in rupees). A line that steps up at each monthly rest, a dot for today, ticks at every rest."""
    if len(points) < 2:
        return ""
    W, H, L, R, T, B = 420, 240, 80, 14, 28, 38
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, x1, y1 = min(xs), max(xs) or 1, max(ys) or 1.0
    sx = lambda x: L + (x - x0) / max(1, x1 - x0) * (W - L - R)
    sy = lambda y: H - B - y / y1 * (H - T - B)
    line = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in points)
    shown = [r for r in rest_offsets if x0 <= r <= x1]
    every = max(1, -(-len(shown) // 6))                      # at most six day labels, so they never run into each other
    ticks = "".join(f'<line x1="{sx(r):.1f}" y1="{T}" x2="{sx(r):.1f}" y2="{H - B}" class="grid-line" stroke="#d9dde3" stroke-dasharray="3 3"/>'
                    + (f'<text x="{sx(r):.1f}" y="{H - B + 14}" font-size="12" text-anchor="middle" class="axis" fill="#555">{r}d</text>' if n % every == 0 else "") for n, r in enumerate(shown))
    ycap = rupees_sign(y1, 0)
    cur = next((y for x, y in points if x >= today_offset), points[-1][1])
    late_half = sx(today_offset) > W / 2                    # the label goes to the side with room, so it is never cut off
    dot = (f'<circle cx="{sx(today_offset):.1f}" cy="{sy(cur):.1f}" r="5" class="today" fill="#c62828"/>'
           f'<text x="{sx(today_offset) + (-8 if late_half else 8):.1f}" y="{max(sy(cur) - 8, T + 10):.1f}" text-anchor="{"end" if late_half else "start"}" font-size="12" class="today" fill="#c62828">today: {rupees_sign(cur, 0)}</text>') if x0 <= today_offset <= x1 else ""
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" class="chart" role="img" aria-label="{e(title)}" xmlns="http://www.w3.org/2000/svg">'
            f'<title>{e(title)}</title><rect x="0" y="0" width="{W}" height="{H}" class="plot" fill="#fff"/>'
            f'<line x1="{L}" y1="{H - B}" x2="{W - R}" y2="{H - B}" class="axis-line" stroke="#888"/><line x1="{L}" y1="{T}" x2="{L}" y2="{H - B}" class="axis-line" stroke="#888"/>'
            f'<text x="{L - 6}" y="{T + 4}" font-size="12" text-anchor="end" class="axis" fill="#555">{e(ycap)}</text><text x="{L - 6}" y="{H - B}" font-size="12" text-anchor="end" class="axis" fill="#555">0</text>'
            f'{ticks}<polyline points="{line}" fill="none" class="curve" stroke="#0b5cad" stroke-width="2.5"/>{dot}'
            f'<text x="{W / 2:.0f}" y="{H - 4}" font-size="12" text-anchor="middle" class="axis" fill="#555">days after the due date (dashed lines: monthly rests)</text></svg>')


def clock_series(evaluate_at, due, today, horizon: int = 60, max_points: int = 70) -> Tuple[List[Tuple[int, float]], int, List[int]]:
    """evaluate_at(date) -> interest. Samples from the due date to ``horizon`` days past today. Returns (points, today offset, rest offsets)."""
    from datetime import timedelta
    last = max(1, (today - due).days + horizon)
    step = max(1, -(-last // max_points))
    offs = sorted(set(list(range(0, last + 1, step)) + [last] + [d for d in range(30, last + 1, 30)] + [max(0, (today - due).days)]))
    pts = [(o, evaluate_at(due + timedelta(days=o))) for o in offs]
    return pts, max(0, (today - due).days), list(range(30, last + 1, 30))
