"""The portal SPA's Phase 5c pages (app/static): what pytest can pin down
without a browser - the real-click checks are in the phase's browser run
(Gate 1 Q2). Since the 6a-2 review round a minimal jsdom harness runs the
real page too (portal/spa-tests, `npm run test:portal` from frontend/ -
D54). The page's code is read as index.html loads it (page_files.py; Phase 8 split app.js)."""
import re

import pytest

from app.tests.page_files import INDEX, STYLES
from app.tests.page_files import PAGE_JS as APP_JS


def _function(name):
    m = re.search(r"async function " + name + r"\([^)]*\)\{(.*?)\n  \}", APP_JS, re.S)
    assert m, name
    return m.group(1)


def _plain_function(name):
    m = re.search(r"\n  function " + name + r"\([^)]*\)\{(.*?)\n  \}", APP_JS, re.S)
    assert m, name
    return m.group(1)


def _rules_for(selector_part):
    """Every CSS rule whose selector mentions `selector_part`: (selector, body)."""
    css = re.sub(r"/\*.*?\*/", "", STYLES, flags=re.S)
    return [(s.strip(), b.replace(" ", "")) for s, b in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
            if selector_part in s]


def test_live_regions_stay_in_the_accessibility_tree_while_empty():
    """RF1 (a11y H-1): display:none or visibility:hidden takes a region out of
    the accessibility tree, and a message put into a region that appears with
    it is often not announced - empty regions collapse, the toast only fades."""
    for part in (".notice", ".toast", ".sr-only"):
        rules = _rules_for(part)
        assert rules, part
        for selector, body in rules:
            assert "display:none" not in body and "visibility:hidden" not in body, selector
    assert "padding:0" in dict(_rules_for(".notice:empty"))[".notice:empty"]
    # the toasts (Phase 8, N1512): each stays on its stack until it is dismissed - no fade, no clock; their
    # words are said by ONE persistent region for a screen reader (#toast, .sr-only - clipped, never out of
    # the tree)
    toast_div = re.search(r'<div id="toast"[^>]*>', INDEX).group(0)
    assert 'class="sr-only"' in toast_div and 'role="status"' in toast_div
    body = _plain_function("toast")
    assert "'hidden'" not in body and "classList" not in body


def test_a_repeated_message_is_announced_again():
    """RF1 (a11y M-2): the regions are emptied first and the message is set a
    moment later, so the same sentence twice is announced twice; a newer
    message (or a clear) cancels one that is still waiting."""
    body = _plain_function("say")
    cancel = body.index("clearTimeout(sayLater)")
    empty = max(body.index("$('say').textContent=''"), body.index("$('oops').textContent=''"))
    later = body.index("sayLater=setTimeout(")
    assert cancel < empty < later
    # 6c review A5: into the top open dialog's status line when it has one - then (Phase 8, A56-8) the line
    # under a control pressed is brought into view, once the words are in
    assert ("(box || $(kind==='alert'?'oops':'say')).textContent=text; lineInSight(); },100)"
            in body[later:])
    toast = _plain_function("toast")
    # (Phase 8, A56-2: its sentence - the first since the tab moved on says how to reach its Dismiss)
    timer = "t._s=setTimeout(()=>{ t.textContent=sentenceOf(msg);"
    assert toast.index("t.textContent=''") < toast.index(timer)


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


def test_password_problems_are_tied_to_their_fields():
    """RF11 (a11y M-1): the problems and the mismatch are read with the field
    they are about, and that field is marked invalid until the next try."""
    page = _function("linkPage")
    assert re.search(r'<input id="np1"[^>]*aria-describedby="np1-error np-problems np-hint"', page)
    assert re.search(r'<input id="np2"[^>]*aria-describedby="np2-error"', page)
    assert 'id="np2-error"' in page and 'id="np-problems"' in page
    body = _function("doLink")
    start = body.index("p1.removeAttribute('aria-invalid'); p2.removeAttribute('aria-invalid');")
    mismatch = body.index("mismatch.textContent='The two passwords are not the same.';")
    np2_invalid = body.index("p2.setAttribute('aria-invalid','true');")
    assert start < mismatch < np2_invalid < body.index("e.detail.password")
    assert "p1.setAttribute('aria-invalid','true');" in body[body.index("e.detail.password"):]
    assert "display:none" in dict(_rules_for(".problems:empty"))[".problems:empty"]


@pytest.mark.parametrize("action", ["doLogin", "doRegister", "doForgot", "doLink"])
def test_every_account_form_submits_with_enter_and_is_checked_first(action):
    """RF12 (a11y M-3): `required` and type=email were never enforced (the
    buttons were not in a form) and Enter did nothing. Each form now submits
    through one CSP-safe listener that checks the fields first."""
    form = re.search(r'<form data-n="\$\{NONCE\}" data-submit="Emp.' + action
                     + r'" novalidate>(.*?)</form>', APP_JS, re.S)
    assert form, action
    assert re.search(r'<button type="submit" class="primary"', form.group(1))
    assert f'data-act="Emp.{action}"' not in APP_JS         # no second way in


