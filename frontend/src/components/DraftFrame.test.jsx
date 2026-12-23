// Phase 9c, K8-a (K8 - PLAN_PHASE9C_BUILD.md 5.7; BD-03; the gate's 4.4 and 4.10 (e)): DraftFrame - a draft in our
// fixed frame, every field React text. K8's sample draft shows in it, and R10's approval preview and demo inbox reuse
// it with its props exactly as 5.7 writes them: {senderName, senderAddress, subject, greeting, paragraphs, buttonLabel,
// signOff, link?, simulated, keptFrom?}. Whatever a field holds - a tag, a script, a character reference - is shown as
// the text it is, never made into an element (the output gate strips them on the server; the frame never relies on
// it). "Simulated - not written by Claude" wherever the simulated provider wrote it (simulated.py's LABEL); "Kept from
// <date>" for a kept draft (N3118); the button a link only for an http(s) address - our traced link (R3) - and never
// for another scheme (R10 checks the link's shape too, SR-14).
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import DraftFrame, { SIMULATED } from "./DraftFrame.jsx";
import { backend, pyStrings } from "../test/aiProvider.js";
import { localDate } from "../time.js";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";

const DRAFT = { senderName: "Payroll team", senderAddress: "payroll@example.test",
  subject: "Action needed: confirm your payroll details", greeting: "Hello,",
  paragraphs: ["Our records need one more check.", "Please confirm them today."], buttonLabel: "Confirm details",
  signOff: "Payroll team", simulated: false };
const frame = () => document.querySelector(".draft-frame");
// the frame's words in its order, each block's text
const blocks = () => [...frame().querySelectorAll("dt, dd, p")].map((el) => el.textContent);

describe("a draft in our fixed frame", () => {
  test("each field in its place: the sender and the address, the subject, the greeting, the paragraphs in order, the "
    + "button, the sign-off", () => {
    render(<DraftFrame {...DRAFT} />);
    expect(blocks()).toEqual(["From", "Payroll team <payroll@example.test>", "Subject",
      "Action needed: confirm your payroll details", "Hello,", "Our records need one more check.",
      "Please confirm them today.", "Confirm details", "Payroll team"]);
    expect(screen.queryByText(SIMULATED)).toBeNull();
    expect(screen.queryByText(/^Kept from/)).toBeNull();
  });

  test("a sender with no address (a sample draft: its sender is the draft's sender role): the name alone", () => {
    render(<DraftFrame {...DRAFT} senderAddress="" />);
    expect(blocks()[1]).toBe("Payroll team");
  });

  test("every field holding a tag, a script or a character reference shows it as text - no element is made", () => {
    const tags = (n) => `<b>bold ${n}</b> <script>alert(${n})</script> <img src=x onerror="alert(${n})"> `
      + "&amp; &#60;i&#62;";
    render(<DraftFrame senderName={tags(1)} senderAddress={tags(2)} subject={tags(3)} greeting={tags(4)}
                       paragraphs={[tags(5), tags(6)]} buttonLabel={tags(7)} signOff={tags(8)} simulated={false}
                       link="https://127.0.0.1:8000/sim/l?rid=abc" />);
    expect(blocks()).toEqual(["From", `${tags(1)} <${tags(2)}>`, "Subject", tags(3), tags(4), tags(5), tags(6), tags(7),
      tags(8)]);
    expect(frame().querySelectorAll("b, script, img, i")).toHaveLength(0);
    expect(screen.getByRole("link")).toHaveTextContent(tags(7));
  });

  test("the frame draws no HTML of its own making: no dangerouslySetInnerHTML, no innerHTML", () => {
    const source = readFileSync(join(process.cwd(), "src", "components", "DraftFrame.jsx"), "utf-8");
    expect(source).not.toMatch(/dangerouslySetInnerHTML|innerHTML|outerHTML|insertAdjacentHTML/);
  });

  test("simulated: labelled with the backend's own words (simulated.py LABEL)", () => {
    expect(SIMULATED).toBe(pyStrings(backend("ai", "simulated.py"), "LABEL"));
    render(<DraftFrame {...DRAFT} simulated />);
    expect(frame()).toHaveTextContent(SIMULATED);
  });

  test("a kept draft says when it was kept from", () => {
    render(<DraftFrame {...DRAFT} keptFrom="2026-12-01T09:30:00Z" />);
    expect(screen.getByText(`Kept from ${localDate("2026-12-01T09:30:00Z")}`)).toBeInTheDocument();
  });
});

describe("the button: a link only for an http(s) address", () => {
  test.each(["http://127.0.0.1:8000/sim/l?rid=abc", "https://[::1]:8000/sim/l?rid=abc"])("%s: a link, opened apart",
    (link) => {
      render(<DraftFrame {...DRAFT} link={link} />);
      const a = screen.getByRole("link", { name: "Confirm details" });
      expect(a).toHaveAttribute("href", link);
      expect(a).toHaveAttribute("target", "_blank");
      expect(a).toHaveAttribute("rel", "noopener noreferrer");
    });

  test.each([["no link", undefined], ["null", null], ["javascript:", "javascript:alert(1)"],
    ["data:", "data:text/html,<b>x</b>"], ["a relative address", "/sim/l?rid=abc"], ["a spaced scheme", " http://x"],
    ["not a text", 7]])("%s: the button's words, no link", (_, link) => {
    render(<DraftFrame {...DRAFT} link={link} />);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("Confirm details")).toBeInTheDocument();
    expect(frame().querySelector("[href]")).toBeNull();
  });
});
