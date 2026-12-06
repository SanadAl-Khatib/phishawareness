import React, { useEffect, useRef } from "react";
import { screenReplaced } from "../away.js";
import { titleOf } from "../product.js";

// One safety net around the whole console (the user's Gate 2 answer E2; N649): an error while a page is drawn
// shows this card - a heading, one sentence, "Reload" - never a blank page. The focus goes to the heading, which
// the sentence describes, so it is heard once (no live region besides); it sits in the signed-out cards' layout,
// which holds at 320 px. The error is written to the browser's console - its name, its message and where among the
// components it happened - never the page's text, the props or the state. What a boundary does NOT catch (React):
// an error in an event handler, in asynchronous code (a timer, a promise - every request's answer), or in this
// card itself. The console's lists keep saying a failed read themselves (review FX47, FX90, FX106).
export const TITLE = "This page could not be shown";
export const SAID = "The console hit an error while drawing it. Reload to go on - anything typed and not yet saved "
  + "has to be typed again.";
const LOGGED = "The console could not draw this page:";

function Card() {
  const heading = useRef(null);
  useEffect(() => {
    document.title = titleOf(TITLE);          // the page says what it shows, as every card does (FR1, RA14 / RR8)
    screenReplaced();                         // drawn: a covered page's cover goes - this card holds no account (G1)
    heading.current?.focus();
  }, []);
  return (
    <div className="login-wrap">
      <main className="login-card panel">
        <div className="panel-body">
          <h1 className="login-title" ref={heading} tabIndex={-1} aria-describedby="draw-failed-text">{TITLE}</h1>
          <p id="draw-failed-text" className="login-sub">{SAID}</p>
          <button type="button" className="primary-btn" onClick={() => window.location.reload()}>Reload</button>
        </div>
      </main>
    </div>
  );
}

export default class DrawFailed extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error, info) {
    // what failed and where - never the page's text, the props or the state
    console.error(`${LOGGED} ${error?.name || "Error"}: ${error?.message || ""}`, info?.componentStack || "");
  }

  render() {
    return this.state.failed ? <Card /> : this.props.children;
  }
}
