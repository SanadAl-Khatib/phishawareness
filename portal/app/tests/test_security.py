"""
Portal security regression tests: HTML sanitizer, response headers, and
scheme validation on the ticket webhook + module URLs.
"""
from app.sanitize import sanitize_html
from app.tests.conftest import auth


def _admin_token(client):
    r = client.post("/api/portal/admin/auth/login",
                    json={"email": "op@acme.test", "password": "x"})
    return r.json()["access_token"]


def test_sanitizer_strips_scripts_and_handlers():
    dirty = ('<h3>Lesson</h3><script>alert(1)</script>'
             '<img src=x onerror="alert(1)"><a href="javascript:alert(1)">x</a>'
             '<b>keep</b>')
    clean = sanitize_html(dirty)
    assert "<script" not in clean.lower()
    assert "onerror" not in clean.lower()
    assert "javascript:" not in clean.lower()
    assert "<img" not in clean.lower()          # img not on the allowlist
    assert "<h3>" in clean and "<b>keep</b>" in clean   # formatting kept


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "frame-ancestors 'none'" in (r.headers.get("Content-Security-Policy") or "")


def test_ticket_webhook_rejects_non_http(client, fake_pa):
    atok = _admin_token(client)
    r = client.put("/api/portal/admin/ticket-config", headers=auth(atok),
                   json={"enabled": True, "webhook_url": "file:///etc/passwd"})
    assert r.status_code == 400


def test_module_rejects_javascript_urls(client, fake_pa):
    atok = _admin_token(client)
    r = client.post("/api/portal/admin/modules", headers=auth(atok),
                    json={"key": "sec-test", "title": "Sec", "kind": "remediation",
                          "lesson_html": "<b>ok</b><script>bad()</script>",
                          "resource_url": "javascript:alert(1)",
                          "video_embed_url": "https://www.youtube.com/embed/ok"})
    assert r.status_code == 200
    mods = client.get("/api/portal/admin/modules", headers=auth(atok)).json()
    mod = next(x for x in mods if x["key"] == "sec-test")
    assert mod["resource_url"] is None                      # javascript: dropped
    assert mod["video_embed_url"] == "https://www.youtube.com/embed/ok"


# --- audit H15: foreign keys are enforced ------------------------------------
def test_the_portal_database_enforces_foreign_keys(client):
    import pytest
    from sqlalchemy.exc import IntegrityError

    import app.db as dbm
    from app import models as m
    with dbm.engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    db = dbm.SessionLocal()
    try:
        db.add(m.Assignment(user_id="no-such-user", module_id="no-such-module", reason="manual"))
        with pytest.raises(IntegrityError):
            db.flush()
    finally:
        db.rollback()
        db.close()


# --- audit L1: protocol-relative links ---------------------------------------
def test_the_sanitizer_drops_links_to_other_hosts_disguised_as_paths():
    from app.sanitize import sanitize_html
    for href in ("//evil.example/x", "/\\evil.example", "/\t/evil.example", " //evil.example"):
        out = sanitize_html(f'<a href="{href}">x</a>')
        assert "evil" not in out, href
    assert 'href="/api/portal/policies"' in sanitize_html('<a href="/api/portal/policies">p</a>')
    assert 'href="https://ok.example"' in sanitize_html('<a href="https://ok.example">o</a>')


# --- audit L2: training video embeds -----------------------------------------
def _module(client, video):
    from app.tests.conftest import auth
    tok = client.post("/api/portal/admin/auth/login",
                      json={"email": "a@acme.test", "password": "x"}).json()["access_token"]
    return client.post("/api/portal/admin/modules", headers=auth(tok), json={
        "key": f"k-{abs(hash(video))}", "title": "T", "content_html": "<p>x</p>",
        "video_embed_url": video, "questions": []})


def test_videos_embed_only_from_known_video_hosts(client, fake_pa):
    assert _module(client, "https://evil.example/embed/x").status_code == 422
    assert _module(client, "http://www.youtube.com/embed/x").status_code == 422   # https only
    assert _module(client, "https://www.youtube.com/embed/abc").status_code == 200
    assert _module(client, "https://player.vimeo.com/video/1").status_code == 200


def test_a_stored_foreign_embed_is_not_served(client, fake_pa):
    import app.db as dbm
    from app import models as m
    from app.tests.conftest import auth
    r = client.post("/api/portal/auth/register", json={
        "email": "v@acme.test", "password": "secret1", "full_name": "V",
        "department": "D", "job_title": "J"})
    tok = r.json()["access_token"]
    a = client.get("/api/portal/assignments", headers=auth(tok)).json()[0]
    db = dbm.SessionLocal()
    try:                                   # saved before the rule existed
        db.query(m.Module).filter_by(key=a["module"]["key"]).one().video_embed_url = (
            "https://evil.example/embed/x")
        db.commit()
    finally:
        db.close()
    view = client.get(f"/api/portal/assignments/{a['id']}", headers=auth(tok)).json()
    assert view["module"]["video_embed_url"] is None


def test_the_csp_frames_only_video_hosts(client):
    csp = client.get("/health").headers["content-security-policy"]
    frame = next(d for d in csp.split(";") if d.strip().startswith("frame-src"))
    assert "https://www.youtube.com" in frame and "https://player.vimeo.com" in frame
    assert " https: " not in frame + " " and not frame.strip().endswith("https:")


