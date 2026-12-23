"""docs/INTEGRATIONS_GUIDE.md, docs/GoPhish_Integration.md, docs/GoPhish_Runbook.md, instrumentation/README.md
and its example page, held to the code: which servers may be called, who sees which button, what an import
changes, the ways to link a campaign, when an unsigned webhook is taken, and what keeps the landing page's
signals away."""
import inspect
import re
import sqlite3
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.accounts import service_tokens
from app.api.manage import directory, gophish
from app.config import Settings, settings
from app.db import models as m
from app.integrations import beacon, entra, gophish_sync, gophish_webhook, ldap_dir, outbound, recipients
from app.main import app
from app.scoring import constants as C

ROOT = Path(__file__).resolve().parents[3]


def _raw(*path: str) -> str:
    return ROOT.joinpath(*path).read_text(encoding="utf-8")


def _flat(*path: str) -> str:
    return " ".join(_raw(*path).split())


GUIDE = _flat("docs", "INTEGRATIONS_GUIDE.md")
GOPHISH = _flat("docs", "GoPhish_Integration.md")
RUNBOOK = _flat("docs", "GoPhish_Runbook.md")
SCRIPT = _flat("instrumentation", "README.md")
PANELS = ("frontend", "src", "components", "integration")


# --- the integrations guide ---------------------------------------------------------------------------------
@pytest.mark.parametrize("listed,url,shared,allowed", [
    ("", "https://127.0.0.1:3333", False, True), ("", "https://127.0.0.1:3334", False, True),
    ("", "https://127.0.0.1:3334", True, False), ("", "https://gophish.corp.example:3333", False, False),
    ("gophish.corp.example,dc1.corp.example", "https://gophish.corp.example:3333", True, True),
    (".corp.example", "ldap://dc7.corp.example:389", True, True), ("*", "ldap://10.0.0.5:389", False, False),
    ("10.0.0.5", "ldap://10.0.0.5:389", False, True)])
def test_which_servers_may_be_called(monkeypatch, listed, url, shared, allowed):
    """Section 1, "Name your servers first": this computer while there is one organisation, the server's own
    two addresses, and what INTEGRATION_HOST_ALLOWLIST names."""
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", listed)
    monkeypatch.setattr(settings, "GOPHISH_API_URL", "https://127.0.0.1:3333")
    monkeypatch.setattr(settings, "LDAP_URI", "")
    monkeypatch.setattr(outbound, "_addresses", lambda host: set())
    host, port = outbound._host_port(url)
    assert outbound.host_allowed(host, port, shared) is allowed
    assert "INTEGRATION_HOST_ALLOWLIST=gophish.corp.example,dc1.corp.example" in GUIDE
    assert ("this computer itself (`localhost`, `127.0.0.1`) while the installation has one organisation, "
            "and the addresses in `GOPHISH_API_URL` and `LDAP_URI`") in GUIDE
    assert "the message names the setting" in GUIDE
    if not listed:
        with pytest.raises(outbound.HostNotAllowed, match="INTEGRATION_HOST_ALLOWLIST"):
            outbound.check_url("https://elsewhere.example")


def test_the_two_hosts_of_microsoft_and_the_directory_id():
    assert entra._ALLOWED_HOSTS == {"login.microsoftonline.com", "graph.microsoft.com"}
    for host in entra._ALLOWED_HOSTS:
        assert f"`{host}`" in GUIDE
    for right in re.findall(r"(?:has the form|domain names, such as) `([^`]+)`", GUIDE):
        assert entra.is_directory_id(right)
    assert not entra.is_directory_id("contoso.com/../x")


def test_the_table_of_the_api_is_the_routes_with_their_roles():
    routes = {}
    for route in directory.router.routes + gophish.router.routes:
        assert isinstance(route, APIRoute)
        source = inspect.getsource(route.endpoint)
        assert ("Depends(_ADMIN)" in source) != ("Depends(_MANAGE)" in source)
        [method] = route.methods
        routes[method, re.sub(r"\{\w+\}", "{id}", route.path)] = (
            "administrator" if "Depends(_ADMIN)" in source else "operator")
    table = {}
    for method, path, more, role in re.findall(
            r"^\| `(GET|POST|DELETE) (/integration/[^`]+)`((?:, `/\w+`)*) \| (\w+) \|",
            _raw("docs", "INTEGRATIONS_GUIDE.md"), re.M):
        for one in [path, *(path.rsplit("/", 1)[0] + other for other in re.findall(r"`(/\w+)`", more))]:
            table[method, one] = role
    assert table == routes and len(table) == 20


