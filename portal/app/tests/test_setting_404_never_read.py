"""PhishAwareness's own 404 for the sign-in countries setting, before the portal ever read it (Phase 7b, the
re-review's RS3 - FX84): the log line says what is true - "Off: no sign-in is checked by country" - and not
"the setting read last stays", which it says only while a copy that is on stays (until the 404 has lasted
a day: test_portal_sign_in_countries.py). Only httpx is faked (that module's `backend`)."""
from __future__ import annotations

import logging

from app.tests import test_portal_sign_in_countries as sic

backend, _fresh_job_state = sic.backend, sic._fresh_job_state          # their fixtures
NEVER_READ = ("sign-in countries: PhishAwareness has no such setting for this portal's organisation "
              "(HTTP 404 - it may be older than this portal) - Off: no sign-in is checked by country")


def test_a_404_before_any_read_says_off(backend, caplog):
    backend.answer = sic._Answer(404, {"detail": "Not Found"})          # an older PhishAwareness, at once
    with caplog.at_level(logging.WARNING, logger="app.upkeep"):
        sic._run(0)
    assert sic._effective() == sic._countries().OFF
    assert sic._lines(caplog, "sign-in countries") == [NEVER_READ]
