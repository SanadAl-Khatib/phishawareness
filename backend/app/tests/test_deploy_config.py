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


def test_the_example_file_beside_it_says_what_the_encryption_key_protects():
    """docs-10 of the final security review: it spoke of the integrations' secrets alone, and whoever let the
    key go lost every authenticator key with it (chat 76)."""
    text = " ".join((COMPOSE.parent / ".env.example").read_text(encoding="utf-8").replace("#", " ").split())
    assert ("It encrypts every secret in the database: those of the integrations, the Claude key and "
            "everybody's authenticator key.") in text
    assert "without it nobody's sign-in code can be checked" in text


def test_postgres_credentials_come_from_env_and_stay_local():
    db = _services()["db"]
    assert db["environment"]["POSTGRES_PASSWORD"].startswith("${POSTGRES_PASSWORD:?")
    assert db["ports"] == ["127.0.0.1:5432:5432"]
    backend = _services()["backend"]["environment"]
    assert "${POSTGRES_USER" in backend["DATABASE_URL"]
    assert "POSTGRES_PASSWORD" not in backend["DATABASE_URL"]        # any character of it: the test below
    assert backend["PGPASSWORD"].startswith("${POSTGRES_PASSWORD:?")


def _filled(value: str, given: dict) -> str:
    """What compose makes of a value of the file: ${NAME:-default} and ${NAME:?message}."""
    import re
    return re.sub(r"\$\{(\w+)(?::([-?])([^}]*))?\}",
                  lambda found: given.get(found[1]) or (found[3] if found[2] == "-" else ""), value)


def _password_asked_for(server) -> bytes:
    """One Postgres server's side of a sign-in, as far as the password, which is asked for in clear."""
    import struct
    server.settimeout(60)
    with server, server.accept()[0] as asked, asked.makefile("rb") as said:
        while True:
            size, code = struct.unpack("!II", said.read(8))
            said.read(size - 8)
            if code == 196608:                                               # the startup message (3.0)
                break
            asked.sendall(b"N")                                              # encryption asked for: none here
        asked.sendall(b"R" + struct.pack("!II", 8, 3))
        size = struct.unpack("!I", said.read(5)[1:])[0]
        return said.read(size - 4).rstrip(b"\0")


def test_a_postgres_password_of_any_characters_reaches_the_database_whole():
    """Final security review, scripts-10: the password stood in the address. An "@" in it cut the address, so
    the backend looked for a host named after the password's second half and wrote that into its log at every
    try; a "%41" was read as an "A". The real driver, with what compose gives the backend, against a socket
    that asks for the password."""
    import os
    import socket
    import subprocess
    import sys
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy.engine import make_url
    password = "Spring@Gate7%41/:#?&=x"
    environment = {name: _filled(value, {"POSTGRES_PASSWORD": password})
                   for name, value in _services()["backend"]["environment"].items()
                   if name == "DATABASE_URL" or name.startswith("PG")}
    address = make_url(environment["DATABASE_URL"])
    assert (address.host, address.port, address.username, address.database) == ("db", 5432, "phish",
                                                                                "phishawareness")
    server = socket.create_server(("127.0.0.1", 0))
    environment["DATABASE_URL"] = environment["DATABASE_URL"].replace(
        "@db:5432/", f"@127.0.0.1:{server.getsockname()[1]}/")
    connect = "import os, sqlalchemy; sqlalchemy.create_engine(os.environ['DATABASE_URL']).connect()"
    with ThreadPoolExecutor() as pool:
        told = pool.submit(_password_asked_for, server)
        run = subprocess.run([sys.executable, "-c", connect], env={**os.environ, **environment},
                             capture_output=True, text=True, timeout=120)
        assert told.result(timeout=60) == password.encode()
    assert run.returncode == 1 and "Gate7" not in run.stdout + run.stderr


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


# --- trusted countries (Phase 7b; the early review's Q2) -------------------------------------------
def test_the_trusted_countries_settings_come_from_env():
    """The emergency switch SIGN_IN_COUNTRIES=off, the daily download and the
    lookup service are set in .env: compose passes each one through with the
    app's own default - the lookup service's token with none."""
    env = _services()["backend"]["environment"]
    assert env["SIGN_IN_COUNTRIES"] == "${SIGN_IN_COUNTRIES:-on}"
    assert env["COUNTRY_DOWNLOAD"] == "${COUNTRY_DOWNLOAD:-1}"
    for name in ("COUNTRY_LOOKUP", "COUNTRY_LOOKUP_KEY", "COUNTRY_LOOKUP_DAILY_MAX"):
        assert env[name] == "${" + name + ":-}", name
    assert "DEV_LOOPBACK_COUNTRY" not in env                     # development only