def test_in_the_console_the_administrators_alone_see_the_four_buttons():
    """"Who may do what": the API lets operators import, sync and complete; the screen offers it to
    administrators."""
    directory, sync = _raw(*PANELS, "DirectoryPanel.jsx"), _raw(*PANELS, "GoPhishSyncPanel.jsx")
    assert re.search(r"\{isAdmin && <button [^\n]*onClick=\{doSync\}", directory)
    assert re.search(r"\n +<button [^\n]*onClick=\{doPreview\}", directory)
    assert re.search(r"\{isAdmin && <button [^\n]*onClick=\{doSync\}", sync)
    in_a_row = r'\{isAdmin && <button className="btn-ghost btn-sm" disabled=\{!c\.linked\}'
    assert len(re.findall(in_a_row, sync)) == 2
    assert ("In the console they are also the only ones who see the buttons to import people, to sync, and "
            "to complete or delete a campaign.") in GUIDE
    assert "there an operator may import, sync and complete too (section 5)" in GUIDE


def test_what_an_import_changes():
    person = m.Employee
    assert [column.type.length for column in (person.full_name, person.department, person.job_title,
                                              person.office_location)] == [200, 120, 160, 160]
    assert "(200, 120, 160 and 160 characters) is cut to that length" in GUIDE
    assert person.email.type.length == 200 and "An address above 200 characters" in GUIDE
    assert person.directory_id.type.length - len("entra:") == 94 and "a directory id above 94" in GUIDE
    for mapped in (entra._map({"mail": "a@corp.example"}), ldap_dir._map({"mail": "a@corp.example"})):
        assert (mapped["department"], mapped["job_title"]) == ("Unassigned", "Employee")
    assert 'a person gets "Unassigned", without a job title "Employee"' in GUIDE
    added = gophish_sync._new_employee("t", "a@corp.example", {})
    assert added.department == "Imported" and 'with the department "Imported"' in GUIDE
    assert "**Preview** shows the first 15 people" in GUIDE
    for module in (entra, ldap_dir):
        assert inspect.signature(module.preview).parameters["limit"].default == 15


def test_whom_a_sync_does_not_add():
    """Held to the rule by test_a_removed_person_stays_removed.py."""
    assert ("Somebody who was removed from the staff list stays off it: the sync leaves them and their "
            "events out.") in GUIDE
    assert "what GoPhish sent to an address they had earlier does not come back" in GUIDE
    of_the_roster = _flat("docs", "Administration.md")
    assert "add them again, with the address the campaigns were sent to" in of_the_roster
    assert "Delete the old campaigns in GoPhish before you add the colleague." in of_the_roster
    assert ("The same happens when a colleague already has an address that the removed person had earlier. "
            "Then use **Mark departed** instead of Remove, or delete the old campaigns in GoPhish "
            "first.") in of_the_roster
    assert "adds people who are missing, but nobody who was removed from the list." in GOPHISH


def test_how_long_and_how_large_gophishs_answer_may_be():
    most = outbound.ANSWER_BYTES // (1024 * 1024)
    assert f"arrive within {outbound.ANSWER_S} seconds and be no larger than {most} MB" in GUIDE
    assert ("The sync asks for one campaign after the other, so it takes a single campaign of about 70,000 "
            "recipients to reach that size.") in GUIDE
    assert 70_000 * 700 < outbound.ANSWER_BYTES < 80_000 * 700      # bytes a person, as measured


