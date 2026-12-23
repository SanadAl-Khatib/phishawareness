"""Phase 8, N1404 - the user's answer of 30 Nov ("2. D"): Campaign alerts' "seen" is remembered on the
server, per account - a new endpoint and a new table, approved with that answer.

The campaigns read (`GET .../dashboard/campaigns`) carries each campaign's `seen`: how many of its
submissions THIS account has been shown - 0 without a row, so an account's first look counts everything as
new, once. The mark (`POST .../dashboard/campaigns/seen`) names the campaigns the alerts showed, each with the
figure they showed, and the department the read gave; the server stores the smaller of its own figure now -
the read's own count for that account (N1503) - and the larger of what was stored and the figure shown
(N1513 - it replaced N1501's smaller of the two, built as N1657), only when what the account is served now
is that department (N1511), and only for the campaigns it is served: any other id is passed over in silence,
the answer the same (N1502). Every role served the read may mark; CSRF and the tab's account as
for every change; a busy database stores nothing (503). The rows go with their account, their campaign and
their organisation - and when what the account is served changes (N1504). No audit row (N1658). The cases
shared with Postgres: campaign_alerts_seen_cases.py.
"""
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect

import app.db.base as base
from app.api import two_step
from app.api.security import served_department
from app.db import models as m
from app.main import app
from app.tests import campaign_alerts_seen_cases as cases
from app.tests.accounts import make_user, own_code, seed_headers, sign_in
from app.tests.test_department_viewer_campaigns import _campaign

SEEN = "/api/v1/tenants/{tid}/dashboard/campaigns/seen"
MADE_UP = "00000000-0000-4000-8000-000000000000"


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


# --- the read and the mark -------------------------------------------------------------------------------
def test_an_accounts_first_look_counts_everything_and_a_mark_is_its_own(client):
    cases.a_mark_is_this_accounts_own()


def test_a_mark_stores_the_smaller_of_the_figure_now_and_the_larger_of_stored_and_shown(client):
    """N1513 (replacing N1657 - review R-2): what is stored is the smaller of the server's own figure now
    and the larger of what was stored and what the alerts showed. A submission that came after the alerts'
    read stays new; a mark from an older read lowers nothing a newer one marked; never above what the server
    counts; a figure that fell (someone who submitted left) is brought down. Each account's own row only.
    One campaign named twice: the smaller of its figures (N1653)."""
    tid, camps = cases.organisation()
    _, auth, ann = cases.signed_in(tid)
    _, other_auth, other = cases.signed_in(tid, "operator")
    spring, autumn, key = camps["Spring"], camps["Autumn"], ann["id"]
    for shown, kept in ((2, 2), (1, 2), (0, 2), (999_999, 3), (2, 3)):
        assert cases.mark(client, tid, auth, {spring: shown}).status_code == 200
        assert cases.stored(tid)[(key, spring)] == kept, shown
    assert cases.mark(client, tid, other_auth, {spring: 1}).status_code == 200      # another account: its own
    assert cases.stored(tid)[(other["id"], spring)] == 1
    with base.SessionLocal() as db:                       # one of Spring's three submitters leaves
        event = (db.query(m.InteractionEvent)
                 .filter_by(campaign_id=spring, event_type=m.EventType.submitted).first())
        db.get(m.Employee, event.employee_id).active = False
        db.commit()
    assert cases.read(client, tid, auth)[spring]["submitted"] == 2
    assert cases.mark(client, tid, auth, {spring: 2}).status_code == 200
    assert cases.stored(tid)[(key, spring)] == 2
    for twice in ((1, 0), (0, 1)):
        r = client.post(SEEN.format(tid=tid), headers=auth, json={"campaigns": [
            {"campaign_id": autumn, "submitted": n} for n in twice]})
        assert r.status_code == 200, r.text
        assert cases.stored(tid)[(key, autumn)] == 0, twice


def test_a_department_viewers_mark_agrees_with_their_read(client):
    cases.a_department_viewers_mark_agrees_with_their_read()


# --- N1511: the department the read was for ------------------------------------------------------------
def test_the_read_names_the_department_its_figures_count(client):
    cases.the_read_names_the_department_its_figures_count()


def test_a_tab_read_before_a_move_marks_nothing_after_it(client):
    cases.a_tab_read_before_a_move_marks_nothing_after_it()