def test_the_submit_listener_checks_before_it_sends():
    listener = APP_JS[APP_JS.index("document.addEventListener('submit'"):]
    listener = listener[:listener.index("\n});") + 4]
    order = ["ev.preventDefault();", "form.dataset.n !== NONCE", "actionOf(form.dataset.submit)",
             "btn.getAttribute('aria-disabled') === 'true'", "App.checkFields(form)",
             "act.target[act.fn]()", "btn.setAttribute('aria-disabled', 'true')"]
    places = [listener.index(part) for part in order]
    assert places == sorted(places)
    check = _plain_function("checkFields")
    for part in ("f.checkValidity()", "f.id+'-error'", "box.textContent = bad ? problemWith(f) : ''",
                 "setAttribute('aria-invalid','true')",
                 "removeAttribute('aria-invalid')", "shout(problemWith(first));", "first.focus()"):
        assert part in check, part
    # 6c: an alert goes into the TOP open dialog's own region (review A5), else the page's
    shout = _plain_function("shout")
    assert "const top=topModal(), box=top && top.querySelector('[role=\"alert\"]');" in shout
    assert "if(!box){ say(text,'alert'); return; }" in shout


def test_every_checked_field_has_its_error_element():
    for field in ("le", "lp", "re", "fe", "np1", "np2"):
        assert re.search(r'id="' + field + r'"[^>]*aria-describedby="[^"]*' + field + r'-error',
                         APP_JS.replace("${id}", field)), field
    assert '<p class="small field-error" id="${id}-error"></p>' in APP_JS
    for field in ("lp", "np1", "np2"):
        assert f'id="{field}-error"' in APP_JS, field


def test_signing_in_lands_on_the_dashboard_heading():
    """RF13 (a11y M-4): after signing in the focus fell to the page body and
    the button stopped being busy before the dashboard had loaded."""
    # 6c: the password is the first of two steps - the code step signs in
    assert "await finishAuth(d, d.recovery_codes_left);" in _function("doCode")
    body = _function("finishAuth")
    loaded = body.index("if(await dashboard() && App.state.empUser){")    # A3: only if it loaded
    assert loaded < body.index("App.focusHeading();")
    assert loaded < body.index("App.say(left==null ? 'Signed in.'")
    render = _plain_function("render")
    # the dashboard's pages are the rail's since Phase 8, item 5b - drawn after the page's own heading
    assert '<div class="tabs"' not in render
    assert render.index("<h1") < render.index("App.rail(")


def test_the_way_back_is_a_real_button():
    """RF14 (a11y M-5): the only way back from "Forgot password?" was an <a>
    without href - not in the tab order, not a link or a button to a screen
    reader."""
    screen = _plain_function("authScreen")
    assert "<a " not in screen
    assert re.search(r'<button type="button" class="linkish" data-n="\$\{NONCE\}" '
                     r'data-act="\$\{tab===.forgot.\?.Emp.authScreen.:.App.landing.\}">', screen)
    assert "Back to sign in" in screen and "Back to the start page" in screen


def test_only_a_refused_link_is_called_unusable():
    """RF19 (silent-failure SF-7): any failure to check the link - no network,
    too many tries, a server error - said "This link cannot be used", and the
    person threw away a link that still works. Only a 400 means that; anything
    else offers "Try again" with the same link."""
    page = _function("linkPage")
    assert "const dead=failed.status===400;" in page
    assert "${dead?'This link cannot be used':'The link could not be checked'}" in page
    assert re.search(r"\$\{dead\?'':`<button type=\"button\" class=\"primary\" data-n=\"\$\{NONCE\}\" "
                     r"data-act=\"Emp.linkPage\">Try again</button>", page)


def test_a_used_link_updates_the_header_and_sign_out_forgets_the_address():
    """RF19 (code L2): after a link signed the old session out, the header still
    named that person; a sign-out left the last address typed in the form for
    the next person at this computer."""
    body = _function("doLink")
    cleared = body.index("App.stopWatch(); App.state.empUser=null;")
    # the sign-in form after it: a sign-in begun, through signInAgain (N1805, N1952)
    assert cleared < body.index("App.setChrome();") < body.index("App.signInAgain('employee');")
    assert "Emp.forget();" in _function("logout")
    forget = _plain_function("forget")
    assert "prefill='';" in forget and "linkToken=null;" in forget
    assert re.search(r"return \{ authScreen,[^}]*\bforget\b", APP_JS)


