import React, { useEffect, useState } from "react";
import { THEME_EVENT, chooseTheme } from "../theme.js";

// The switch "Dark mode" (Phase 8, S5; N707): a button with role="switch" whose visible words are always its name -
// a voice user says what they see (WCAG 2.5.3) - and whose aria-checked says whether the dark palette is on. Every
// switch on the page follows the page's theme (theme.js says THEME_EVENT when it changes: this switch, another one,
// the system's setting, another tab).
const isDark = () => document.documentElement.getAttribute("data-theme") !== "light";

// `title`: its words as a tooltip, where they are not seen (the folded rail)
export default function ThemeSwitch({ title }) {
  const [dark, setDark] = useState(isDark);
  useEffect(() => {
    const follow = () => setDark(isDark());
    window.addEventListener(THEME_EVENT, follow);
    follow();                                   // a change between the first draw and now
    return () => window.removeEventListener(THEME_EVENT, follow);
  }, []);
  return (
    <button type="button" role="switch" aria-checked={dark} className="theme-switch" title={title}
            onClick={() => chooseTheme(dark ? "light" : "dark")}>
      <span className="switch-track" aria-hidden="true"><span className="switch-knob" /></span>
      <span className="switch-label">Dark mode</span>
    </button>
  );
}
