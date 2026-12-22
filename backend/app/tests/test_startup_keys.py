"""The keys the backend starts with (Phase 5d, audit N8). A value published
with PhishAwareness - the development defaults, the .env.example
placeholders - is never this install's own: anyone could forge a sign-in or
open a copied database with it. Outside development (any ENV not on the
development allow-list - staging and typos included, not only production)
the backend refuses to start on one, or on a SECRET_KEY shorter than 32
characters; in development it starts and says so loudly, naming the setting
and the fix, never the value. A value that is no Fernet key is met the
same way (N3754): it was found when the first secret was read or saved."""
import os

os.environ["DATABASE_URL"] = "sqlite://"

import subprocess  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

from app.config import settings  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
DEV_SECRET = "dev-only-change-me"
DEV_FERNET = "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM="
STRONG = "a-real-deployment-key-0123456789abcdef"
OWN = Fernet.generate_key().decode()
OTHER = Fernet.generate_key().decode()


def _start(**env):
    """Import app.main in a fresh interpreter - where the refusal lives."""
    run_env = {k: v for k, v in os.environ.items()
               if k not in ("SECRET_KEY", "ENCRYPTION_KEY", "ENCRYPTION_OLD_KEYS", "ENV")}
    run_env.update({"DATABASE_URL": "sqlite://", **env})
    assert run_env["USE_DOTENV"] == "0"                     # never a developer's backend/.env
    return subprocess.run([sys.executable, "-c", "import app.main"], env=run_env, cwd=BACKEND,
                          capture_output=True, text=True, timeout=120)


def _refused(run, *names):
    assert run.returncode != 0, run.stderr
    said = run.stderr.strip().splitlines()[-1]
    assert said.startswith("RuntimeError:") and "make_local_secrets.py" in said
    problem = said.split("Give this install")[0]           # not the fix, which names both
    for name in names:
        assert name in problem
    for value in (DEV_SECRET, DEV_FERNET, "replace-with-", STRONG, OWN, OTHER):
        assert value not in run.stderr                      # never the value itself
    return said


@pytest.mark.parametrize("env", ["production", "staging", "qa", "prodution", ""])
def test_outside_development_the_published_signing_key_is_refused(env):
    said = _refused(_start(ENV=env, SECRET_KEY=DEV_SECRET, ENCRYPTION_KEY=OWN), "SECRET_KEY")
    assert "ENCRYPTION_KEY" not in said.split("Give this install")[0]   # the problem, not the fix


@pytest.mark.parametrize(("keys", "named"), [
    ({"SECRET_KEY": "replace-with-64-random-hex-chars", "ENCRYPTION_KEY": OWN}, ["SECRET_KEY"]),
    ({"SECRET_KEY": STRONG, "ENCRYPTION_KEY": DEV_FERNET}, ["ENCRYPTION_KEY"]),
    ({"SECRET_KEY": STRONG, "ENCRYPTION_KEY": "replace-with-a-generated-fernet-key"},
     ["ENCRYPTION_KEY"]),
    ({"SECRET_KEY": STRONG, "ENCRYPTION_KEY": OWN, "ENCRYPTION_OLD_KEYS": f"{OTHER}, {DEV_FERNET}"},
     ["ENCRYPTION_OLD_KEYS"]),
    ({"SECRET_KEY": " replace-with-64-random-hex-chars ", "ENCRYPTION_KEY": f"{DEV_FERNET}\t"},
     ["SECRET_KEY", "ENCRYPTION_KEY"]),
])
def test_production_refuses_every_published_key(keys, named):
    _refused(_start(ENV="production", **keys), *named)


PORTAL_DEV_FERNET = "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM="
SAME_KEY_SPELT_OTHERWISE = [DEV_FERNET[:20] + "." + DEV_FERNET[20:],          # a stray character
                            PORTAL_DEV_FERNET.replace("-", "+")]             # standard base64