def test_a_mark_without_a_department_is_taken_as_the_whole_organisation(client):
    """A body that does not say its department is taken as None: an administrator's is stored; a viewer's is
    not - their read was their department's - and the answer is the same."""
    tid, camps = cases.organisation()
    _, admin, boss = cases.signed_in(tid)
    _, viewer_auth, _ = cases.signed_in(tid, "dept_viewer", department_scope="Finance")
    body = {"campaigns": [{"campaign_id": camps["Spring"], "submitted": 2}]}
    answers = [client.post(SEEN.format(tid=tid), headers=auth, json=body) for auth in (viewer_auth, admin)]
    assert [(r.status_code, r.json()) for r in answers] == [(200, {"status": "seen"})] * 2
    assert cases.stored(tid) == {(boss["id"], camps["Spring"]): 2}


def test_a_mark_for_another_department_stores_nothing(client):
    """The department a mark says must be what the account is served: an administrator saying "Finance", a
    Finance viewer saying "Sales" or nothing - nothing stored, the same 200; the Finance viewer saying
    "Finance" is stored."""
    tid, camps = cases.organisation()
    spring = camps["Spring"]
    _, admin, _ = cases.signed_in(tid)
    _, auth, viewer = cases.signed_in(tid, "dept_viewer", department_scope="Finance")
    for who, said in ((admin, "Finance"), (auth, "Sales"), (auth, None), (auth, "finance")):
        r = cases.mark(client, tid, who, {spring: 2}, said)
        assert (r.status_code, r.json()) == (200, {"status": "seen"}), said
    assert cases.stored(tid) == {}
    assert cases.mark(client, tid, auth, {spring: 2}, "Finance").status_code == 200
    assert cases.stored(tid) == {(viewer["id"], spring): 2}


@pytest.mark.parametrize("department", ["d" * 121, 5, ["Finance"], {"name": "Finance"}],
                         ids=["121 characters", "a number", "a list", "an object"])
def test_a_department_out_of_bounds_is_refused_and_stores_nothing(client, department):
    tid, camps = cases.organisation()
    _, auth, _ = cases.signed_in(tid)
    r = client.post(SEEN.format(tid=tid), headers=auth, json={
        "campaigns": [{"campaign_id": camps["Spring"], "submitted": 1}], "department": department})
    assert r.status_code == 422, r.text
    assert cases.stored(tid) == {}


def test_a_campaign_not_served_is_passed_over_in_silence(client):
    """N1502: for a Sales viewer, Finance's Autumn, another organisation's Spring, a made-up id and a deleted
    campaign are stored for nobody - and the answer is the one a mark of their own campaign gets, byte for
    byte."""
    tid, camps = cases.organisation()
    other_tid, other = cases.organisation()
    _, auth, viewer = cases.signed_in(tid, "dept_viewer", department_scope="Sales")
    gone = _campaign(tid, "Gone")
    with base.SessionLocal() as db:
        db.delete(db.get(m.Campaign, gone))
        db.commit()
    answers = [cases.mark(client, tid, auth, figures, "Sales") for figures in (
        {camps["Spring"]: 1},
        {camps["Spring"]: 1, camps["Autumn"]: 1, other["Spring"]: 3, MADE_UP: 1, gone: 1},
        {camps["Autumn"]: 1, other["Spring"]: 3, MADE_UP: 1})]
    assert [(r.status_code, r.content) for r in answers] == [(200, b'{"status":"seen"}')] * 3
    assert cases.stored(tid) == {(viewer["id"], camps["Spring"]): 1}
    assert cases.stored(other_tid) == {}


def test_every_role_that_is_served_the_read_may_mark(client):
    tid, camps = cases.organisation()
    spring = camps["Spring"]
    for role, kw in (("org_admin", {}), ("operator", {}), ("dept_viewer", {"department_scope": "Finance"}),
                     ("super_admin", {})):
        _, auth, who = cases.signed_in(None if role == "super_admin" else tid, role, **kw)
        r = cases.mark(client, tid, auth, {spring: 2}, kw.get("department_scope"))
        assert r.status_code == 200, (role, r.text)
        assert cases.stored(tid)[(who["id"], spring)] == 2, role


