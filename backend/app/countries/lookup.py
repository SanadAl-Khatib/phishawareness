"""The second source: an outside lookup service, asked which country a network
is USED in (Phase 7b, step 3b: N201-N204, N208, N211, N254 onward; twin of
the other app's app/countries/lookup.py - the same text byte for byte: what
differs between the apps - the settings, the tables, the database session -
comes through _here.py).

The one provider is IPinfo Lite (PROVIDER "ipinfo", the user's pick of 14 Nov
2026): a free account's token, no daily limit of its own. Its terms ask for
CREDIT, with a link to CREDIT_URL, wherever its answers are shown.

What leaves the server (N203): only the first address of the network that
sessions.ip_prefix gives (the /24 of an IPv4 address, the /48 of an IPv6
one), in one HTTPS GET to the fixed host of API; the token in the
Authorization header, never in the address. The opener is fetch.py's: the
system's certificate authorities, no redirects, TIMEOUT_S per socket
operation, DEADLINE_S for the whole question - every read held to the time
left (the early review's S3) -, MAX_BODY at most. The provider also sees this
server's own address and the time.

Who may be asked about (N201): this module refuses a special address itself -
a network whose first address is not a global one (country_of's PRIVATE
ranges are all among them; a loopback given a country by DEV_LOOPBACK_COUNTRY
too) - and never sends it. Whether the organisation ticked the box and whether the
registries' files call the network inside are the CALLERS' questions (steps
4, 5 and 7); so is N207's rule: never wait for an answer while holding a
database write lock. The workers open their own short sessions.

The answer, parsed strictly: a two-letter upper-case code is a country; the
provider's own "no country" (a bogon or an anycast address, without a code)
is NO_COUNTRY - remembered as such; anything else is no answer (None).

Remembered for a day (N204): in this app's table (network_countries /
portal_network_countries), with a small in-process copy in front of it. An
answer younger than FRESH answers without a question; an older one is not
used. The upkeep job deletes the rows after 7 days.

No answer (N208): a timeout, a network or HTTPS error, an HTTP error, a
refused token, the provider's limit, an answer that does not parse, the daily
cap, one account's daily questions (ACCOUNT_DAILY_MAX, counted in this
process: networks are many - the early review's S4), the breaker, no service
set up, too many questions waiting. The breaker:
after BREAKER_AFTER failures in a row no question is sent for BREAKER_FOR.
Each kind is logged at once, then about once a FAILURE_LOG_EVERY while it
lasts, with how many were left out (as refresh.py does); a good answer clears
them. A line says what went wrong - never the network, never the token.

The days' counts: one row per day (UTC) in this app's table - how many
questions were sent (`asked`) and how many could not be asked (`not_asked`),
each an UPDATE that adds to it, right across processes and restarts. A
question takes its place under COUNTRY_LOOKUP_DAILY_MAX there before it is
sent. The upkeep job deletes the rows after 90 days. `not_asked` counts by
the ASKER, not by the question (FX125, N636): a question that brings no
answer - refused unsent, or sent and failed - counts once for each of its
askers that did not say it is counted elsewhere (`counted`: FX76, FX121) -
the one that started it and each one that joined it.

What callers have:
- available(): a known provider AND a token on this server;
- remembered(network): the fresh answer, if there is one (None otherwise);
- ask(network, then=None, account=None, counted=False): in the background -
  at most one question in flight per network; `then(answer)` is called once,
  in a worker's thread (never the caller's, which may hold a lock), with the
  answer or None; `account`: whose question it is - a new question counts on
  it (joining one in flight, or a remembered answer, costs nothing); when
  none goes out, its false answer says why (NotAsked);
- wait(network, seconds, account=None, counted=False): ask, and wait at most that long -
  None at once when nothing may be asked, the breaker is open, today's cap
  or the account's is reached or every worker is busy (the question still
  goes, in the background);
- state(): the provider's name, its credit line, when the last answer came,
  today's and yesterday's counts - for the setting page and the daily summary.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.countries import fetch
from app.countries._here import log, session, settings, tables

PROVIDER = "ipinfo"                    # COUNTRY_LOOKUP's one accepted name
NAME = "IPinfo Lite"
CREDIT = "IP address data is powered by IPinfo"
CREDIT_URL = "https://ipinfo.io"
API = "https://api.ipinfo.io/lite/"
TIMEOUT_S = 3                          # per socket operation
DEADLINE_S = 5                         # the whole question, every read held to the time left (S3)
MAX_BODY = 4096                        # an answer is ~250 bytes
CHUNK = 1024
FRESH = timedelta(hours=24)            # an answer younger than this is used (N204)
BREAKER_AFTER = 3                      # failures in a row ...
BREAKER_FOR = timedelta(minutes=5)     # ... and no question is sent for this long (N208)
FAILURE_LOG_EVERY = timedelta(days=1)
WORKERS = 4                            # questions sent at once
MAX_WAITING = 64                       # questions in flight at most (sent or queued)
MEMORY = 10_000                        # networks in the in-process copy at most
ACCOUNT_DAILY_MAX = 50                 # new questions one account may cause a day, in this process (S4)
ACCOUNTS = 10_000                      # accounts counted at most (the one counted longest ago goes first)
DAILY_REFUSALS = ("cap", "account")    # refusals that hold to the next UTC day: asked again only then (FX76)
NO_COUNTRY = "none"                    # the provider's own "no country"
_CODE = re.compile(r"[A-Z]{2}\Z")
_POOL = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="country-lookup")
_clock = time.monotonic


# the system CAs, hostname checked; no redirects; proxies from the environment as usual; the deadline
_OPENER = fetch.opener()


class _Unreadable(ValueError):
    """The answer is not one this module reads (the reason names no value)."""


class _Status(ValueError):
    """An answer that is not 200 and not an HTTP error."""

    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- is there a service --------------------------------------------------------------------------------
_said_unknown = False


def available() -> bool:
    """Is a lookup service set up on this server - the one known provider AND
    its token? Any other name is no service (said once)."""
    global _said_unknown
    name = settings.COUNTRY_LOOKUP.strip().lower()
    if not name:
        return False
    if name != PROVIDER:
        if not _said_unknown:
            _said_unknown = True
            log.error("country lookup: COUNTRY_LOOKUP names a provider this app does not know (only %r) - "
                      "there is no lookup service", PROVIDER)
        return False
    return bool(settings.COUNTRY_LOOKUP_KEY.strip())


# --- which network, and may it be asked about ----------------------------------------------------------
def network_of(network) -> str | None:
    """The network as sessions.ip_prefix gives it (the /24, the /48) for an
    address or a network inside one; None for anything else."""
    try:
        net = ipaddress.ip_network(str(network).strip(), strict=False)
    except ValueError:
        return None
    mapped = getattr(net.network_address, "ipv4_mapped", None)
    if mapped is not None:                          # ::ffff:a.b.c.d is the IPv4 address
        net = ipaddress.ip_network(f"{mapped}/{max(net.prefixlen - 96, 0)}", strict=False)
    bits = 24 if net.version == 4 else 48
    if net.prefixlen < bits:                        # a wider block is not one network
        return None
    return str(net.supernet(new_prefix=bits)) if net.prefixlen > bits else str(net)


def _special(net: str) -> bool:
    """N201 / N182: never sent - every network whose first address is not a
    global one: country_of's PRIVATE ranges (private, loopback, link-local,
    IPv6 unique-local, carrier NAT - the test checks each), documentation,
    benchmarking, reserved, multicast."""
    first = ipaddress.ip_network(net).network_address
    return not first.is_global or first.is_multicast


# --- failures: at once, then about once a day ----------------------------------------------------------
_KINDS = {
    "no_service": "no lookup service is set up on this server (COUNTRY_LOOKUP and its key)",
    "timeout": "the service did not answer in time{why}",
    "network": "the service could not be reached{why}",
    "token": "the service refused the token{why}",
    "limit": "the service's limit is reached{why}",
    "http": "the service answered with an error{why}",
    "answer": "the service's answer could not be read{why}",
    "cap": "today's questions (COUNTRY_LOOKUP_DAILY_MAX) are all used",
    "account": "one account's questions today (ACCOUNT_DAILY_MAX) are all used",
    "breaker": "questions failed several times in a row - none is sent for a few minutes",
    "busy": "too many questions are waiting",
    "database": "a count or an answer could not be read or written{why}",
    "bug": "a question failed unexpectedly{why}",
}
_log_lock = threading.Lock()
_failures: dict[str, list] = {}       # the kind -> [when last logged, how many since]


def _scrub(text: str, net: str | None = None) -> str:
    """Never the token, never the network or the address asked."""
    key = settings.COUNTRY_LOOKUP_KEY.strip()
    if key:
        text = text.replace(key, "<the token>")
    if net:                                     # the network's text begins with its first address
        text = text.replace(str(ipaddress.ip_network(net).network_address), "<the address>")
    return text


def _failed(kind: str, now: datetime, why: str = "", net: str | None = None) -> None:
    with _log_lock:
        seen = _failures.get(kind)
        if seen is not None and now - seen[0] < FAILURE_LOG_EVERY:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _failures[kind] = [now, 0]
    more = f" - {left_out} more such failures since the last such line" if left_out else ""
    what = _scrub(_KINDS[kind].format(why=f" ({why})" if why else ""), net)
    then = ("the answers are still used" if kind == "database"
            else "the registries' files decide alone")
    say = log.error if kind in ("bug", "database") else log.warning
    say("country lookup: %s - %s%s", what, then, more)


def _worked() -> None:
    with _log_lock:
        _failures.clear()


def _why(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, urllib.error.URLError):
        return f"{type(exc).__name__}: {exc.reason}"
    return f"{type(exc).__name__}: {exc}"


def _kind(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return {401: "token", 403: "token", 429: "limit"}.get(exc.code, "http")
    if isinstance(exc, _Status):
        return "http"
    reason = getattr(exc, "reason", None) if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(reason, TimeoutError):
        return "timeout"
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return "network"
    return "answer"                                   # a ValueError: not an answer this module reads


_UNREACHABLE = (OSError, http.client.HTTPException, ValueError)


# --- the breaker ---------------------------------------------------------------------------------------
_lock = threading.Lock()              # the breaker, the cap's day, the copy and the questions in flight
_in_row = 0
_open_until: datetime | None = None
_capped_on: date | None = None


def _broke(now: datetime) -> None:
    global _in_row, _open_until
    with _lock:
        _in_row += 1
        opened = _in_row >= BREAKER_AFTER
        if opened:
            _open_until = now + BREAKER_FOR
    if opened:
        _failed("breaker", now)


def _held() -> None:
    global _in_row, _open_until
    with _lock:
        _in_row, _open_until = 0, None


# --- the question --------------------------------------------------------------------------------------
def _ask(first: str) -> bytes:
    """One GET for `first`; the answer's body. ValueError past MAX_BODY,
    TimeoutError past DEADLINE_S - every read waits only the time left."""
    deadline = fetch.Deadline(DEADLINE_S, TIMEOUT_S, _clock, f"{DEADLINE_S} s")
    req = fetch.Request(API + first, deadline, {
        "Authorization": "Bearer " + settings.COUNTRY_LOOKUP_KEY.strip(),
        "Accept": "application/json", "User-Agent": "PhishAwareness-country-lookup"})
    body = b""
    with _OPENER.open(req, timeout=TIMEOUT_S) as resp:
        if resp.status != 200:
            raise _Status(resp.status)
        while chunk := resp.read(CHUNK):
            body += chunk
            if len(body) > MAX_BODY:
                raise _Unreadable(f"larger than {MAX_BODY} bytes")
            deadline.check()                            # an answer that is not the socket's too
    return body


def _parse(body: bytes, first: str) -> str:
    """A country's code, or NO_COUNTRY; _Unreadable for anything else."""
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError:
        raise _Unreadable("not JSON") from None
    if not isinstance(data, dict):
        raise _Unreadable("not an object")
    try:
        ip = data.get("ip")
        same = isinstance(ip, str) and ipaddress.ip_address(ip) == ipaddress.ip_address(first)
    except ValueError:
        same = False
    if not same:
        raise _Unreadable("not the address asked")
    code = data.get("country_code")
    if code is None:
        if data.get("bogon") is True or data.get("anycast") is True:
            return NO_COUNTRY
        raise _Unreadable("no country code")
    if isinstance(code, str) and _CODE.match(code):
        return code
    raise _Unreadable("not a country code")


