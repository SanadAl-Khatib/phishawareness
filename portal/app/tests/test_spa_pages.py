"""The portal SPA's Phase 5c pages (app/static): what pytest can pin down
without a browser - the real-click checks are in the phase's browser run
(Gate 1 Q2; a JS test harness comes with the app.js split in Phase 8b)."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "static"
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")


def _function(name):
    m = re.search(r"async function " + name + r"\(\)\{(.*?)\n  \}", APP_JS, re.S)
    assert m, name
    return m.group(1)


def test_sign_up_sends_only_an_address():
    """H3: no name, department or password is typed at sign-up any more."""
    body = _function("doRegister")
    assert "body:{email:prefill}" in body and "password" not in body
    assert 'id="rp"' not in APP_JS and 'id="rn"' not in APP_JS


def test_the_link_token_leaves_the_address_bar_at_once():
    take = re.search(r"function takeLink\(\)\{(.*?)\n  \}", APP_JS, re.S).group(1)
    assert "#link=" in take and "history.replaceState" in take
    assert "addEventListener('hashchange'" in APP_JS            # pasted into an open tab
    assert "if(Emp.takeLink())" in APP_JS                       # and at page load


def test_the_page_keeps_persistent_live_regions():
    assert re.search(r'<div id="say"[^>]*role="status"', INDEX)
    assert re.search(r'<div id="oops"[^>]*role="alert"', INDEX)


def test_password_problems_are_listed_one_by_one():
    body = _function("doLink")
    assert "e.detail.password" in body and "createElement('li')" in body
    assert "pw!==again" in body                                 # the repeat field


def test_a_busy_button_refuses_more_clicks():
    assert "el.getAttribute('aria-disabled') === 'true'" in APP_JS
    assert "el.setAttribute('aria-disabled', 'true')" in APP_JS


def test_a_used_link_signs_out_whoever_was_signed_in_here():
    assert "localStorage.removeItem(App.K.emp)" in _function("doLink")