def test_the_nightly_recompute_settings_come_from_env():
    """Phase 9b (N2968): the nightly recompute's switch and its time of day are set in .env - compose
    passes the backend only what it lists, each with the app's own default."""
    env = _services()["backend"]["environment"]
    assert env["NIGHTLY_RECOMPUTE"] == "${NIGHTLY_RECOMPUTE:-1}"
    assert env["NIGHTLY_RECOMPUTE_AT"] == "${NIGHTLY_RECOMPUTE_AT:-02:00}"


def test_the_claude_switch_comes_from_env():
    """Phase 9c (the manager's call N3331): AI_DRAFTS=off in .env did nothing under compose, and said nothing
    - compose passes the backend only what it lists. It passes the switch as set; not set, the backend gets
    it EMPTY, which it reads as on, as unset (test_ai_drafts_switch.READ's second line, held here). A local
    run cannot be followed in the container (its landing page answers this computer alone), so
    SIM_LANDING_BASE is not passed. The Claude key is no setting: it is saved in the console."""
    from app.tests.test_ai_drafts_switch import READ
    env = _services()["backend"]["environment"]
    assert env["AI_DRAFTS"] == "${AI_DRAFTS:-}"
    assert ({"AI_DRAFTS": ""}, (True, None)) in READ and ({}, (True, None)) in READ
    assert "SIM_LANDING_BASE" not in env
    assert not [name for name in env if name.startswith("ANTHROPIC")]


def test_the_country_data_outlives_the_container():
    """The registries' file (about 55 MB, fetched once a day) lives on a
    volume: a new container keeps the last good copy instead of checking
    nobody until its first download. Its folder is the volume's - fixed here,
    not taken from .env (a path of the host would be no folder in the container)."""
    backend = _services()["backend"]
    assert backend["environment"]["COUNTRY_DATA_DIR"] == "/app/country_data"
    assert "country_data:/app/country_data" in backend["volumes"]
    assert "country_data" in yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["volumes"]


def test_backend_image_never_contains_a_developers_country_data():
    """A developer's country data (backend/country_data) is local data like a
    database: never in the image - the code that reads it is."""
    ignore = Path(__file__).resolve().parents[2] / ".dockerignore"
    patterns = [ln.strip() for ln in ignore.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
    for rel in ("country_data/countries.table", "country_data/nro-delegated-stats"):
        assert _docker_ignored(rel, patterns), rel
    for rel in ("app/countries/__init__.py", "app/countries/refresh.py", "app/countries/names.py"):
        assert not _docker_ignored(rel, patterns), rel


def test_both_env_examples_name_every_trusted_countries_setting():
    """Each new setting has its line in the backend's and the portal's
    .env.example (the portal's with PORTAL_), the lookup service's empty."""
    import re
    root = Path(__file__).resolve().parents[3]
    names = ("COUNTRY_DOWNLOAD", "COUNTRY_DATA_DIR", "SIGN_IN_COUNTRIES", "DEV_LOOPBACK_COUNTRY",
             "COUNTRY_LOOKUP", "COUNTRY_LOOKUP_KEY", "COUNTRY_LOOKUP_DAILY_MAX")
    for app, prefix in (("backend", ""), ("portal", "PORTAL_")):
        text = (root / app / ".env.example").read_text(encoding="utf-8")
        for name in names:
            assert re.search(rf"^(# )?{prefix}{name}=", text, re.M), f"{app}: {prefix}{name}"
        for name in ("COUNTRY_LOOKUP", "COUNTRY_LOOKUP_KEY", "COUNTRY_LOOKUP_DAILY_MAX"):
            assert re.search(rf"^{prefix}{name}=$", text, re.M), f"{app}: {prefix}{name} not empty"


# what a person calls a copy of a .env kept beside it (setup.ps1 asks for a backup), and other .env files
# - and make_local_secrets.py's lock beside them (an empty file)
KEY_FILE_COPIES = (".env.bak", ".env.old", ".env.backup", ".env.2026-12-22", ".env.production", ".env.lock")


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
                 "..env.0123abcd.tmp/.env",          # make_local_secrets.py's private folder (5d)
                 *KEY_FILE_COPIES, *(f"kept/{name}" for name in KEY_FILE_COPIES),
                 ".api.lock"]                        # api_start.py's, an empty file
    for rel in must_skip:
        assert _docker_ignored(rel, patterns), rel
    must_keep = ["app/main.py", "app/db/migrate.py", "migrations/env.py",
                 "migrations/versions/b4c5d6e7f8a9_drop_redundant_indexes.py",
                 "alembic.ini", "requirements.txt", "scripts/rotate_encryption_key.py",
                 ".env.example", "kept/.env.example"]
    for rel in must_keep:
        assert not _docker_ignored(rel, patterns), rel


