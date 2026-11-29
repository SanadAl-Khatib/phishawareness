// The window's width as the console's media queries hear it - jsdom has no layout, so matchMedia is answered here:
// every "(max-width: <n>px)" query matches while the width is n px or less; any other query (a theme, a motion
// setting) does not.
import { vi } from "vitest";

export function windowAt(px) {
  vi.stubGlobal("matchMedia", (media) => {
    const max = /^\(max-width:\s*(\d+)px\)$/.exec(media);
    return { media, matches: !!max && px <= Number(max[1]), addEventListener() {}, removeEventListener() {} };
  });
}