# --- the remembered answers ----------------------------------------------------------------------------
_memory: dict[str, tuple[str, datetime]] = {}     # network -> (answer, answered_at)


def _keep(net: str, answer: str, at: datetime) -> None:
    with _lock:
        if len(_memory) >= MEMORY:
            for old in [n for n, (_, when) in _memory.items() if _now() - when >= FRESH]:
                del _memory[old]
            if len(_memory) >= MEMORY:
                _memory.clear()
        _memory[net] = (answer, at)


def _in_memory(net: str, now: datetime) -> str | None:
    with _lock:
        hit = _memory.get(net)
        if hit is not None and now - hit[1] >= FRESH:
            del _memory[net]
            hit = None
    return hit[0] if hit is not None else None


def _utc(at: datetime) -> datetime:
    return at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)


def _from_table(net: str, now: datetime, db=None) -> str | None:
    """The table's fresh answer (another process's, or one from before a
    restart) - into the copy."""
    answers, _ = tables()
    s = db if db is not None else session()
    try:
        row = s.execute(select(answers.country, answers.answered_at).where(answers.network == net)).first()
    finally:
        if db is None:
            s.close()
    if row is None or now - _utc(row.answered_at) >= FRESH:
        return None
    answer = row.country or NO_COUNTRY
    _keep(net, answer, _utc(row.answered_at))
    return answer


