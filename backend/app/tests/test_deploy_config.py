"""
Regression tests for the docker-compose deployment file (audit finding H7).

It hard-coded ENV=development (so production safeguards never engaged),
never forwarded ENCRYPTION_KEY or the webhook/beacon secrets (the public
development Fernet key encrypted every stored secret), and published
Postgres - with phish/phish credentials - on every network interface.
"""
from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.yml"


def _services():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_env_is_not_forced_to_development():
    env = _services()["backend"]["environment"]
    assert env["ENV"] == "${ENV:-development}"          # .env decides


def test_secrets_are_forwarded_without_insecure_defaults():
    env = _services()["backend"]["environment"]
    for required in ("SECRET_KEY", "ENCRYPTION_KEY"):
        assert env[required].startswith("${" + required + ":?"), required
    for optional in ("GOPHISH_WEBHOOK_SECRET", "BEACON_INGEST_TOKEN", "ENCRYPTION_OLD_KEYS"):
        assert env[optional] == "${" + optional + ":-}", optional
    text = COMPOSE.read_text(encoding="utf-8")
    assert "dev-only-change-me" not in text and "phish:phish" not in text


def test_postgres_credentials_come_from_env_and_stay_local():
    db = _services()["db"]
    assert db["environment"]["POSTGRES_PASSWORD"].startswith("${POSTGRES_PASSWORD:?")
    assert db["ports"] == ["127.0.0.1:5432:5432"]
    url = _services()["backend"]["environment"]["DATABASE_URL"]
    assert "${POSTGRES_PASSWORD:?" in url and "${POSTGRES_USER" in url


def test_the_api_is_local_by_default_and_proxy_aware():
    backend = _services()["backend"]
    assert backend["ports"] == ["${API_BIND:-127.0.0.1}:8000:8000"]
    assert backend["environment"]["FORWARDED_ALLOW_IPS"] == "${FORWARDED_ALLOW_IPS:-127.0.0.1}"


def test_backend_and_portal_locks_agree_on_shared_packages(tmp_path):
    """Code review (4b-1): the portal's lock is installed into the backend's
    environment, so a shared package locked at two versions would silently
    change one. The check CI runs finds none - and does catch one."""
    import importlib.util
    import shutil
    from pathlib import Path
    script = Path(__file__).parents[2] / "scripts" / "check_lock_versions.py"
    spec = importlib.util.spec_from_file_location("check_lock_versions", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.mismatches() == []

    for lock in mod.LOCKS:
        (tmp_path / lock).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(mod.ROOT / lock, tmp_path / lock)
    portal = tmp_path / "portal" / "requirements.txt"
    text = portal.read_text(encoding="utf-8")
    pin = next(line for line in text.splitlines() if line.startswith("fastapi=="))
    portal.write_text(text.replace(pin, "fastapi==0.0.1 \\"), encoding="utf-8")
    assert any(p.startswith("fastapi:") for p in mod.mismatches(tmp_path))


def _docker_ignored(rel: str, patterns: list[str]) -> bool:
    """Docker's rule for the build context, simplified: patterns are
    relative to the context root, `**/` matches any depth, a directory
    pattern excludes everything under it, the last matching line wins."""
    from fnmatch import fnmatchcase
    parts = rel.split("/")
    prefixes = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    ignored = False
    for pat in patterns:
        negate = pat.startswith("!")
        pat = pat.lstrip("!").rstrip("/")
        alternatives = {pat, pat[3:]} if pat.startswith("**/") else {pat}
        if any(fnmatchcase(p, alt) for p in prefixes for alt in alternatives):
            ignored = not negate
    return ignored


def test_backend_image_never_contains_local_data_or_environments():
    """Final DB review (Phase 4): `docker compose build` copied the whole
    backend folder into the image - the real roster database
    (phishawareness.db, 180 people), the preview database, a Windows
    virtualenv, caches and any local .env."""
    backend = Path(__file__).resolve().parents[2]
    ignore = backend / ".dockerignore"
    assert ignore.is_file()
    patterns = [ln.strip() for ln in ignore.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
    must_skip = ["phishawareness.db", "preview_backend.db", "data/other.sqlite3",
                 "phishawareness.db-wal", "phishawareness.db.pre-b4c5d6e7f8a9.bak",
                 ".venv/Scripts/python.exe", ".env", ".pytest_cache/v/x",
                 ".ruff_cache/x", "app/__pycache__/main.cpython-312.pyc",
                 "app/tests/test_api.py",
                 "..env.0123abcd.tmp/.env"]          # make_local_secrets.py's private folder (5d)
    for rel in must_skip:
        assert _docker_ignored(rel, patterns), rel
    must_keep = ["app/main.py", "app/db/migrate.py", "migrations/env.py",
                 "migrations/versions/b4c5d6e7f8a9_drop_redundant_indexes.py",
                 "alembic.ini", "requirements.txt", "scripts/rotate_encryption_key.py",
                 ".env.example"]
    for rel in must_keep:
        assert not _docker_ignored(rel, patterns), rel


def test_the_backend_restarts_after_a_failed_start():
    """Database review: a startup migration that fails (a lock wait given up,
    a database that is not ready) stops the backend; compose starts it
    again rather than leaving the service down."""
    assert _services()["backend"]["restart"] == "unless-stopped"


def test_database_copies_and_journals_are_never_committed():
    """Startup copies a SQLite database before migrating it (real people's
    data) and SQLite's WAL mode keeps -wal/-shm files beside it."""
    import shutil
    import subprocess

    import pytest
    if not shutil.which("git"):
        pytest.skip("git is not available")
    repo = Path(__file__).resolve().parents[3]
    for rel in ("backend/phishawareness.db", "backend/phishawareness.db.pre-b4c5d6e7f8a9.bak",
                "backend/phishawareness.db.pre-b4c5d6e7f8a9-20260927T000000Z.bak",
                "backend/phishawareness.db.pre-b4c5d6e7f8a9.bak.tmp",
                "backend/phishawareness.db.pre-b4c5d6e7f8a9.bak.tmp-journal",
                "backend/phishawareness.db-wal", "backend/phishawareness.db-shm",
                "portal/portal.db-journal",
                "backend/..env.0123abcd.tmp/.env", "portal/..env.0123abcd.tmp/.env"):
        run = subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=repo)
        assert run.returncode == 0, f"{rel} is not git-ignored"
