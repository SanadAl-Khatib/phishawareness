// useSaid (hooks.js): what a live region says. A region whose text does not
// change is not announced, so every sentence goes into an EMPTIED region a
// moment later - the same one said twice is heard twice (Phase 6b review A7).
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { useSaid } from "./hooks.js";

describe("useSaid", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  const region = () => {
    const { result, unmount } = renderHook(() => useSaid());
    return {
      text: () => result.current[0],
      say: (next) => act(() => result.current[1](next)),
      after: (ms) => act(() => { vi.advanceTimersByTime(ms); }),
      unmount,
    };
  };

  test("starts empty, and a sentence is in it a tenth of a second later", () => {
    const r = region();
    expect(r.text()).toBe("");
    r.say("Copied.");
    expect(r.text()).toBe("");
    r.after(99);
    expect(r.text()).toBe("");
    r.after(1);
    expect(r.text()).toBe("Copied.");
  });

  test("the same sentence again: emptied at once, then said again", () => {
    const r = region();
    r.say("Copied.");
    r.after(100);
    r.say("Copied.");
    expect(r.text()).toBe("");
    r.after(100);
    expect(r.text()).toBe("Copied.");
  });

  test("another sentence takes the place of the last one the same way", () => {
    const r = region();
    r.say("Copied.");
    r.after(100);
    r.say("Could not copy it.");
    expect(r.text()).toBe("");
    r.after(100);
    expect(r.text()).toBe("Could not copy it.");
  });

  test("a sentence on its way is dropped by the next one", () => {
    const r = region();
    r.say("Save them first.");
    r.after(50);
    r.say("");                      // what it was about is over
    r.after(50);                    // the first one's moment has come ...
    expect(r.text()).toBe("");      // ... and it is not said
    r.after(200);
    expect(r.text()).toBe("");
  });

  test("saying nothing empties the region and leaves it empty", () => {
    const r = region();
    r.say("Copied.");
    r.after(100);
    r.say("");
    expect(r.text()).toBe("");
    r.after(200);
    expect(r.text()).toBe("");
  });

  test("its say stays the same function from render to render", () => {
    const { result, rerender } = renderHook(() => useSaid());
    const first = result.current[1];
    rerender();
    expect(result.current[1]).toBe(first);
  });
});