def test_the_typed_address_survives_a_switch_of_screen():
    """RF24 (a11y L-1): Sign in -> Create account -> Forgot password lost the
    address typed so far."""
    screen = _plain_function("authScreen")
    keep = screen.index("const typed=document.querySelector('#le,#re,#fe');")
    assert keep < screen.index("if(typed) prefill=typed.value.trim();") < screen.index("innerHTML")


@pytest.mark.parametrize("action,says", [("doLogin", "Signing in..."), ("doRegister", "Sending..."),
                                         ("doForgot", "Sending..."), ("doLink", "Saving...")])
def test_a_request_that_runs_is_announced(action, says):
    """RF24 (a11y L-2): a screen reader heard nothing between the press and
    the answer."""
    body = _function(action)
    assert body.index(f"App.say('{says}');") < body.index("await App.api(")


def test_the_link_page_names_the_account_for_password_managers():
    """RF24 (a11y L-3): a new password is saved under the right account only
    when the page carries the account's address as a username field."""
    page = _function("linkPage")
    assert ('<input id="np-user" type="email" autocomplete="username" readonly '
            'value="${App.esc(info.email)}">') in page
    assert '<label for="np-user">' in page


@pytest.mark.parametrize("where,title", [
    ("landing", "title('');"), ("authScreen", "App.title(TITLES[tab]);"),
    ("render", "App.title(ownName(tab));"),     # each page its own name (Phase 8, item 6b - N706)
])
def test_every_screen_has_its_own_title(where, title):
    """RF24 (a11y L-4): the tab title never changed, so a screen reader user
    could not tell the screens apart by it."""
    assert title in _plain_function(where)


def test_the_link_page_titles_say_what_the_link_is_for():
    page = _function("linkPage")
    assert "App.title(dead?'Link cannot be used':'Link not checked');" in page
    assert "App.title(LINK_TITLES[info.purpose]||'Choose a password');" in page
    helper = _plain_function("title")
    assert "document.title" in helper and "PRODUCT" in helper  # the name is one constant (Phase 8, T4)
    assert "const PRODUCT='Awareness & Remediation Portal';" in APP_JS


@pytest.mark.parametrize("screen", ["landing", "authScreen", "linkPage"])
def test_every_action_on_the_account_screens_is_a_button(screen):
    """Re-review A1 (a11y HIGH): the start page's two cards and the Sign in /
    Create account tabs were <div data-act> - no Tab stop, no role, no key:
    a keyboard user could not reach the roster sign-up at all."""
    body = (_function(screen) if screen == "linkPage" else _plain_function(screen))
    tags = re.findall(r"<(\w+)[^>]*data-act=", body)
    assert tags and set(tags) == {"button"}, tags


def test_the_choices_and_tabs_say_what_they_are():
    landing = _plain_function("landing")
    assert landing.count('<button type="button" class="card"') == 2
    # Phase 8, B5-5 (WCAG 2.5.3): each card is named by all it shows - its words - not by its title alone with
    # the line under it as a description (start-cards-named.test.js reads the names)
    assert "aria-labelledby" not in landing and "aria-describedby" not in landing
    for who in ("emp", "adm"):
        assert f'id="choose-{who}-t"' in landing and f'id="choose-{who}-d"' in landing
    screen = _plain_function("authScreen")
    assert '<div class="tabs" role="group" aria-label="Sign in or create an account">' in screen
    assert screen.count('<button type="button" class="tab') == 2
    assert "aria-pressed=\"${tab==='login'}\"" in screen
    assert "aria-pressed=\"${tab==='register'}\"" in screen
    # the first rule named button.tab - the one outside every @media block: the forced-colours block names
    # button.tab too (RP6), after every rule it overrides (forced-colours.test.js pins that)
    button_tab = [body for selector, body in _rules_for("button.tab") if selector == "button.tab"][0]
    assert "background:none" in button_tab and "border:0" in button_tab


def test_a_dashboard_that_did_not_load_says_so():
    """Re-review A3 (a11y MEDIUM): a non-401 failure left the Sign in form on
    screen with only a passing toast - and then "Signed in." was announced."""
    body = _function("dashboard")
    failed = body[body.index("}catch(e){"):body.index("render(tab);")]
    assert "if(e.handled) return false;" in failed     # a 401: the signed-out screen says it
    assert "return trainingFailed(tab, e.status ? e.message : 'The portal did not answer.', lead);" in failed
    # its card - one place for a failed read and an answer it cannot draw (item 6, L1), led by what a change
    # did; the focus to where the person can be when the card took it - never from where they have it (C-4)
    card = _plain_function("trainingFailed")
    for part in ("App.title('Training not loaded');", "<h1>${TRAINING_FAILED}</h1>",
                 """data-act="Emp.retry" data-args='["${tab}"]'>Try again</button>""",
                 "if(App.focusLost()) App.regain();", "return false;"):
        assert part in card, part
    assert "const TRAINING_FAILED='Your training could not be loaded';" in APP_JS
    assert body.rstrip().endswith("return true;")