def test_the_other_spellings_are_the_same_keys():
    for spelt, original in zip(SAME_KEY_SPELT_OTHERWISE, (DEV_FERNET, PORTAL_DEV_FERNET), strict=True):
        assert spelt != original
        token = Fernet(original.encode()).encrypt(b"x")
        assert Fernet(spelt.encode()).decrypt(token) == b"x"


@pytest.mark.parametrize(("keys", "named"), [
    # published with PhishAwareness for the other app or in an older example file (review SEC-F3)
    ({"SECRET_KEY": "change-me-to-a-long-random-string", "ENCRYPTION_KEY": OWN}, ["SECRET_KEY"]),
    ({"SECRET_KEY": "dev-portal-secret-change-me" + "-padded-to-32-chars", "ENCRYPTION_KEY": OWN}, []),
    ({"SECRET_KEY": STRONG, "ENCRYPTION_KEY": PORTAL_DEV_FERNET}, ["ENCRYPTION_KEY"]),
    ({"SECRET_KEY": STRONG, "ENCRYPTION_KEY": SAME_KEY_SPELT_OTHERWISE[0]}, ["ENCRYPTION_KEY"]),
    ({"SECRET_KEY": STRONG, "ENCRYPTION_KEY": OWN,
      "ENCRYPTION_OLD_KEYS": SAME_KEY_SPELT_OTHERWISE[1]}, ["ENCRYPTION_OLD_KEYS"]),
])
def test_every_value_published_with_phishawareness_is_refused(keys, named):
    run = _start(ENV="production", **keys)
    if not named:
        assert run.returncode == 0, run.stderr                # not published: only similar
        return
    _refused(run, *named)


def test_the_portals_published_signing_value_is_refused_by_the_backend():
    _refused(_start(ENV="production", SECRET_KEY="dev-portal-secret-change-me",
                    ENCRYPTION_KEY=OWN), "SECRET_KEY")


def test_the_built_in_encryption_key_is_refused_when_none_is_set():
    _refused(_start(ENV="production", SECRET_KEY=STRONG), "ENCRYPTION_KEY")


def test_outside_development_a_short_signing_key_is_refused():
    said = _refused(_start(ENV="staging", SECRET_KEY="k" * 31, ENCRYPTION_KEY=OWN), "SECRET_KEY")
    assert "shorter than 32" in said
    assert _start(ENV="staging", SECRET_KEY="k" * 32, ENCRYPTION_KEY=OWN).returncode == 0


def test_an_install_with_its_own_keys_starts_anywhere():
    for env in ("production", "staging"):
        run = _start(ENV=env, SECRET_KEY=STRONG, ENCRYPTION_KEY=OWN, ENCRYPTION_OLD_KEYS=OTHER)
        assert run.returncode == 0, run.stderr


@pytest.mark.parametrize("env", ["development", "dev", "local", "test"])
def test_development_starts_on_the_published_keys(env):
    run = _start(ENV=env)                                   # the built-in defaults
    assert run.returncode == 0, run.stderr


# --- the warning in development ------------------------------------------------
def _warnings(monkeypatch):
    from app import main
    said = []
    monkeypatch.setattr(main.log, "warning", lambda *a, **k: said.append(a[0] % a[1:]))
    return main, said


def test_development_on_a_published_key_warns_loudly(monkeypatch):
    main, said = _warnings(monkeypatch)
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SECRET_KEY", DEV_SECRET)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", DEV_FERNET)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    main.log_key_configuration()
    assert len(said) == 1
    assert "SECRET_KEY, ENCRYPTION_KEY" in said[0] and "make_local_secrets.py" in said[0]
    assert DEV_SECRET not in said[0] and DEV_FERNET not in said[0]


def test_own_keys_give_no_warning(monkeypatch):
    main, said = _warnings(monkeypatch)
    monkeypatch.setattr(settings, "SECRET_KEY", STRONG)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", OWN)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", OTHER)
    main.log_key_configuration()
    assert said == []