def remembered(network, *, now: datetime | None = None, db=None) -> str | None:
    """The fresh answer for `network` (a code or NO_COUNTRY); None when there
    is none (or the table cannot be read - logged). `db`: the caller's own
    session, so a request asks the pool for no second connection."""
    net = network_of(network)
    if net is None:
        return None
    now = now or _now()
    hit = _in_memory(net, now)
    if hit is not None:
        return hit
    try:
        return _from_table(net, now, db)
    except SQLAlchemyError as exc:
        _failed("database", now, type(exc).__name__)
        return None


def _remember(net: str, answer: str, now: datetime) -> None:
    answers, _ = tables()
    country = None if answer == NO_COUNTRY else answer
    change = (update(answers).where(answers.network == net).values(country=country, answered_at=now)
              .execution_options(synchronize_session=False))
    try:
        with session() as s:
            if s.execute(change).rowcount == 0:
                s.add(answers(network=net, country=country, answered_at=now))
            try:
                s.commit()
            except IntegrityError:                      # another process wrote it meanwhile
                s.rollback()
                s.execute(change)
                s.commit()
    except SQLAlchemyError as exc:
        _failed("database", now, type(exc).__name__)


# --- the days' counts ----------------------------------------------------------------------------------
def _reserve(day: date) -> bool:
    """One question of `day`'s cap, taken before it is sent: False when the
    cap is reached. SQLAlchemyError when the database cannot count. Decided
    by the count, not by the row (the database review's D1): on Postgres,
    under READ COMMITTED, a day another process began after the UPDATE found
    none is seen by the read - below the cap, a place is taken in it."""
    _, days = tables()
    cap = settings.COUNTRY_LOOKUP_DAILY_MAX
    take = (update(days).where(days.day == day, days.asked < cap).values(asked=days.asked + 1)
            .execution_options(synchronize_session=False))
    for _ in range(2):
        with session() as s:
            if s.execute(take).rowcount == 1:
                s.commit()
                return True
            asked = s.execute(select(days.asked).where(days.day == day)).scalar()
            if asked is not None or cap < 1:
                s.rollback()
                if asked is not None and asked < cap:
                    continue                            # begun by another process meanwhile: the UPDATE again
                return False
            s.add(days(day=day, asked=1, not_asked=0))
            try:
                s.commit()
                return True
            except IntegrityError:                      # another process began the day meanwhile
                s.rollback()
    return False


