"""The pictures of the portal's database, docs/diagrams/erd_portal*.mmd, are its models (the final security
review's critic-10). The backend's app/tests/data_model_pictures.py, loaded by its path, says what is read and
how; its three pictures are held by its own test of this name."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from app import models as m
from app.db import Base

HELPER = Path(__file__).resolve().parents[3] / "backend" / "app" / "tests" / "data_model_pictures.py"
_spec = importlib.util.spec_from_file_location("data_model_pictures", HELPER)
dmp = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = dmp        # its dataclass looks itself up there
_spec.loader.exec_module(dmp)

FILES = sorted(dmp.PICTURES.glob("erd_portal*.mmd"))


def test_every_table_stands_in_one_picture_and_all_that_is_said_of_it_is_true():
    pictures = dmp.of_files(FILES)
    assert dmp.faults(pictures, Base.metadata) == []
    assert sum(len(picture.tables) for picture in pictures.values()) == len(Base.metadata.tables)


def test_the_one_link_into_the_other_database_is_drawn_as_one():
    """Dotted, and by a column without a foreign key: `pa_employee_id`, the person's id in PhishAwareness."""
    pictures = dmp.of_files(FILES)
    assert {name: picture.dotted for name, picture in pictures.items() if picture.dotted} == {
        "erd_portal": [("employees", "portal_users", "pa_employee_id")]}
    assert not m.PortalUser.__table__.c.pa_employee_id.foreign_keys
    assert m.PortalUser.__table__.c.pa_employee_id.nullable
    source = (dmp.PICTURES / "erd_portal.mmd").read_text(encoding="utf-8")
    assert '    employees |o..o{ portal_users : "pa_employee_id"\n' in source
    # its other end stands in a picture of the backend's, which the backend's test holds to its models
    assert "employees" not in Base.metadata.tables
    assert pictures["erd_portal"].ends == {"employees": "erd"}
    assert "employees" in dmp.read((dmp.PICTURES / "erd.mmd").read_text(encoding="utf-8")).tables


@pytest.mark.parametrize("was, instead, said", [
    ("float last_hrs", "float cached_hrs", "erd_portal: portal_users has no column cached_hrs"),
    ('string pa_service_token "encrypted"', "string pa_service_token", "settings.pa_service_token is"),
    ("    ticket_log {", "    tickets {", "ticket_log stands in 0 pictures"),
    ("policies ||--o{ policy_acks", "policies |o--o{ policy_acks", "is no foreign key"),
])
def test_a_picture_that_is_wrong_is_found(was, instead, said):
    texts = {file.stem: file.read_text(encoding="utf-8") for file in FILES}
    assert texts["erd_portal"].count(was) == 1
    texts["erd_portal"] = texts["erd_portal"].replace(was, instead)
    found = dmp.faults({name: dmp.read(text) for name, text in texts.items()}, Base.metadata)
    assert any(said in fault for fault in found), found