def test_the_warning_is_given_at_every_start(tmp_path, monkeypatch):
    """The real lifespan (on a database of its own, as test_migrate does)."""
    from fastapi.testclient import TestClient

    from app.db import base
    from app.main import app
    main, said = _warnings(monkeypatch)
    eng = create_engine(f"sqlite:///{(tmp_path / 'start.db').as_posix()}", future=True)
    monkeypatch.setattr(base, "engine", eng)
    monkeypatch.setitem(base.SessionLocal.kw, "bind", eng)
    monkeypatch.setattr(settings, "USE_ALEMBIC", False)
    monkeypatch.setattr(settings, "SECRET_KEY", STRONG)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", OWN)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", DEV_FERNET)
    with TestClient(app):
        pass
    eng.dispose()
    assert [s for s in said if "ENCRYPTION_OLD_KEYS" in s]


def test_the_warning_names_only_the_risk_the_keys_carry(monkeypatch):
    """An old-key list still holding the development key (a re-keying that
    stopped half-way) exposes copied databases - not sign-ins (review CR-L2)."""
    main, said = _warnings(monkeypatch)
    monkeypatch.setattr(settings, "SECRET_KEY", STRONG)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", OWN)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", DEV_FERNET)
    main.log_key_configuration()
    assert len(said) == 1 and "copied database" in said[0] and "sign-in" not in said[0]
    said.clear()
    monkeypatch.setattr(settings, "SECRET_KEY", DEV_SECRET)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    main.log_key_configuration()
    assert len(said) == 1 and "sign-in" in said[0] and "copied database" not in said[0]


# --- a value that is no Fernet key (the final security review, batch A - R2; N3754) ------------------------
BAD, CUT = "not-a-fernet-key", OWN[:-4]
MALFORMED = ("ENCRYPTION_KEY is not a Fernet key (32 url-safe base64 bytes) - secrets stored already open "
             "only with the key they were saved under")


def _old_keys_said(entries: str) -> str:
    them = "it" if entries.startswith("entry ") else "them"
    return f"ENCRYPTION_OLD_KEYS: {entries} - correct {them} or take {them} out"


def _keys(key=OWN, old="", secret=STRONG) -> dict:
    """The three settings, as the environment has them."""
    return {"SECRET_KEY": secret, "ENCRYPTION_KEY": key, "ENCRYPTION_OLD_KEYS": old}


def _set(monkeypatch, key=OWN, old="", secret=STRONG, env="development"):
    for name, value in (("ENV", env), ("SECRET_KEY", secret), ("ENCRYPTION_KEY", key),
                        ("ENCRYPTION_OLD_KEYS", old)):
        monkeypatch.setattr(settings, name, value)


def _refused_as_malformed(run, *problems):
    """Refused at the start, each of `problems` said, and no key's value anywhere."""
    assert run.returncode != 0
    said = run.stderr.strip().splitlines()[-1]
    assert said.startswith("RuntimeError: ENV=") and all(one in said for one in problems), said
    for value in (BAD, CUT, OWN, OTHER, STRONG):
        assert value not in run.stderr
    return said


@pytest.mark.parametrize(("env", "value"), [("production", BAD), ("staging", CUT), ("production", "")],
                         ids=["another text", "cut short", "empty"])
def test_outside_development_an_encryption_key_that_is_none_is_refused_at_the_start(env, value):
    """It was found when the first secret was read or saved: a start that looked fine, then a 500."""
    said = _refused_as_malformed(_start(ENV=env, **_keys(value)), MALFORMED)
    assert "ENCRYPTION_OLD_KEYS:" not in said and "published" not in said


def test_every_problem_is_said_at_once():
    _refused_as_malformed(
        _start(ENV="production", **_keys(BAD, f"{OTHER},{BAD}", "short")),
        "SECRET_KEY is shorter than 32", MALFORMED, _old_keys_said("entry 2 is not a Fernet key"))


