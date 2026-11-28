"""Phase 8, item 1: the page's own files are asked for again at each use. They carry no version in their
address, so a browser that kept them by its own guess could pair a new index.html with old scripts - the
page then runs half of one build and half of another. `Cache-Control: no-cache` makes the browser ask
first; an unchanged file is then a short 304 by its ETag. Fonts and images are left to the browser; the
API and the health check get nothing from this rule; the security policy is the same as before, on every
answer (Omar's change, taken by the file's kind instead of a list of five paths: a new script cannot be
missed)."""
from app import middleware
from app.middleware import _csp
from app.sanitize import video_hosts
from app.tests.page_files import SCRIPTS, STYLESHEET


def test_the_page_and_every_file_it_loads_are_asked_for_again(client):
    paths = ["/", "/index.html", f"/{STYLESHEET}", *(f"/{name}" for name in SCRIPTS)]
    assert len(paths) > 3                                     # the page's scripts are among them
    for path in paths:
        r = client.get(path)
        assert r.status_code == 200, path
        assert r.headers.get("cache-control") == "no-cache", path


def test_an_unchanged_file_is_a_304_that_still_says_no_cache_and_carries_the_policy(client):
    first = client.get(f"/{STYLESHEET}")
    again = client.get(f"/{STYLESHEET}", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
    assert again.headers.get("cache-control") == "no-cache"
    assert again.headers.get("content-security-policy") == _csp()


def test_the_rule_goes_by_the_kind_of_file():
    for path in ("/", "/index.html", "/js/core.js", "/js/a-later-part.js", "/css/portal.css",
                 "/manifest.webmanifest"):
        assert middleware._revalidate(path), path
    for path in ("/fonts/ibm-plex-sans-latin-400-normal.woff2", "/favicon.svg", "/health",
                 "/api/portal/me", "/docs"):
        assert not middleware._revalidate(path), path


def test_the_api_and_the_health_check_get_nothing_from_it(client):
    assert "cache-control" not in client.get("/health").headers
    # the API's answers are never stored - item 1c's no-store, not the page's no-cache
    assert client.get("/api/portal/auth/session").headers.get("cache-control") == "no-store"


def test_the_security_policy_is_exactly_as_before(client):
    # every directive pinned: a later edit cannot widen it unseen (no font-src, no remote origin - the
    # fonts and the page's scripts are files of our own, so default-src and script-src 'self' cover them)
    frames = " ".join(f"https://{h}" for h in video_hosts())
    assert client.get("/").headers["content-security-policy"] == (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        f"frame-src {frames}; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; "
        "base-uri 'self'; form-action 'none'")
