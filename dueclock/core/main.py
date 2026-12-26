"""ASGI entry point: ``uvicorn dueclock.core.main:app`` (data directory from DUECLOCK_DATA_DIR)."""
import os

from . import jsonlog
from .api import create_core_app
from .preflight import enforce_in_production
from .redact import install as _install_redaction
from .scheduler import attach

enforce_in_production(os.environ)          # DUECLOCK_ENV=production: refuse to start on an unsafe configuration
app = create_core_app()
jsonlog.install(os.environ)               # DUECLOCK_LOG_JSON=1: one JSON object per line (before redaction, so the new handler is filtered too)
_install_redaction(("", "uvicorn", "uvicorn.error", "uvicorn.access", "dueclock", "dueclock.request"))     # no API keys, tokens or database passwords in server logs
attach(app, os.environ)                    # DUECLOCK_SCHEDULER=1: run reminders inside this process every DUECLOCK_SCHEDULER_MINUTES
