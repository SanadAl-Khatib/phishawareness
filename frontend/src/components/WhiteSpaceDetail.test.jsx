// A refusal whose `detail` is only white space has no words (Phase 7b, review FX108 - agent C's find in FX103). The
// console's refusals (api.js toError) took any non-empty text as the server's sentence, so "   " was said as it was:
// an alert of spaces - empty to the eye and to a screen reader - on every form and page that says a refusal. Now
// such a detail reads as no words: "The server did not answer properly (<status>) - try again in a moment.", as a
// detail of "" or no JSON does; the refusal's other fields (its code) are read as before, and a sentence with
// spaces round it is said as it is. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { markReviewed } from "../api.js";
import { fakeServer, signIn } from "../test/server.js";

const notProper = (status) => `The server did not answer properly (${status}) - try again in a moment.`;
const MARK = "POST /api/v1/review/e1/reviewed";

describe("toError: a detail of only white space is no words", () => {
  test.each([
    [404, { detail: "   " }],
    [409, { detail: "\n\t ", code: "not_now" }],
    [500, { detail: " " }],
  ])("%s %j: the not-proper sentence", async (status, body) => {
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    fakeServer({ [MARK]: { status, body } });
    const refused = await markReviewed("e1").catch((ex) => ex);
    expect(refused.status).toBe(status);
    expect(refused.message).toBe(notProper(status));
    expect(refused.code).toBe(body.code ?? null);                      // its other fields as before
  });

  test("a sentence with spaces round it is said as it is", async () => {
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    fakeServer({ [MARK]: { status: 500, body: { detail: "  Something broke.  " } } });
    expect((await markReviewed("e1").catch((ex) => ex)).message).toBe("  Something broke.  ");
  });
});

describe("on the pages", () => {
  const US = { code: "US", name: "United States (US)" };
  const ENTRY = { id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
    kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
    at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null, how: "sign_in",
    country: { files: US, lookup: null, outside: [US] }, time_zone: null,
    allowances: [{ id: "a1", scope: "listed", countries: ["US"], until: "2026-11-29T00:00:00Z",
                   granted_by: "boss@example.test" }] };
  async function pressed(path, answer, open, press) {
    signIn({ email: "admin@example.test", role: "org_admin" });
    document.cookie = "pa_csrf=csrf-1; path=/";
    fakeServer({ "GET /api/v1/review": { body: { entries: [ENTRY] } }, [path]: answer });
    render(<ReviewList role="org_admin" />);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: open }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: press }));
    return dialog;
  }

  test("Remove refused 404 with spaces: the page's alert line says the not-proper sentence", async () => {
    await pressed("POST /api/v1/review/allowances/a1/remove", { status: 404, body: { detail: "   " } }, "Remove",
                  "Yes, remove it");
    const alert = screen.getAllByRole("alert")[0];
    await waitFor(() => expect(alert.textContent).toBe(notProper(404)));
    expect(alert).toHaveFocus();
  });

  test("Mark reviewed refused 500 with spaces: the dialog says the not-proper sentence", async () => {
    const dialog = await pressed(MARK, { status: 500, body: { detail: "  " } }, "Mark reviewed", "Mark reviewed");
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(notProper(500)));
  });
});
