import React, { useEffect, useRef } from "react";

// The card every signed-out screen sits in: sign-in, forgot password,
// first-run setup and the account link page. These screens change without a
// page load, so each new title takes the focus to its heading - keyboard and
// screen-reader users land on the new screen, not on the page body (WCAG
// 2.4.3, review FX8).
export default function AuthCard({ title, sub, children }) {
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus(); }, [title]);
  return (
    <div className="login-wrap">
      <main className="login-card panel fade-in">
        <div className="panel-body">
          <div className="brandmark" style={{ marginBottom: 16 }}>
            <div className="glyph" aria-hidden="true">◇</div>
            <div>
              <div className="title">Phishing Risk Console</div>
              <div className="subtitle">Risk scoring &amp; analytics</div>
            </div>
          </div>
          <h1 className="login-title" ref={heading} tabIndex={-1}>{title}</h1>
          {sub && <div className="login-sub">{sub}</div>}
          {children}
        </div>
      </main>
    </div>
  );
}