def test_the_focus_lands_somewhere_after_sign_out_and_back():
    """Re-review A2 (a11y MEDIUM): Sign out and "Back to the start page" hid or
    replaced the focused button - the focus fell to the page body and nothing
    was said; a saved sign-in opened the dashboard without moving the focus."""
    landing = _plain_function("landing")
    heading = landing.index('<h1 class="center choose-heading">How would you like to continue?</h1>')
    assert heading < landing.index('<div class="choose">')
    assert landing.rstrip().endswith("focusHeading();")
    logout = _function("logout")
    assert logout.index("landing();") < logout.index("say('Signed out.');")
    assert "Emp.dashboard().then((ok)=>{ if(ok) focusHeading(); });" in _function("enter")


def test_field_problems_are_our_own_english_sentences():
    """Re-review A4 (a11y MEDIUM): the browser's validationMessage is in the
    browser's language inside a lang=en page (read with the wrong voice) and
    says little ("Please fill out this field.")."""
    assert "validationMessage" not in APP_JS
    helper = _plain_function("problemWith")
    assert ("if(f.validity.valueMissing || (f.required && !f.value.trim())) "
            "return f.dataset.missing || 'Fill in this field.';") in helper
    assert "'Enter an address like name@company.com.'" in helper
    assert "shout(problemWith(first));" in _plain_function("checkFields")
    for field, text in (("${id}", "Enter your work email."), ("lp", "Enter your password."),
                        ("np1", "Choose a new password."), ("np2", "Type the new password again.")):
        assert re.search(r'<input id="' + re.escape(field) + r'"[^>]*data-missing="'
                         + re.escape(text) + '"', APP_JS), field


def test_checking_a_link_is_announced_and_so_is_why_it_failed():
    """Re-review A5 (a11y LOW): "Try again" gave no sign that it ran, and the
    reason for a failure was never read."""
    page = _function("linkPage")
    assert page.index("App.say('Checking your link...');") < page.index("await App.api(")
    tail = page[page.index("if(!info){"):]
    assert tail.index("App.focusHeading();") < tail.index("App.say(failed.message,'alert'); return;")
    # a good link: the check is over - "Checking your link..." must not stay
    # above the form (final review #1)
    good = page[page.index("prefill=info.email;"):]
    assert good.index("App.say('');") < good.index("App.focusHeading();")


def test_a_read_only_field_does_not_look_editable():
    """Re-review A6 (a11y LOW): the link page's Account field looked like one
    to type in; typing did nothing."""
    rule = dict(_rules_for("input[readonly]"))["input[readonly]"]
    assert "background:transparent" in rule and "border-style:dashed" in rule


def test_old_messages_do_not_follow_the_person_around_the_dashboard():
    """Re-review A7 (a11y LOW): "Signed in." / "Your password is set" stayed
    above every later dashboard tab - the first thing the reading cursor met."""
    render = _plain_function("render")
    assert render.index("App.say('');") < render.index("App.view().innerHTML")
    finish = _function("finishAuth")
    assert finish.index("await dashboard()") < finish.index("App.say(left==null ? 'Signed in.'")


def test_a_dashboard_retry_lands_on_the_tab_asked_for():
    """Final review #2: "Try again" on the error card called dashboard() with
    no tab (a failed Policies load came back as Training) and nothing moved
    the focus when it worked - the button it was on was gone."""
    assert "if(await dashboard(tab)) App.focusHeading();" in _function("retry")
    assert re.search(r"return \{ authScreen,[^}]*\bretry\b", APP_JS)


def test_a_busy_button_refuses_more_clicks():
    assert "el.getAttribute('aria-disabled') === 'true'" in APP_JS
    assert "el.setAttribute('aria-disabled', 'true')" in APP_JS


def test_the_sync_toast_says_who_could_not_be_synced():
    """RF9 (review SF-3): "Synced 3 employees" hid that none was on the roster
    (each count: spa-tests/sync-says-who-left.test.js)."""
    said = re.search(r"function syncSaid\(r\)\{(.*?)\n  \}", APP_JS, re.S).group(1)
    assert "r.not_on_roster" in said and "r.unreachable" in said
    assert "not on the staff list" in said and "could not be asked" in said
    # since item 6 (L1) the result's words are made once, then said - by the toast, or as the lead of the
    # overview's failure card when the overview read after the sync fails (N1011)
    body = re.search(r"async function sync\(\)\{(.*?)\n  \}", APP_JS, re.S).group(1)
    assert body.count("syncSaid(r)") == 1
    assert "App.toast(words" in body and "overview(words)" in body


def test_a_used_link_signs_out_whoever_was_signed_in_here():
    assert "App.api('/api/portal/auth/logout'" in _function("doLink")
