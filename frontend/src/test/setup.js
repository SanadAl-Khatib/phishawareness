// Runs before every console test file (vite.config.js `test.setupFiles`).
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setImmediate } from "node:timers";
import { afterEach, expect } from "vitest";
import { pageOpenedSignedOut } from "../api.js";
import { pageLoadedAfresh } from "../away.js";
import { takeUnexpected } from "./server.js";

// Every test types and clicks with no delay between keys (review FX120, N731): user-event's default hands the event
// loop back after each key and click, and under load each turn waits for the CPU - a test that typed two sign-ins
// took 2-4 s alone and 8-12 s beside three full runs, past Vitest's 5 s (FX119) - and a test that runs out of time
// goes on typing into the NEXT test's focused field. With no delay each string goes in at one go.
// But each ACTION (a click, a string typed) waits for the event loop to turn once first, as a person never acts in
// the instant a screen appears: what React scheduled for that screen runs first - its effects, such as AuthCard
// taking the focus to the new heading. Without that turn, typing that began at once lost its keys to that move ("o"
// of "  op@example.test" - the next keys went to the heading). A timer's turn, then an immediate's: React's
// scheduler runs its work as an immediate. Here once, for every `userEvent.setup()`; a test that wants a delay
// passes its own.
const settle = async () => {
  await new Promise((resolve) => { setTimeout(resolve, 0); });
  await new Promise((resolve) => { setImmediate(resolve); });
};
const ACTIONS = ["click", "dblClick", "tripleClick", "type", "keyboard", "clear", "paste", "tab", "hover", "unhover",
                 "pointer", "selectOptions", "deselectOptions", "upload", "copy", "cut"];
const setupUser = userEvent.setup;
userEvent.setup = (options = {}) => {
  const user = setupUser({ delay: null, ...options });
  for (const name of ACTIONS) {
    const action = user[name];
    if (typeof action === "function") {
      user[name] = async (...args) => {
        await settle();
        return action(...args);
      };
    }
  }
  return user;
};

afterEach(() => {
  cleanup();
  // Every test starts signed out, on a plain address - and on a tab that shows
  // no account yet (api.js keeps that for the whole test file otherwise).
  localStorage.clear();
  pageOpenedSignedOut();             // the next test's page opens with nobody signed in (RS3)
  pageLoadedAfresh();                // ... and with no cover of the last one's (G1: only a reload ends some)
  window.history.replaceState(null, "", "/");
  document.cookie.split(";").forEach((c) => {
    const name = c.split("=")[0].trim();
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  });
  // A request no test expected is a failure, not a silent 500.
  expect(takeUnexpected()).toEqual([]);
});
