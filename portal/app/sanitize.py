"""
Minimal allowlist HTML sanitizer for admin-authored lesson / policy content.

Portal admins are trusted (verified against PhishAwareness), but content they
paste is later rendered into other employees' browsers, so - defence in depth -
we allowlist a small set of formatting tags and drop everything else: scripts,
iframes, style, event-handler attributes, and javascript: links. Text is HTML-
escaped. Parsing is done with the stdlib HTMLParser (not regex), so it is not
trivially bypassed by odd markup.
"""
from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser

_ALLOWED = {
    "h1", "h2", "h3", "h4", "h5", "p", "br", "hr", "ul", "ol", "li",
    "b", "strong", "i", "em", "u", "s", "a", "code", "pre", "blockquote",
    "span", "div", "table", "thead", "tbody", "tr", "td", "th", "caption",
    "small",
}
_SELF_CLOSING = {"br", "hr"}


def _safe_href(v: str | None) -> str | None:
    v = (v or "").strip()
    low = v.lower()
    if low.startswith(("http://", "https://", "mailto:")):
        return v
    # A site-relative path only: "//host" and "/\host" - also split by the
    # tabs and newlines browsers ignore inside a URL - lead to another host
    # (audit L1).
    squeezed = re.sub(r"[\x00-\x20]", "", v)
    if squeezed.startswith("/") and squeezed[1:2] not in ("/", "\\"):
        return v
    return None


# the longest text a policy or a lesson may have - a longer one is refused (routes_admin.py)
MAX_HTML = 100_000


class UnreadableMarkup(ValueError):
    """The text opens far more tags and comments than it ends."""

    def __init__(self):
        super().__init__('This text cannot be read as HTML: too many of its tags start with "<" and '
                         'never end with ">". Correct them and try again.')


# How far the parser may look in vain, in all, in characters: a tag or comment that never ends is searched
# to the end of the text, then taken as words, and the next "<" is searched the same way - 100,000 characters
# of "<a <a <a" took minutes (annex row D16). Ten times the longest text: one with a few stray "<" comes out
# as it always did, and more of them is no text somebody wrote.
_IN_VAIN_MOST = 10 * MAX_HTML


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._in_vain = 0

    # Each construct's own reader answers where it ends, or below 0: not in this text.
    def _ends(self, start: int, end: int) -> int:
        if end < 0:
            self._in_vain += len(self.rawdata) - start
            if self._in_vain > _IN_VAIN_MOST:
                raise UnreadableMarkup
        return end

    def parse_starttag(self, i):
        return self._ends(i, super().parse_starttag(i))

    def parse_endtag(self, i):
        return self._ends(i, super().parse_endtag(i))

    def parse_comment(self, i, report=1):
        return self._ends(i, super().parse_comment(i, report))

    def parse_pi(self, i):
        return self._ends(i, super().parse_pi(i))

    def parse_html_declaration(self, i):
        return self._ends(i, super().parse_html_declaration(i))

    def handle_starttag(self, tag, attrs):
        if tag not in _ALLOWED:
            return
        if tag in _SELF_CLOSING:
            self.out.append(f"<{tag}>")
            return
        if tag == "a":
            href = None
            for k, v in attrs:
                if k.lower() == "href":
                    href = _safe_href(v)
            if href:
                self.out.append(
                    f'<a href="{escape(href, quote=True)}" '
                    'rel="noopener noreferrer" target="_blank">')
            else:
                self.out.append("<a>")
        else:
            self.out.append(f"<{tag}>")

    def handle_startendtag(self, tag, attrs):
        if tag in _ALLOWED:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in _ALLOWED and tag not in _SELF_CLOSING:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        self.out.append(escape(data))


def sanitize_html(html: str, max_len: int = MAX_HTML) -> str:
    """`html` with the tags of the allowlist alone, its words escaped. Raises
    UnreadableMarkup rather than read a text of unended tags for minutes."""
    if not html:
        return ""
    p = _Sanitizer()
    try:
        p.feed(html[:max_len])
        p.close()
    except UnreadableMarkup:
        raise
    except Exception:
        return escape(html[:max_len])
    return "".join(p.out)


_VIDEO_HOSTS = ("www.youtube.com", "youtube.com", "www.youtube-nocookie.com",
                "player.vimeo.com")
_EMBED_PATHS = {"www.youtube.com": "/embed/", "youtube.com": "/embed/",
                "www.youtube-nocookie.com": "/embed/", "player.vimeo.com": "/video/"}


def video_hosts() -> tuple[str, ...]:
    """Hosts a lesson may embed video from: YouTube, Vimeo and any listed in
    PORTAL_VIDEO_EMBED_HOSTS. The CSP's frame-src is built from the same list."""
    from app.config import settings
    extra = [h.strip().lower() for h in (settings.VIDEO_EMBED_HOSTS or "").split(",")]
    return _VIDEO_HOSTS + tuple(h for h in extra if h)


def safe_video_embed(url: str | None) -> str | None:
    """The embed URL if it is https on a known video host, else None - any
    https page used to be embeddable in a lesson (audit L2)."""
    from urllib.parse import urlsplit
    url = (url or "").strip()
    # parsed the way a browser would: a backslash counts as "/", and user
    # info ("x@host") can hide the real host from a Python parser
    if "\\" in url or "@" in url:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() != "https" or host not in video_hosts():
        return None
    if host in _EMBED_PATHS and not parts.path.startswith(_EMBED_PATHS[host]):
        return None                       # a player, not an arbitrary page
    return url
