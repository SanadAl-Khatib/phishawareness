// FX134 (the browser check's W49-2, chat 49): the sign-in countries section's failed read. It was the "Loading..."
// paragraph turned into role="alert" together with its words - React kept the one <p>, so the role came with the
// text, which some screen readers do not read out - and it offered no way to try again (its words say "try again
// in a moment": only a reload did). Now it is built as the console's other failed reads (the review list's, the
// Security panel's): an alert region that is on the page while the section loads, its words taken once, and "Try
// again", which hands the focus to the section's heading first (the button goes when pressed) and reads the
// setting again - a read that fails again empties the region first, so it is read out again.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { deferred } from "../test/server.js";
import { ALERT_JO, PAGE, page, section } from "../test/signInCountries.jsx";

const BUSY = { status: 500, body: { detail: "The database is busy." } };
const FAILED = "Couldn't load the sign-in countries: The database is busy.";
// the section's panel while it loads or after its read failed (no form yet)
async function panel() {
  const heading = await screen.findByRole("heading", { name: "Sign-in countries" });
  return heading.closest(".panel");
}
// every text a region takes from now on
function heard(box) {
  const took = [];
  new MutationObserver(() => took.push(box.textContent))
    .observe(box, { childList: true, characterData: true, subtree: true });
  return took;
}

describe("the section's failed read (FX134)", () => {
  test("is said in an alert region that is there while it loads - the same element, its words taken once",
    async () => {
      const held = deferred();
      page({ [PAGE]: () => held.promise });
      const sec = await panel();
      expect(within(sec).getByText("Loading...")).toBeInTheDocument();
      const alert = within(sec).getByRole("alert");                  // there before any failure, empty
      expect(alert).toHaveTextContent(/^$/);
      const took = heard(alert);
      held.resolve(BUSY);
      await waitFor(() => expect(alert).toHaveTextContent(FAILED));
      expect(within(sec).getByRole("alert")).toBe(alert);           // the role did not come with the words
      expect(took.filter(Boolean)).toEqual([FAILED]);
      expect(within(sec).queryByText("Loading...")).toBeNull();
    });

  test("Try again: the focus on the section's heading first, the setting read again - and the section drawn",
    async () => {
      const { server, user } = page({ [PAGE]: [BUSY, { body: ALERT_JO }] });
      const sec = await panel();
      const heading = within(sec).getByRole("heading", { name: "Sign-in countries" });
      await user.click(await within(sec).findByRole("button", { name: "Try again" }));
      expect(document.activeElement).toBe(heading);                 // the button went: the focus on the heading
      const drawn = await section();
      expect(server.sent(PAGE)).toHaveLength(2);
      expect(within(drawn).queryByRole("button", { name: "Try again" })).toBeNull();
      // the heading keeps the focus - and stays focusable (a browser takes the focus from one that stops being)
      expect(document.activeElement).toBe(within(drawn).getByRole("heading", { name: "Sign-in countries" }));
      expect(document.activeElement.getAttribute("tabindex")).toBe("-1");
    });

  test("Try again that fails again: the region is emptied, then says it again - read out again", async () => {
    const again = deferred();
    const { user } = page({ [PAGE]: [BUSY, () => again.promise] });
    const sec = await panel();
    const alert = within(sec).getByRole("alert");
    await waitFor(() => expect(alert).toHaveTextContent(FAILED));
    const took = heard(alert);
    await user.click(within(sec).getByRole("button", { name: "Try again" }));
    expect(alert).toHaveTextContent(/^$/);                         // emptied while it reads again
    expect(within(sec).getByText("Loading...")).toBeInTheDocument();
    again.resolve({ status: 503, body: { detail: "Still busy." } });
    await waitFor(() => expect(alert).toHaveTextContent("Couldn't load the sign-in countries: Still busy."));
    expect(took).toEqual(["", "Couldn't load the sign-in countries: Still busy."]);
    expect(document.activeElement).toBe(within(sec).getByRole("heading", { name: "Sign-in countries" }));
  });
});
