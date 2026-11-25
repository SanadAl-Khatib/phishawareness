"""FX133 (the browser check's W49-1): a save the lookup service did not answer in time for is saved by the
registry files, with a warning for the page. The console says "Saved." and then that warning - which ended
"The setting was saved." too, so the status line said it twice. The warning now says only what is new. A
fake provider replaces the opener; nothing is sent outside."""
from __future__ import annotations

import threading

from app.tests import test_sign_in_countries_lookup as save
from app.tests.test_sign_in_countries import FR, Browser

clock, org, table, provider = save.clock, save.org, save.table, save.provider       # their fixtures


def test_a_save_the_lookup_did_not_answer_for_says_only_what_is_new(org, table, provider):
    provider.gate = threading.Event()                                  # no answer in time
    r = Browser(org["boss"], FR).put(org["tid"], **save.BLOCK, **save.TICKED)
    assert r.status_code == 200, r.text
    assert r.json()["warning"] == ("The lookup service did not answer in time, so your own address was "
                                   "checked with the registry files only.")
