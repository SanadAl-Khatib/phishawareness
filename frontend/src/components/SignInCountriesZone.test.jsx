// The time zone is picked from the list the form has, and any refusal of it
// is said in plain words (Phase 7b, review FX32 - the browser check's BD2).
// The field sent any text, and a zone the server does not know came back as
// "time_zone: not a time zone this server knows (an IANA name such as
// Europe/Paris)." - the API's field name in the sentence. Now a zone that is
// not on the list is said before anything is sent. The list: the browser's
// IANA names with "UTC" (Chrome's and Node's lists leave it out), the saved
// zone and the viewer's own (each may be a name the browser's list spells
// another way: Asia/Kolkata for Asia/Calcutta) - matched whatever the case,
// and sent as the list spells it. The server's own refusal of a zone (its
// names may differ from the browser's) is said in plain words. Only fetch is
// replaced.
import process from "node:process";
import { waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { pickZone } from "./SignInCountries.jsx";
import { ALERT_JO, CODE, PAGE, SAVE, ZONE, page, save, section, setting, typeCode } from "../test/signInCountries.jsx";

const NOT_LISTED = "Mars/Olympus is not on the list of time zones. Pick one from the list, such as Europe/Paris.";
const REFUSED = "This server does not know the time zone Asia/Tokyo. Pick another from the list - a city with the "
  + "same time will do. Nothing was saved.";
const HINT = "Pick it from the list - an IANA name, such as Europe/Paris. Your organisation's days end at midnight "
  + "there - a device trusted for the day, and \"Allow until\".";
// FastAPI's own 422 for the field (backend SignInCountriesIn._zone)
const UNKNOWN_ZONE = { status: 422, body: { detail: [{ type: "value_error", loc: ["body", "time_zone"],
  msg: "Value error, not a time zone this server knows (an IANA name such as Europe/Paris)", input: "x" }] } };

async function typeZone(user, sec, text) {
  const field = within(sec).getByLabelText(ZONE);
  await user.clear(field);
  await user.type(field, text);
}
const offered = (sec) => [...document.getElementById(within(sec).getByLabelText(ZONE).getAttribute("list"))
  .querySelectorAll("option")].map((o) => o.value);
const sentZone = async (server) => {
  await waitFor(() => expect(server.sent(SAVE)).toHaveLength(1));
  return server.sent(SAVE)[0].json().time_zone;
};

describe("the time zone (FX32)", () => {
  test("one that is not on the list is said before anything is sent - in plain words, the focus on it", async () => {
    const { server, user } = page({ [PAGE]: { body: ALERT_JO }, [SAVE]: UNKNOWN_ZONE });
    const sec = await section();
    await typeZone(user, sec, "Mars/Olympus");
    await typeCode(user, sec);
    await save(user, sec);
    const alert = within(sec).getByRole("alert");
    await waitFor(() => expect(alert.textContent).toBe(NOT_LISTED));
    expect(alert).toHaveFocus();
    expect(server.sent(SAVE)).toHaveLength(0);
    expect(within(sec).getByLabelText(CODE)).toHaveValue("123456");
    expect(within(sec).getByLabelText(ZONE)).toHaveAccessibleDescription(HINT);       // the field says so first
  });

  test("one the server does not know is said in plain words - no field name - and the code kept", async () => {
    const { server, user } = page({ [PAGE]: { body: ALERT_JO }, [SAVE]: UNKNOWN_ZONE });
    const sec = await section();
    await typeZone(user, sec, "Asia/Tokyo");                         // on the browser's list
    await typeCode(user, sec);
    await save(user, sec);
    const alert = within(sec).getByRole("alert");
    await waitFor(() => expect(alert.textContent).toBe(REFUSED));
    expect(alert).toHaveFocus();
    expect(server.sent(SAVE)).toHaveLength(1);
    expect(within(sec).getByLabelText(CODE)).toHaveValue("123456");   // a 422: the code was not looked at
  });

  test("another 422 of the save keeps the server's words", async () => {
    const other = { status: 422, body: { detail: [{ type: "value_error", loc: ["body", "countries"],
      msg: "Value error, not a country code: XX", input: ["XX"] }] } };
    const { user } = page({ [PAGE]: { body: ALERT_JO }, [SAVE]: other });
    const sec = await section();
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("alert").textContent).toBe("countries: not a country code: XX."));
  });

  test("one typed in another case is sent as the list spells it", async () => {
    const { server, user } = page({ [PAGE]: { body: ALERT_JO }, [SAVE]: { body: ALERT_JO } });
    const sec = await section();
    await typeZone(user, sec, "  europe/PARIS ");
    await typeCode(user, sec);
    await save(user, sec);
    expect(await sentZone(server)).toBe("Europe/Paris");
  });

  test("UTC is on the list, though the browser's names may leave it out", async () => {
    const { server, user } = page({ [PAGE]: { body: ALERT_JO }, [SAVE]: { body: ALERT_JO } });
    const sec = await section();
    expect(offered(sec)).toContain("UTC");
    expect(offered(sec)).toContain("Europe/Paris");
    await typeZone(user, sec, "utc");
    await typeCode(user, sec);
    await save(user, sec);
    expect(await sentZone(server)).toBe("UTC");
  });

  test("the saved zone is on the list as it is spelt - the browser's list spells it another way", async () => {
    const saved = { ...ALERT_JO, time_zone: "Asia/Kolkata" };          // the browser's list: Asia/Calcutta
    const { server, user } = page({ [PAGE]: { body: saved }, [SAVE]: { body: saved } });
    const sec = await section();
    expect(within(sec).getByLabelText(ZONE)).toHaveValue("Asia/Kolkata");
    expect(offered(sec)).toContain("Asia/Kolkata");
    await typeCode(user, sec);
    await save(user, sec);
    expect(await sentZone(server)).toBe("Asia/Kolkata");
    expect(within(sec).getByRole("alert")).toBeEmptyDOMElement();
  });

  test("a browser with no list of names sends the zone as typed - the server checks it", () => {
    expect(pickZone(" Mars/Olympus ", null, [])).toBe("Mars/Olympus");
    expect(pickZone(" europe/paris ", null, ["Europe/Paris"])).toBe("Europe/Paris");
    expect(pickZone("Mars/Olympus", null, ["Europe/Paris"])).toBeNull();
  });

  // last: it moves this process's own time zone, and Node keeps it after a delete of TZ
  test("the viewer's own zone is on the list - the browser's list may leave it out", async () => {
    const was = process.env.TZ;
    const own = Intl.DateTimeFormat().resolvedOptions().timeZone;
    process.env.TZ = "Etc/GMT+3";                                   // no Etc/ name on the browser's list
    try {
      const fresh = setting({ mode: "alert", countries: ALERT_JO.countries });       // no zone saved yet
      const { server, user } = page({ [PAGE]: { body: fresh }, [SAVE]: { body: ALERT_JO } });
      const sec = await section();
      expect(within(sec).getByLabelText(ZONE)).toHaveValue("Etc/GMT+3");
      expect(offered(sec)).toContain("Etc/GMT+3");
      await typeCode(user, sec);
      await save(user, sec);
      expect(await sentZone(server)).toBe("Etc/GMT+3");
    } finally {
      process.env.TZ = own;
      if (was === undefined) delete process.env.TZ;
      else process.env.TZ = was;
    }
  });
});
