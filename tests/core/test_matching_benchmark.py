"""F-019 acceptance: on labelled synthetic credits the matcher must find the right invoices >= 90% of the time with ZERO wrong auto-confirms,
and must never auto-confirm a credit that has no right answer (ambiguous twins, unknown payers)."""
import pytest

from dueclock.core.matching import suggest
from tests.core import matching_bench as mb


@pytest.mark.parametrize("seed", [7, 11, 23, 42, 101])
def test_accuracy_and_no_wrong_auto_confirms(seed):
    m = mb.evaluate(lambda c, i: suggest(c, i), seed=seed)
    assert m["top1_accuracy"] >= 0.90, m["failures"][:5]
    assert m["wrong_auto_confirms"] == 0, [f for f in m["failures"] if f[0].startswith(("AUTO", "WRONG"))][:5]
    assert m["auto_confirmed"] >= 15                                   # the safe path is actually used


def test_truncated_names_and_cheque_narrations_resolve_the_payer():
    from dueclock.core.matching import name_similarity, parse_narration
    assert name_similarity("ANAND SUPP", "Anand Industrial Supplies") >= 0.8
    assert name_similarity("KAVERI HYDR", "Kaveri Hydraulics LLP") >= 0.8
    assert name_similarity("ABC TRADERS", "Anand Industrial Supplies") < 0.6
    assert parse_narration("CHQ DEP 620579 ORION MACHINE TOOLS PAYMENT").name == "ORION MACHINE TOOLS"
