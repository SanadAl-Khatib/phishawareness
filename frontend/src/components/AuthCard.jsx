import React, { useEffect, useRef } from "react";
import ThemeSwitch from "./ThemeSwitch.jsx";
import { Mark } from "./icons.jsx";
import { PRODUCT, titleOf } from "../product.js";

// The card every signed-out screen sits in: sign-in, forgot password,
// first-run setup and the account link page. These screens change without a
// page load, so each new title takes the focus to its heading - keyboard and
// screen-reader users land on the new screen, not on the page body (WCAG
// 2.4.3, review FX8).
// `heading`: a ref the screen keeps to the heading, to send the focus there
// itself - before a control that has it removes itself (review FX4).
// `describedBy`: the id of what the screen has to tell first (the password
// form's notice) - said with the heading, where the focus goes (BD50-1, N904).
export default function AuthCard({ title, sub, children, heading: given, describedBy }) {
  const own = useRef(null);
  const heading = given || own;
  useEffect(() => { heading.current?.focus(); }, [title, heading]);
  useEffect(() => { document.title = titleOf(title); }, [title]);     // WCAG 2.4.2 (N706)
  return (
    <div className="login-wrap">
      <main className="login-card panel fade-in">
        <div className="panel-body">
          <div className="brandmark">
            <Mark />
            <div>
              <div className="title">{PRODUCT}</div>
              <div className="subtitle">Risk scoring &amp; analytics</div>
            </div>
          </div>
          <div className="login-divider" aria-hidden="true" />
          <h1 className="login-title" ref={heading} tabIndex={-1} aria-describedby={describedBy}>{title}</h1>
          {sub && <div className="login-sub">{sub}</div>}
          {children}
          {/* last in the card: the screen's own work comes first (Phase 8, S5) */}
          <div className="card-foot"><ThemeSwitch /></div>
        </div>
      </main>
    </div>
  );
}
