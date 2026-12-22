"""The portal's single-page app on server-side sessions (Phase 6a-2 step 7;
M15's cookie half): static checks of the page's scripts and index.html. The behaviour
runs in jsdom in portal/spa-tests (`npm run test:portal` from frontend/ -
the review round's harness, D54) and in the real browser check. No token is
ever kept in the browser: the session cookie is
httpOnly; requests carry the CSRF cookie's value and the account the tab
shows; a session that ended is shown with why; "Still there?" two minutes
before the idle end.
"""
import re

import pytest

from app.tests.page_files import INDEX, SCRIPTS, STATIC
from app.tests.page_files import PAGE_JS as APP_JS

ADMIN_JS = APP_JS[APP_JS.index("const Adm = (() => {"):]


def _fn(name, source=APP_JS):
    """The body of `function name(...)` or `async function name(...)` at the
    modules' indent."""
    m = re.search(r"\n  (?:async )?function " + name + r"\([^)]*\)\{(.*?)\n  \}", source, re.S)
    assert m, name
    return m.group(1)


def test_no_token_is_kept_in_the_browser():
    # Phase 8, item 4: js/theme.js keeps the person's theme - the one script that touches localStorage, and
    # nothing of an account; the page's other scripts keep nothing there
    assert "js/theme.js" in SCRIPTS
    for name in SCRIPTS:
        if name != "js/theme.js":
            assert "localStorage.setItem" not in (STATIC / name).read_text(encoding="utf-8"), name
    theme = (STATIC / "js" / "theme.js").read_text(encoding="utf-8")
    # item 7: the rail's fold too
    assert re.findall(r"'(portal_[a-z_]+)'", theme) == ["portal_theme", "portal_nav_collapsed"]
    assert "access_token" not in APP_JS and "'Bearer '+" not in APP_JS
    assert "opt.headers['Authorization']" not in APP_JS
    assert "empToken" not in APP_JS and "adminToken" not in APP_JS


@pytest.mark.parametrize("key", ["portal_emp_token", "portal_admin_token", "portal_admin_meta"])
def test_the_old_tokens_are_wiped_at_load(key):
    """A browser that signed in before 6a-2 still holds a 12-hour JWT."""
    assert f"'{key}'" in APP_JS
    boot = _fn("boot")
    assert "localStorage.removeItem(k)" in boot and "for(const k of LEGACY)" in boot
    assert boot.index("localStorage.removeItem(k)") < boot.index("takeLink()")


def test_every_request_carries_the_cookie_the_csrf_value_and_the_tabs_account():
    api = _fn("api")
    assert "credentials:'same-origin'" in api
    assert "if(method!=='GET')" in api and "opt.headers['X-CSRF-Token']=" in api
    assert "cookie(admin?'portal_admin_csrf':'portal_csrf')" in api
    assert "opt.headers['X-Portal-As']=who" in api
    assert "state.admin&&state.admin.id" in api and "state.empUser&&state.empUser.id" in api
    cookie = _fn("cookie")
    assert "['__Host-'+name, name]" in cookie         # production names first


def test_an_ended_session_or_another_account_is_shown_not_acted_on():
    api = _fn("api")
    assert "r.status===401 && err.code" in api and "ended(admin?'admin':'employee'" in api
    assert "r.status===409 && err.code==='other_account'" in api
    assert "otherAccount(admin?'admin':'employee');" in api
    assert "err.handled=true;" in api and "if(!quiet" in api
    # (since the re-review's A-1 a refusal is said under the control pressed too - in the same block)
    assert "if(!e.handled){ say(refused(e),'alert');" in _fn("fail")


