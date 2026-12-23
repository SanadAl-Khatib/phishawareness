"""Phase 9b, chat 65 (the Python review's P7; the manager's call): the nightly recompute's night on the
server's own clock - night_boundary with no zone, what production passes (upkeep.Job.zone is None) - across
the changes of summer time. test_nightly_recompute.py tests that path only in mid-July, when no zone changes
its offset, and the changes only with zones of its own (ZoneInfo): a no-zone path that took an offset as
fixed - the moment's, or the server's at its start - would be an hour off on each change's day, the night's
recompute an hour early or late (or twice), and pass there.

Here a child Python runs night_boundary with no zone under TZ=EST5EDT: its C library's local time is then the
US Eastern clock - EST (UTC-5), and EDT (UTC-4) from the second Sunday of March to the first Sunday of
November, the rules the C runtime gives that name (Windows' and glibc's alike). Its answers must be New
York's, derived by hand below and checked against the time-zone data (America/New_York): on 8 March 2026 the
clocks jump from 02:00 EST to 03:00 EDT at 07:00 UTC - that day's 02:00 never shows, and is read on the
offset before the change, the moment the clock jumps; on 1 November 2026 they go back from 02:00 EDT to 01:00
EST at 06:00 UTC - 01:00 to 01:59 come twice, 02:00 once, at 07:00 UTC. A platform whose C library does not
apply TZ (the child's offsets in January and July are not -5 h and -4 h) skips the child's test - only
there."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.accounts import upkeep

UTC = timezone.utc
TWO = time(2, 0)
BACKEND = Path(__file__).resolve().parents[2]
NEW_YORK = ZoneInfo("America/New_York")

# Each moment, in UTC, and the night's boundary on New York's clock at it - by hand:
CASES = [
    # 8 March, 01:59 EST: that day's 02:00 has not come - the night is 7 March's, 02:00 EST = 07:00 UTC
    (datetime(2026, 3, 8, 6, 59, tzinfo=UTC), datetime(2026, 3, 7, 7, 0, tzinfo=UTC)),
    # 8 March, 07:00 UTC - the jump (02:00 EST is 03:00 EDT): the skipped 02:00, read on EST, is this moment
    (datetime(2026, 3, 8, 7, 0, tzinfo=UTC), datetime(2026, 3, 8, 7, 0, tzinfo=UTC)),
    # 1 November, 01:30 EDT - the first of its two 01:30s: that day's 02:00 (EST, 07:00 UTC) has not come -
    # the night is 31 October's, 02:00 EDT = 06:00 UTC
    (datetime(2026, 11, 1, 5, 30, tzinfo=UTC), datetime(2026, 10, 31, 6, 0, tzinfo=UTC)),
    # 1 November, 02:30 EST - after the change: that day's 02:00 EST = 07:00 UTC
    (datetime(2026, 11, 1, 7, 30, tzinfo=UTC), datetime(2026, 11, 1, 7, 0, tzinfo=UTC)),
]

# The child: its local offsets in mid-January and mid-July (does its C library apply TZ?), then
# night_boundary with no zone at each moment given - every answer as ISO 8601.
_CHILD = """\
import json, sys
from datetime import datetime, time, timezone
from app.accounts.upkeep import night_boundary
offsets = [datetime(2026, month, 15, 12, tzinfo=timezone.utc).astimezone().utcoffset().total_seconds()
           for month in (1, 7)]
answers = [night_boundary(datetime.fromisoformat(moment), time(2, 0)).isoformat() for moment in sys.argv[1:]]
print(json.dumps({"offsets": offsets, "answers": answers}))
"""


def _on_the_eastern_clock(moments: list[datetime]) -> dict:
    """What the child says, run with TZ=EST5EDT - the suite's environment otherwise (never a .env file)."""
    env = dict(os.environ, TZ="EST5EDT")
    assert env["USE_DOTENV"] == "0"
    r = subprocess.run([sys.executable, "-c", _CHILD, *(moment.isoformat() for moment in moments)], env=env,
                       cwd=BACKEND, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_answers_by_hand_are_new_yorks():
    """The derivations above, held to the time-zone data: night_boundary given America/New_York itself."""
    for moment, boundary in CASES:
        assert upkeep.night_boundary(moment, TWO, NEW_YORK) == boundary


def test_with_no_zone_the_servers_clock_keeps_its_0200_across_both_changes():
    seen = _on_the_eastern_clock([moment for moment, _ in CASES])
    if seen["offsets"] != [-5 * 3600, -4 * 3600]:
        pytest.skip(f"this platform's C library does not apply TZ=EST5EDT (its offsets: {seen['offsets']})")
    answers = [datetime.fromisoformat(answer) for answer in seen["answers"]]
    assert answers == [boundary for _, boundary in CASES]
