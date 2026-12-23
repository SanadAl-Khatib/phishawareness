"""Annex row D16 of the final security review: a text of tags that never end is
refused at once, and every other text comes out as before.

Python's HTML parser looks for the end of each "<a " up to the end of the text,
gives it up, and does the same for the next: 10,000 characters of "<a <a <a"
took 7.6 seconds, 100,000 (what a policy or a lesson may hold) minutes. How far
it may look in vain is counted now (sanitize._ends).

Later versions of that parser read some of these texts in one go, and drop what
never ends instead of keeping it as words: no test here says which of the two a
broken text meets, or what it comes out as - only that it is quick, and that the
count changes nothing.
"""
import contextlib
import time

import pytest

import app.db as dbm
from app import models as m
from app import sanitize
from app.sanitize import MAX_HTML, UnreadableMarkup, sanitize_html
from app.seed import MODULES, SAMPLE_POLICY
from app.tests.accounts import admin_sign_in
from app.tests.conftest import auth

# what each repeats up to 100,000 characters, and what the text ends with
HOSTILE = [("<a ", ""), ("<a\n", ""), ("<a/", ""), ("<a b=c ", ""), ('<a b="', ""), ("<a b='", ""),
           ("<a", ""), ('<a b=">" ', " c='"), ("if a<b then ", ""), ("</a ", ""), ("</1", ""), ("<!--", ""),
           ("<!--a>", ""), ("<!-- -- ", ""), ("<?", ""), ("<!a", ""), ("<!doctype ", ""), ("<![cdata[", "")]
# long, and read to its end once
LONG = ["<b>", "<b></b>", "< ", "<", "&#", "&", "<a x='y'>", "<!--a-->", "<script></script>"]


def _text(unit, tail="", n=MAX_HTML):
    return (unit * n)[:n - len(tail)] + tail


@pytest.mark.parametrize("unit", ["<a ", "</a ", "<!--", "<?", "<!a", "<![cdata["])
def test_each_construct_that_never_ends_is_counted(unit, monkeypatch):
    monkeypatch.setattr(sanitize, "_IN_VAIN_MOST", 0)
    assert sanitize_html("<p>all of it ends</p><!-- so --><br>") == "<p>all of it ends</p><br>"
    with pytest.raises(UnreadableMarkup):
        sanitize_html("<p>one does not</p>" + unit)


@pytest.mark.parametrize("unit, tail", HOSTILE, ids=[repr(unit) for unit, _ in HOSTILE])
def test_a_text_of_unended_tags_is_refused_or_read_at_once(unit, tail):
    began = time.perf_counter()
    with contextlib.suppress(UnreadableMarkup):
        sanitize_html(_text(unit, tail))
    assert time.perf_counter() - began < 10                 # 0.8 s at most, measured; minutes before


@pytest.mark.parametrize("unit", LONG)
def test_a_long_text_whose_tags_end_is_read(unit):
    began = time.perf_counter()
    sanitize_html(_text(unit))
    assert time.perf_counter() - began < 10


GOOD = [
    ("<p>Use <b>strong</b> passwords &amp; a manager.</p>",
     "<p>Use <b>strong</b> passwords &amp; a manager.</p>"),
    ("<p>5 < 6, and 3 > 2</p>", "<p>5 &lt; 6, and 3 &gt; 2</p>"),
    ('<p>x</p><a href="https://x.example/?a=1&b=2">y</a>',
     '<p>x</p><a href="https://x.example/?a=1&amp;b=2" rel="noopener noreferrer" target="_blank">y</a>'),
    ('<!-- a note --><p onclick="x()">z</p><script>alert(1)</script>', "<p>z</p>alert(1)"),
]


@pytest.mark.parametrize("given, kept", GOOD)
def test_a_good_text_comes_out_as_before(given, kept):
    assert sanitize_html(given) == kept


def test_the_count_changes_no_text_it_lets_through(monkeypatch):
    seeded = [mod["lesson_html"] for mod in MODULES if mod.get("lesson_html")]
    seeded += [SAMPLE_POLICY["body_html"]]
    assert len(seeded) == 5
    texts = seeded + [_text(text) for text in seeded]           # 100,000 characters, the last tag torn
    texts += ["a<b, " * 9 + "word " * 19_000,                           # stray ones in a long text
              "<p>no end <a href=", "if a<b and c<d then stop", "<p>x</p><!-- never ended <p>y</p>",
              '<p>one quote <a href="https://x.example>y</a> and <b>on</b></p>', "</p", "<?x", "<!x", "<"]
    counted = [sanitize_html(text) for text in texts]
    monkeypatch.setattr(sanitize, "_IN_VAIN_MOST", float("inf"))
    assert counted == [sanitize_html(text) for text in texts]


def test_the_administrator_is_told_and_nothing_is_kept(client, fake_pa, monkeypatch):
    monkeypatch.setattr(sanitize, "_IN_VAIN_MOST", 100)
    admin = auth(admin_sign_in(client, "op@acme.test")["session"])
    hostile = "<p>Rules</p>" + "<a " * 50
    said = ('This text cannot be read as HTML: too many of its tags start with "<" and never end with '
            '">". Correct them and try again.')
    policy = {"title": "Hostile", "body_html": hostile, "triggers_remediation": False}
    module = {"key": "hostile", "title": "Hostile", "lesson_html": hostile}
    for path, body in (("policies", policy), ("modules", module)):
        r = client.post(f"/api/portal/admin/{path}", headers=admin, json=body)
        assert (r.status_code, r.json()["detail"]) == (422, said)
    with dbm.SessionLocal() as db:
        assert db.query(m.Policy).filter_by(title="Hostile").count() == 0
        assert db.query(m.Module).filter_by(title="Hostile").count() == 0
