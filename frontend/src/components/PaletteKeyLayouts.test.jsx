// Phase 8's fix round, R-8: Ctrl+K opens the command palette on every keyboard layout. A layout that writes no Latin
// letters (Arabic, Hebrew, Russian, Greek) gives the K key another `key` ("ن", "ל", "л", "κ"): there the key is
// known by its place (`code` "KeyK"). A Latin layout is read by its letter, as before - Dvorak's Ctrl+T (whose key
// sits where QWERTY's K is) stays the browser's own.
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } };
const palette = () => screen.queryByRole("dialog", { name: "Search the console" });

async function console_() {
  window.history.replaceState(null, "", "/");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer(READS);
  render(<App />);
  await screen.findByRole("banner");
}
// the key pressed with Ctrl; `true` when the page let the browser have it (not prevented)
const press = (key, code) => fireEvent.keyDown(document, { key, code, ctrlKey: true });

describe("Ctrl+K on every keyboard layout (R-8)", () => {
  test.each([["a Russian", "л"], ["an Arabic", "ن"], ["a Hebrew", "ל"], ["a Greek", "κ"]])(
    "%s layout: the K key opens it - and closes it", async (_, key) => {
      await console_();
      expect(press(key, "KeyK")).toBe(false);
      expect(palette()).not.toBeNull();
      press(key, "KeyK");
      expect(palette()).toBeNull();
    });

  test("a Latin layout is read by its letter: Dvorak's K opens it", async () => {
    await console_();
    press("k", "KeyV");
    expect(palette()).not.toBeNull();
  });

  test("Caps Lock on: the letter K, as written", async () => {
    await console_();
    press("K", "KeyV");
    expect(palette()).not.toBeNull();
  });

  test("Dvorak's Ctrl+T - its key where QWERTY's K is - stays the browser's", async () => {
    await console_();
    expect(press("t", "KeyK")).toBe(true);
    expect(palette()).toBeNull();
  });
});
