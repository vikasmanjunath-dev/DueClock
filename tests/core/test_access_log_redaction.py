"""uvicorn's access formatter reads record.args itself, so redaction has to clean the arguments and keep them."""
import io
import logging

from uvicorn.logging import AccessFormatter

from dueclock.core import redact

FMT = '%(client_addr)s - "%(request_line)s" %(status_code)s'


def test_an_access_log_line_survives_redaction_and_hides_the_buyer_link_token():
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.setFormatter(AccessFormatter(FMT, use_colors=False))
    handler.addFilter(redact.RedactFilter())
    errors = []
    handler.handleError = lambda record: errors.append(record)
    lg = logging.getLogger("uvicorn.access.test")
    lg.handlers, lg.propagate = [handler], False
    lg.setLevel(logging.INFO)
    lg.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/p/abcdefghijklmnop.qrstuvwxyz012345", "1.1", 200)
    assert not errors
    assert "/p/[redacted]" in out.getvalue() and "abcdefghijklmnop" not in out.getvalue() and "200" in out.getvalue()
