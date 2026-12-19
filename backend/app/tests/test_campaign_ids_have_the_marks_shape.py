"""Phase 8, S-2 (N1665) checked - the manager, 5 Dec: a Campaign alerts mark refuses, with a 422 for the
whole mark, any campaign id that is not the model's own shape (`schemas.CAMPAIGN_ID_SHAPE`: lower-case
hex, 8-4-4-4-12). One campaign of another shape would make every mark that names it a 422, and the
alerts would say for ever that they could not mark it. So every campaign id the campaigns read can serve
must have that shape.

It does: every campaign row is made with the model's default `models._uuid` (`str(uuid.uuid4())`) - the
Manage API (`api/manage/campaigns.py`), the GoPhish launch (`api/manage/gophish.py`) and sync
(`integrations/gophish_sync.py`), the sample data (`api/routes.py`: its own names are mapped to real
ids), the demo seed (`scripts/demo_seed.py`, Phase 9c's L2: the same way) and a local run's create
(`api/sim_runs.py`, Phase 9c's R1: the same way); the events' ingestion and the webhook only take
existing campaigns; no migration, other script or tool writes one; and since the first commit the
column's default has been `_uuid`.

What these tests search, read by Python's own parser - the backend's code in app/, scripts/ and
migrations/, not the tests (the re-review's S-4 and C-4: the search's words now say what it sees). A
name is "bound to a campaign" when the same file assigns it - with `=`, `:=` or an annotation, unpacked
too - an expression that names the class, its `__table__` or a `table("campaigns")` /
`Table("campaigns")` (a campaign made or read, a query, the table), or loops it over one (a `for`, an
`async for` or a comprehension).
1. the Campaign class called - by its name, as `<module>.Campaign`, or by another name an import or an
   assignment gives it - with an `id`, a positional argument or a `**` spread (what a spread gives
   cannot be told);
2. an `id` set afterwards - `x.id = ...`, `x.id += ...` or `setattr(x, "id", ...)` - on a name bound
   to a campaign;
3. a row written without the model: a call named `insert`, `update`, `bulk_insert_mappings`,
   `bulk_save_objects`, `bulk_update_mappings` or `bulk_insert` (Alembic's), or by another name an
   import gives one of them, that names the class, its `__table__` or a `table("campaigns")`, or is
   given or called on a name bound to a campaign - whatever its values, as what they give the id cannot
   be told;
4. SQL text in a string: INSERT INTO campaigns, or UPDATE campaigns SET - quoted, or after a schema.
They turn red when one of these is found, when the search no longer finds the places campaigns are
made today (MAKERS), or when the model's default changes shape. What they cannot see: SQL in other forms
or put together at run time, the class looked up by its name as text, and a campaign, the class or its
table reached through a name bound only to another name (`for c in campaigns`, `x = c`) or passed in
from another function.
"""
import ast
import re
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
          "app/api/routes.py", "scripts/demo_seed.py", "app/api/sim_runs.py"}
CLASS, TABLE = "Campaign", "campaigns"
# the calls that write rows without the model's constructor: SQLAlchemy's core statements (and a query's
# bulk update), the session's bulk paths, Alembic's bulk_insert
WRITES = {"insert", "update", "bulk_insert_mappings", "bulk_save_objects", "bulk_update_mappings",
          "bulk_insert"}
SQL_WRITE = re.compile(r'\binsert\s+into\s+(?:"?\w+"?\s*\.\s*)?"?campaigns"?(?![\w.])'
                       r'|\bupdate\s+(?:"?\w+"?\s*\.\s*)?"?campaigns"?\s+set\b', re.IGNORECASE)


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


def _called(call: ast.Call):
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)


def _names_of_the_class(tree) -> set[str]:
    """What the file may call the class: its own name, an alias an import gives it, and a name it is
    assigned to (`Camp = m.Campaign`, and so on down a chain of such names)."""
    names = {CLASS} | {alias.asname or alias.name for node in ast.walk(tree)
                       if isinstance(node, ast.ImportFrom) for alias in node.names if alias.name == CLASS}
    while True:
        more = {t.id for node in ast.walk(tree) if isinstance(node, ast.Assign)
                and _is_the_class(node.value, names) for t in node.targets if isinstance(t, ast.Name)}
        if more <= names:
            return names
        names |= more


def _write_names(tree) -> set[str]:
    """The calls that write rows without the model, and any other name an import gives one of them."""
    return WRITES | {alias.asname for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                     for alias in node.names if alias.name in WRITES and alias.asname}


