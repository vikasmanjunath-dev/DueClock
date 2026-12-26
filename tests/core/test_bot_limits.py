"""The inbound handler never goes deaf, and a confirmed payment is checked against what is owed now."""
from datetime import date

from tests.core.test_opt_out_reach import BOTH, RECORDS, out, send
from tests.core.test_reminders import Env, rec


def test_stop_still_works_after_thousands_of_other_numbers(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    e.run()
    for i in range(5005):
        send(e, "hello", phone=f"9170{i:08d}")
    send(e, "STOP")
    assert out(e) == BOTH


def test_one_number_is_still_cut_off_after_sixty_messages_an_hour_but_stop_is_heard(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    e.run()
    for _ in range(70):
        send(e, "hello")
    send(e, "STOP")
    assert out(e) == BOTH


def test_a_payment_confirmed_after_the_balance_dropped_is_refused(tmp_path):
    from dueclock.core import owner_bot as OB
    e = Env(tmp_path, records=[rec(1, amount=5000)])
    iid = e.invoices()["INV/1"]["id"]
    items = lambda s, t: [{"id": iid, "number": "INV/1", "buyer": "Zenith", "outstanding": e.invoices()["INV/1"]["outstanding"]}]
    ctx = OB.BotCtx(date(2027, 1, 11), e.now, items, None, None, e.app.state.add_adjustment)
    assert "Reply YES" in OB.handle(e.store, "paid inv/1 5000", ctx)
    e.sync([rec(1, amount=5000, pending=2000)])                        # Tally now shows part of it paid
    assert "only Rs 2,000 is outstanding" in OB.handle(e.store, "yes", ctx)
    assert not any(a["note"] == "recorded by WhatsApp" for a in e.store.list_adjustments(iid))
