// Runs before every console test file (vite.config.js `test.setupFiles`).
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, expect } from "vitest";
import { setSession } from "../api.js";
import { takeUnexpected } from "./server.js";

afterEach(() => {
  cleanup();
  // Every test starts signed out, on a plain address - and on a tab that shows
  // no account yet (api.js keeps that for the whole test file otherwise).
  localStorage.clear();
  setSession(null);
  window.history.replaceState(null, "", "/");
  document.cookie.split(";").forEach((c) => {
    const name = c.split("=")[0].trim();
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  });
  // A request no test expected is a failure, not a silent 500.
  expect(takeUnexpected()).toEqual([]);
});
