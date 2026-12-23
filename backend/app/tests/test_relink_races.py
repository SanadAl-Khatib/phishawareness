"""A campaign linked to another GoPhish number at the same moment as a sync or a webhook of the old one (the
final security review, py-7): relink_race_cases.py on two real connections to SQLite's file; test_postgres.py
runs the same on Postgres."""
import pytest

from app.tests import relink_race_cases as cases


@pytest.mark.usefixtures("fresh_db")
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_link_moved_at_the_same_moment(case):
    case()


@pytest.mark.usefixtures("fresh_db")
@pytest.mark.parametrize("how", cases.HOW)
def test_one_linked_to_the_same_number_meanwhile_keeps_its_rids(monkeypatch, how):
    """Another request gave it the number, and a sync its recipients' rids, while GoPhish was asked: they are
    the number's own, not the old one's."""
    import app.db.base as base
    from app.db import models as m
    from app.integrations import gophish_admin
    from app.tests.gophish_race_cases import Told
    told = Told()

    def meanwhile(tenant, ref):
        with base.SessionLocal() as s:
            s.get(m.Campaign, told.cid).external_ref = ref
            s.commit()
        return gophish_admin.LinkCheck()
    monkeypatch.setattr(gophish_admin, "link_check", meanwhile)
    assert cases._relink(told, how)() == 200
    assert cases._left(told) == (cases.NEW, [told.rid])


@pytest.mark.usefixtures("fresh_db")
@pytest.mark.parametrize("how", cases.HOW)
def test_a_mixed_campaign_linked_long_ago_can_be_unlinked(how):
    """By the link route too: the guide's call takes a number off, and links nothing (edges-6 of the check of
    the mends)."""
    import app.db.base as base
    from app.db import models as m
    from app.tests.gophish_race_cases import Told
    told = Told()
    with base.SessionLocal() as s:
        s.get(m.Campaign, told.cid).attack_vector = m.AttackVector.mixed
        s.commit()
    assert cases._relink(told, how)() == 422
    assert cases._relink(told, how, "")() == 200
    assert cases._left(told) == ("", [None])


@pytest.mark.usefixtures("fresh_db")
def test_a_campaign_that_became_mixed_while_gophish_was_asked_is_not_linked(monkeypatch):
    """Read again after the question: another edit made it one that no GoPhish campaign can be."""
    import app.db.base as base
    from app.db import models as m
    from app.integrations import gophish_admin
    from app.tests.gophish_race_cases import Told

    def mixed(tenant, ref):
        with base.SessionLocal() as s:
            s.get(m.Campaign, told.cid).attack_vector = m.AttackVector.mixed
            s.commit()
        return gophish_admin.LinkCheck()
    monkeypatch.setattr(gophish_admin, "link_check", mixed)
    for how in cases.HOW:
        told = Told()
        assert cases._relink(told, how)() == 422
        assert cases._left(told) == (told.ref, [told.rid])
