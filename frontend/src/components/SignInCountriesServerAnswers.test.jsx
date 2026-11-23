// The setting page reads the server's own answers (Phase 7b, chat 47 - the
// merge of agent C1's console half with agent A's server half, N501-N503).
// The bodies here are the backend's, as its tests pin them:
// test_sign_in_countries.py (the whole GET body - its 17 fields),
// test_portal_read_on_record.py (the property set; a time as pydantic writes
// it, "...Z", with or without microseconds) and
// test_own_network_refused_by_the_lookup.py (the 409 bodies, with a code the
// names table does not hold said as itself). Only fetch is replaced.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { getSignInCountries } from "../api.js";
import { localDateTime } from "../time.js";
import { fakeServer, signIn } from "../test/server.js";
import { PAGE, SAVE, page, paragraph, save, section, typeCode } from "../test/signInCountries.jsx";

// test_sign_in_countries.py::test_an_administrator_reads_the_setting_and_their_address_now
const GET = {
  tenant_id: "t1", mode: "off", countries: [], time_zone: null,
  second_source: false, updated_at: null, updated_by: null,
  your_address: { country: "FR", name: "France (FR)", second: null, second_name: null },
  data: { has_data: true, date: "2026-11-10", is_old: false },
  install_off: false, install_switch_unknown: false, lookup_service: false, warning: null,
  lookup: { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
            credit_url: "https://ipinfo.io", service: false, last_answer: null, not_asked_yesterday: 0 },
  portal_token: false, portal_read_at: null,
  changed: false };
// saved, then read by the organisation's portal - the times as the server writes them
const SAVED_AT = "2026-11-23T09:00:00.250000Z";
const READ_AT = "2026-11-23T09:00:15Z";
const ALERT = { ...GET, mode: "alert", countries: [{ code: "FR", name: "France (FR)" }], time_zone: "Europe/Paris",
                updated_at: SAVED_AT, updated_by: "boss@example.test", portal_token: true, portal_read_at: READ_AT };
// the server's sentences (agent A, c900049) and the page's own (C1, N550)
const serverSaid = (name) => `The lookup service (IPinfo Lite) places your own address now in ${name}, outside the `
  + `countries you chose: this setting would stop you too. Add ${name}, or save it from inside one of them. `
  + "Nothing was saved.";
const pageSaid = (name) => `The lookup service places your own address now in ${name} - outside the countries you `
  + `chose, so this setting would stop you too. Add ${name}, or save it from inside one of them. Nothing was saved.`;
const FILES = "Your own address now is outside the countries you chose: this setting would stop you too. Add your "
  + "country, or save it from inside one of them. Nothing was saved.";

describe("the server's own answers (N501-N503)", () => {
  test("its whole GET body is read as it is", async () => {
    signIn({ role: "org_admin" });
    fakeServer({ [PAGE]: { body: GET } });
    await expect(getSignInCountries("t1")).resolves.toEqual(GET);
  });

  test("a setting its portal read since the change, with the server's times", async () => {
    page({ [PAGE]: { body: ALERT } });
    const sec = await section();
    expect(paragraph(sec, `The portal last read this setting on ${localDateTime(READ_AT)}.`)).not.toBeNull();
    expect(paragraph(sec, `Last changed by boss@example.test, ${localDateTime(SAVED_AT)}.`)).not.toBeNull();
  });

  test("its answer to a save that changed the setting", async () => {
    const answer = { ...ALERT, mode: "block", updated_at: "2026-11-23T10:30:00.000001Z", changed: true };
    const { user } = page({ [PAGE]: { body: ALERT }, [SAVE]: { body: answer } });
    const sec = await section();
    await user.click(within(sec).getByRole("radio", { name: /^Block/ }));
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status").textContent).toBe(
      "Saved. The other administrators are told by email. The portal follows the change within 5 minutes."));
    expect(paragraph(sec, "The portal has not read this setting since it was last changed - it last read it on "
      + `${localDateTime(READ_AT)}. It reads it every 5 minutes; if it still has not after that, the portal's log `
      + "says why.")).not.toBeNull();
  });

  test.each([["United States (US)", "US"], ["QZ", "QZ"]])(
    "its 409 of the lookup service (%s) is said in the page's words, with IPinfo's credit line", async (name, code) => {
      const { user } = page({ [PAGE]: { body: { ...ALERT, second_source: true } }, [SAVE]: { status: 409,
        body: { detail: serverSaid(name), code: "own_network_outside_lookup", second: code, second_name: name } } });
      const sec = await section();
      await typeCode(user, sec);
      await save(user, sec);
      await waitFor(() => expect(within(sec).getByRole("alert").textContent).toBe(pageSaid(name)));
      expect(paragraph(sec, "IP address data is powered by IPinfo")).not.toBeNull();
    });

  test("its 409 of the registry files keeps the server's sentence", async () => {
    const { user } = page({ [PAGE]: { body: ALERT },
                            [SAVE]: { status: 409, body: { detail: FILES, code: "own_network_outside" } } });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("alert").textContent).toBe(FILES));
    expect(within(sec).queryByText(/powered by/)).toBeNull();
  });
});