def _is_the_class(node, names) -> bool:
    return ((isinstance(node, ast.Name) and node.id in names)
            or (isinstance(node, ast.Attribute) and node.attr == CLASS))


def _is_the_table(node) -> bool:
    """`table("campaigns")` / `Table("campaigns", ...)`: the table without the model (the model's own
    `__table__` names the class)."""
    return (isinstance(node, ast.Call) and _called(node) in ("table", "Table")
            and any(isinstance(first, ast.Constant) and first.value == TABLE for first in node.args[:1]))


def _names_it(node, names) -> bool:
    return any(_is_the_class(n, names) or _is_the_table(n) for n in ast.walk(node))


def _held(tree, names) -> set[str]:
    """The names bound to a campaign (the module docstring's words): a campaign made or read, a query, the
    table."""
    held = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value is not None \
                and _names_it(node.value, names):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            held |= {n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)}
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)) and _names_it(node.iter, names):
            held |= {n.id for n in ast.walk(node.target) if isinstance(n, ast.Name)}
    return held


def _flagged(source: str) -> list[str]:
    """Each of the four ways the module docstring names, found in `source`: "<line>: <which>"."""
    tree = ast.parse(source)
    names, writes, found = _names_of_the_class(tree), _write_names(tree), []
    held = _held(tree, names)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_the_class(node.func, names):                     # 1
            keys = {k.arg for k in node.keywords}
            if "id" in keys or None in keys or node.args:
                found.append(f"{node.lineno}: made with an id of its own (or one that cannot be told)")
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AugAssign) else [])
        if any(isinstance(t, ast.Attribute) and t.attr == "id" and isinstance(t.value, ast.Name)
               and t.value.id in held for t in targets) \
                or (isinstance(node, ast.Call) and _called(node) == "setattr" and len(node.args) > 1
                    and isinstance(node.args[0], ast.Name) and node.args[0].id in held
                    and isinstance(node.args[1], ast.Constant) and node.args[1].value == "id"):  # 2
            found.append(f"{node.lineno}: an id set on a campaign")
        if isinstance(node, ast.Call) and _called(node) in writes:                               # 3
            parts = [*node.args, *(k.value for k in node.keywords)]
            if isinstance(node.func, ast.Attribute):
                parts.append(node.func.value)
            if any(_names_it(part, names) or (isinstance(part, ast.Name) and part.id in held)
                   for part in parts):
                found.append(f"{node.lineno}: a row written without the model")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and SQL_WRITE.search(node.value):                                                   # 4
            found.append(f"{node.lineno}: SQL text that writes campaigns")
    return found


def _campaigns_made(source: str) -> set[int]:
    tree = ast.parse(source)
    names = _names_of_the_class(tree)
    return {node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.Call) and _is_the_class(node.func, names)}


def test_the_models_default_is_the_shape_the_mark_takes():
    column = m.Campaign.__table__.c.id
    assert column.server_default is None and column.default is not None and column.default.is_callable
    made = {column.default.arg(None) for _ in range(500)}
    assert len(made) == 500 and all(_taken_by_the_mark(cid) for cid in made)


def test_the_search_finds_the_ways_campaigns_are_made_today():
    assert {name.split("/")[0] for name, _ in _sources()} == {"app", "scripts", "migrations"}
    made = {name for name, source in _sources() if _campaigns_made(source)}
    assert MAKERS <= made, f"campaigns found made only in {sorted(made)} - the search looks elsewhere"


def test_no_campaign_is_given_an_id_of_its_own_in_any_way_searched():
    found = [f"{name}:{line}" for name, source in _sources() for line in _flagged(source)]
    assert found == [], ("look at each - a campaign id of another shape makes every mark naming it a "
                         f"422: {found}")


