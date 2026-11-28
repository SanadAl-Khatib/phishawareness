"""Phase 8, item 1b (B1-1, the browser check after item 1): before Phase 8 the page's files carried
no Cache-Control, so a browser could keep the OLD index.html by its own guess - and that page asks
for /app.js (its one script, gone with the split) and /styles.css. /app.js stays as a transition
file: one reload, which brings the new page (the new page never asks for /app.js, so it cannot
loop). The style sheet has a new address, so no old copy of it is ever paired with the new page;
the old address answers 404."""
import re

from app.tests.page_files import INDEX, SCRIPTS, STYLESHEET


def test_an_old_page_asking_for_app_js_gets_the_transition_script(client):
    r = client.get("/app.js")
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0] in ("text/javascript", "application/javascript")
    assert r.headers.get("cache-control") == "no-cache"
    assert "location.reload()" in r.text


def test_the_new_page_never_asks_for_the_old_files():
    assert "app.js" not in SCRIPTS and "/app.js" not in INDEX
    assert "styles.css" not in INDEX
    assert re.findall(r'<link rel="stylesheet" href="/([^"]+)">', INDEX) == [STYLESHEET] == ["css/portal.css"]


def test_the_style_sheet_is_at_its_new_address_and_the_old_one_is_gone(client):
    r = client.get("/css/portal.css")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/css")
    assert r.headers.get("cache-control") == "no-cache"
    assert client.get("/styles.css").status_code == 404
