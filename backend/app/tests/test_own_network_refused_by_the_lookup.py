"""FX33 (Phase 7b review: the browser check's D3 = BD3; the manager's N502;
design call N515): a save refused because the LOOKUP SERVICE places the
saver's own network outside the new list says so - a code of its own,
`own_network_outside_lookup`, the service's answer (`second`, a code) and its
name (`second_name`, as "Your address now" has them), and a sentence that
names the service and that country. Before, it answered the registry files'
code and sentence ("Your own address now is outside the countries you chose
...") while the page above showed the files' "Your address now: Jordan (JO)"
with Jordan chosen - the administrator could not see why. The files' own
refusal keeps its code and its sentence, with no answer of the service. A
fake provider replaces the opener; nothing is sent outside."""
from __future__ import annotations

import pytest

from app.api.manage import sign_in_countries as route
from app.main import app
from app.tests import test_sign_in_countries as page
from app.tests import test_sign_in_countries_lookup as lookup_tests
from app.tests.test_sign_in_countries import ALERT, DE, FR, Browser, _refused_and_code_kept

clock, org, table = page.clock, page.org, page.table        # its fixtures
provider = lookup_tests.provider                            # a fake lookup service
BLOCK, TICKED = lookup_tests.BLOCK, lookup_tests.TICKED


def _said(country):
    return (f"The lookup service (IPinfo Lite) places your own address now in {country}, outside the "
            f"countries you chose: this setting would stop you too. Add {country}, or save it from inside "
            "one of them. Nothing was saved.")


@pytest.mark.parametrize("setting", [ALERT, BLOCK])
def test_the_services_outside_answer_says_the_service_and_its_country(org, table, provider, setting):
    provider.country = "US"
    boss = Browser(org["boss"], FR)
    code = _refused_and_code_kept(boss, org["tid"], "own_network_outside_lookup", **setting, **TICKED)
    r = boss.put(org["tid"], code=code, **setting, **TICKED)            # the code was not used: again
    assert (r.status_code, r.json()) == (409, {
        "detail": _said("United States (US)"), "code": "own_network_outside_lookup",
        "second": "US", "second_name": "United States (US)"})


def test_a_code_outside_the_names_table_is_said_as_itself(org, table, provider):
    """N424 / N481: the lookup service may answer a code the names table does
    not hold - said as itself, as everywhere."""
    provider.country = "QZ"
    r = Browser(org["boss"], FR).put(org["tid"], **ALERT, **TICKED)
    assert (r.status_code, r.json().get("second"), r.json().get("second_name")) == (409, "QZ", "QZ")
    assert r.json()["detail"] == _said("QZ")


@pytest.mark.parametrize("ticked", [False, True])
def test_the_files_refusal_keeps_its_code_and_its_sentence(org, table, provider, ticked):
    """Outside by the registry files (France's network, Germany alone chosen):
    refused before the service is asked - as before, with no answer of it."""
    provider.country = "US"
    r = Browser(org["boss"], FR).put(org["tid"], mode="alert", countries=["DE"], time_zone="Europe/Paris",
                                      second_source=ticked)
    assert (r.status_code, r.json()) == (409, {"detail": route.OWN_NETWORK_OUTSIDE,
                                               "code": "own_network_outside"})
    assert provider.requests == []
    from_germany = Browser(org["boss2"], DE).put(org["tid"], mode="alert", countries=["DE"],
                                                 time_zone="Europe/Paris")
    assert from_germany.status_code == 200                              # inside by the files: saved


def test_the_new_code_and_its_two_fields_are_in_the_description():
    spec = app.openapi()
    refused = spec["components"]["schemas"]["SignInCountriesRefusedOut"]
    assert set(refused["properties"]["code"]["enum"]) == {
        "no_country_data", "own_network_outside", "own_network_outside_lookup", "no_lookup_service",
        "no_address"}
    for field in ("second", "second_name"):
        assert {"type": "string"} in refused["properties"][field]["anyOf"]
    put = spec["paths"]["/api/v1/tenants/{tenant_id}/manage/sign-in-countries"]["put"]
    assert "own_network_outside_lookup" in put["responses"]["409"]["description"]