@pytest.mark.parametrize(("old", "entries"), [
    (f"{OTHER},{BAD}", "entry 2 is not a Fernet key"),
    (f", {OTHER}, ,{CUT}", "entry 4 is not a Fernet key"),            # by its place: the blank ones count
    (f"{BAD},{OTHER},{CUT}", "entries 1 and 3 are not Fernet keys"),
    (f"{BAD},{CUT},{BAD}", "entries 1, 2 and 3 are not Fernet keys"),
], ids=["the second", "blanks before it", "two", "three"])
def test_an_old_key_that_is_none_is_named_by_its_place_in_the_list(monkeypatch, old, entries):
    _set(monkeypatch, old=old)
    assert settings.key_problems() == [_old_keys_said(entries)]


LISTS = ["", " ", ",", f"{OTHER},", f" , {OTHER} ,, "]


@pytest.mark.parametrize("old", LISTS, ids=["empty", "a blank", "a comma", "a trailing comma", "blanks"])
def test_an_empty_list_blanks_and_a_trailing_comma_are_allowed(monkeypatch, old):
    _set(monkeypatch, old=old)
    assert settings.key_problems() == []


def test_a_list_with_blanks_starts_in_production():
    run = _start(ENV="production", **_keys(old=LISTS[-1]))
    assert run.returncode == 0, run.stderr


KEYS = {"another text": BAD, "cut short": CUT, "empty": "", "its own": OWN,
        "spaces and a line break": f" {OWN}\n", "standard base64": OWN.replace("-", "+").replace("_", "/"),
        "a byte order mark": chr(0xFEFF) + OWN, "a stray letter": OWN + chr(0xE9),
        "a placeholder": "replace-with-a-generated-fernet-key"}


@pytest.mark.parametrize("value", KEYS.values(), ids=KEYS)
def test_the_start_judges_a_key_as_the_first_secret_would(monkeypatch, value):
    """A problem exactly when a secret could not be saved with it (crypto._fernet)."""
    from app import crypto
    for keys in ({"key": value}, *([{"old": value}] if value else [])):
        _set(monkeypatch, **keys)
        try:
            works = bool(crypto.encrypt("a secret"))
        except crypto.CryptoError:
            works = False
        assert (settings.key_problems() == []) is works, keys.keys()


def test_a_published_placeholder_is_said_once_as_published(monkeypatch):
    _set(monkeypatch, key=KEYS["a placeholder"], old=KEYS["a placeholder"])
    assert settings.key_problems() == [
        "ENCRYPTION_KEY, ENCRYPTION_OLD_KEYS hold a value published with PhishAwareness"]


@pytest.mark.parametrize(("key", "old", "named"), [
    (BAD, "", MALFORMED), (OWN, f"{OTHER},{BAD}", _old_keys_said("entry 2 is not a Fernet key"))],
    ids=["the key", "an old key"])
def test_development_says_which_key_is_none(monkeypatch, key, old, named):
    """As with a published key: it starts, and says so loudly at every start. What it means here is that no
    secret can be read or saved - not that one in a copied database can."""
    main, said = _warnings(monkeypatch)
    _set(monkeypatch, key=key, old=old)
    main.log_key_configuration()
    [line] = said
    assert named in line and "no secret can be read or saved" in line
    assert "copied database" not in line and "sign-in" not in line
    for value in (BAD, OWN, OTHER):
        assert value not in line


def test_development_starts_with_a_key_that_is_none():
    run = _start(ENV="development", **_keys(BAD, BAD))
    assert run.returncode == 0, run.stderr


def test_a_published_and_a_malformed_key_are_each_said_with_their_risk(monkeypatch):
    main, said = _warnings(monkeypatch)
    _set(monkeypatch, key=DEV_FERNET, old=BAD)
    main.log_key_configuration()
    [line] = said
    assert "copied database" in line and "no secret can be read or saved" in line
