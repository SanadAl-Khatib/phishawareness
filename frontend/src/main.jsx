import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { takeLinkToken } from "./link.js";
import "./styles.css";

// Before the first render: an account link's token leaves the address bar at once.
const initialLink = takeLinkToken();

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App initialLink={initialLink} />
  </React.StrictMode>
);
