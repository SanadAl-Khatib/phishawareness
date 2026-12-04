// Phase 8, the fourth browser look's B4-3 (MEDIUM, WCAG 2.4.11 - N1553 seen in a browser), with the manager's call
// N1516: toasts that stay until dismissed (A-12) made, at 320 px, a band 163 px tall at the window's foot, and Tab
// landed on controls wholly under it. The stack takes room and never covers what has the focus: while toasts are
// shown the page keeps their band's height free at its foot (the content's end), a control that takes the focus is
// scrolled clear of them (a margin at its foot as tall), and a control that has the focus when a toast comes over it
// is scrolled clear too. The toasts still stay until dismissed. jsdom has no layout: the band's place is the stack's
// box (replaced here, as the outermost I/O of a layout), and the sheet's rules are read.
import React from "react";
import { act, fireEvent, render, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { toasts } from "../notify.js";
import { rulesFor } from "../test/css.js";
import Toasts from "./Toasts.jsx";

const stack = () => document.querySelector(".toasts");
const room = () => document.documentElement.style.getPropertyValue("--toasts-room");
const FOCUSABLE = [".main a[href]", ".main button", ".main input", ".main select", ".main textarea",
  ".main [tabindex]"];
// the window 740 px tall; the stack's band from `top` to the window's foot; a control of `.main` at `at`
function layout(top, at = { top: 100, bottom: 140 }) {
  vi.spyOn(window, "innerHeight", "get").mockReturnValue(740);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function rect() {
    if (this.classList?.contains("toasts")) {
      const shown = this.querySelectorAll(".toast").length;
      return shown ? { top, bottom: 724, height: 724 - top, left: 16, right: 304, width: 288 }
        : { top: 724, bottom: 724, height: 0, left: 16, right: 304, width: 288 };
    }
    if (this.dataset?.at) return { ...at, height: at.bottom - at.top, left: 16, right: 200, width: 184 };
    if (this.closest?.(".toast")) return { top: 680, bottom: 710, height: 30, left: 260, right: 290, width: 30 };
    return { top: 0, bottom: 0, height: 0, left: 0, right: 0, width: 0 };
  });
}
const drawn = () => render(
  <div className="shell"><main className="workspace"><div className="main">
    <h1 tabIndex={-1}>People</h1><button type="button" data-at="row">Zaid Barakat</button>
  </div><Toasts /></main></div>);

afterEach(() => { vi.restoreAllMocks(); });

describe("toasts never cover what has the focus (B4-3, N1516)", () => {
  test("toasts shown: the page keeps their band's height free at its foot; none shown: none kept", () => {
    layout(561);
    drawn();
    expect(room()).toBe("0px");
    act(() => { toasts.exported(1); toasts.exported(2); toasts.exported(3); });
    expect(room()).toBe("179px");                                          // 740 - 561
    for (const button of within(stack()).getAllByRole("button")) fireEvent.click(button);
    expect(room()).toBe("0px");
  });

  test("the room follows the band: a window resized is measured again", () => {
    layout(561);
    drawn();
    act(() => { toasts.exported(1); });
    vi.spyOn(window, "innerHeight", "get").mockReturnValue(900);
    act(() => { window.dispatchEvent(new Event("resize")); });
    expect(room()).toBe("339px");                                          // 900 - 561
  });

  test("the stack gone (another view): nothing is kept", () => {
    layout(561);
    const { unmount } = drawn();
    act(() => { toasts.exported(1); });
    unmount();
    expect(room()).toBe("");
  });

  test("the sheet: the content keeps the room at its end; each of its controls a margin as tall at its foot", () => {
    expect(rulesFor("html")).toMatch(/--toasts-room:\s*0px/);                 // none kept until Toasts says
    expect(rulesFor(".main::after")).toMatch(/height:\s*var\(--toasts-room\)/);
    expect(rulesFor(".main::after")).toMatch(/content:\s*""/);
    for (const selector of FOCUSABLE) {
      expect(rulesFor(selector), selector).toMatch(/scroll-margin-bottom:\s*var\(--toasts-room\)/);
    }
  });

  test("a toast that comes over the control with the focus: that control is scrolled clear", () => {
    layout(561, { top: 640, bottom: 684 });                                // under the band to come
    drawn();
    const row = document.querySelector("[data-at]");
    row.scrollIntoView = vi.fn();
    row.focus();
    act(() => { toasts.exported(1); });
    expect(row.scrollIntoView).toHaveBeenCalledWith({ block: "nearest" });
  });

  test("... one above the band, or a focus outside the content, is left where it is", () => {
    layout(561, { top: 100, bottom: 140 });
    drawn();
    const row = document.querySelector("[data-at]");
    row.scrollIntoView = vi.fn();
    row.focus();
    act(() => { toasts.exported(1); });
    expect(row.scrollIntoView).not.toHaveBeenCalled();
    const dismiss = within(stack()).getByRole("button", { name: "Dismiss: Exported 1 selected person." });
    dismiss.scrollIntoView = vi.fn();
    dismiss.focus();                                                       // in the stack itself (F8 took it there)
    act(() => { toasts.exported(2); });
    expect(dismiss.scrollIntoView).not.toHaveBeenCalled();
  });
});
