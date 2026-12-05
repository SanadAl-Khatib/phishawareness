"""Phase 8, S-2 (N1665) checked - the manager, 5 Dec: a Campaign alerts mark refuses, with a 422 for the whole
mark, any campaign id that is not the model's own shape (`schemas.CAMPAIGN_ID_SHAPE`: lower-case hex,
8-4-4-4-12). One campaign of another shape would make every mark that names it a 422, and the alerts would say
for ever that they could not mark it. So every campaign id the campaigns read can serve must have that shape.

It does: every campaign row is made with the model's default `models._uuid` (`str(uuid.uuid4())`) - the Manage
API (`api/manage/campaigns.py`), the GoPhish launch (`api/manage/gophish.py`) and sync
(`integrations/gophish_sync.py`), the sample data (`api/routes.py`: its own names are mapped to real ids); the
events' ingestion and the webhook only take existing campaigns; no migration, script or tool inserts one; and
since the first commit the column's default has been `_uuid`. These tests turn red when a new way of making a
campaign gives it an id of its own, or the model's default changes shape.
"""
import ast
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.schemas import CampaignSeenIn
from app.db import models as m
from app.main import app
from app.tests import campaign_alerts_seen_cases as cases
from app.tests.accounts import seed_headers

BACKEND = Path(__file__).resolve().parents[2]
SEARCHED = ("app", "scripts", "migrations")
MAKERS = {"app/api/manage/campaigns.py", "app/api/manage/gophish.py", "app/integrations/gophish_sync.py",
          "app/api/routes.py"}


def _taken_by_the_mark(campaign_id: str) -> bool:
    try:
        CampaignSeenIn(campaign_id=campaign_id, submitted=0)
    except ValueError:
        return False
    return True


def _sources():
    for top in SEARCHED:
        for path in sorted((BACKEND / top).rglob("*.py")):
            if "tests" not in path.relative_to(BACKEND).parts:
                yield path.relative_to(BACKEND).as_posix(), path.read_text(encoding="utf-8")


def _campaigns_made(source: str):
    """Every call of `Campaign(...)` / `<module>.Campaign(...)`: (line, its keywords, positional?, **?)."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
            if name == "Campaign":
                keys = {k.arg for k in node.keywords}
                yield node.lineno, keys - {None}, bool(node.args), None in keys


def test_the_models_default_is_the_shape_the_mark_takes():
    column = m.Campaign.__table__.c.id
    assert column.server_default is None and column.default is not None and column.default.is_callable
    made = {column.default.arg(None) for _ in range(500)}
    assert len(made) == 500 and all(_taken_by_the_mark(cid) for cid in made)


def test_no_way_of_making_a_campaign_gives_it_an_id_of_its_own():
    made, own = set(), []
    for name, source in _sources():
        for line, keys, positional, spread in _campaigns_made(source):
            made.add(name)
            if "id" in keys or positional or spread:
                own.append(f"{name}:{line}")
    assert MAKERS <= made, f"campaigns found made only in {sorted(made)} - the search looks elsewhere"
    assert own == [], f"a campaign made with an id of its own (or one that cannot be told): {own}"


def test_no_campaign_row_is_written_by_hand():
    by_hand = [name for name, source in _sources()
               if "insert into campaigns" in source.lower() or "Campaign.__table__" in source]
    assert by_hand == []


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def test_every_campaign_the_read_serves_can_be_marked(client):
    """Through the real routes: the sample data's campaigns and one made in Manage are all served with an id
    the mark takes - and one mark naming every one of them is stored for every one."""
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 12, "n_campaigns": 6, "seed": 47}).json()
    tid = body["tenant_id"]
    _, auth, _ = cases.signed_in(tid)
    r = client.post(f"/api/v1/tenants/{tid}/manage/campaigns", headers=auth, json={
        "name": "Made in Manage", "tier": 1, "attack_vector": "credential_harvest"})
    assert r.status_code == 201, r.text
    listed = cases.read(client, tid, auth)
    assert len(listed) == 7 and r.json()["id"] in listed
    assert [cid for cid in listed if not _taken_by_the_mark(cid)] == []
    shown = {cid: c["submitted"] for cid, c in listed.items()}
    assert cases.mark(client, tid, auth, shown).status_code == 200
    assert {campaign for (_, campaign) in cases.stored(tid)} == set(listed)