# --- audit M15 (CSP half): no inline script ----------------------------------
def test_the_csp_forbids_inline_script(client):
    csp = client.get("/health").headers["content-security-policy"]
    script = next(d for d in csp.split(";") if d.strip().startswith("script-src"))
    assert "'unsafe-inline'" not in script


def test_the_spa_has_no_inline_event_handlers():
    import re
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "static"
    for name in ("app.js", "index.html"):
        text = (static / name).read_text(encoding="utf-8")
        assert not re.search(r"\son[a-z]+\s*=\s*[\"']", text), name
        assert "javascript:" not in text, name



# --- Phase 3b security review follow-ups ------------------------------------
def _admin_tok(client):
    return client.post("/api/portal/admin/auth/login",
                       json={"email": "a@acme.test", "password": "x"}).json()["access_token"]


def _employee_id(client, atok, email="h@acme.test"):
    from app.tests.conftest import auth
    client.post("/api/portal/auth/register", json={
        "email": email, "password": "secret1", "full_name": "H", "department": "D",
        "job_title": "J"})
    rows = client.get("/api/portal/admin/employees", headers=auth(atok)).json()
    return next(r["id"] for r in rows if r["email"] == email)


def test_assignment_reasons_are_a_fixed_list(client, fake_pa):
    # an operator stored HTML in `reason` that the SPA printed unescaped - with
    # the delegated click listener, a hidden overlay that re-saved the settings
    from app.tests.conftest import auth
    atok = _admin_tok(client)
    uid = _employee_id(client, atok)
    key = client.get("/api/portal/admin/modules", headers=auth(atok)).json()[0]["key"]
    bad = '<div data-act="Adm.saveSettings" style="position:fixed;inset:0"></div>'
    r = client.post(f"/api/portal/admin/employees/{uid}/assign", headers=auth(atok),
                    json={"module_key": key, "reason": bad})
    assert r.status_code == 422
    r = client.post(f"/api/portal/admin/employees/{uid}/assign", headers=auth(atok),
                    json={"module_key": key, "reason": "manual"})
    assert r.status_code == 200, r.text


def test_module_kind_and_key_are_validated(client, fake_pa):
    from app.tests.conftest import auth
    atok = _admin_tok(client)
    base = {"title": "T", "content_html": "<p>x</p>", "questions": []}
    assert client.post("/api/portal/admin/modules", headers=auth(atok), json={
        **base, "key": "ok-key", "kind": "<img src=https://x.example/p>"}).status_code == 422
    assert client.post("/api/portal/admin/modules", headers=auth(atok), json={
        **base, "key": "a<b", "kind": "remediation"}).status_code == 422
    assert client.post("/api/portal/admin/modules", headers=auth(atok), json={
        **base, "key": "fine-key-1", "kind": "remediation"}).status_code == 200


def test_the_spa_escapes_and_only_runs_its_own_actions():
    import re
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "static" / "app.js").read_text(encoding="utf-8")
    for raw in ("${a.reason}", "${m.kind}", "${m.key}", "}[a.reason]||a.reason"):
        assert raw not in js, raw
    assert re.findall(r'data-n="\$\{NONCE\}" data-act="', js)
    # every action attribute carries the nonce (selectors like [data-act=...] aside)
    assert not re.findall(r'(?<!\[)(?<!data-n="\$\{NONCE\}" )data-act="', js)
    assert "el.dataset.n !== NONCE" in js


def test_the_csp_forbids_forms_and_remote_images(client):
    csp = client.get("/health").headers["content-security-policy"]
    assert "form-action 'none'" in csp
    img = next(d for d in csp.split(";") if d.strip().startswith("img-src"))
    assert "https:" not in img


def test_video_urls_are_parsed_like_a_browser_would():
    from app.sanitize import safe_video_embed
    assert safe_video_embed("https://evil.example\\@www.youtube.com/embed/x") is None
    assert safe_video_embed("https://user@www.youtube.com/embed/x") is None
    assert safe_video_embed("https://www.youtube.com/watch?v=x") is None
    assert safe_video_embed("https://www.youtube.com/embed/x") == "https://www.youtube.com/embed/x"
    assert safe_video_embed("https://player.vimeo.com/video/1") == "https://player.vimeo.com/video/1"


def test_training_cannot_be_assigned_to_someone_who_left(client, fake_pa):
    from app.tests.conftest import auth
    atok = _admin_tok(client)
    uid = _employee_id(client, atok, "gone@acme.test")
    fake_pa.emps["gone@acme.test"]["active"] = False
    client.post("/api/portal/admin/sync", headers=auth(atok))
    key = client.get("/api/portal/admin/modules", headers=auth(atok)).json()[0]["key"]
    r = client.post(f"/api/portal/admin/employees/{uid}/assign", headers=auth(atok),
                    json={"module_key": key})
    assert r.status_code == 409


def test_production_refuses_to_start_on_the_development_secret():
    """Security review: the portal's fail-fast in main.py itself, run in a
    fresh interpreter (the tests run with their own key)."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    from app.config import settings
    env = {k: v for k, v in os.environ.items() if not k.startswith("PORTAL_")}
    env.update({"PORTAL_DATABASE_URL": "sqlite://", "PORTAL_ENV": "production",
                "PORTAL_SECRET_KEY": settings._DEV_SECRET})
    r = subprocess.run([sys.executable, "-c", "import app.main"], env=env,
                       cwd=Path(__file__).parents[2], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode != 0
    assert "PORTAL_SECRET_KEY is still the development default" in r.stderr
