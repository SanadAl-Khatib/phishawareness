"""The portal page's files as the browser loads them (Phase 8, item 12: app.js was split into ordered plain
files). index.html names the page's scripts in the order they run; the tests read the page's code through
PAGE_JS - every script in that order - never one file by name."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "static"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
STYLES = (STATIC / "styles.css").read_text(encoding="utf-8")
SCRIPTS = re.findall(r'<script src="/([^"]+)"></script>', INDEX)
PAGE_JS = "".join((STATIC / name).read_text(encoding="utf-8") for name in SCRIPTS)
