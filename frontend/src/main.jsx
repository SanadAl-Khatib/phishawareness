import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { installAway } from "./away.js";
import { takeLinkToken } from "./link.js";
import { followTheme, showTheme } from "./theme.js";
import "./styles.css";

// Before the first render: an account link's token leaves the address bar at once.
const initialLink = takeLinkToken();
// the theme public/theme-boot.js set before the first paint, kept right while the page runs (Phase 8, S5)
showTheme();
followTheme();
// A page the browser gives back from its back-forward cache shows nothing of the account until the server confirms
// the sign-in (Phase 8, G1): its leaving and its return are heard from the start, before the first draw
installAway();

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App initialLink={initialLink} />
  </React.StrictMode>
);
