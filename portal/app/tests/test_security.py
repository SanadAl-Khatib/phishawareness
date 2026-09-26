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
                          "video_embed_url": "http://ok.example/embed"})
    assert r.status_code == 200
    mods = client.get("/api/portal/admin/modules", headers=auth(atok)).json()
    mod = next(x for x in mods if x["key"] == "sec-test")
    assert mod["resource_url"] is None                      # javascript: dropped
    assert mod["video_embed_url"] == "http://ok.example/embed"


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
    for href in ("//evil.example/x", "/\evil.example", "/\t/evil.example", " //evil.example"):
        out = sanitize_html(f'<a href="{href}">x</a>')
        assert "evil" not in out, href
    assert 'href="/api/portal/policies"' in sanitize_html('<a href="/api/portal/policies">p</a>')
    assert 'href="https://ok.example"' in sanitize_html('<a href="https://ok.example">o</a>')
