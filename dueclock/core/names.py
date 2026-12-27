"""One key for one buyer (T-082): the same name typed on two systems must match."""
from __future__ import annotations

import unicodedata

_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad\u200e\u200f"))


def buyer_key(name: str) -> str:
    """Compatibility-normalised (composed accents, full-width forms), invisible characters removed, case-folded, single spaces."""
    text = unicodedata.normalize("NFKC", name).translate(_INVISIBLE)
    return " ".join(unicodedata.normalize("NFKC", text.casefold()).split())


def legacy_key(name: str) -> str:
    """How keys were made before: rows stored then must still be found."""
    return " ".join(name.lower().split())
