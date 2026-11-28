import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { takeLinkToken } from "./link.js";
import { followTheme, showTheme } from "./theme.js";
import "./styles.css";

// Before the first render: an account link's token leaves the address bar at once.
const initialLink = takeLinkToken();
// the theme public/theme-boot.js set before the first paint, kept right while the page runs (Phase 8, S5)
showTheme();
followTheme();

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App initialLink={initialLink} />
  </React.StrictMode>
);
