"""The pictures of the backend's database, docs/diagrams/erd.mmd, erd_accounts.mmd and erd_ai.mmd, are its
models (the final security review's critic-10). data_model_pictures.py says what is read and how. The portal's
two are held by the portal's own test of this name."""
from __future__ import annotations

import re

import pytest

from app.db import models as m
from app.tests import data_model_pictures as dmp

FILES = sorted(file for file in dmp.PICTURES.glob("erd*.mmd") if not file.stem.startswith("erd_portal"))


def test_every_table_stands_in_one_picture_and_all_that_is_said_of_it_is_true():
    pictures = dmp.of_files(FILES)
    assert dmp.faults(pictures, m.Base.metadata) == []
    assert sum(len(picture.tables) for picture in pictures.values()) == len(m.Base.metadata.tables)
    # one database: no link leads out of it, and each table drawn again says where it stands
    assert not any(picture.dotted for picture in pictures.values())
    assert {where for picture in pictures.values() for where in picture.ends.values()} <= set(pictures)


@pytest.mark.parametrize("was, instead, said", [
    ("string gophish_base_url", "string gophish_url", "erd: tenants has no column gophish_url"),
    ('string ingest_token "encrypted"', "string ingest_token", "erd: tenants.ingest_token is"),
    ("string full_name", 'string full_name "encrypted"', "erd: employees.full_name is"),
    ("float hrs ", "int hrs ", "erd: employee_scores.hrs is"),
    ("    beacon_pending {", "    beacons {", "erd: there is no table beacons"),
    ("    beacon_pending {", "    beacons {", "beacon_pending stands in 0 pictures"),
    ("employees ||--o| employee_scores", "employees ||--o{ employee_scores", "is no foreign key"),
    ('    users ||--o{ campaign_alerts_seen : "user_id"\n', "", "'user_id') is not drawn"),
    ("(in erd_accounts)", "(in erd_ai)", "erd: users does not stand in erd_ai"),
])
def test_a_picture_that_is_wrong_is_found(was, instead, said):
    """The check itself: each kind of fault it is here for, put into a copy."""
    texts = {file.stem: file.read_text(encoding="utf-8") for file in FILES}
    assert texts["erd"].count(was) == 1
    texts["erd"] = texts["erd"].replace(was, instead)
    found = dmp.faults({name: dmp.read(text) for name, text in texts.items()}, m.Base.metadata)
    assert any(said in fault for fault in found), found


def test_a_line_no_test_reads_is_refused():
    text = FILES[0].read_text(encoding="utf-8")
    with pytest.raises(AssertionError, match="not a line the pictures are written in"):
        dmp.read(text + "    tenants ||--|{ employees : has\n")


def test_each_source_has_its_picture_and_the_start_page_leads_to_it():
    page = (dmp.PICTURES.parent / "00_START_HERE.html").read_text(encoding="utf-8")
    sources, drawn = ({file.stem for file in dmp.PICTURES.glob(kind)} for kind in ("*.mmd", "*.png"))
    assert sources == drawn
    assert set(re.findall(r'href="diagrams/(\w+)\.png"', page)) == drawn