def _not_asked(day: date, n: int = 1) -> None:
    """`n` askers whose question could not be asked, on `day` (N636)."""
    _, days = tables()
    add = (update(days).where(days.day == day).values(not_asked=days.not_asked + n)
           .execution_options(synchronize_session=False))
    try:
        with session() as s:
            if s.execute(add).rowcount == 0:
                s.add(days(day=day, asked=0, not_asked=n))
            try:
                s.commit()
            except IntegrityError:                      # another process began the day meanwhile
                s.rollback()
                s.execute(add)
                s.commit()
    except SQLAlchemyError as exc:
        _failed("database", _now(), type(exc).__name__)


# --- one question, in a worker -------------------------------------------------------------------------
class _Question:
    """A question in flight: its waiters wait on `done`; `then` are called
    once it is; `counting`: how many of its askers count it as not asked
    when it brings no answer (N636)."""
    __slots__ = ("answer", "done", "then", "counting")

    def __init__(self, counting: int = 0):
        self.answer, self.done, self.then, self.counting = None, threading.Event(), [], counting


_in_flight: dict[str, _Question] = {}
_by_account: dict[str, tuple[date, int]] = {}      # account -> (the day, its new questions that day)


def _spend(account: str, day: date) -> bool:
    """One of `account`'s questions of `day` (under _lock): False once its
    ACCOUNT_DAILY_MAX are used. At most ACCOUNTS accounts are counted, in a
    line by last use - a question or a refusal moves its account to the end:
    past ACCOUNTS, the one counted longest ago goes (another day's first),
    never every account's at once, so no cap restarts mid-day (FX10,
    N431). Bounded memory, O(1)."""
    seen = _by_account.pop(account, None)
    used = seen[1] if seen is not None and seen[0] == day else 0
    if len(_by_account) >= ACCOUNTS:
        del _by_account[next(iter(_by_account))]
    spent = used < ACCOUNT_DAILY_MAX
    _by_account[account] = (day, used + 1 if spent else used)
    return spent


