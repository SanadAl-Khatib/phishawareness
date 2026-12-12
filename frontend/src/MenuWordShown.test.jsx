// Phase 8, the fourth browser look's B4-6 with the manager's N1518. The place sentence tells a person on a phone
// "Menu, then Account" (N1507) - but the console's phone bar showed only an icon there: the word "Menu" was its name
// for a screen reader alone. The button shows the word beside its icon, as the portal page does, so the sentence is
// true to the eye: the word is its name (no other label - what is seen is what is named), the icon hidden from a
// screen reader; at a phone's width the button has room for both, and stays a 44 px target. Only fetch and matchMedia
// are replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { declsOf, media } from "./test/css.js";
import { accountBlock, fakeServer, signIn } from "./test/server.js";
import { fakeMedia } from "./test/window.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const menu = () => screen.getByRole("button", { name: "Menu" });

async function phone() {
  fakeMedia({ phone: true });
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer(Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])));
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}

describe("the phone bar's Menu shows its word (B4-6, N1518)", () => {
  test("the word Menu beside its icon - its name, and no other label", async () => {
    await phone();
    expect(menu()).toHaveTextContent(/^Menu$/);
    expect(menu()).not.toHaveAttribute("aria-label");
    expect(menu().querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  // the place sentence's "(on a phone: Menu, then Account)" (WhereSecurity.test.jsx pins its words), by sight
  test("the place sentence's way is the one seen: the word Menu, then Account", async () => {
    const user = await phone();
    await user.click(screen.getByText("Menu", { selector: ".menu-btn span" }));
    expect(within(accountBlock()).getByRole("link", { name: "Account" })).toBeVisible();
  });

  test("at a phone's width it has room for the word beside the icon, and stays a 44 px target", () => {
    const rules = declsOf(media("(max-width: 760px)"), ".menu-btn");
    expect(rules).toMatch(/display:\s*inline-grid/);
    expect(rules).toMatch(/grid-auto-flow:\s*column/);
    expect(rules).toMatch(/gap:\s*8px/);
    expect(rules).toMatch(/min-width:\s*44px/);
    expect(rules).not.toMatch(/(^|[^-])width:\s*44px/);                       // a fixed 44 px would cut the word
    expect(rules).toMatch(/padding:\s*0 12px/);
    expect(rules).toMatch(/(^|[^-])height:\s*44px/);
  });
});
