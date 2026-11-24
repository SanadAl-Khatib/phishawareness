// A save that got no yes says what it got - not SAVE_UNREAD (Phase 7b, review FX92 - the re-review's RF2-3). Only
// a 2xx the page cannot read may have saved the setting (SaveUnread.test.jsx). The server not reached, or a
// refusal that is no JSON (a proxy's 502 page), keeps its own sentence and the code in the field, as before.
// Driven through Manage -> Settings with the page's own fixtures; only fetch is replaced.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, test, vi } from "vitest";
import { ALERT_JO, CODE, PAGE, SAVE, page, save, section, typeCode } from "../test/signInCountries.jsx";

const SAVE_UNREAD = "The server's answer to the save could not be read, so this page cannot tell whether the "
  + "setting was saved. Load the page again to see it.";

describe("a save with no yes keeps its own words and the code", () => {
  test.each([
    ["the server cannot be reached", () => Promise.reject(new TypeError("Failed to fetch")),
     "The server cannot be reached - check the connection and try again."],
    ["a refusal that is no JSON (a proxy's 502 page)",
     () => Promise.resolve(new Response("<html>Bad gateway</html>", { status: 502,
                                                                      headers: { "Content-Type": "text/html" } })),
     "The server did not answer properly (502) - try again in a moment."],
  ])("%s", async (_, answer, said) => {
    const { server, user } = page({ [PAGE]: { body: ALERT_JO } });
    const fetched = globalThis.fetch;
    vi.stubGlobal("fetch", (url, opts = {}) => (opts.method === "PUT" ? answer() : fetched(url, opts)));
    const sec = await section();
    await typeCode(user, sec, "123456");
    await save(user, sec);
    const alert = within(sec).getByRole("alert");
    await waitFor(() => expect(alert).toHaveTextContent(said));
    expect(alert).not.toHaveTextContent(SAVE_UNREAD);
    expect(within(sec).getByLabelText(CODE)).toHaveValue("123456");
    expect(server.sent(SAVE)).toHaveLength(0);           // (it never reached the fake server)
  });
});