def _question(net: str) -> str | None:
    """The answer about `net` - a code or NO_COUNTRY - or None: no answer,
    which its askers count (_leave)."""
    global _capped_on
    now = _now()
    try:
        hit = _from_table(net, now)
        if hit is not None:
            return hit
        if not _reserve(now.date()):
            with _lock:
                _capped_on = now.date()
            _failed("cap", now)
            return None
    except SQLAlchemyError as exc:
        _failed("database", now, type(exc).__name__)
        return None
    first = str(ipaddress.ip_network(net).network_address)
    try:
        answer = _parse(_ask(first), first)
    except _UNREACHABLE as exc:
        _failed(_kind(exc), now, _why(exc), net)
        _broke(now)
        return None
    _held()
    _worked()
    _keep(net, answer, now)
    _remember(net, answer, now)
    return answer


def _call(then, answer) -> None:
    try:
        then(answer)
    except Exception:        # deliberate: a caller's callback must not end the worker silently
        log.exception("country lookup: a caller's callback failed")


def _leave(net: str, q: _Question, day: date, answer) -> None:
    """The question leaves the questions in flight. No answer: counted as
    not asked by its askers (N636) - in two steps: the askers so far, before
    it leaves, so whatever waits for it or is called back finds the count
    written; then, where it leaves, any asker that joined while that was
    written - each either counted with it or starting anew, never lost.
    Nothing is written for an answer, or when every asker counts elsewhere."""
    counted = 0
    try:
        if answer is None:
            with _lock:
                counted = q.counting
            if counted:
                _not_asked(day, counted)
    finally:
        with _lock:
            _in_flight.pop(net, None)
            late = q.counting - counted if answer is None else 0
    if late:
        _not_asked(day, late)


def _run(net: str, q: _Question) -> None:
    answer, day = None, _now().date()
    try:
        answer = _question(net)
    except Exception as exc:  # deliberate: a bug must not vanish in the worker - said, without the network
        now = _now()          # and, as every other failure, no answer and one for the breaker (FX20, N437)
        _failed("bug", now, _why(exc), net)
        _broke(now)
    finally:
        q.answer = answer
        try:
            _leave(net, q, day, answer)
        finally:
            q.done.set()
            for then in q.then:
                _call(then, answer)


def _refusal(now: datetime) -> str | None:
    """Why no question may be sent now (under _lock)."""
    if _open_until is not None and now < _open_until:
        return "breaker"
    if _capped_on == now.date():
        return "cap"
    if len(_in_flight) >= MAX_WAITING:
        return "busy"
    return None


def _start(net: str | None, then, account: str | None = None,
           counted: bool = False) -> tuple[_Question | None, str | None, str | None]:
    """(the question in flight, None, None) - or (None, the answer at once -
    a remembered one -, None), or (None, None, why none went out: "nothing"
    to ask, "no_service", or the refusal - "breaker", "cap", "busy",
    "account"). A NEW question counts on `account` (S4). Unless `counted`
    (FX76, FX121), this asker counts as not asked once if no answer comes: a
    refusal at once; a question it starts or joins when it brings none
    (_leave - N636)."""
    if net is None or _special(net):
        return None, None, "nothing"
    now = _now()
    if not available():
        _failed("no_service", now)
        return None, None, "no_service"
    hit = _in_memory(net, now)
    if hit is not None:
        return None, hit, None
    with _lock:
        q = _in_flight.get(net)
        if q is not None:
            if then is not None:
                q.then.append(then)
            if not counted:
                q.counting += 1
            return q, None, None
        refusal = _refusal(now)
        if refusal is None and account is not None and not _spend(account, now.date()):
            refusal = "account"
        if refusal is None:
            q = _in_flight[net] = _Question(0 if counted else 1)
            if then is not None:
                q.then.append(then)
    if refusal is not None:
        _failed(refusal, now)
        if not counted:
            _POOL.submit(_not_asked, now.date())
        return None, None, refusal
    _POOL.submit(_run, net, q)
    return q, None, None


