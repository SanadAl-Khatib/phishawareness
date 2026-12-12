"""The portal page's files as the browser loads them (Phase 8, item 12: app.js was split into ordered plain
files). index.html names the page's scripts in the order they run; the tests read the page's code through
PAGE_JS - every script in that order - never one file by name."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "static"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
# the style sheet the page links (item 1b moved it to a new address: no old cached copy is paired with it)
STYLESHEET = re.search(r'<link rel="stylesheet" href="/([^"]+)">', INDEX).group(1)
STYLES = (STATIC / STYLESHEET).read_text(encoding="utf-8")
SCRIPTS = re.findall(r'<script src="/([^"]+)"></script>', INDEX)
PAGE_JS = "".join((STATIC / name).read_text(encoding="utf-8") for name in SCRIPTS)
