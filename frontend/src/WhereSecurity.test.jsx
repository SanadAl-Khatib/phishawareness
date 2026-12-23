// Phase 8, S14 with the manager's call N1507: the layout moved Account out of the top right - it is in the side menu
// (a folded rail: its icon, named and with its tooltip; on a phone: behind Menu). Every place of the console that says
// where Security is says it as it now is, word for word as the backend's emails and the portal (N1507):
// "In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page."
// The old "(top right)" is nowhere in the console or its guide.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import SignedOut from "./components/SignedOut.jsx";

const WHERE = "In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that "
  + "page.";
const src = join(process.cwd(), "src");
const guide = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8");
const flat = (text) => text.replace(/\s+/g, " ");
function sources(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(js|jsx)$/.test(name) && !/\.test\.(js|jsx)$/.test(name) ? [path] : [];
  });
}

describe("where Security is, as the console is laid out now (S14, N1507)", () => {
  test.each([
    ["different_browser", "You were signed out because this sign-in was used from another browser. If that wasn't "
      + `you, sign in again and go to Security. ${WHERE}`],
    ["network_code_failed", "You were signed out because wrong codes were typed for this sign-in from a network it "
      + `had not used. If that wasn't you, sign in again and go to Security. ${WHERE}`],
  ])("the signed-out screen %s says it", (code, said) => {
    render(<SignedOut reason={{ code, detail: "", where: null }} onSignIn={() => {}} onForgot={() => {}} />);
    expect(screen.getByText(said)).toBeInTheDocument();
  });

  test("the administrators' guide says it - the sentence, and the Security page's place", () => {
    expect(flat(guide)).toContain(`says where it is: "${WHERE}"`);
    expect(flat(guide)).toContain("### The Security page Every role has it: **Account**, in the side menu.");
  });

  test("\"top right\" is nowhere in the console's code or its guide", () => {
    const left = sources(src).filter((file) => /top right/i.test(readFileSync(file, "utf-8")))
      .map((file) => file.slice(src.length + 1));
    expect(left).toEqual([]);
    expect(guide).not.toMatch(/top right/i);
  });
});
