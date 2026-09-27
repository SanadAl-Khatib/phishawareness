"""Rebuild app/data/common_passwords.txt.gz - the bundled list of common and
leaked passwords the password policy refuses (Phase 5b-1, decision D).

Source: SecLists (MIT licence), Passwords/Common-Credentials/
Pwdb_top-10000000.txt at commit SOURCE_COMMIT - the ten million most common
passwords from public breach compilations. Download it, then:

    curl -sSfL -o Pwdb_top-10000000.txt https://raw.githubusercontent.com/danielmiessler/SecLists/<SOURCE_COMMIT>/Passwords/Common-Credentials/Pwdb_top-10000000.txt
    python scripts/build_password_list.py Pwdb_top-10000000.txt

The script refuses a file whose SHA-256 is not SOURCE_SHA256 (pass --any to
build from another list on purpose, and update app/data/README.md).

What is kept - only what could otherwise pass the policy, nothing weaker:
every entry is NFKC-normalised and case-folded (the policy compares a new
password the same way), and entries shorter than 12 characters are dropped:
the policy refuses those by length before it looks at the list, and
case-folding never shortens a string, so none of them could ever match a
password that passes the length rule. Duplicates after folding are merged;
the rest is sorted and gzipped (fixed header, so a rebuild is byte-identical).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import sys
import unicodedata
from pathlib import Path

SOURCE_COMMIT = "12274c98fdebe98c7a7284914436a472ed469aed"
SOURCE_SHA256 = "18dc49ca32b62455a61e3398f4ab9f93eb700ff142fa0d4b9fd11a727f3b80e4"
MIN_LENGTH = 12
OUT = Path(__file__).resolve().parents[1] / "app" / "data" / "common_passwords.txt.gz"


def fold(password: str) -> str:
    """The one comparison form - app.accounts.passwords uses the same."""
    return unicodedata.normalize("NFKC", password).casefold()


def build(source: Path, out: Path = OUT, check_hash: bool = True) -> dict:
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if check_hash and digest != SOURCE_SHA256:
        raise SystemExit(f"{source}: SHA-256 {digest} is not the pinned {SOURCE_SHA256}")
    kept: set[str] = set()
    lines = undecodable = 0
    for raw in data.splitlines():
        lines += 1
        try:
            entry = fold(raw.decode("utf-8"))
        except UnicodeDecodeError:
            undecodable += 1
            continue
        if len(entry) >= MIN_LENGTH:
            kept.add(entry)
    text = "".join(f"{entry}\n" for entry in sorted(kept)).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(text)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(buf.getvalue())
    return {"source_sha256": digest, "lines": lines, "undecodable": undecodable,
            "kept": len(kept), "gz_bytes": len(buf.getvalue()),
            "gz_sha256": hashlib.sha256(buf.getvalue()).hexdigest()}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("--any", action="store_true", help="skip the pinned SHA-256 check")
    args = parser.parse_args(argv)
    for key, value in build(args.source, check_hash=not args.any).items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
