"""Sane bounds for money typed or synced into the product. A paise count must fit a database integer (PostgreSQL BIGINT, SQLite INTEGER: 9.2e18), and no invoice of a small
manufacturer is anywhere near 10,000 crore rupees; a larger number is a typo or an attack and is refused with a clear message instead of crashing a request."""
MAX_RUPEES = 1e11