def test_a_service_token_and_another_organisations_account_mark_nothing(client):
    tid, camps = cases.organisation()
    other_tid, _ = cases.organisation()
    _, elsewhere, _ = cases.signed_in(other_tid)
    token = {"Authorization": "Bearer pa_svc_" + "A" * 43}
    refused = [cases.mark(client, tid, auth, {camps["Spring"]: 1}) for auth in (token, elsewhere)]
    assert [r.status_code for r in refused] == [403, 403]
    assert refused[1].json()["detail"] == "not permitted for this tenant"
    assert cases.stored(tid) == {}


def test_a_mark_by_cookie_needs_the_sessions_csrf_value(client):
    tid, camps = cases.organisation()
    browser, ann = TestClient(app), make_user(tid)
    sign_in(browser, ann["email"], ann["password"])          # the session's cookies, as a browser keeps them
    url, body = SEEN.format(tid=tid), {"campaigns": [{"campaign_id": camps["Spring"], "submitted": 2}]}
    refused = browser.post(url, json=body)
    assert (refused.status_code, refused.json()["detail"]) == (403, "missing or invalid CSRF token")
    assert cases.stored(tid) == {}
    done = browser.post(url, json=body, headers={"X-CSRF-Token": browser.cookies.get("pa_csrf")})
    assert done.status_code == 200, done.text
    assert cases.stored(tid) == {(ann["id"], camps["Spring"]): 2}


def test_a_tab_that_names_another_account_marks_nothing(client):
    """N1005: a tab that shows another account than the session's is refused before anything happens."""
    tid, camps = cases.organisation()
    _, auth, ann = cases.signed_in(tid)
    url, body = SEEN.format(tid=tid), {"campaigns": [{"campaign_id": camps["Spring"], "submitted": 2}]}
    refused = client.post(url, json=body, headers={**auth, "X-Console-As": "bob%40acme.test"})
    assert (refused.status_code, refused.json()) == (409, {
        "detail": "This browser is now signed in to another account.", "code": "other_account"})
    assert cases.stored(tid) == {}
    done = client.post(url, json=body, headers={**auth, "X-Console-As": quote(ann["email"])})
    assert done.status_code == 200, done.text


def test_a_busy_database_marks_nothing_and_says_so(client, fresh_db, monkeypatch):
    """Another writer holds the database (a roster import, a directory sync): the mark waits a short while,
    then answers 503 with Retry-After - nothing stored."""
    monkeypatch.setattr(two_step, "SIGN_IN_WAIT_MS", 300)
    tid, camps = cases.organisation()
    _, auth, _ = cases.signed_in(tid)
    holder = fresh_db.connect()
    try:
        holder.exec_driver_sql("BEGIN IMMEDIATE")
        r = cases.mark(client, tid, auth, {camps["Spring"]: 2})
    finally:
        holder.rollback()
        holder.close()
    assert (r.status_code, r.headers.get("retry-after")) == (503, "5"), r.text
    assert cases.stored(tid) == {}


# --- the bounds (N1653) ------------------------------------------------------------------------------------
def _made_up(i: int) -> str:
    """A campaign id of the model's own shape (models._uuid: str(uuid.uuid4())) that names no campaign."""
    return f"{i:08x}-0000-4000-8000-{i:012x}"


def _with_own(own: str, other: str) -> list:
    return [{"campaign_id": own, "submitted": 1}, {"campaign_id": other, "submitted": 1}]


OUT_OF_BOUNDS = {
    "51 campaigns": lambda own: [{"campaign_id": own, "submitted": 1}]
    + [{"campaign_id": _made_up(i), "submitted": 1} for i in range(50)],
    "a figure below 0": lambda own: [{"campaign_id": own, "submitted": 1},
                                    {"campaign_id": _made_up(1), "submitted": -1}],
    "a figure above 1,000,000": lambda own: [{"campaign_id": own, "submitted": 1_000_001}],
    "an id of 37 characters": lambda own: _with_own(own, "c" * 37),
    "an empty id": lambda own: _with_own(own, ""),
    # S-2 (N1665): an id is the model's own shape - lower-case hex in 8-4-4-4-12 - or nothing is done (422)
    "a NUL in an id": lambda own: _with_own(own, "\x00"),
    "an id of another shape": lambda own: _with_own(own, "c" * 36),
    "an id in capitals": lambda own: _with_own(own, own.upper()),
    "an id with more before it": lambda own: _with_own(own, "a" + own),
    "an id with more after it": lambda own: _with_own(own, own + "a"),
    "an id with a line end": lambda own: _with_own(own, own + "\n"),
    "a figure in words": lambda own: [{"campaign_id": own, "submitted": "three"}],
    "a figure with a fraction": lambda own: [{"campaign_id": own, "submitted": 1.5}],
    "no figure": lambda own: [{"campaign_id": own}],
    "not a list": lambda own: own,
}