SEEN = {
    "a constructor with an id": "c = m.Campaign(id='x', name='n')",
    "a constructor with a positional argument": "c = m.Campaign('x')",
    "a constructor with a spread": "c = m.Campaign(**fields)",
    "the class by its own name": "from app.db.models import Campaign\nc = Campaign(id='x')",
    "an alias an import gives it": "from app.db.models import Campaign as Camp\nc = Camp(id='x')",
    "an alias an assignment gives it": "Made = m.Campaign\nCamp = Made\nc = Camp(id='x')",
    "an id set after it is made": "c = m.Campaign(name='n')\nc.id = 'x'",
    "an id set on a campaign read": "c = db.get(m.Campaign, cid)\nc.id = 'x'",
    "an id set on a campaign read, annotated": "c: m.Campaign = db.get(m.Campaign, cid)\nc.id = 'x'",
    "an id set on a campaign read in a condition":
        "if (c := db.get(m.Campaign, cid)) is not None:\n    c.id = 'x'",
    "an id set on a campaign unpacked": "c, made = m.Campaign(name='n'), True\nc.id = 'x'",
    "an id changed in place": "c = db.get(m.Campaign, cid)\nc.id += '-x'",
    "an id set by setattr in a loop": "for c in db.query(m.Campaign):\n    setattr(c, 'id', 'x')",
    "an id set in an async loop":
        "async def f():\n    async for c in stream(m.Campaign):\n        c.id = 'x'",
    "an id set in a comprehension over pairs":
        "[setattr(c, 'id', 'x') for c, _ in db.query(m.Campaign, m.Employee)]",
    "a core insert": "db.execute(insert(m.Campaign).values(id='x'))",
    "a core insert through its module": "db.execute(sa.insert(m.Campaign).values(id='x'))",
    "a core insert by an alias an import gives it":
        ("from sqlalchemy.dialects.postgresql import insert as pg_insert\n"
         "db.execute(pg_insert(m.Campaign).values(id='x'))"),
    "a core update": "db.execute(update(m.Campaign).values(id='x'))",
    "a query's bulk update": "db.query(m.Campaign).filter_by(id=a).update({'id': b})",
    "the table's own insert": "db.execute(m.Campaign.__table__.insert().values(id='x'))",
    "the table bound to a name, then written":
        "t = m.Campaign.__table__\ndb.execute(t.insert().values(id='x'))",
    "a bulk insert of mappings": "db.bulk_insert_mappings(m.Campaign, rows)",
    "a bulk insert of mappings, by keyword": "db.bulk_insert_mappings(mapper=m.Campaign, mappings=rows)",
    "a bulk save": "db.bulk_save_objects([m.Campaign(name='n')])",
    "Alembic's bulk insert": "op.bulk_insert(sa.table('campaigns', sa.column('id')), [{'id': 'x'}])",
    "Alembic's bulk insert of a table bound to a name":
        "campaigns = sa.table('campaigns', sa.column('id'))\nop.bulk_insert(campaigns, [{'id': 'x'}])",
    "SQL text": "conn.execute(text('INSERT INTO campaigns (id) VALUES (:i)'))",
    "SQL text, quoted, after its schema":
        "conn.exec_driver_sql('insert into public.\"campaigns\" (id) values (%s)')",
    "SQL text that changes an id": "op.execute('UPDATE campaigns SET id = lower(id)')",
}
NOT_SEEN = {
    "the model's default": "c = m.Campaign(tenant_id=t, name='n')",
    "another model": ("t = m.CampaignTarget(id='x')\nt.id = 'y'\n"
                      "db.execute(insert(m.CampaignAlertsSeen.__table__).values(rows))"),
    "another table without the model":
        "t = sa.table('campaign_targets', sa.column('id'))\nop.bulk_insert(t, [{'id': 'x'}])",
    "a read": "n = db.query(m.Campaign).filter_by(tenant_id=t).count()",
    "another table's text": "conn.execute(text('INSERT INTO campaigns_archive (id) VALUES (1)'))",
    "a dict's update": "seen.update({cid: 1})",
    "a dict's update with a campaign's figures": "c = db.get(m.Campaign, cid)\nseen.update({c.id: c.name})",
    "another class's alias": "Target = m.CampaignTarget\nt = Target(id='x')",
    "the class kept on an object": "registry.model = m.Campaign",
    "another field of a campaign set":
        "c = db.get(m.Campaign, cid)\nc.name = 'renamed'\nsetattr(c, 'status', 'done')",
    "an id set on something else": "self.id = claims.get('sub')\nsetattr(user, 'id', uid)",
}


@pytest.mark.parametrize("way", SEEN)
def test_the_search_sees_each_way_its_words_name(way):
    assert _flagged(SEEN[way]) != []


@pytest.mark.parametrize("what", NOT_SEEN)
def test_the_search_leaves_what_gives_no_campaign_an_id(what):
    assert _flagged(NOT_SEEN[what]) == []


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def test_every_campaign_the_read_serves_can_be_marked(client):
    """Through the real routes: the sample data's campaigns and one made in Manage are all served with an
    id the mark takes - and one mark naming every one of them is stored for every one."""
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
