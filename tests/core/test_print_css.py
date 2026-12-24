"""Print rules (T-068): what a person gets when they print the owner pages. A rule check only: a real print preview has not been inspected."""
import re

from dueclock.core import owner_pages


def _print_block():
    m = re.search(r"@media print\{((?:[^{}]*\{[^{}]*\})*)\}", owner_pages.CSS)
    assert m, "owner pages need a print stylesheet"
    return m.group(1)


def test_print_hides_navigation_forms_and_buttons_and_uses_plain_colours():
    css = _print_block()
    assert re.search(r"header,form,\.noprint,button\{display:none!important\}", css)
    assert "background:#fff" in css and "color:#000" in css
    assert "text-decoration:none" in css                              # links print as text, not blue underlines


def test_noprint_is_only_ever_hidden_inside_the_print_block():
    outside = re.sub(r"@media print\{(?:[^{}]*\{[^{}]*\})*\}", "", owner_pages.CSS)
    assert ".noprint" not in outside                                  # a stray rule here would hide the element on screen too
