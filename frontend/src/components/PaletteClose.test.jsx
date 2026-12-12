// Phase 8, the fourth browser look's B4-5 (MEDIUM, a touch phone) with the manager's call N1517: the command palette
// had no way out without a keyboard but choosing a result - it held no button, a tap on its backdrop did nothing (a
// modal dialog keeps its backdrop for the page) and the phone's Back is refused under a dialog (N1135, R-1). Now it has
// a Close button a finger reaches, and a tap outside it - a press that begins and ends on its backdrop - closes it; the
// focus goes back where it was. The other dialogs keep their backdrop as it was. Only fetch is replaced.
import React from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { media, rulesFor } from "../test/css.js";
import { fakeServer, signIn } from "../test/server.js";
import Dialog from "./Dialog.jsx";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const palette = () => screen.queryByRole("dialog", { name: "Search the console" });
const backdrop = () => palette().closest(".modal-scrim");
// a pointer's press that begins and ends on `el` - a finger's tap there
function press(el) {
  fireEvent.pointerDown(el);
  fireEvent.pointerUp(el);
  fireEvent.click(el);
}

async function opened() {
  window.history.replaceState(null, "", "/#/overview");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
  render(<App />);
  await screen.findByRole("banner");
  const user = userEvent.setup();
  const search = screen.getByRole("button", { name: /^Search/ });
  await user.click(search);
  await waitFor(() => expect(palette()).not.toBeNull());
  return { user, search };
}

describe("the command palette can be closed by touch (B4-5, N1517)", () => {
  test("its Close button closes it - the focus back on what opened it", async () => {
    const { user, search } = await opened();
    await user.click(within(palette()).getByRole("button", { name: "Close" }));
    expect(palette()).toBeNull();
    expect(search).toHaveFocus();
  });

  test("a tap outside it, on its backdrop, closes it", async () => {
    await opened();
    press(backdrop());
    expect(palette()).toBeNull();
  });

  test("a press that began inside it and ended outside (text dragged in its field) closes nothing", async () => {
    await opened();
    const field = within(palette()).getByRole("combobox");
    fireEvent.pointerDown(field);
    fireEvent.pointerUp(backdrop());
    fireEvent.click(backdrop());
    expect(palette()).not.toBeNull();
  });

  test("a press that began outside and ended inside closes nothing either", async () => {
    await opened();
    fireEvent.pointerDown(backdrop());
    fireEvent.pointerUp(within(palette()).getByRole("combobox"));
    fireEvent.click(backdrop());
    expect(palette()).not.toBeNull();
  });

  test("its Close is a finger's size on a touch screen", () => {
    const coarse = media("(pointer: coarse)");
    const decls = [...coarse.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
      .filter(([, s]) => s.split(",").map((x) => x.trim()).includes(".palette-close")).map(([, , d]) => d).join("\n");
    expect(decls).toMatch(/min-height:\s*44px/);
    expect(decls).toMatch(/min-width:\s*44px/);
    expect(rulesFor(".palette-head")).toMatch(/display:\s*flex/);
  });
});

describe("every other dialog keeps its backdrop for the page", () => {
  test("a tap on a modal's backdrop closes nothing", () => {
    const onCancel = vi.fn();
    render(<div className="shell"><Dialog title="Mark as reviewed?" onCancel={onCancel}><p>Sure?</p></Dialog></div>);
    act(() => { press(document.querySelector(".modal-scrim")); });
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { name: "Mark as reviewed?" })).toBeInTheDocument();
  });
});