def test_the_backend_restarts_after_a_failed_start():
    """Database review: a startup migration that fails (a lock wait given up,
    a database that is not ready) stops the backend; compose starts it
    again rather than leaving the service down."""
    assert _services()["backend"]["restart"] == "unless-stopped"


def test_a_copy_of_a_key_file_is_never_committed():
    """Final security review, scripts-8: git ignored .env alone. setup.ps1 asks for a backup of both key
    files, and the databases' copies beside them are ignored, so the folder looked safe - and the next
    `git add -A` committed SECRET_KEY and ENCRYPTION_KEY from a backend/.env.bak. The four example files are
    not ignored."""
    import shutil
    import subprocess

    import pytest
    if not shutil.which("git"):
        pytest.skip("git is not available")
    repo = Path(__file__).resolve().parents[3]

    def ignored(rel):
        return subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=repo).returncode == 0
    for folder in ("", "backend/", "portal/", "frontend/"):
        for name in (".env", *KEY_FILE_COPIES):
            assert ignored(folder + name), f"{folder}{name} is not git-ignored"
        assert (repo / folder / ".env.example").is_file() and not ignored(f"{folder}.env.example"), folder
    assert ignored("backend/.api.lock")                      # api_start.py's, an empty file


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


# --- what the example files say -----------------------------------------------------------------------------
def test_every_setting_an_example_file_sets_is_read():
    """Final security review, docs-9: ACCESS_TOKEN_EXPIRE_MINUTES=480 stood in backend/.env.example and
    nothing read it. An operator who set 60 believed that a stolen session ended after an hour."""
    import re
    root = Path(__file__).resolve().parents[3]
    readers = {"backend": root / "backend" / "app", "portal": root / "portal" / "app"}
    for folder, app in readers.items():
        example = (root / folder / ".env.example").read_text(encoding="utf-8")
        code = "\n".join(path.read_text(encoding="utf-8") for path in app.rglob("*.py")
                         if "tests" not in path.parts)
        names = re.findall(r"^(\w+)=", example, re.M)
        assert names and [name for name in names if f'"{name}"' not in code] == [], folder
    compose = COMPOSE.read_text(encoding="utf-8")
    names = re.findall(r"^(\w+)=", (root / ".env.example").read_text(encoding="utf-8"), re.M)
    assert names and [name for name in names if "${" + name + ":" not in compose] == []


def test_the_example_file_says_how_long_a_session_lasts():
    """Fixed in the code, and said where the setting that did nothing stood."""
    from datetime import timedelta

    from app.accounts import sessions
    assert (sessions.IDLE, sessions.ABSOLUTE) == (timedelta(minutes=30), timedelta(hours=8))
    example = (Path(__file__).resolve().parents[2] / ".env.example").read_text(encoding="utf-8")
    assert ("# A sign-in ends after 30 minutes without use, and after 8 hours in any case. Both are\n"
            "# fixed in the code; no setting changes them.\n") in example


def test_the_example_file_says_the_words_use_alembic_takes():
    """scripts-11: "Set to any value", and `on` was taken as not set: the app then migrated the database its
    operator wanted to migrate by hand."""
    import os
    import subprocess
    import sys
    backend = Path(__file__).resolve().parents[2]
    ask = "from app.config import settings; print(settings.USE_ALEMBIC)"
    taken = {word: subprocess.run([sys.executable, "-c", ask], cwd=backend, capture_output=True, text=True,
                                  env={**os.environ, "USE_ALEMBIC": word}, timeout=60).stdout.strip()
             for word in ("1", "true", "yes", "on", "")}
    assert taken == {"1": "True", "true": "True", "yes": "True", "on": "False", "": "False"}
    example = (backend / ".env.example").read_text(encoding="utf-8")
    assert "Set to 1, true or yes when an" in example and "any value when" not in example
