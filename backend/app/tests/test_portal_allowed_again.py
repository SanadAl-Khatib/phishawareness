"""A wider allowance removed at the portal and given again within the hour reaches the administrators
again (Phase 7b, the re-review's RS1 - FX80; the manager's call N509): the portal's telling carries
`again: true` when an allowance of that same widening was removed since it was last told, and
PhishAwareness then tells it - it does not answer `throttled`; its day cap still bounds it. A plain repeat
of a telling stays `throttled` (FX1, N422 (a)). The portal's side is its test_allow_again_after_removal.py.
Only the mail transport is replaced."""
from __future__ import annotations

from datetime import datetime, timezone

import app.db.base as base
from app.api import routes_auth
from app.db import models as m
from app.tests import test_portal_allowed as told
from app.tests import test_portal_step_up as step_up
from app.tests.accounts import make_user

portal, acme, admin = step_up.portal, step_up.tid, told.admin          # their fixtures


def test_a_widening_told_again_after_its_removal_is_told(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert told._tell(portal, h, acme).json() == {"status": "ok"}
    assert told._tell(portal, h, acme).json() == {"status": "throttled"}               # a plain repeat
    assert told._tell(portal, h, acme, again=True).json() == {"status": "ok"}         # removed meanwhile
    assert len(told._alerts("boss2@acme.test")) == 2


def test_the_day_cap_still_bounds_a_widening_told_again(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    with base.SessionLocal() as s:                       # the organisation's day of wider allowances, spent
        for n in range(routes_auth.WIDER_A_DAY):
            s.add(m.AuditLog(tenant_id=acme, actor="someone@acme.test", action=routes_auth.WIDER_ACTION,
                             created_at=datetime.now(timezone.utc),
                             detail={"employee": f"e{n}@acme.test", "countries": ["JP"],
                                     "until": "2026-01-01"}))
        s.commit()
    r = told._tell(portal, h, acme, again=True)
    assert (r.status_code, r.json().get("code")) == (429, routes_auth.DAY_FULL)
    assert told._alerts("boss2@acme.test") == []