def test_the_signed_out_screen_says_why_and_offers_the_way_back():
    ended = _fn("ended")
    assert "<h1>You are signed out</h1>" in ended and "${esc(body.detail)}" in ended
    assert "body.code==='signed_in_elsewhere'" in ended and "whereText(w)" in ended
    assert 'data-act="App.signInAgain" data-args=\'["${kind}"]\'' in ended
    # "reset your password" - a sign-in begun: through signInAgain, so what was said there goes (N1805, N1952)
    assert "data-act=\"App.signInAgain\" data-args='[\"employee\",\"forgot\"]'" in ended
    assert "focusHeading();" in ended
    assert "say(said ? body.detail+' '+said : body.detail, 'alert');" in ended   # where too (C7)
    assert ended.index("stopWatch();") < ended.index("view().innerHTML")
    where = _fn("whereText")
    assert "when(w.at)" in where and "w.browser" in where and "w.network" in where
    # every time in the page's language, never the browser's (review C4)
    assert "toLocaleString()" not in APP_JS and "toLocaleDateString()" not in APP_JS
    assert "toLocaleTimeString([]" not in APP_JS


def test_another_account_in_this_browser_offers_that_accounts_screens():
    """Review C6: "Continue" reloaded the start page (behaviour:
    spa-tests/ended.test.js). It says that the tab showed somebody else (the
    final security review's po-auth-4: spa-tests/other-account-ended.test.js)."""
    other = _fn("otherAccount")
    assert "another account" in other and """data-act="App.enter" data-args='["${kind}", true]'""" in other
    assert "location.reload" not in APP_JS
    assert "stopWatch();" in other and "focusHeading();" in other


def test_a_page_load_asks_the_server_who_is_signed_in():
    enter = _fn("enter")
    assert "api(sessionPath(mode),{quiet:true})" in enter
    assert ("const sessionPath=(mode)=>mode==='admin'?'/api/portal/admin/auth/session'"
            ":'/api/portal/auth/session';") in APP_JS
    assert "over=e.status===401 && !!e.code && e.code!=='signed_out';" in enter
    assert "if(over && !other){" in enter           # another account's end is not told here (po-auth-4)
    assert "bind(mode, s);" in enter


def test_signing_out_asks_the_server_and_a_busy_one_keeps_the_session():
    logout = _fn("logout")
    assert "'/api/portal/admin/auth/logout'" in logout and "'/api/portal/auth/logout'" in logout
    # any failure keeps the tab signed in (behaviour: spa-tests/sign-out.test.js)
    failed = logout.index("problem(e.status===503 ? e.message : 'Could not sign out - try again.');")
    assert failed < logout.index("stopWatch();") < logout.index("landing();")
    assert "if(e.status===409 && e.code==='other_account'){ otherAccount(mode); return; }" in logout
    assert "const mode=watch ? watch.mode : state.mode;" in logout


def test_still_there_is_a_modal_alert_dialog_and_escape_stays():
    dialog = _fn("stillDialog")
    assert "document.createElement('dialog')" in dialog
    assert "setAttribute('role','alertdialog')" in dialog
    assert "setAttribute('aria-labelledby','still-h')" in dialog
    assert "setAttribute('aria-describedby','still-p')" in dialog
    # Escape = the first choice (behaviour: spa-tests/still-there.test.js)
    assert ("addEventListener('cancel',(ev)=>{ ev.preventDefault(); "
            "if(d.dataset.end==='idle') stay(); else keepWorking(); })") in dialog
    assert 'data-act="App.stay"' in dialog and 'data-act="App.logout"' in dialog
    assert 'data-act="App.keepWorking"' in dialog
    opened = _fn("openStill")
    # opened through modal(), which keeps the order modals were opened in (6c review A5)
    assert "modal(d);" in opened and "lastFocus=document.activeElement" in opened
    assert "lastFocus.focus()" in _fn("closeStill")


