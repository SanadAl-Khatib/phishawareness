"""Phase 8, item 3 (decision 7, N701, N704): the portal serves the page's fonts itself - fourteen files of
the Fontsource packages 5.3.0 (IBM Plex Sans 400 / 500 / 600, IBM Plex Mono 400 / 500, Space Grotesk 500 /
600, each weight latin and latin-ext) - as fonts, never sniffed as anything else, and left to the browser's
own caching (item 1 revalidates only the page's text files). spa-tests/fonts.test.js pins the faces."""
import pytest

FILES = [f"{family}-{subset}-{weight}-normal.woff2"
         for family, weights in (("ibm-plex-sans", (400, 500, 600)), ("ibm-plex-mono", (400, 500)),
                                 ("space-grotesk", (500, 600)))
         for weight in weights for subset in ("latin", "latin-ext")]


def test_the_fourteen_files():
    assert len(FILES) == 14 and len(set(FILES)) == 14


@pytest.mark.parametrize("name", FILES)
def test_each_font_is_served_as_a_font_and_kept_by_the_browser(client, name):
    r = client.get(f"/fonts/{name}")
    assert r.status_code == 200, name
    assert r.headers["content-type"] == "font/woff2"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "cache-control" not in r.headers
    assert r.content[:4] == b"wOF2"                       # a WOFF2 file, as its name says
