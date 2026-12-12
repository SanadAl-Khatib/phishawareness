// The window as the console's media queries hear it - jsdom has no layout, so matchMedia is answered here (the code
// review's RC3: ONE stub, where each test file had its own). `fakeMedia({ phone, narrow, light })`: a phone's width
// (760 px or less - a phone is narrow too), a narrow window (1080 px or less, where the rail folds by itself), the
// system's light theme (`light: false` - the dark one; not given - neither query matches). Any other query does not
// match. `set({ ... })` changes the window while the page is open: each query whose answer changes tells its
// listeners, as a browser does.
import { act } from "@testing-library/react";
import { vi } from "vitest";

export function fakeMedia(state = {}) {
  const now = { ...state };
  const answer = (media) => {
    if (media === "(max-width: 760px)") return !!now.phone;
    if (media === "(max-width: 1080px)") return !!(now.phone || now.narrow);
    if (media === "(prefers-color-scheme: light)") return now.light === true;
    if (media === "(prefers-color-scheme: dark)") return now.light === false;
    return false;
  };
  const queries = [];
  vi.stubGlobal("matchMedia", (media) => {
    const heard = new Set();
    const query = { media, get matches() { return answer(media); },
                    addEventListener: (type, f) => heard.add(f), removeEventListener: (type, f) => heard.delete(f) };
    queries.push({ query, heard, was: answer(media) });
    return query;
  });
  return {
    set(next) {
      Object.assign(now, next);
      act(() => {
        for (const q of queries) {
          const matches = q.query.matches;
          if (matches !== q.was) {
            q.was = matches;
            q.heard.forEach((f) => f({ matches, media: q.query.media }));
          }
        }
      });
    },
  };
}

// ... at a width in px: a phone at 760 or less, narrow at 1080 or less
export const windowAt = (px) => fakeMedia({ phone: px <= 760, narrow: px <= 1080 });