def test_still_there_goes_by_the_servers_clock_and_asks_without_counting():
    poll, heard, timed = _fn("poll"), _fn("heard"), _fn("timed")      # behaviour: spa-tests/poll.test.js
    assert "Date.parse(s.now) - Date.now()" in heard
    # timed(): what the last answer says - also when Block refused a poll (Phase 7b, N408)
    assert "w.idleUntil=Date.parse(s.idle_until)" in heard and "timed(w);" in heard and "WARN_MS" in timed
    assert "api(sessionPath(w.mode),{quiet:true})" in poll    # a GET: never counts as activity
    assert "e.status===401" in poll and "ended(w.mode" in poll
    stay = _fn("stay")
    assert "'/api/portal/auth/session/keepalive'" in stay and "method:'POST'" in stay
    assert "'/api/portal/admin/auth/session/keepalive'" in stay
    # inside the dialog (B1) - Block's refusal there too, as it is (Phase 7b, N408)
    assert "problem(e.code===OUTSIDE_COUNTRY ? e.message" in stay
    assert ": (e.status ? e.message : 'The portal did not answer.')" in stay


def test_the_admin_sign_in_is_a_real_form():
    """Found in chat 11: Enter did not submit and the labels were not tied to
    the inputs."""
    form = re.search(r'<form data-n="\$\{NONCE\}" data-submit="Adm.doLogin" novalidate>(.*?)</form>',
                     ADMIN_JS, re.S)
    assert form
    form = form.group(1)
    for field, auto in (("ae", "username"), ("ap", "current-password")):
        assert f'<label for="{field}">' in form and f'id="{field}"' in form
        assert f'autocomplete="{auto}"' in form and f'id="{field}-error"' in form
    assert form.count("required data-missing=") == 2
    assert '<button type="submit" class="primary"' in form
    assert 'data-act="Adm.doLogin"' not in APP_JS


def test_after_an_admin_sign_in_the_focus_lands_on_the_new_screen():
    """Browser check (chat 12): the sign-in form was replaced, the focus fell
    to the page body and the tab still said "Administrator sign in"."""
    login = _fn("doLogin", ADMIN_JS)
    # not "Signed in." over an overview that failed (behaviour: spa-tests/admin.test.js)
    assert "if(await home()!==false){ App.focusHeading(); App.say('Signed in.'); }" in login
    home = _fn("home", ADMIN_JS)
    assert "App.title(" in home and "return ({overview," in home
    # ... unless that sign-in has ended meanwhile: the focus is then the next page's (RF3) - or another
    # page was chosen meanwhile (FX132: the overview answers false; spa-tests/admin-page-late.test.js)
    assert ("const still=Adm.mine(); Adm.home().then((shown)=>{ if(still() && shown!==false) "
            "focusHeading(); });") in _fn("enter")


def test_signing_in_binds_the_tab_and_starts_the_watch():
    assert "App.bind('employee'," in _fn("finishAuth")
    assert "App.bind('admin'," in _fn("doLogin", ADMIN_JS)
    bind = _fn("bind")
    assert "startWatch(mode);" in bind and "state.until=s.signed_in_until;" in bind


def test_the_header_says_until_when():
    # in the rail's account block and in the phone bar (N1001; spa-tests/sign-in-end.test.js draws both)
    assert 'id="until"' in INDEX and 'id="untilBar"' in INDEX
    chrome = _fn("setChrome")
    assert "const ends = signedIn&&state.until ? clock(state.until) : '';" in chrome
    assert "endsBy($('until'), ends); endsBy($('untilBar'), ends);" in chrome
    ends = _fn("endsBy")
    assert "part('until-words', 'Sign-in ends by ')" in ends
    assert "part('until-words', ' at the latest')" in ends


def test_a_used_link_signs_this_browser_out_at_the_server():
    """A link wins over an open session: whoever was signed in here."""
    link = _fn("doLink")
    # whoever is signed in here - not this tab's account (review CR-L2)
    assert "App.api('/api/portal/auth/logout',{method:'POST',quiet:true,asTab:false})" in link
    # the sign-in form after it: a sign-in begun (N1805, N1952)
    assert link.index("/api/portal/auth/logout") < link.index("App.signInAgain('employee');")
