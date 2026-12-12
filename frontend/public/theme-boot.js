// The console's theme before the first paint (Phase 8, S5; N707) - a plain script in the page's <head>, from this
// site (no inline script), so a light system never sees a dark flash. The same rules as src/theme.js: the stored
// choice "light" or "dark" wins; another stored value counts as none and is removed; else the system's setting;
// else dark. src/theme.js keeps it right while the page runs.
(function () {
  var KEY = "phish_console_theme";
  var theme = null;
  try {
    var value = localStorage.getItem(KEY);
    if (value === "light" || value === "dark") theme = value;
    else if (value !== null) localStorage.removeItem(KEY);
  } catch { /* storage unavailable: nothing chosen */ }
  if (!theme) {
    try { theme = window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"; } catch { theme = "dark"; }
  }
  document.documentElement.setAttribute("data-theme", theme);
})();