@pytest.mark.parametrize("bad", OUT_OF_BOUNDS, ids=list(OUT_OF_BOUNDS))
def test_a_mark_out_of_bounds_is_refused_and_stores_nothing(client, bad):
    tid, camps = cases.organisation()
    _, auth, _ = cases.signed_in(tid)
    body = {"campaigns": OUT_OF_BOUNDS[bad](camps["Spring"])}
    r = client.post(SEEN.format(tid=tid), headers=auth, json=body)
    assert r.status_code == 422, r.text
    assert cases.stored(tid) == {}


def test_a_mark_at_its_bounds_is_taken(client):
    tid, camps = cases.organisation()
    _, auth, ann = cases.signed_in(tid)
    fifty = [{"campaign_id": camps["Spring"], "submitted": 1_000_000}]
    fifty += [{"campaign_id": _made_up(i), "submitted": i % 2} for i in range(49)]
    r = client.post(SEEN.format(tid=tid), headers=auth, json={"campaigns": fifty})
    assert r.status_code == 200, r.text
    assert cases.stored(tid) == {(ann["id"], camps["Spring"]): 3}


def test_an_empty_mark_writes_nothing(client):
    tid, _ = cases.organisation()
    _, auth, _ = cases.signed_in(tid)
    writes = []

    def write(_conn, _cursor, statement, *_a):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            writes.append(statement)
    event.listen(base.engine, "before_cursor_execute", write)
    try:
        r = client.post(SEEN.format(tid=tid), headers=auth, json={"campaigns": []})
    finally:
        event.remove(base.engine, "before_cursor_execute", write)
    assert (r.status_code, r.json()) == (200, {"status": "seen"})
    assert writes == []


# --- where the rows go -------------------------------------------------------------------------------------
def test_the_rows_go_with_their_account_and_their_campaign(client):
    """Through Manage's real routes: an account removed takes its rows; a campaign deleted takes its rows."""
    tid, camps = cases.organisation()
    _, boss, _ = cases.signed_in(None, "super_admin")
    _, ann_auth, ann = cases.signed_in(tid, "operator")
    _, bob_auth, bob = cases.signed_in(tid, "operator")
    spring, autumn = camps["Spring"], camps["Autumn"]
    for auth in (ann_auth, bob_auth):
        assert cases.mark(client, tid, auth, {spring: 3, autumn: 1}).status_code == 200
    assert client.delete(f"/api/v1/tenants/{tid}/manage/users/{ann['id']}", headers=boss).status_code == 200
    assert cases.stored(tid) == {(bob["id"], spring): 3, (bob["id"], autumn): 1}
    assert client.delete(f"/api/v1/tenants/{tid}/manage/campaigns/{autumn}", headers=boss).status_code == 200
    assert cases.stored(tid) == {(bob["id"], spring): 3}


# N1504: what the account is served - security.served_department: a department only for a viewer
SERVED_CHANGES = {
    "a viewer's department": (("dept_viewer", "Finance"), {"department_scope": "Sales"}, False),
    "to a viewer": (("org_admin", None), {"role": "dept_viewer", "department_scope": "Finance"}, False),
    "from a viewer": (("dept_viewer", "Finance"), {"role": "operator"}, False),
    "administrator to operator": (("org_admin", None), {"role": "operator"}, True),
    "operator to administrator": (("operator", None), {"role": "org_admin"}, True),
    "the same department again": (("dept_viewer", "Finance"), {"department_scope": " Finance "}, True),
    "an operator's department": (("operator", None), {"department_scope": "Sales"}, True),
}


