// The setting page says when the portal last read the setting (Phase 7b,
// review FX18 - the silent-failure review's F5, the console's section; N501).
// "The portal follows the change within 5 minutes" was said after every save
// and never checked: a portal that could not read the setting kept its old
// copy - or Off - and nothing in PhishAwareness showed it. The answer now
// carries `portal_token` (the organisation has one: a portal can read the
// setting) and `portal_read_at` (when its portal last read it; null: never
// noted). With no portal token, or a setting never saved, the section says
// nothing about the portal; else it says that the portal has not read the
// setting since its last change - or when it last read it. Only fetch is
// replaced.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { getSignInCountries } from "../api.js";
import { localDateTime } from "../time.js";
import { fakeServer, signIn } from "../test/server.js";
import { ALERT_JO, PAGE, SAVE, page, paragraph, save, section, setting, typeCode }
  from "../test/signInCountries.jsx";

const CHANGED_AT = ALERT_JO.updated_at;                   // 2026-11-18T08:00:00Z
const FOLLOW = "It reads it every 5 minutes; if it still has not after that, the portal's log says why.";
const NOT_SINCE = `The portal has not read this setting since it was last changed. ${FOLLOW}`;
const notSinceRead = (at) => "The portal has not read this setting since it was last changed - it last read it on "
  + `${localDateTime(at)}. ${FOLLOW}`;
const readOn = (at) => `The portal last read this setting on ${localDateTime(at)}.`;
const SAVED = "Saved. The other administrators are told by email. The portal follows the change within 5 minutes.";
const SAVED_NO_PORTAL = "Saved. The other administrators are told by email.";
const portalLines = (sec) => within(sec).queryAllByText(/^The portal (has not read|last read)/);
const withPortal = (read, extra = {}) => ({ ...ALERT_JO, portal_token: true, portal_read_at: read, ...extra });

describe("the portal's reads of the setting (FX18, N501)", () => {
  test("no portal token: nothing about the portal - not even after a save", async () => {
    const none = withPortal("2026-11-18T09:00:00Z", { portal_token: false });
    const { user } = page({ [PAGE]: { body: none },
                            [SAVE]: { body: { ...none, updated_at: "2026-11-23T10:00:00Z", changed: true } } });
    const sec = await section();
    expect(portalLines(sec)).toEqual([]);
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status").textContent).toBe(SAVED_NO_PORTAL));
    expect(portalLines(sec)).toEqual([]);
  });

  test("the save's answer says whether there is a portal - its token gone meanwhile: nothing about it", async () => {
    const { user } = page({ [PAGE]: { body: withPortal(null) },
                            [SAVE]: { body: withPortal(null, { portal_token: false, mode: "block",
                                                               updated_at: "2026-11-23T10:00:00Z", changed: true }) } });
    const sec = await section();
    expect(paragraph(sec, NOT_SINCE)).not.toBeNull();
    await user.click(within(sec).getByRole("radio", { name: /^Block/ }));
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status").textContent).toBe(SAVED_NO_PORTAL));
    expect(portalLines(sec)).toEqual([]);
  });

  test("a setting never saved: nothing about the portal", async () => {
    page({ [PAGE]: { body: setting({ portal_token: true, portal_read_at: null }) } });
    expect(portalLines(await section())).toEqual([]);
  });

  test("no read noted since the change: the portal has not read it since", async () => {
    page({ [PAGE]: { body: withPortal(null) } });
    expect(paragraph(await section(), NOT_SINCE)).not.toBeNull();
  });

  test("its last read came before the change: not read since - and when it last read it", async () => {
    const before = "2026-11-18T07:58:00Z";
    page({ [PAGE]: { body: withPortal(before) } });
    const sec = await section();
    expect(paragraph(sec, notSinceRead(before))).not.toBeNull();
    expect(portalLines(sec)).toHaveLength(1);
  });

  test.each([["after the change", "2026-11-18T08:05:00Z"], ["at the change's very time", CHANGED_AT]])(
    "its last read came %s: when it last read it", async (_, at) => {
      page({ [PAGE]: { body: withPortal(at) } });
      const sec = await section();
      expect(paragraph(sec, readOn(at))).not.toBeNull();
      expect(portalLines(sec)).toHaveLength(1);
    });

  test("after a save: the portal follows - and the page says it has not read the new setting yet", async () => {
    const read = "2026-11-18T08:05:00Z";
    const answer = withPortal(read, { mode: "block", updated_at: "2026-11-23T10:00:00Z", changed: true });
    const { user } = page({ [PAGE]: { body: withPortal(read) }, [SAVE]: { body: answer } });
    const sec = await section();
    expect(paragraph(sec, readOn(read))).not.toBeNull();
    await user.click(within(sec).getByRole("radio", { name: /^Block/ }));
    await typeCode(user, sec);
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status").textContent).toBe(SAVED));
    expect(paragraph(sec, notSinceRead(read))).not.toBeNull();
    expect(portalLines(sec)).toHaveLength(1);
  });

  test.each([
    ["no portal token field", (b) => Object.fromEntries(Object.entries(b).filter(([k]) => k !== "portal_token"))],
    ["a portal token that is not yes or no", (b) => ({ ...b, portal_token: "yes" })],
    ["no portal read field", (b) => Object.fromEntries(Object.entries(b).filter(([k]) => k !== "portal_read_at"))],
    ["a portal read that is no time", (b) => ({ ...b, portal_read_at: "a while ago" })],
  ])("%s is a failed read", async (_, change) => {
    signIn({ role: "org_admin" });
    fakeServer({ [PAGE]: { body: change(withPortal("2026-11-18T08:05:00Z")) } });
    await expect(getSignInCountries("t1")).rejects.toThrow(
      "The server did not answer properly (200) - try again in a moment.");
  });
});
