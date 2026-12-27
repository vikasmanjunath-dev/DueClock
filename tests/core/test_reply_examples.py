"""The messages that ask a buyer to type a date give an example; typing that example back must work in every language."""
import re
from datetime import date

import pytest

from dueclock.core import buyer_assistant as BA

TODAY = date(2027, 1, 10)


def templates(name):
    R = BA.REPLY
    value = R[name] if name in R else {lang: R[lang][name] for lang in R}
    return list(value.values()) if isinstance(value, dict) else list(value)


@pytest.mark.parametrize("name", ["ask_date", "unknown"])
def test_the_example_date_in_each_language_is_understood(name):
    texts = templates(name)
    assert len(texts) == 3
    for text in texts:
        example = re.search(r"\d{1,2}(?:/\d{1,2}| [^\W\d_]+[^\s,.।]*)", text.replace("{days} ", ""))
        assert example, text
        assert BA.parse_date(example[0], TODAY) == date(2027, 1, 15), (example[0], text)
