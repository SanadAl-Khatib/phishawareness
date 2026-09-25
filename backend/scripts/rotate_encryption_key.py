"""
Re-encrypt every stored secret under the current ENCRYPTION_KEY (audit H16).

    1. Generate a new key:
         python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    2. Set ENCRYPTION_KEY=<new key> and ENCRYPTION_OLD_KEYS=<previous key>
       (backend/.env or the environment) and restart: secrets stay readable.
    3. From backend/:  python scripts/rotate_encryption_key.py
    4. Remove ENCRYPTION_OLD_KEYS and restart.

All or nothing: if a secret opens with none of the configured keys, the run
stops and nothing is changed.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.crypto import CryptoError, reencrypt_all  # noqa: E402
from app.db.base import engine  # noqa: E402


def main() -> int:
    try:
        with engine.begin() as conn:
            n = reencrypt_all(conn)
    except CryptoError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"re-encrypted {n} stored secret(s) under the current ENCRYPTION_KEY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
