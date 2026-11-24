"""The registries' file, kept current (Phase 7b, step 2: N183, N184, N196,
N197, N215; twin of the other app's app/countries/refresh.py).

Once a day (daily, from the upkeep job - in a thread of its own, the download
is 55 MB) and only while COUNTRY_DOWNLOAD is on:
1. the small published `.sha256` first; when it is the one of the table in
   use, nothing more is fetched (N215);
2. otherwise the NRO's combined file, over HTTPS (fetch.py's opener: the
   system's certificate authorities, no redirects, a deadline that holds for
   every read - the early review's S3 - and a size cap, as breach.py asks),
   into the data folder;
3. its SHA-256 must be the published one;
4. N183's checks: the parse must succeed, and each registry's count must be at
   least MIN_SHARE of the table in use;
5. the new table is written beside the old one and swapped in only when it is
   complete (a rename) - then used.
Whatever fails, the table in use stays - and the log says what failed: at
once, then about once a FAILURE_LOG_EVERY while it lasts (as the upkeep job
does). A failed refresh is tried again RETRY later.

The table is saved in the data folder (TABLE) as its arrays, so a start reads
a few MB, not the 55 MB file; the downloaded file is deleted once read.

With no internet (COUNTRY_DOWNLOAD=0) the operator imports the file - the
combined one or the five registries' own - with `python -m app.countries
import <file or folder>...`: the same checks, the same swap.

N184: no data at all, or data older than OLD, never blocks anyone - has_data(),
data_date() and is_old() say which, for the later steps and the setting page;
the daily step logs it (no data: an error; old: a warning) - at once, then
about once a FAILURE_LOG_EVERY while it lasts. A daily step that runs past
HELD (its download held: a name lookup has no time limit) is logged by the
upkeep's runs, with the data's state, as the step itself cannot (N440).

A saved table that is not one is not read again until it changes - said at
once, then about once a FAILURE_LOG_EVERY (the late python review's P6, N430).
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.error
from array import array
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app import countries
from app.countries import fetch
from app.countries._here import log, settings
from app.countries.delegated import NOT_A_COUNTRY, REGISTRIES, ParseError, Table, parse

URL = "https://ftp.ripe.net/pub/stats/ripencc/nro-stats/latest/nro-delegated-stats"
SHA_URL = URL + ".sha256"
TIMEOUT_S = 30                # per socket operation
DEADLINE_S = 15 * 60          # each request in all (the checksum, the download) - every read held to it
MAX_BYTES = 256 << 20         # the file is ~57 MB (Nov 2026)
MAX_SHA_BYTES = 1024
CHUNK = 1 << 20
MIN_SHARE = 0.8               # a registry's count against the table in use's (N183)
OLD = timedelta(days=7)       # data older than this is still used - with a warning (N184)
RETRY = timedelta(hours=1)    # a refresh that failed is tried again this much later
DAY = timedelta(days=1)
FAILURE_LOG_EVERY = timedelta(days=1)
HELD = timedelta(hours=1)     # a daily step running longer is held - its two requests have DEADLINE_S each
TABLE = "countries.table"     # the saved table, in the data folder
PART = "nro-delegated-stats.{pid}.part"   # the download being written - per process (N237)
NEW = TABLE + ".{pid}.new"                # the new table being written - per process (N237)
LEFTOVER = re.compile(r"(nro-delegated-stats|countries\.table)(\.\d+)?\.(part|new)\Z")
FORMAT = 1
_UNREACHABLE = (OSError, http.client.HTTPException, ValueError)
_HEADERS = {"User-Agent": "PhishAwareness-country-data"}
_SHA = re.compile(r"([0-9a-fA-F]{64})(\s|\Z)")
_CODE = re.compile(r"[A-Z]{2}\Z")            # a country's code, as delegated.parse reads it
_DATE = re.compile(r"\d{8}\Z")
_OFF = ("0", "false", "no", "off")
_ON = ("", "1", "true", "yes", "on")         # "": set but empty - as unset, the default (on)
_clock = time.monotonic


# the system CAs, hostname checked; no redirects; proxies from the environment as usual; the deadline
_OPENER = fetch.opener()


class Refused(Exception):
    """A new file that may not replace the table in use: what is wrong."""


# --- the switches ------------------------------------------------------------------------------------
def enabled() -> bool:
    """Is the country check on for this install (N196)? SIGN_IN_COUNTRIES=off
    makes every organisation behave as Off; anything else leaves each
    organisation's own setting - a value that is neither on nor off too (the
    safe side), said by switch_unknown()."""
    return settings.SIGN_IN_COUNTRIES.strip().lower() not in _OFF


def switch_unknown() -> str | None:
    """SIGN_IN_COUNTRIES's value when the switch does not know it - neither
    on nor off (the silent-failure review's F6, N436): enabled() takes it as
    on, and the start's log and the setting page say so. None: on or off."""
    value = settings.SIGN_IN_COUNTRIES.strip()
    return None if value.lower() in _ON + _OFF else value


def downloading() -> bool:
    """Does this install fetch the file itself (COUNTRY_DOWNLOAD)?"""
    return settings.COUNTRY_DOWNLOAD.strip().lower() not in _OFF


def data_dir() -> Path:
    return Path(settings.COUNTRY_DATA_DIR)


# --- N184: the data's state ---------------------------------------------------------------------------
def has_data() -> bool:
    return countries.current() is not None


def _day_of(table: Table | None) -> date | None:
    return datetime.strptime(table.date, "%Y%m%d").date() if table is not None else None


def data_date() -> date | None:
    """The date of the file the table in use was read from, None without one."""
    return _day_of(countries.current())


def is_old(now: datetime) -> bool:
    """Is the table in use older than OLD (no table: not old - it is missing)?"""
    day = data_date()
    return day is not None and now.date() - day > OLD


def data_state(now: datetime) -> tuple[bool, date | None, bool]:
    """(has_data, its date, is_old) from ONE read of the table in use (FX62):
    a table installed between two reads - a first download finishing - never
    answers has_data with no date."""
    table = countries.current()
    day = _day_of(table)
    return table is not None, day, day is not None and now.date() - day > OLD


_state_said: tuple[str, datetime] | None = None     # N440: the data's state said last - (which, when)


def _say_state(now: datetime) -> None:
    """N184's lines - each state at once, then about once a FAILURE_LOG_EVERY
    while it lasts (N440: the hourly retry of a failed refresh does not
    repeat them); nothing while the data is fresh."""
    global _state_said
    day = data_date()
    if day is not None and now.date() - day <= OLD:
        return
    state = "none" if day is None else "old"
    with _log_lock:
        if _state_said is not None and _state_said[0] == state and now - _state_said[1] < FAILURE_LOG_EVERY:
            return
        _state_said = (state, now)
    if day is None:
        log.error("country data: there is none - the country check is skipped for every organisation until "
                  "the registries' file is downloaded or imported (python -m app.countries import <file>)")
    else:
        log.warning("country data: the registries' file is from %s, older than %d days - still used",
                    day.isoformat(), OLD.days)


# --- failures: at once, then about once a day -------------------------------------------------------------
_log_lock = threading.Lock()
_failures: dict[str, list] = {}       # the kind of failure -> [when last logged, how many since]


def _failed(kind: str, now: datetime, what: str) -> None:
    with _log_lock:
        seen = _failures.get(kind)
        if seen is not None and now - seen[0] < FAILURE_LOG_EVERY:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _failures[kind] = [now, 0]
    more = f" - {left_out} more such failures since the last such line" if left_out else ""
    stays = "the table in use stays" if has_data() else "there is still no country data"
    log.warning("country data: %s - %s; tried again later%s", what, stays, more)


def _worked() -> None:
    with _log_lock:
        _failures.clear()


def _news(kind: str, now: datetime) -> tuple[bool, int]:
    """For an error line that would come back at every run (FX81, the
    re-review's RS4, RS7): (say it now, how many were left out since its
    last line) - at once, then about once a FAILURE_LOG_EVERY per `kind`, as
    _failed says its own."""
    with _log_lock:
        seen = _failures.get(kind)
        if seen is not None and now - seen[0] < FAILURE_LOG_EVERY:
            seen[1] += 1
            return False, 0
        _failures[kind] = [now, 0]
        return True, seen[1] if seen is not None else 0


def _over(prefix: str) -> None:
    """What `prefix` names worked: its next failure is news at once."""
    with _log_lock:
        for kind in [kind for kind in _failures if kind.startswith(prefix)]:
            del _failures[kind]


def _more(left_out: int) -> str:
    return f" - {left_out} more such failures since the last such line" if left_out else ""


def clear() -> None:
    """Forget what was logged and the saved table refused (the tests)."""
    global _bad_table, _state_said, _held_said
    _worked()
    with _log_lock:
        _bad_table = _state_said = _held_said = None


# --- the saved table ------------------------------------------------------------------------------------
_ARRAYS = ("v4_first", "v4_last", "v4_code", "v6_first", "v6_last", "v6_code")


def _save(table: Table, sha256: str | None, path: Path) -> None:
    head = {"format": FORMAT, "date": table.date, "sha256": sha256, "counts": table.counts,
            "codes": list(table.codes), "byteorder": sys.byteorder,
            "arrays": {name: [getattr(table, name).typecode, len(getattr(table, name))] for name in _ARRAYS}}
    with open(path, "wb") as f:
        f.write(json.dumps(head).encode("ascii") + b"\n")
        for name in _ARRAYS:
            getattr(table, name).tofile(f)
        f.flush()
        os.fsync(f.fileno())


_TYPECODES = {name: getattr(Table(), name).typecode for name in _ARRAYS}
_FAMILIES = (("v4_first", "v4_last", "v4_code"), ("v6_first", "v6_last", "v6_code"))


def _read(path: Path) -> tuple[Table, str | None]:
    """The saved table and the SHA-256 of its file; ValueError (or TypeError)
    when it is not one - a damaged head too (N238): each array of its own
    typecode, the three arrays of a family of one length, every code an index
    into `codes`; and, as a downloaded file is checked (the early review's
    S6), what parse() could have made - see _as_parsed."""
    with open(path, "rb") as f:
        head = json.loads(f.readline())
        if not isinstance(head, dict):
            raise ValueError("not a table")
        if head.get("format") != FORMAT or head.get("byteorder") != sys.byteorder:
            raise ValueError("another format")
        table = Table(codes=tuple(head["codes"]), counts=dict(head["counts"]), date=head["date"])
        for name in _ARRAYS:
            typecode, length = head["arrays"][name]
            if typecode != _TYPECODES[name]:
                raise ValueError(f"{name} is not of its typecode")
            data = array(typecode)
            data.fromfile(f, length)
            setattr(table, name, data)
        if f.read(1):
            raise ValueError("more than the table")
    for family in _FAMILIES:
        if len({len(getattr(table, name)) for name in family}) != 1:
            raise ValueError(f"{family[0][:2]}'s arrays differ in length")
        code = getattr(table, family[2])
        if code and max(code) >= len(table.codes):
            raise ValueError(f"{family[2]} names a code that is not in the table")
    _as_parsed(table)
    return table, head.get("sha256")


def _as_parsed(table: Table) -> None:
    """S6: a saved table is one parse() could have made, or ValueError (a
    TypeError for a value of another kind): each code a country's - two
    upper-case letters, not a region - and each once; the counts not below
    zero; the date a day, YYYYMMDD; each family's blocks in order, none
    ending before it starts, none sharing an address with the one before.
    Once a load, O(n)."""
    if len(set(table.codes)) != len(table.codes):
        raise ValueError("a code twice")
    if not all(_CODE.match(code) and code not in NOT_A_COUNTRY for code in table.codes):
        raise ValueError("a code that is not a country's")
    if not all(count >= 0 for count in table.counts.values()):
        raise ValueError("a count below zero")
    if not _DATE.match(table.date):
        raise ValueError("not a date")
    datetime.strptime(table.date, "%Y%m%d")
    for first_name, last_name, _ in _FAMILIES:
        before = -1
        for first, last in zip(getattr(table, first_name), getattr(table, last_name), strict=True):
            if first <= before or last < first:
                raise ValueError(f"{first_name[:2]}'s blocks are out of order")
            before = last


_installed_sha: str | None = None
_loaded_stamp: tuple[int, int] | None = None   # (mtime_ns, size) of the saved table read
_bad_table: tuple | None = None                # P6: the table refused - (its stamp, why, when last said)


def load(now: datetime | None = None) -> bool:
    """Read the saved table into use - when it is not the one read already
    (the import command, or another app sharing the folder, may have written
    it). True when a table is in use. A file that cannot be read leaves the
    table in use, with an error. One that is not a table (P6) is not read
    again until it changes: said again about once a FAILURE_LOG_EVERY when
    `now` is given (the upkeep's runs) - a file that could not be opened is
    tried again at the next run."""
    global _installed_sha, _loaded_stamp, _bad_table
    path = data_dir() / TABLE
    try:
        stat = path.stat()
    except FileNotFoundError:
        return has_data()
    stamp = (stat.st_mtime_ns, stat.st_size)
    if stamp == _loaded_stamp and has_data():
        return True
    if _still_bad(stamp, path, now):
        return has_data()
    try:
        table, sha = _read(path)
    except (OSError, ValueError, KeyError, TypeError, EOFError) as exc:
        name = type(exc).__name__
        if isinstance(exc, OSError):           # held by another program, say: it may be read next time -
            # said at once, then about once a day (FX81)
            say, left_out = _news(f"open:{name}", now or datetime.now(timezone.utc))
            if say:
                log.error("country data: the saved table %s could not be read (%s) - it is not used%s", path,
                          name, _more(left_out))
            return has_data()
        log.error("country data: the saved table %s could not be read (%s) - it is not used", path, name)
        _bad_table = (stamp, name, now)
        return has_data()
    _over("open:")
    countries.install(table)
    _installed_sha, _loaded_stamp = sha, stamp
    return True


def _still_bad(stamp: tuple[int, int], path: Path, now: datetime | None) -> bool:
    """P6: is the saved table at `stamp` the one refused already? Then it is
    not read - and said again when a FAILURE_LOG_EVERY has passed (or it was
    refused with no time: at the start, by the import command)."""
    global _bad_table
    with _log_lock:
        if _bad_table is None or _bad_table[0] != stamp:
            return False
        _, why, said = _bad_table
        if now is None or (said is not None and now - said < FAILURE_LOG_EVERY):
            return True
        _bad_table = (stamp, why, now)
    log.error("country data: the saved table %s is still the one that could not be read (%s) - it is not "
              "used until it changes", path, why)
    return True


def at_start() -> None:
    """The app's start, before requests are served: the saved table into use
    (N236) - a restart must not run without the country check until the first
    upkeep run. Nothing here stops the start: a missing or broken saved table
    leaves no table in use, with what load() says. A value of the switch that
    is neither on nor off is said here, as an error (F6, N436)."""
    unknown = switch_unknown()
    if unknown is not None:
        log.error("country data: SIGN_IN_COUNTRIES is %r, a value the switch does not know - it is "
                  "taken as on: each organisation's own setting applies (off, 0, false or no turns the "
                  "checks off)", unknown)
    try:
        load()
    except Exception:        # deliberate: the start goes on - the log says why
        log.exception("country data: the saved table could not be read at the start - the next upkeep run "
                      "tries again")


def _replace(src: Path, dst: Path) -> None:
    os.replace(src, dst)


def _check(table: Table) -> None:
    """N183: each registry at least MIN_SHARE of the table in use's count."""
    old = countries.current()
    if old is None:
        return
    for registry in REGISTRIES:
        before, now = old.counts.get(registry, 0), table.counts.get(registry, 0)
        if now < before * MIN_SHARE:
            raise Refused(f"the new file has {now} lines of {registry}, under {MIN_SHARE:.0%} of the "
                          f"{before} of the table in use")


def install_lines(lines, sha256: str | None) -> Table:
    """Parse, check, write beside the old one, swap - then use (N183). Refused
    (or ParseError, OSError) when it may not: the table in use stays."""
    global _installed_sha, _loaded_stamp
    table = parse(lines)
    _check(table)
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    new = folder / NEW.format(pid=os.getpid())
    _save(table, sha256, new)
    _replace(new, folder / TABLE)
    stat = (folder / TABLE).stat()
    countries.install(table)
    _installed_sha, _loaded_stamp = sha256, (stat.st_mtime_ns, stat.st_size)
    return table


# --- the download -------------------------------------------------------------------------------------------
def _why(exc: BaseException) -> str:
    """What went wrong, for the operator."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code} {exc.reason}"
    if isinstance(exc, urllib.error.URLError):
        return f"{type(exc).__name__}: {exc.reason}"
    return f"{type(exc).__name__}: {exc}"


def _deadline() -> fetch.Deadline:
    return fetch.Deadline(DEADLINE_S, TIMEOUT_S, _clock, f"{DEADLINE_S // 60} minutes")


def _published_sha() -> str:
    with _OPENER.open(fetch.Request(SHA_URL, _deadline(), _HEADERS), timeout=TIMEOUT_S) as resp:
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        body = resp.read(MAX_SHA_BYTES + 1)
    found = _SHA.match(body.decode("ascii", "replace").strip()) if len(body) <= MAX_SHA_BYTES else None
    if found is None:
        raise ValueError("not a SHA-256")
    return found.group(1).lower()


def _download(path: Path) -> str:
    """The file into `path`; its SHA-256. ValueError past MAX_BYTES,
    TimeoutError past DEADLINE_S - every read waits only the time left."""
    deadline = _deadline()
    digest, size = hashlib.sha256(), 0
    req = fetch.Request(URL, deadline, _HEADERS)
    with _OPENER.open(req, timeout=TIMEOUT_S) as resp, open(path, "wb") as out:
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        while chunk := resp.read(CHUNK):
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError(f"larger than {MAX_BYTES >> 20} MB")
            deadline.check()                     # an answer that is not the socket's too
            digest.update(chunk)
            out.write(chunk)
    return digest.hexdigest()


def refresh(now: datetime) -> bool:
    """Steps 1-5 above; True when the table in use is the published one (or
    the download is off), False when something failed - logged."""
    if not downloading():
        return True
    try:
        published = _published_sha()
    except _UNREACHABLE as exc:
        _failed("checksum", now, f"the published SHA-256 could not be fetched ({_why(exc)})")
        return False
    if published == _installed_sha:
        _worked()
        return True
    folder = data_dir()
    part = folder / PART.format(pid=os.getpid())
    try:
        folder.mkdir(parents=True, exist_ok=True)
        try:
            got = _download(part)
        except _UNREACHABLE as exc:
            _failed("download", now, f"the download failed ({_why(exc)})")
            return False
        if got != published:
            _failed("sha256", now, "the download is not the published file (its SHA-256 differs)")
            return False
        try:
            with open(part, "rb") as f:
                table = install_lines(f, published)
        except ParseError as exc:
            _failed("parse", now, f"the new file could not be read ({exc})")
            return False
        except Refused as exc:
            _failed("refused", now, str(exc))
            return False
        except OSError as exc:
            _failed("write", now, f"the new table could not be saved ({_why(exc)})")
            return False
    finally:
        part.unlink(missing_ok=True)
    _worked()
    log.info("country data: the registries' file of %s is in use (%d blocks)", table.date, len(table))
    return True


_next: datetime | None = None          # when the daily step is due again (None: at the first run)
_running = threading.Lock()
_began: datetime | None = None         # N440: when the last daily step began (read while it runs)
_held_said: datetime | None = None     # N440: when that step's held line was last said


def _clear_leftovers(now: datetime) -> None:
    """A download or a new table that a stopped process left in the folder
    (N237): removed once it is older than a day - no live writer takes that
    long (DEADLINE_S)."""
    try:
        found = [p for p in data_dir().iterdir() if LEFTOVER.match(p.name)]
    except OSError:
        return                                 # no folder yet: nothing left over
    for path in found:
        try:
            if now.timestamp() - path.stat().st_mtime > DAY.total_seconds():
                path.unlink()
        except OSError:
            pass                               # gone meanwhile, or held: the next day tries again


def due(now: datetime) -> bool:
    return _next is None or now >= _next


def daily(now: datetime) -> bool:
    """The daily step: read what another writer saved (the import command, the
    other app sharing the folder - and, at the first run, what this process
    saved before it stopped), refresh, say the state (N184). Due again a day
    later - RETRY later when the refresh failed."""
    global _next
    load()
    _clear_leftovers(now)
    done = refresh(now)
    _say_state(now)
    _next = now + (DAY if done else RETRY)
    return done


def _start_thread(target) -> None:
    threading.Thread(target=target, name="country-data", daemon=True).start()


def _held(now: datetime) -> bool:
    """N440: has the daily step running in its thread been on past HELD (its
    download held, say - a name lookup has no time limit: N416's residual)?
    Said at once, then about once a FAILURE_LOG_EVERY while it lasts."""
    global _held_said
    with _log_lock:
        began = _began
        if began is None or now - began < HELD:
            return False
        if _held_said is not None and now - _held_said < FAILURE_LOG_EVERY:
            return True
        _held_said = now
    log.error("country data: the daily step started at %s UTC has not ended - its download may be held (a "
              "name lookup has no time limit); no other daily step starts until it ends or the app restarts",
              began.strftime("%Y-%m-%d %H:%M"))
    return True


def upkeep_step(now: datetime) -> bool:
    """The upkeep's step, at every run: the saved table read when another
    writer changed it (the import command, the other app); daily when it is
    due - in a thread of its own while the download is on (a 55 MB download
    must not hold the upkeep's other steps), here when it is off. False when
    not due, or when the last one still runs - held past HELD, that is said
    here with the data's state, which the held step cannot say (N440). A
    thread that cannot be started lets the lock go, said as an error (FX53):
    the next run starts the step again."""
    global _began, _held_said
    load(now)                                 # a table imported or saved meanwhile: in use within a run
    if not due(now):
        return False
    if not downloading():
        daily(now)
        return True
    if not _running.acquire(blocking=False):
        if _held(now):
            _say_state(now)
        return False
    with _log_lock:
        _began, _held_said = now, None         # a new step: its hold is news at once

    def run():
        global _next
        try:
            daily(now)
        except Exception:        # deliberate: a bug must not end silently - the log says why
            log.exception("country data: the daily step failed")
            _next = now + RETRY
        finally:
            _running.release()

    try:
        _start_thread(run)
    except Exception as exc:  # deliberate: a step whose thread cannot start must not keep the lock (FX53)
        with _log_lock:
            _began = None
        _running.release()
        say, left_out = _news("start", now)    # it comes back at every run: once a day (FX81)
        if say:
            log.error("country data: the daily step could not be started (%s) - the next upkeep run tries "
                      "again%s", type(exc).__name__, _more(left_out))
        return False
    _over("start")
    return True


# --- the import command ------------------------------------------------------------------------------------
_FILES = re.compile(r"(nro-delegated-stats|delegated-[a-z]+-extended)[^.]*\Z")


def _files(paths: list[str]) -> list[Path]:
    """The files of `paths` - a folder gives its registry files (not their
    .md5 / .sha256 / .asc)."""
    found = []
    for name in paths:
        path = Path(name)
        if path.is_dir():
            found += sorted(p for p in path.iterdir() if p.is_file() and _FILES.match(p.name))
        else:
            found.append(path)
    return found


def import_files(paths: list[str]) -> tuple[bool, str]:
    """The operator's drop-in: the combined file or the five registries' own,
    with the download's checks. (done, what to say)."""
    files = _files(paths)
    if not files:
        return False, "no registry file found"
    sha = None
    try:
        if len(files) == 1:
            with open(files[0], "rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
    except OSError as exc:
        return False, f"not imported: {_why(exc)}"
    load()                                     # the table in use: what the 80 % check compares with

    def lines():
        for path in files:
            with open(path, "rb") as f:
                yield from f
    try:
        table = install_lines(lines(), sha)
    except (ParseError, Refused) as exc:
        return False, f"not imported: {exc} - the table in use stays"
    except OSError as exc:
        return False, f"not imported: {_why(exc)} - the table in use stays"
    return True, (f"imported {', '.join(p.name for p in files)}: the registries' file of {table.date}, "
                  f"{len(table)} blocks, in {data_dir()}")
