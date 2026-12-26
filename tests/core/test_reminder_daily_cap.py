"""G2: at most one message per buyer per day, on every phase of the reminder pass, and nothing to a paused or promised invoice."""
from datetime import timedelta

from dueclock.core.messaging import MockSender, SendResult
from tests.core.test_reminders import Env, rec

TWO = [rec(1), rec(2)]          # one buyer, two invoices


class FlakyOnce(MockSender):
    """The first send fails in a way worth retrying; later ones work."""

    def __init__(self):
        super().__init__()
        self.fail = 1

    def send_template(self, **kw):
        if self.fail:
            self.fail -= 1
            return SendResult(False, error="503", retryable=True)
        return super().send_template(**kw)


def _paid(e):
    e.store.db.execute("UPDATE invoices SET status = 'PAID' WHERE tenant_id = ?", (e.tid,))


def _reminded(e, step="S1"):
    """Mark every invoice as reminded on an earlier day without sending anything now."""
    for i in e.invoices().values():
        eid = e.store.claim_step(i["id"], step, "whatsapp", "t", "en", "2027-01-01T05:00:00+00:00")
        e.store.update_event(eid, status="sent", sent_at="2027-01-01T05:00:00+00:00")


def _promise(e, number, day):
    iid = e.invoices()[number]["id"]
    e.store.set_promise(iid, day)
    e.store.add_event(iid, None, "promise", {"date": day}, at=e.now.isoformat(timespec="seconds"))


def test_two_paid_invoices_give_one_receipt_a_day(tmp_path):
    e = Env(tmp_path, records=TWO)
    _reminded(e)
    _paid(e)
    assert e.run()["receipts"] == 1 and e.run()["receipts"] == 0 and len(e.sender.sent) == 1
    e.now += timedelta(days=1)
    assert e.run()["receipts"] == 1 and len(e.sender.sent) == 2


def test_two_promises_give_one_confirmation_a_day(tmp_path):
    e = Env(tmp_path, records=TWO)
    _reminded(e)
    _promise(e, "INV/1", "2027-01-25")
    _promise(e, "INV/2", "2027-01-26")
    assert e.run()["confirmations"] == 1 and len(e.sender.sent) == 1
    e.now += timedelta(days=1)
    assert e.run()["confirmations"] == 1 and len(e.sender.sent) == 2


def test_only_the_latest_promised_date_is_confirmed(tmp_path):
    e = Env(tmp_path)
    _reminded(e)
    _promise(e, "INV/1", "2027-01-20")
    _promise(e, "INV/1", "2027-01-25")
    for _ in range(3):
        e.run()
        e.now += timedelta(days=1)
    assert [m["template"].split("_")[1] for m in e.sender.sent] == ["s6"]
    assert [x["step"] for x in e.events() if x["step"].startswith("S6")] == ["S6:2027-01-25"]


def test_a_paused_invoice_gets_no_confirmation_or_receipt(tmp_path):
    e = Env(tmp_path)
    _reminded(e)
    _promise(e, "INV/1", "2027-01-25")
    e.store.db.execute("UPDATE invoices SET paused = 1 WHERE tenant_id = ?", (e.tid,))
    assert e.run()["confirmations"] == 0
    _paid(e)
    assert e.run()["receipts"] == 0 and e.sender.sent == []


def test_a_retry_waits_when_the_buyer_already_had_a_message_today(tmp_path):
    e = Env(tmp_path, sender=FlakyOnce(), records=[rec(1)])
    assert e.run()["retried"] == 1
    e.now += timedelta(days=1)
    e.sync(TWO)
    other = e.invoices()["INV/2"]["id"]
    eid = e.store.claim_step(other, "S1", "whatsapp", "t", "en", e.now.isoformat(timespec="seconds"))
    e.store.update_event(eid, status="delivered", sent_at=e.now.isoformat(timespec="seconds"))
    assert e.run()["sent"] == 0 and e.sender.sent == []
    e.now += timedelta(days=1)
    assert e.run()["sent"] == 1 and len(e.sender.sent) == 1


def test_a_retry_that_goes_out_today_uses_up_todays_message(tmp_path):
    e = Env(tmp_path, sender=FlakyOnce(), records=[rec(1)])
    e.run()
    e.now += timedelta(days=1)
    e.sync(TWO)
    assert e.run()["sent"] == 1 and e.run()["sent"] == 0 and len(e.sender.sent) == 1


def test_two_pending_retries_do_not_block_each_other(tmp_path):
    e = Env(tmp_path, records=TWO)
    for i in e.invoices().values():
        eid = e.store.claim_step(i["id"], "S1", "whatsapp", "t", "en", e.now.isoformat(timespec="seconds"))
        e.store.update_event(eid, status="retry", attempts=1, next_attempt_at=e.now.isoformat(timespec="seconds"))
    assert e.run()["sent"] == 1
    e.now += timedelta(days=1)
    assert e.run()["sent"] == 1 and len(e.sender.sent) == 2


def test_a_retry_waits_while_the_buyers_promise_is_pending(tmp_path):
    e = Env(tmp_path, sender=FlakyOnce())
    e.run()
    iid = e.invoices()["INV/1"]["id"]
    e.store.set_promise(iid, "2027-01-20")
    e.now += timedelta(days=1)
    assert e.run()["sent"] == 0 and e.sender.sent == []
    assert [x["status"] for x in e.events()] == ["retry"]
