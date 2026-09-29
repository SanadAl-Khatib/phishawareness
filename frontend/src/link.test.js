import { describe, expect, test } from "vitest";
import { takeLinkToken } from "./link.js";

const TOKEN = "Abc_def-0123456789abcdefghijklmnopqrstuvwxy";   // 43 characters, like the server's

describe("the token in an account link", () => {
  test("is taken once and removed from the address bar without a new history entry", () => {
    window.history.replaceState(null, "", `/console/?tab=x#link=${TOKEN}`);
    const entries = window.history.length;
    expect(takeLinkToken()).toBe(TOKEN);
    expect(window.location.hash).toBe("");
    expect(window.location.pathname + window.location.search).toBe("/console/?tab=x");
    expect(window.location.href).not.toContain(TOKEN);
    expect(window.history.length).toBe(entries);
    expect(takeLinkToken()).toBeNull();                  // gone for good
  });

  test("an address without a link is left alone", () => {
    window.history.replaceState(null, "", "/#overview");
    expect(takeLinkToken()).toBeNull();
    expect(window.location.hash).toBe("#overview");
  });

  test("a damaged link is removed too, and reads as an unusable one", () => {
    window.history.replaceState(null, "", "/#link=abc%20def<script>");
    expect(takeLinkToken()).toBe("");
    expect(window.location.hash).toBe("");
  });
});
