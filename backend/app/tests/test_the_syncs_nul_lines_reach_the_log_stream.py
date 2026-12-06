"""The lines this round added for a record a sync passes over - a text of it holds a NUL character
(0x00), N1816 - reach the backend's log stream, the `phishawareness` logger (app/logging_config.py:
its handler, with the time, the level and the logger's name), as the backend's other lines do (Phase 8,
review S56c-5). gophish_sync.py's logger was new in this round and stood outside it: with no handler on
the root logger, Python's last-resort handler printed the bare text on stderr. The other tests patch the
module's `log` itself (nul_cases.logged_by), so they could not see where a line goes."""
import logging
from unittest.mock import patch

from app.tests.nul_cases import _gophish_campaign, _org

NUL = "\x00"


class _Kept(logging.Handler):
    """Every record that reaches the logger it is added to."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def _on_the_stream(run) -> list:
    """(logger, level) of each NUL line that reached the backend's stream while `run()` ran."""
    stream, kept = logging.getLogger("phishawareness"), _Kept()
    stream.addHandler(kept)
    try:
        run()
    finally:
        stream.removeHandler(kept)
    return [(r.name, r.levelname) for r in kept.records if "holds a NUL character" in r.getMessage()]


def test_the_directory_syncs_line_reaches_the_stream(fresh_db, dev_mail):
    from app.integrations import entra
    tid, headers, client = _org()
    users = [{"displayName": "Nul Dept", "mail": "nul.dir@corp.example", "department": "I" + NUL + "T",
              "jobTitle": "Engineer"}]

    def sync():
        with patch.object(entra, "fetch_users", lambda tenant, limit=None: users):
            r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=headers)
        assert r.status_code == 200, r.text
    assert _on_the_stream(sync) == [("phishawareness.directory_sync", "WARNING")]


def test_the_gophish_syncs_lines_reach_the_stream(fresh_db, dev_mail):
    from app.integrations import gophish_sync
    tid, headers, client = _org()
    campaigns = [_gophish_campaign(9301, "Winter drill", [("rid-nul", "nul" + NUL + "@corp.example", {})]),
                 _gophish_campaign("9302" + NUL, "Odd id", [("rid-odd", "odd.gp@corp.example", {})])]

    def sync():
        with patch.object(gophish_sync, "list_campaigns", lambda tenant: campaigns):
            r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/sync", headers=headers)
        assert r.status_code == 200, r.text
    assert _on_the_stream(sync) == [("phishawareness.gophish_sync", "WARNING")] * 2
