"""T-129, T-130: long words wrap, keyboard focus is visible, and motion is only used when the visitor has not asked for less."""
import re

from dueclock.core import buyer_page, owner_pages, theme


def test_long_words_wrap():
    for css in (buyer_page.CSS, owner_pages.CSS):
        assert re.search(r"body\{[^}]*overflow-wrap:break-word", css) and re.search(r"a,h1[^{]*\{overflow-wrap:anywhere\}", css)
        assert re.search(r"th[^{}]*\{overflow-wrap:normal\}", css)          # a narrow column must not split its own heading


def test_focus_is_visible_on_every_screen():
    for css in (theme.BASE_CSS, buyer_page.CSS, owner_pages.CSS):
        assert re.search(r":focus(-visible)?\{[^}]*outline:\s*[1-9]", css)


def test_motion_is_opt_out():
    for css in (theme.BASE_CSS, buyer_page.CSS, owner_pages.CSS):
        outside = re.sub(r"@media\s*\(prefers-reduced-motion:no-preference\)\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
        assert not re.search(r"(transition|animation)\s*:", outside), re.findall(r".{40}(?:transition|animation):.{40}", outside)


def test_money_never_breaks_across_lines():
    assert re.search(r"\.t b\{[^}]*white-space:nowrap", owner_pages.CSS) and re.search(r"\.amt\{[^}]*overflow-wrap:normal", buyer_page.CSS)