@pytest.mark.parametrize("change", SERVED_CHANGES, ids=list(SERVED_CHANGES))
def test_the_seen_rows_go_when_what_the_account_is_served_changes(client, change):
    """N1504: when the account is served other figures - its department as a viewer, or its role to or from
    `dept_viewer` - what it saw was another scope's: its rows go, and its next look counts everything as new,
    once. Between administrator and operator the same figures are served: they stay. Another account's
    always stay."""
    (role, department), body, kept = SERVED_CHANGES[change]
    tid, camps = cases.organisation()
    spring = camps["Spring"]
    _, auth, who = cases.signed_in(tid, role, department_scope=department)
    _, other_auth, other = cases.signed_in(tid, "dept_viewer", department_scope="Finance")
    for a, as_read in ((auth, served_department(role, department)), (other_auth, "Finance")):
        assert cases.mark(client, tid, a, {spring: 1}, as_read).status_code == 200
    _, boss, _ = cases.signed_in(None, "super_admin")      # may change any account, an administrator's too
    r = client.patch(f"/api/v1/tenants/{tid}/manage/users/{who['id']}", headers=boss,
                     json={**body, "code": own_code(boss)})                # for the two higher roles
    assert r.status_code == 200, r.text
    left = cases.stored(tid)
    assert ((who["id"], spring) in left) is kept
    assert left[(other["id"], spring)] == 1


# --- what it costs (audit M7) -----------------------------------------------------------------------------
def _sample(client, n_campaigns: int):
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 12, "n_campaigns": n_campaigns, "seed": 41}).json()
    _, auth, _ = cases.signed_in(body["tenant_id"])
    return body["tenant_id"], auth


def _statements(fn, starting: str | None = None) -> int:
    n = [0]

    def one(_conn, _cursor, statement, *_a):
        if starting is None or statement.lstrip().upper().startswith(starting):
            n[0] += 1
    event.listen(base.engine, "before_cursor_execute", one)
    try:
        fn()
    finally:
        event.remove(base.engine, "before_cursor_execute", one)
    return n[0]


def _all_shown(listed: dict) -> dict:
    return {cid: c["submitted"] for cid, c in listed.items()}


def test_the_read_costs_the_same_for_more_campaigns_with_seen_rows(client):
    cost = []
    for n in (2, 9):
        tid, auth = _sample(client, n)
        listed = cases.read(client, tid, auth)
        assert cases.mark(client, tid, auth, _all_shown(listed)).status_code == 200
        assert len(cases.stored(tid)) == len(listed) == n
        cost.append(_statements(lambda tid=tid, auth=auth: cases.read(client, tid, auth), "SELECT"))
    assert cost[0] == cost[1], cost


def test_a_mark_costs_the_same_for_more_campaigns(client):
    cost = []
    for n in (2, 9):
        tid, auth = _sample(client, n)
        shown = _all_shown(cases.read(client, tid, auth))
        cost.append(_statements(lambda tid=tid, auth=auth, shown=shown: cases.mark(client, tid, auth, shown)))
        assert len(cases.stored(tid)) == n
    assert cost[0] == cost[1], cost


# --- at the same moment (on Postgres too: test_postgres.py) -----------------------------------------------
@pytest.mark.parametrize("case", cases.AT_ONCE, ids=lambda case: case.__name__)
def test_at_the_same_moment(client, case):
    case()


# --- the migration (on Postgres too) -----------------------------------------------------------------------
@pytest.fixture
def eng(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}")
    yield engine
    engine.dispose()


def test_the_seen_table_and_its_cascades(eng):
    cases.the_seen_table_and_its_cascades(eng)


def test_the_models_and_the_migration_build_the_same_seen_table(eng, tmp_path):
    """A database built from the models (create_all - the tests) holds the table exactly as a migrated one:
    its columns, its keys with their ON DELETE, its indexes."""
    from sqlalchemy import text

    from app.db.base import Base
    from app.db.migrate import migrate_to_head
    migrate_to_head(eng)
    built = create_engine(f"sqlite:///{tmp_path / 'built.db'}")
    try:
        Base.metadata.create_all(built)

        def shape(engine):
            found = inspect(engine)
            columns = sorted((c["name"], str(c["type"]), c["nullable"], bool(c["primary_key"]))
                             for c in found.get_columns("campaign_alerts_seen"))
            keys = sorted((tuple(k["constrained_columns"]), k["referred_table"], k["options"].get("ondelete"))
                          for k in found.get_foreign_keys("campaign_alerts_seen"))
            with engine.connect() as c:
                indexes = sorted(" ".join(sql.split()) for sql in c.execute(text(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' "
                    "AND tbl_name = 'campaign_alerts_seen' AND sql IS NOT NULL")).scalars())
            return columns, keys, indexes
        assert shape(built) == shape(eng)
        assert shape(eng)[1] == [(("campaign_id",), "campaigns", "CASCADE"),
                                 (("tenant_id",), "tenants", "CASCADE"), (("user_id",), "users", "CASCADE")]
    finally:
        built.dispose()
