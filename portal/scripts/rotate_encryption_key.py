"""
Re-encrypt the portal's stored secrets under the current PORTAL_ENCRYPTION_KEY
(audit H16).

    1. Generate a new key:
         python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    2. Set PORTAL_ENCRYPTION_KEY=<new key> and PORTAL_ENCRYPTION_OLD_KEYS=<previous
       key> and restart: secrets stay readable.
    3. From portal/:  python scripts/rotate_encryption_key.py
    4. Remove PORTAL_ENCRYPTION_OLD_KEYS and restart.

All or nothing: if a secret opens with none of the configured keys, the run
stops and nothing is changed.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.crypto import CryptoError, reencrypt_all  # noqa: E402
from app.db import SessionLocal  # noqa: E402


def main() -> int:
    db = SessionLocal()
    try:
        n = reencrypt_all(db)
        db.commit()
    except CryptoError as e:
        db.rollback()
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()
    print(f"re-encrypted {n} stored secret(s) under the current PORTAL_ENCRYPTION_KEY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
