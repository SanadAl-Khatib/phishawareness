// Phase 8's fix round, T8 (found by C5): the notice line's Dismiss removes the line - and itself with it. Pressed by
// keyboard, the focus fell to the page body; the next Tab started from the top. It goes to the view's name now (the
// line is about the page - FX4's rule for the note about recovery codes: the focus goes to what it was about). A
// Dismiss that never had the focus (a click in Safari) moves nothing. Only fetch is replaced.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { fakeServer, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE]));
const FAILED = "Recompute failed: The scoring service is down.";
const h1 = () => screen.getByRole("heading", { level: 1 });
const line = () => screen.queryByText(FAILED, { selector: ".main .banner" });

async function failedRecompute() {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  fakeServer({ ...READS, "POST /api/v1/tenants/t1/recompute": { status: 500,
                                                                 body: { detail: "The scoring service is down." } } });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(screen.getByRole("button", { name: /Recompute/ }));
  await screen.findByText(FAILED, { selector: ".main .banner" });
  return user;
}

describe("the notice line's Dismiss never drops the focus to the page body (T8)", () => {
  test("pressed by keyboard: the line goes, the focus to the view's name", async () => {
    const user = await failedRecompute();
    act(() => { within(line()).getByRole("button", { name: "Dismiss error" }).focus(); });
    await user.keyboard("{Enter}");
    expect(line()).toBeNull();
    expect(document.activeElement).not.toBe(document.body);
    expect(h1()).toHaveFocus();
  });

  test("a click that gave it no focus moves nothing", async () => {
    await failedRecompute();
    const recompute = screen.getByRole("button", { name: /Recompute/ });
    act(() => { recompute.focus(); });
    fireEvent.click(within(line()).getByRole("button", { name: "Dismiss error" }));
    await act(async () => {});
    expect(line()).toBeNull();
    expect(recompute).toHaveFocus();
  });
});
