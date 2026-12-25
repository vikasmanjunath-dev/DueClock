"""Container image rules (T-114): not root, has a health check, base image pinned to a minor version, production mode on, nothing fetched from the network at build except pinned requirements."""
import pathlib
import re

DF = (pathlib.Path(__file__).resolve().parents[2] / "Dockerfile").read_text()
LINES = [ln.strip() for ln in DF.replace("\\\n", " ").splitlines() if ln.strip() and not ln.strip().startswith("#")]


def _all(instr):
    return [ln[len(instr):].strip() for ln in LINES if ln.upper().startswith(instr + " ")]


def test_the_server_does_not_run_as_root():
    users = _all("USER")
    assert users and users[-1] not in ("root", "0") and "useradd" in DF


def test_a_health_check_hits_the_health_route_on_the_served_port():
    hc = _all("HEALTHCHECK")
    assert len(hc) == 1 and "/v1/health" in hc[0] and "PORT" in hc[0] and "--timeout" in hc[0]


def test_base_image_is_pinned_to_a_minor_version_and_production_mode_is_on():
    assert re.fullmatch(r"python:3\.\d+-slim", _all("FROM")[0])
    assert "DUECLOCK_ENV=production" in " ".join(_all("ENV"))


def test_no_remote_downloads_at_build_and_the_command_is_serve():
    assert not _all("ADD") and "curl " not in DF and "wget " not in DF
    assert '"serve"' in _all("CMD")[0]
    assert any("requirements-server.txt" in ln for ln in LINES)