def test_from_which_size_on_gophish_itself_is_slow_and_what_helps():
    """GoPhish's short list, measured on a real 0.12.1 (people-4 of the check of batch K; N3965): its time
    grows with the people and with the square of the campaigns. The command was run on its database, where the
    list of 60 campaigns of 2,000 people went from 10.3 to 0.14 seconds; here it runs on a table of the same
    columns."""
    part = _raw("docs", "INTEGRATIONS_GUIDE.md").partition("### When GoPhish becomes slow")[2]
    part = part.partition("\n### ")[0]
    rows = [(int(n), int(p.replace(",", "")), float(took)) for n, p, took in re.findall(
        r"^\| (\d+) \| ([\d,]+) \| ([\d.]+) s \|$", part, re.M)]
    assert len(rows) == 6
    measured = {people: max(row for row in rows if row[1] == people) for people in (2_000, 11_000)}
    limit = {people: n * (outbound.ANSWER_S / took) ** 0.5 for people, (n, _, took) in measured.items()}
    assert (round(limit[11_000], -1), round(limit[2_000], -1)) == (60, 150)
    assert "at about 60 campaigns of 11,000 people or 150 of 2,000" in " ".join(part.split())
    assert gophish_sync.NOT_IN_TIME in part
    [command] = re.findall(r'^python -c "([^"\n]*)"$', part, re.M)
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE results (id INTEGER PRIMARY KEY, campaign_id BIGINT, user_id BIGINT, r_id TEXT)")
    with mock.patch.object(sqlite3, "connect", lambda name: {"gophish.db": db}[name]):
        exec(command, {})
    [(_, _, _, plan)] = db.execute("EXPLAIN QUERY PLAN SELECT count(*) FROM results WHERE campaign_id = 1")
    assert "results_by_campaign" in plan


def test_when_a_sync_takes_a_number_off_and_when_it_cannot():
    """Held to the rule by test_gophish_set_up_anew.py."""
    part = GOPHISH.partition("### When GoPhish was set up anew")[2].partition("## 5.")[0]
    assert gophish_sync._CLOCKS_APART == timedelta(days=1)
    assert ("results from more than a day before the new launch, and recipients whose ids GoPhish does not "
            "list") in part
    assert "keeps its results, its people, its date and its tier" in part
    assert ("dated more than a day after the launch in GoPhish and has recipients whose ids GoPhish does not "
            "list") in part
    assert "`unlink_gophish`" in part and "set up anew within a day of the old campaign" in part
    assert "launched from the console and no event of it was ever stored here" in part
    assert "unless the sync broke off" in part and "number" not in gophish_sync.STOPPED_AFTER
    assert ("If you connect the old GoPhish again, its campaigns get their numbers back at the next **Sync "
            "now**, as long as a sync or a launch took them off.") in part
    assert ('for the newer campaign with `{"external_ref": ""}`, then for the old one with its old '
            "number") in part
    assert ("a report by the email's own link name the recipient's id, so they are stored on the old "
            "campaign") in part
    assert ("neither does a report that GoPhish reads from a mailbox: these are stored on the new "
            "campaign") in part
    assert "What the landing page's script tells waits one day at most" in part
    assert recipients.PENDING_TTL == timedelta(days=1)
    assert "section 4" in gophish_sync.DATE_KEPT and "Take the number off" not in gophish_sync.DATE_KEPT
    source = inspect.getsource(gophish_webhook)
    assert 'reasons.append("another_rid")' in source
    for text in (GOPHISH, RUNBOOK):
        assert "`another_rid`" in text


# --- the GoPhish guide --------------------------------------------------------------------------------------
def test_the_scopes_of_a_service_token():
    raw = _raw("docs", "GoPhish_Integration.md")
    table = raw[raw.index("| Scope | Opens |"):raw.index("### The call that links")]
    assert set(re.findall(r"^\| `([\w:]+)` \|", table, re.M)) == set(service_tokens.SCOPES)
    assert "for at most a year" in GOPHISH and service_tokens.MAX_DAYS == 365


@pytest.mark.parametrize("env,taken", [("development", True), ("dev", True), ("local", True), ("test", True),
                                       ("staging", False), ("production", False)])
def test_where_an_unsigned_webhook_is_taken(env, taken):
    here = Settings()
    here.ENV = env
    assert here.is_development() is taken
    assert ("Only while no secret is set at all are unsigned events taken, and only in development (`ENV` is "
            "`development`, `dev`, `local` or `test`).") in GOPHISH


