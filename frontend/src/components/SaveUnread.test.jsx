// The save's answer said yes but could not be read (Phase 7b, review FX67 - C1's find, FX43's field rule). The
// sign-in countries' save answered 200 with an answer of another shape, or a 2xx with no JSON at all (a proxy's
// page): the save may have gone through, so the code in the field was used - each code works once. Both say
// api.js SAVE_UNREAD (review FX92 - the re-review's RF2-3: the no-JSON one said notProper's "try again in a
// moment", where Allow until's twin says it cannot tell - FX85). The field is emptied and has the focus for the
// next code, as after any spent code - and it is not marked invalid: the code was not wrong. The next save sends
// the next code. Driven through Manage -> Settings with the page's own fixtures; only fetch is replaced.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, test, vi } from "vitest";
import { ALERT_JO, CODE, PAGE, SAVE, page, save, section, typeCode } from "../test/signInCountries.jsx";

const SAVE_UNREAD = "The server's answer to the save could not be read, so this page cannot tell whether the "
  + "setting was saved. Load the page again to see it.";
const SAVED = "Saved. The other administrators are told by email.";

// the field after the refusal: empty, focused, not marked - the alert says why, and is not its description
async function spent(sec, said) {
  const alert = within(sec).getByRole("alert");
  await waitFor(() => expect(alert).toHaveTextContent(said));
  const field = within(sec).getByLabelText(CODE);
  expect(field).toHaveValue("");
  expect(field).toHaveFocus();
  expect(field).not.toHaveAttribute("aria-invalid");
  expect(field).not.toHaveAccessibleDescription(expect.stringContaining(said));
}

describe("a save whose yes cannot be read", () => {
  test("an answer of another shape: the code was used - the field empty and focused, not marked; the next save "
       + "sends the next code", async () => {
    const { server, user } = page({ [PAGE]: { body: ALERT_JO },
                                    [SAVE]: [{ body: { saved: "maybe" } }, { body: { ...ALERT_JO, changed: true } }] });
    const sec = await section();
    await typeCode(user, sec, "123456");
    await save(user, sec);
    await spent(sec, SAVE_UNREAD);
    await typeCode(user, sec, "654321");
    await save(user, sec);
    await waitFor(() => expect(within(sec).getByRole("status")).toHaveTextContent(SAVED));
    expect(server.sent(SAVE).map((r) => r.json().code)).toEqual(["123456", "654321"]);
  });

  test.each([200, 202])("an answer that is no JSON (%s - a proxy's page): the same", async (status) => {
    const { server, user } = page({ [PAGE]: { body: ALERT_JO } });
    const fetched = globalThis.fetch;
    vi.stubGlobal("fetch", (url, opts = {}) => (opts.method === "PUT"
      ? Promise.resolve(new Response("<html>A proxy's own page</html>", { status, headers: { "Content-Type": "text/html" } }))
      : fetched(url, opts)));
    const sec = await section();
    await typeCode(user, sec, "123456");
    await save(user, sec);
    await spent(sec, SAVE_UNREAD);
    expect(within(sec).getByRole("alert")).not.toHaveTextContent("try again in a moment");
    expect(server.sent(SAVE)).toHaveLength(0);           // (it went to the proxy)
  });
});
