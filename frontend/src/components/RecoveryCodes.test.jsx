// The recovery codes of two-step sign-in, shown once (Phase 6b): listed,
// copied or saved as a text file - and the person says when they have them.
import React from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import RecoveryCodes, { REVOKE_AFTER_MS } from "./RecoveryCodes.jsx";
import { localDate } from "../time.js";
import { announced } from "../test/server.js";

const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH", "JJJJ-KKKK-LLLL-MMMM"];

function shown(props = {}) {
  const onDone = vi.fn();
  const user = userEvent.setup();               // also gives this window a clipboard
  render(<RecoveryCodes codes={CODES} email="op@example.test" onDone={onDone} {...props} />);
  return { onDone, user };
}

test("lists every code once, in the server's order, and says what they are for", () => {
  shown();
  const list = screen.getByRole("list", { name: "Recovery codes" });
  expect(list).toHaveAttribute("role", "list");       // said outright: Safari drops it from a list without bullets
  expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual(CODES);
  expect(screen.getByText("Each of these codes signs you in once when you cannot use your authenticator "
                          + "app. They are shown only now - keep them somewhere safe, not on the phone "
                          + "that has the app.")).toBeInTheDocument();
  expect(screen.getByRole("status")).toBeEmptyDOMElement();            // there before anything is said
});

test("Copy puts them on the clipboard, one per line, and says so", async () => {
  const { user } = shown();
  await user.click(screen.getByRole("button", { name: "Copy" }));
  await announced("status", "Copied.");
  expect(await navigator.clipboard.readText()).toBe(CODES.join("\n"));
});

test("a browser that refuses to copy says how to do it by hand", async () => {
  const { user } = shown();
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
  await user.click(screen.getByRole("button", { name: "Copy" }));
  await announced("status", "Could not copy them - select the codes and copy them yourself.");
});

test("so does a browser without a clipboard (a page not served over HTTPS)", async () => {
  const { user } = shown();
  const real = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
  try {
    await user.click(screen.getByRole("button", { name: "Copy" }));
    await announced("status", "Could not copy them - select the codes and copy them yourself.");
  } finally {
    if (real) Object.defineProperty(navigator, "clipboard", real);
    else delete navigator.clipboard;
  }
});

test("Download saves them as a text file that says whose they are and when they were made", async () => {
  shown();
  const made = [];
  const clicked = [];
  const { createObjectURL, revokeObjectURL } = URL;
  URL.createObjectURL = (blob) => { made.push(blob); return "blob:recovery-codes"; };
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() {
    clicked.push({ name: this.download, href: this.getAttribute("href"), inPage: this.isConnected });
  });
  const button = screen.getByRole("button", { name: "Download as a text file" });
  vi.useFakeTimers();
  let madeOn;
  try {
    fireEvent.click(button);
    // the day the file was made, read on the clock it was made by (review FX96: read again after the real clock is
    // back, a midnight between the two reads gave another day)
    madeOn = localDate(new Date().toISOString());
    expect(clicked).toEqual([{ name: "phishawareness-recovery-codes.txt", href: "blob:recovery-codes",
                               inPage: true }]);
    // the file's address lives on a while: a browser may fetch it after the click (review FX9)
    vi.advanceTimersByTime(REVOKE_AFTER_MS - 1);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:recovery-codes");
  } finally {
    vi.useRealTimers();
    URL.createObjectURL = createObjectURL;
    URL.revokeObjectURL = revokeObjectURL;
  }
  expect(made).toHaveLength(1);
  expect(made[0].type).toBe("text/plain");
  expect(await made[0].text()).toBe([
    "PhishAwareness recovery codes for op@example.test",
    `Made on ${madeOn}. Earlier codes of this account no longer work.`,
    "",
    ...CODES,
    "",
    "Each code signs you in once when you cannot use your authenticator app.",
    "Keep this file somewhere safe - not on the phone that has the app.",
    "",
  ].join("\r\n"));
  expect(document.querySelector("a[download]")).toBeNull();           // nothing is left in the page
  // the page cannot know that the browser saved it (a blocked download): it says what it did (review FX9)
  await announced("status", "Download started - check that phishawareness-recovery-codes.txt was saved.");
});

test("goes on only when the person says they have them", async () => {
  const { onDone, user } = shown();
  await user.click(screen.getByRole("button", { name: "Copy" }));
  expect(onDone).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "I have saved them" }));
  expect(onDone).toHaveBeenCalledTimes(1);
});

test("the button to go on can be named by the screen that shows the codes", () => {
  shown({ doneLabel: "Done" });
  expect(screen.getByRole("button", { name: "Done" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "I have saved them" })).toBeNull();
});

test("a second Copy is announced again: the region is emptied first (review FX12)", async () => {
  const { user } = shown();
  await user.click(screen.getByRole("button", { name: "Copy" }));
  await announced("status", "Copied.");
  // every text the region takes from here on (review FX120): it is empty only until the 100 ms timer says it again
  // - looked for after the click, that moment was gone under load, and the empty region was never seen
  const region = screen.getByRole("status");
  const texts = [];
  const observer = new MutationObserver(() => texts.push(region.textContent));
  observer.observe(region, { childList: true, characterData: true, subtree: true });
  await user.click(screen.getByRole("button", { name: "Copy" }));
  await announced("status", "Copied.");
  observer.disconnect();
  expect(texts).toEqual(["", "Copied."]);
});
