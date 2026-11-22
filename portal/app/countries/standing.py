"""Where a network stands against an organisation's trusted countries, by both
sources (Phase 7b, N205; twin of the other app's app/countries/standing.py).

stand() takes plain values - is the mode on, the trusted codes, the network,
is the second source ticked, is a lookup service available, and the lookup's
answer when the caller has one - and gives back a Standing:
- `files`: the registries' answer (country_of: a code, PRIVATE, UNKNOWN, or
  None for nothing to compare);
- `second`: the lookup's answer when the box is ticked and the caller has one
  (a code, or lookup.NO_COUNTRY), else None. Only networks the files put
  inside by a country's code are ever asked about (N201); an answer the
  caller has for another network (remembered from another organisation's
  question) still adds its country to `outside`;
- `where`: INSIDE, OUTSIDE or SKIPPED. Inside only when both sources put it
  inside; outside when either puts it outside; the files alone when there is
  no second answer, or when it is NO_COUNTRY (the service has no opinion);
  SKIPPED when there is a network and no country data (N184);
- `outside`: the countries that were outside - each source's answer that is
  not in the list (a code, or UNKNOWN), one or two (N212);
- `ask`: should the service be asked - it is available, the box is ticked and
  the files put the network inside by a country's code (a private network, an
  unknown one and one the files already put outside are never sent).
An Off setting, or no address at all (N34), is INSIDE with nothing to ask.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.countries import PRIVATE, country_of
from app.countries.lookup import NO_COUNTRY

INSIDE, OUTSIDE, SKIPPED = "inside", "outside", "skipped"


@dataclass(frozen=True)
class Standing:
    where: str
    files: str | None = None
    second: str | None = None
    outside: tuple[str, ...] = ()
    ask: bool = False


def stand(on: bool, codes, network: str | None, *, second_source: bool = False,
          available: bool = False, answer: str | None = None, table=None) -> Standing:
    """See the module's text. `table`: the country table in use unless given."""
    if not on or not network:
        return Standing(INSIDE)
    files = country_of(network, table)
    if files == PRIVATE:
        return Standing(INSIDE, files)
    if files is None:                         # a network, and no table: nothing to compare with
        return Standing(SKIPPED)
    second = answer if second_source else None
    if files not in codes:                    # a country not listed, or UNKNOWN: never sent
        outside = (files,)
        if second is not None and second != NO_COUNTRY and second not in codes and second != files:
            outside += (second,)              # an answer remembered from another organisation's question
        return Standing(OUTSIDE, files, second, outside)
    ask = bool(second_source and available)
    if second is None or second == NO_COUNTRY or second in codes:
        return Standing(INSIDE, files, second, ask=ask)
    return Standing(OUTSIDE, files, second, (second,), ask)