class NotAsked(str):
    """ask's answer when no question went out: false - so `if not ask(...)`
    reads as it always did - and its text says why (FX76)."""

    def __bool__(self) -> bool:
        return False


def ask(network, then=None, *, account: str | None = None, counted: bool = False) -> bool | NotAsked:
    """Ask in the background (see the module's text). `then(answer)`, when
    given, is called once in a worker's thread: a code, NO_COUNTRY, or None.
    `account`: whose question it is (S4). True when a question is in flight
    or its answer known now; a NotAsked - false - when none went out:
    refused (the breaker, the cap, too many waiting, the account's quota), no
    service, nothing to ask: the caller may ask again later (the
    silent-failure review's F3, N433). Its text says why: "nothing",
    "no_service", "breaker" or "busy" (either may pass in BREAKER_FOR), "cap"
    or "account" (DAILY_REFUSALS: neither frees before the next UTC day -
    FX76, N620). `counted`: no answer to this asker is counted here -
    neither a refusal now nor the question it starts or joins bringing none
    (N636): it is counted elsewhere, or is no sign-in's - the caller's
    (session, network) pair was refused earlier this UTC day (N620), a
    sign-in's password or code step asks, whose late ask counts (FX121), or
    the setting page's save asks (FX125)."""
    q, answer, why = _start(network_of(network), then, account, counted)
    if q is None and then is not None:
        _POOL.submit(_call, then, answer)
    return True if q is not None or answer is not None else NotAsked(why)


def wait(network, seconds: float, *, account: str | None = None, counted: bool = False) -> str | None:
    """Ask and wait at most `seconds`: a code, NO_COUNTRY, or None (no answer
    in time - the question goes on in the background). `account`: whose
    question it is (S4); `counted`: as ask's."""
    net = network_of(network)
    with _lock:
        queued = net is not None and net not in _in_flight and len(_in_flight) >= WORKERS
    q, answer, _ = _start(net, None, account, counted)
    if q is None:
        return answer
    if queued:                                          # behind every worker: nobody waits (N207)
        return None
    q.done.wait(seconds)
    return q.answer                                     # None until the worker has set it


# --- the state, for the setting page and the daily summary ---------------------------------------------
@dataclass(frozen=True)
class State:
    provider: str | None          # NAME when a service is set up, else None
    credit: str
    credit_url: str
    last_answer: datetime | None  # when the last answer came (any process)
    asked_today: int
    not_asked_today: int
    not_asked_yesterday: int


def state(*, now: datetime | None = None, db=None) -> State:
    """The service's state (days in UTC). SQLAlchemyError when the database
    cannot be read - the caller's request fails as any read would."""
    now = now or _now()
    answers, days = tables()
    s = db if db is not None else session()
    try:
        last = s.execute(select(func.max(answers.answered_at))).scalar()
        counts = {row.day: row for row in s.execute(
            select(days.day, days.asked, days.not_asked)
            .where(days.day.in_([now.date(), now.date() - timedelta(days=1)])))}
    finally:
        if db is None:
            s.close()
    today, yesterday = counts.get(now.date()), counts.get(now.date() - timedelta(days=1))
    return State(provider=NAME if available() else None, credit=CREDIT, credit_url=CREDIT_URL,
                 last_answer=_utc(last) if last is not None else None,
                 asked_today=today.asked if today else 0, not_asked_today=today.not_asked if today else 0,
                 not_asked_yesterday=yesterday.not_asked if yesterday else 0)


def clear() -> None:
    """Forget the copy, the breaker, the cap's day and the failures logged
    (the tests). Questions in flight finish on their own."""
    global _in_row, _open_until, _capped_on, _said_unknown
    with _lock:
        _memory.clear()
        _by_account.clear()
        _in_row, _open_until, _capped_on = 0, None, None
    _said_unknown = False
    _worked()
