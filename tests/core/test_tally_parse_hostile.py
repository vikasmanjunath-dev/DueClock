"""Hostile XML into the Tally parsers (audit): entity-expansion bombs and external entities must end as an error message quickly, never exhaust memory or read a local file."""
import time

from dueclock.core.tally_parse import parse_bills_xml, parse_tally_response

LAUGHS = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">' + "".join(f'<!ENTITY lol{i+1} "{f"&lol{i};" * 10}">' for i in range(9)) +
          ']><ENVELOPE><BILL><BILLNAME>&lol9;</BILLNAME></BILL></ENVELOPE>').replace("<!ENTITY lol1 ", '<!ENTITY lol0 "lol"><!ENTITY lol1 ', 1)
XXE = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><ENVELOPE><BILL><BILLNAME>&x;</BILLNAME><PARTYLEDGERNAME>&x;</PARTYLEDGERNAME></BILL></ENVELOPE>')
REMOTE = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "http://127.0.0.1:9/x">]><ENVELOPE><BILL><BILLNAME>&x;</BILLNAME></BILL></ENVELOPE>')
DEEP = "<a>" * 5000 + "x" + "</a>" * 5000


def _check(fn, xml):
    t = time.time()
    try:
        res = fn(xml)
    except RecursionError:
        res = None                                                      # a very deep document is refused by Python itself; the caller reports a failed read
    assert time.time() - t < 10, "parser took too long"
    return res


def test_entity_expansion_bomb_is_refused_or_harmless():
    for fn in (parse_tally_response, parse_bills_xml):
        res = _check(fn, LAUGHS)
        if res is not None:
            assert res.errors or all(len(repr(r)) < 100_000 for r in res.records), "an expanded bomb reached the records"
            assert len(repr(res)) < 1_000_000


def test_external_entities_are_never_read_or_fetched():
    for xml in (XXE, REMOTE):
        for fn in (parse_tally_response, parse_bills_xml):
            res = _check(fn, xml)
            if res is not None:
                text = repr(res)
                assert "root:" not in text and "/bin/" not in text, text[:200]


def test_pathologically_deep_documents_do_not_crash_the_process():
    for fn in (parse_tally_response, parse_bills_xml):
        _check(fn, DEEP)


def test_the_xml_library_in_use_has_entity_expansion_limits():
    """Python's parser relies on expat >= 2.4.0 for the amplification-factor limit; an older system library would let the bomb above through."""
    import pyexpat
    major, minor = (int(x) for x in pyexpat.EXPAT_VERSION.split("_")[1].split(".")[:2])
    assert (major, minor) >= (2, 4), pyexpat.EXPAT_VERSION