def test_a_synced_campaign_is_tier_2_credential_harvest_in_every_guide():
    source = inspect.getsource(gophish_sync._sync_campaigns)
    assert "tier=2, attack_vector=m.AttackVector.credential_harvest" in source
    for text in (GUIDE, GOPHISH, RUNBOOK):
        assert "as Tier 2 and `credential_harvest`" in text
    # Edit in the campaign's row corrects the two, and every guide that names them says so (N3942)
    corrected = _raw("frontend", "src", "components", "EditCampaign.jsx")
    assert re.findall(r"change\.(\w+) = ", corrected) == ["tier", "attack_vector"]
    for text in (GUIDE, GOPHISH, RUNBOOK):
        assert "with **Edit** in the campaign's row" in text and "cannot correct" not in text
    # the console links a campaign when it is made, and has no field for it later
    campaigns = _raw("frontend", "src", "components", "ManageCampaigns.jsx")
    assert ">GoPhish campaign id (optional)</label>" in campaigns
    assert re.findall(r"updateCampaign\(tenantId, cid, \{ (\w+) \}\)", campaigns) == ["status"]
    assert ("Link a campaign that is already there by a call, below. The console has no field for "
            "that.") in GOPHISH


def test_the_points_of_the_two_other_vectors():
    raw = _raw("docs", "GoPhish_Integration.md")
    table = raw[raw.index("| `event_type`"):]
    rows = dict(re.findall(r"^\| `(\w+)` +\| [^|]+ \| ([^|]+?) \|$", table, re.M))
    del rows["event_type"]                      # the table's head
    assert rows == {"download": f"{C.CD_POINTS['download']}",
                    "chatbot_turn": f"{C.CD_POINTS['chatbot_turn']} per turn, {C.CHATBOT_TURN_CAP} at most",
                    "chatbot_disclosure": f"{C.CD_POINTS['chatbot_disclosure']}"}
    assert not set(rows) & beacon.ALLOWED_EVENTS


# --- the landing page's script ----------------------------------------------------------------------------
@pytest.mark.parametrize("origin,answer", [("http://localhost:5173", 200), ("http://127.0.0.1:5173", 200),
                                           ("https://sim.example.org", 400)])
def test_a_page_at_another_address_is_refused_before_it_can_tell_anything(origin, answer):
    """The script posts JSON, so a browser asks first. By default the server says yes to the console's two
    addresses alone. Every guide that sends a reader to the script says so (final security review,
    ai-sim-2)."""
    asked = TestClient(app).options("/api/v1/integrations/beacon/events?tenant_id=t", headers={
        "Origin": origin, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert asked.status_code == answer
    assert ("`CORS_ORIGINS`, by default the console's two (`http://localhost:5173` and "
            "`http://127.0.0.1:5173`)") in GOPHISH
    assert "by default the console's two" in _flat("docs", "Evaluation.md")
    said = re.compile(r"on a new install the platform takes (none|nothing) from a (GoPhish )?page", re.I)
    for text in (SCRIPT, RUNBOOK, _flat("instrumentation", "example_landing.html")):
        assert said.search(text) and "tracker" in text and "docs/GoPhish_Integration.md" in text
    assert "Events flow in" not in SCRIPT


def test_the_scripts_own_readme():
    assert "at most a day and for at most 5,000 recipients of an organisation" in SCRIPT
    assert (recipients.PENDING_TTL, beacon.PENDING_CAP_PER_TENANT) == (timedelta(days=1), 5000)
    rows = dict(re.findall(r"^\| `(\w+)`[^|]*\| [^|]+ \| (\d+)", _raw("instrumentation", "README.md"), re.M))
    assert rows == {"clicked": str(C.CD_POINTS["clicked"]), "dwell": str(C.CD_POINTS["dwell_over_threshold"]),
                    "field_focus": str(C.CD_POINTS["field_focus"]),
                    "typed_no_submit": str(C.CD_POINTS["typed_no_submit"]),
                    "submitted": str(C.CD_POINTS["submitted"])}
    assert set(rows) - {"submitted"} == beacon.ALLOWED_EVENTS
    words = re.search(r"return /([a-z|]+)/\.test\(hint\);", _raw("instrumentation", "beacon.js")).group(1)
    named = re.search(r"autocomplete holds ((?:`\w+`(?:, | or )?)+)", SCRIPT).group(1)
    assert re.findall(r"`(\w+)`", named) == words.split("|")


def test_beacon_js_pasted_into_a_page_must_lose_its_opening_comment():
    """The example page says so: that comment holds a closing script tag."""
    comment, _, code = _raw("instrumentation", "beacon.js").partition("*/")
    assert "</script>" in comment and "</script" not in code
    page = _flat("instrumentation", "example_landing.html")
    assert "without its opening comment, which holds a closing script tag" in page
