"""A launch from the console goes to nobody who is gone (the check of batch K, people-5; design call N3980) -
shared by test_a_launch_to_a_group.py and test_postgres.py.

A GoPhish group keeps the people it was pushed with. One that still held somebody marked departed was refused
(audit M6); one that still held somebody removed from the staff list was launched to, and they got the
simulated email. A removal keeps marks of the person since N3860, so they are known here too."""
from __future__ import annotations

from unittest import mock

import app.db.base as base
from app.db import models as m
from app.integrations import gophish_admin
from app.tests.gophish_date_cases import FAILED, Org, listed
from app.tests.removed_person_cases import BEN, remove

LAUNCH = {"name": "Spring", "template": "T", "page": "P", "smtp": "S", "group": "Old list",
          "url": "https://x.test", "authorized": True}
ANN, BO = "ann@acme.test", "ben@acme.test"
SAID = ("{n} people in GoPhish group 'Old list' have left the organisation. "
        "Update the group with 'Push group from roster' first.")
# not the same way out (N3984): the push would never bring this address, and with no department chosen it puts
# the whole staff into the group - a group of test mailboxes, of which one was taken off the staff list
REMOVED = ("{n} address(es) in GoPhish group 'Old list' were removed from the staff list. "
           "Take them out of the group in GoPhish, or add them to the staff list again.")


def _org() -> Org:
    """Ann and Ben, and one campaign Ann was in; GoPhish would launch the next as number 2."""
    org = Org(listed(1, events=FAILED))
    org.ask("POST", "/manage/employees", BEN, 201)
    org.sync()
    org.launched = {"id": 2, "status": "In progress", "results": []}
    return org


def _depart(org: Org, email: str) -> None:
    with base.SessionLocal() as s:
        eid = s.query(m.Employee.id).filter_by(tenant_id=org.tid, email=email).scalar()
    org.ask("PATCH", f"/manage/employees/{eid}", {"active": False})


def _launch(org: Org, *group: str, status: int) -> dict:
    """The launch to a group of these addresses, which GoPhish is asked for once; it launches, or is not asked
    to."""
    org.asked.clear()
    with mock.patch.object(gophish_admin, "group_emails", return_value=set(group)) as read:
        said = org.ask("POST", "/manage/integration/gophish/campaigns/launch", LAUNCH, status)
    assert read.call_count == 1 and ("/campaigns/" in org.asked) is (status == 200), org.asked
    return said


def somebody_removed_is_refused_as_somebody_departed_is():
    for gone, said in ((remove, REMOVED), (_depart, SAID)):
        org = _org()
        gone(org, ANN)
        assert _launch(org, ANN, BO, status=409) == {"detail": said.format(n=1)}
        assert _launch(org, BO, status=200)["warning"] is None


def each_is_counted_apart():
    org = _org()
    remove(org, ANN)
    _depart(org, BO)
    assert _launch(org, ANN, BO, status=409) == {"detail": f"{SAID.format(n=1)} {REMOVED.format(n=1)}"}


def removed_and_on_the_staff_list_again_is_no_reason_to_refuse():
    org = _org()
    remove(org, ANN)
    org.ask("POST", "/manage/employees", {**BEN, "full_name": "Ann", "email": ANN}, 201)
    assert _launch(org, ANN, BO, status=200)["warning"] is None


def somebody_nobody_knows_is_no_reason_to_refuse():
    """A group made in GoPhish by hand may hold people the staff list does not have: the sync adds them."""
    org = _org()
    remove(org, ANN)
    assert _launch(org, "new@acme.test", status=200)["warning"] is None


def another_organisations_removal_is_not_ours():
    ours, theirs = _org(), _org()
    remove(theirs, ANN)
    assert _launch(ours, ANN, status=200)["warning"] is None


CASES = [somebody_removed_is_refused_as_somebody_departed_is, each_is_counted_apart,
         removed_and_on_the_staff_list_again_is_no_reason_to_refuse,
         somebody_nobody_knows_is_no_reason_to_refuse, another_organisations_removal_is_not_ours]
