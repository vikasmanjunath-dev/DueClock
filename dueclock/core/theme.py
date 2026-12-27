"""The one source of UI colour, spacing, radius and target-size tokens, shared by the owner and buyer pages. See docs/Design_System.md."""
from __future__ import annotations

import re
from typing import Dict, Tuple

COLORS: Dict[str, Tuple[str, str]] = {                       # name: (light, dark)
    "bg": ("#f4f6f8", "#121214"), "surface": ("#ffffff", "#1c1c1e"), "text": ("#111111", "#f5f5f7"), "muted": ("#555555", "#b3b3b8"),
    "line": ("#d9dde3", "#38383a"), "soft": ("#e8ebee", "#2c2c2e"), "field": ("#888888", "#7c7c80"),
    "accent": ("#0b5cad", "#2997ff"), "on-accent": ("#ffffff", "#00172e"),
    "brand": ("#0b3a6f", "#0b2647"), "on-brand": ("#ffffff", "#ffffff"), "brand-link": ("#dbe9ff", "#dbe9ff"),
    "danger": ("#b3261e", "#ff6961"), "danger-text": ("#b00020", "#ff8a80"), "danger-bg": ("#fdf1ef", "#3a1512"), "danger-line": ("#c0392b", "#ff6961"), "danger-badge": ("#f8d7d3", "#5a201b"),
    "warn-text": ("#8a5a00", "#ffcc66"), "warn-bg": ("#fff8e6", "#33270a"), "warn-line": ("#c77d00", "#d9932b"), "warn-badge": ("#ffeab8", "#4d3a0d"),
    "ok-text": ("#1b5e20", "#8fd694"), "ok-bg": ("#eef8ee", "#12301a"), "ok-line": ("#2e7d32", "#5cb860"), "ok-badge": ("#d5efd8", "#1d4527"),
}
SCALE = {"s1": "4px", "s2": "8px", "s3": "12px", "s4": "16px", "r1": "6px", "r2": "8px", "tap": "44px",
         "t1": "0.75rem", "t2": "0.875rem", "t3": "1rem", "t4": "1.25rem", "t5": "1.875rem"}
SURFACES = ("surface", "bg", "warn-bg", "ok-bg", "danger-bg")


def _root() -> str:
    light = "".join(f"--{k}:{v[0]};" for k, v in COLORS.items()) + "".join(f"--{k}:{v};" for k, v in SCALE.items())
    both = "".join(f"--{k}:light-dark({v[0]},{v[1]});" for k, v in COLORS.items() if v[0] != v[1])
    # the plain values come first so phones without light-dark() still get the light theme
    return f":root{{{light}}}@supports (color:light-dark(#000,#fff)){{@media screen{{:root{{color-scheme:light dark;{both}}}}}}}"


ROOT_CSS = _root()

BASE_CSS = (
    "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);-webkit-text-size-adjust:100%}a{color:var(--accent)}"
    "html.big{font-size:125%}.tr{text-align:right}h1,h2,h3{line-height:1.2;text-wrap:balance}h3{font-size:var(--t3)}p,li{text-wrap:pretty}@media (forced-colors:active){a.b,a.btn,button,summary{border:1px solid ButtonText}}"
    ".skip{position:absolute;left:-999px}.skip:focus{left:var(--s2);top:var(--s2);background:var(--surface);color:var(--text);padding:var(--s2);z-index:9}"
    ":focus-visible{outline:3px solid var(--accent);outline-offset:2px}"
    "input,select,textarea{font:inherit;min-height:var(--tap);padding:var(--s2);background:var(--surface);color:var(--text);border:1px solid var(--field);border-radius:var(--r1);max-width:100%}"
    "input[type=checkbox],input[type=radio]{min-height:0;width:20px;height:20px;vertical-align:middle;accent-color:var(--accent)}"
    "button{cursor:pointer}@media (hover:hover){button:hover,a.b:hover,.btn:hover{filter:brightness(1.1)}}button:active,a.b:active,.btn:active{filter:brightness(.92)}"
    "button:disabled{opacity:.5;cursor:not-allowed}[aria-invalid=true]{border-color:var(--danger-line)}"
    "@media (prefers-reduced-motion:no-preference){button,.btn,a.b{transition:filter .15s ease-out}}"
    "@media (forced-colors:active){button,.btn,a.b,.badge{border:1px solid ButtonText}[aria-current]{font-weight:700;text-decoration:underline}[aria-invalid=true]{border-width:3px}}"
)


def resolve(css: str, mode: int) -> str:
    """CSS with every colour variable replaced by its value in one theme (0 light, 1 dark), for the contrast check."""
    css = re.sub(r"@media print\{(?:[^{}]*\{[^{}]*\})*\}", "", css.replace(ROOT_CSS, ""))          # print always uses the light values
    return re.sub(r"var\(--([a-z0-9-]+)\)", lambda m: COLORS[m.group(1)][mode] if m.group(1) in COLORS else SCALE[m.group(1)], css)
