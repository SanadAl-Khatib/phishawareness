# A deliberate copy of backend/app/accounts/qr.py - test_two_step_copy.py keeps the two the same.
"""The QR code a person scans to add their account to an authenticator app
(Phase 6b; Phase 6 Gate 1 Q2: segno - pure Python, no dependencies).

The server sends the code as rows of modules and the page draws it: no image
is fetched or embedded, so it shows under any Content-Security-Policy (no
`data:` image), and the secret it carries appears in no URL and no cache.
"""
from __future__ import annotations

import segno


def rows(text: str) -> list[str]:
    """`text` as a QR code: one string per row, "1" for a dark module and "0"
    for a light one - a square, WITHOUT the light border ("quiet zone", four
    modules wide) that the page must draw around it. Error correction M or
    better (readable with at least 15 % of it damaged): a higher level is
    taken when it fits the same size."""
    code = segno.make(text, error="m", micro=False)
    return ["".join("1" if module else "0" for module in row) for row in code.matrix]
