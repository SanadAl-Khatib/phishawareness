"""Phase 8, item 17a: the installable app's manifest and its icons are served as the page's other files
are - the manifest as a manifest, asked for again at each use like the page's own files
(middleware._revalidate); each icon it lists is there, of the type it says. The security policy needs
nothing for them: `manifest-src` falls back to `default-src 'self'`, and the icons are images of the
page's own (`img-src 'self'`)."""


def test_the_manifest_is_served_as_a_manifest_and_asked_for_again(client):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/manifest+json")
    assert r.headers.get("cache-control") == "no-cache"
    assert r.json()["start_url"] == "/"


def test_every_icon_it_lists_is_served_with_its_type(client):
    icons = client.get("/manifest.webmanifest").json()["icons"]
    assert icons
    for icon in icons:
        got = client.get(icon["src"])
        assert got.status_code == 200, icon["src"]
        assert got.headers["content-type"].startswith(icon["type"]), icon["src"]
    touch = client.get("/icons/apple-touch-icon.png")
    assert touch.status_code == 200 and touch.headers["content-type"] == "image/png"
