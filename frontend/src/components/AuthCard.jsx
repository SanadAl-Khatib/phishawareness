import React from "react";

// The card every signed-out screen sits in: sign-in, forgot password,
// first-run setup and the account link page.
export default function AuthCard({ title, sub, children }) {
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
          <h1 className="login-title">{title}</h1>
          {sub && <div className="login-sub">{sub}</div>}
          {children}
        </div>
      </main>
    </div>
  );
}
