/*
 * Phishing-Awareness Landing Beacon
 * ---------------------------------
 * Drops onto a SIMULATION landing page (hosted by GoPhish, run by your own
 * security team, against your own consenting employees) and reports the rich
 * interaction signals GoPhish cannot see on its own: dwell time, credential-
 * field focus, and typing-without-submitting. Those feed the compromise-depth
 * ladder in the scoring platform.
 *
 * PRIVACY - non-negotiable, and enforced by what this file does NOT do:
 *   - It never reads an input's .value. Not once. There is no code path here
 *     that can obtain what a person typed.
 *   - It attaches no character-level key logging. "Typing happened" is a single
 *     boolean; the characters are never inspected or transmitted.
 *   - The only number it ever sends is the seconds the page was shown.
 *   - It transmits: event type + (for dwell) seconds. Nothing else.
 *
 * WHEN it reports: the click-through at load, and a credential field's first
 * focus - each once. The stay (dwell): the seconds the page has been SHOWN,
 * within the platform's limits of 0 to 86,400 - counted from the start if the
 * page is shown, paused while it is hidden (another tab, the window
 * minimised, the page left or kept in the back-forward cache) and resumed
 * when it is shown again; a page opened in a background tab counts from its
 * first showing. It is reported once when it first passes 10 s - the
 * platform scores a stay only above 10 s - and again each time the page is
 * hidden, with "typed without submitting" when typing happened and the form
 * was not sent. So a visitor who switches tabs and comes back loses nothing,
 * a tab left open in the background adds nothing, and the platform keeps the
 * longest stay and each flag once. The time shown is read on the page's own
 * steady clock (performance.now), so the computer's clock set forward or back
 * meanwhile adds nothing to it and takes nothing away.
 *
 * If you ever find yourself tempted to send field contents "just for realism",
 * stop: that turns an awareness tool into a credential harvester, the backend
 * will reject it, and it is exactly what this project refuses to build.
 *
 * WHO the events belong to is GoPhish's per-recipient id (`rid`) - never an
 * email address. GoPhish puts it in every landing-page URL (?rid=...), and it
 * is random, so a colleague who reads this page's source cannot use it to put
 * events on someone else's record. A form submission is NOT reported from
 * here: GoPhish receives the form post itself and reports it through its
 * signed webhook, the only source the platform accepts for it.
 *
 * ---- Integration -------------------------------------------------------
 * Paste into the GoPhish landing page, BEFORE loading this script:
 *
 *   <script>
 *     window.PHISH_BEACON = {
 *       endpoint: "https://scoring.example.org/api/v1/integrations/beacon/events",
 *       tenantId: "<tenant-uuid>",
 *       token:    "<BEACON_INGEST_TOKEN>"     // matches the server's beacon token
 *     };
 *   </script>
 *   <script src="beacon.js" defer></script>
 *
 * The rid is read from the page URL automatically; set `rid: "{{.RId}}"` in
 * the config only if your landing page URL doesn't carry it. One snippet works
 * for every campaign that reuses the page - no campaign id needed.
 */
(function () {
  "use strict";

  var cfg = window.PHISH_BEACON || {};
  var rid = cfg.rid;
  if (!rid) {
    try { rid = new URLSearchParams(window.location.search).get("rid"); } catch (e) { rid = null; }
  }
  if (!cfg.endpoint || !cfg.tenantId || !rid) {
    // Misconfigured, or opened outside a campaign (no rid): stay silent
    // rather than spraying errors on a live page.
    return;
  }

  // The platform scores a stay only above this many seconds (its
  // DWELL_THRESHOLD_SECONDS), and accepts none longer than MOST_SECONDS.
  var PASSES_SECONDS = 10;
  var MOST_SECONDS = 86400;

  var typed = false;          // did ANY typing occur? (content never inspected)
  var focusedField = false;   // did a credential-ish field get focus?
  var submitted = false;
  var sentClick = false;
  var away = false;           // hidden, and its stay already reported
  var passed = false;         // a stay above PASSES_SECONDS already reported

  function isHidden() {
    return document.visibilityState === "hidden";
  }

  // The clock the time shown is read on, in milliseconds: performance.now(),
  // which only goes forward - not the computer's clock, which a time sync or a
  // hand can set forward or back while the page is open. A browser without it
  // counts by the computer's clock.
  var steady = Boolean(window.performance &&
                       typeof window.performance.now === "function");
  function clock() {
    return steady ? window.performance.now() : Date.now();
  }

  // The time shown: the showings before this one, and this one while it lasts
  // (shownSince: when the page was last shown; null while it is hidden). A
  // showing that the computer's clock, where it is the one read, was set back
  // below zero counts as none - the time shown before it stays.
  var shownBefore = 0;
  var shownSince = isHidden() ? null : clock();
  function shownMs() {
    var current = shownSince === null ? 0 : Math.max(clock() - shownSince, 0);
    return shownBefore + current;
  }

  // Whole seconds shown, kept within the platform's limits: a stay outside
  // them would be refused together with the events beside it.
  function secondsShown() {
    return Math.min(Math.round(shownMs() / 1000), MOST_SECONDS);
  }

  // Fire-and-forget. sendBeacon survives page unload; fetch is the fallback.
  function emit(events) {
    var payload = JSON.stringify({
      token: cfg.token || null,
      rid: String(rid),
      events: events
    });
    var url = cfg.endpoint + "?tenant_id=" + encodeURIComponent(cfg.tenantId);
    try {
      if (navigator.sendBeacon) {
        navigator.sendBeacon(url, new Blob([payload], { type: "application/json" }));
        return;
      }
    } catch (e) { /* fall through to fetch */ }
    try {
      fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload,
        keepalive: true,
        mode: "cors"
      });
    } catch (e) { /* nothing we can do; never block the page */ }
  }

  // Landing on the page IS the click-through from the email.
  function emitClickOnce() {
    if (sentClick) return;
    sentClick = true;
    emit([{ type: "clicked" }]);
  }

  // Is this input a credential-type field? Decided from the element's TYPE and
  // NAME only - we look at metadata about the field, never its contents.
  function looksLikeCredentialField(el) {
    if (!el || el.tagName !== "INPUT") return false;
    var t = (el.type || "").toLowerCase();
    if (t === "password") return true;
    var hint = ((el.name || "") + " " + (el.id || "") + " " +
                (el.autocomplete || "")).toLowerCase();
    return /pass|pwd|otp|secret|user|email|login|account/.test(hint);
  }

  document.addEventListener("focusin", function (e) {
    if (!focusedField && looksLikeCredentialField(e.target)) {
      focusedField = true;
      emit([{ type: "field_focus" }]);
    }
  });

  // "input" tells us typing happened. We read e.type, never e.target.value.
  document.addEventListener("input", function (e) {
    if (e.target && e.target.tagName === "INPUT") {
      typed = true;
    }
  });

  document.addEventListener("submit", function () {
    // The server reports the submission itself (GoPhish's signed webhook, or
    // the platform's own landing route); here it only means "don't report
    // typed-without-submitting" from now on. Fields are never read. The page
    // being left after the post reports the stay.
    submitted = true;
  });

  // The stay - and, when the page is hidden, typed_no_submit if typing
  // happened and the form was not sent.
  function reportStay(hiding) {
    var seconds = secondsShown();
    var events = [{ type: "dwell", seconds: seconds }];
    if (hiding && typed && !submitted) {
      events.push({ type: "typed_no_submit" });
    }
    if (seconds > PASSES_SECONDS) passed = true;
    emit(events);
  }

  // Page-load: record the click-through immediately so it lands even on a
  // bounce.
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", emitClickOnce);
  } else {
    emitClickOnce();
  }

  // The stay as it first passes PASSES_SECONDS - when the whole seconds shown
  // first read one more - unless a hide has already reported a longer one: a
  // timer that runs only while the page is shown, armed at each show for the
  // rest of the time and cleared at each hide. A timer waits whole
  // milliseconds, so the rest is rounded up. It can run late, never early by
  // its own clock; if the clock the stay is read on says less - rounded by the
  // browser, or the computer's clock set back - it waits until the stay itself
  // has passed.
  var PASSES_MS = (PASSES_SECONDS + 0.5) * 1000;
  var passing = null;
  function msToPass() {
    return Math.ceil(PASSES_MS - shownMs());
  }
  function stayPasses() {
    var left = msToPass();
    if (left > 0) {
      passing = setTimeout(stayPasses, left);
      return;
    }
    reportStay(false);
  }
  function armPassing() {
    if (!passed) passing = setTimeout(stayPasses, msToPass());
  }

  // Each time the page is hidden - another tab, the window minimised, the page
  // left (visibilitychange is the most reliable "leaving" signal on mobile;
  // pagehide also covers a page kept in the back-forward cache) - the count
  // pauses and the stay is reported, once, until the page is shown again
  // (visibilitychange to visible, or pageshow - a return from the back-forward
  // cache, or the load's own); there the count resumes. A page loaded hidden
  // and left unseen reports its stay of 0 at its leaving, as any hide.
  function hidden() {
    if (away) return;
    away = true;
    shownBefore = shownMs();
    shownSince = null;
    clearTimeout(passing);
    reportStay(true);
  }
  function shown() {
    if (shownSince !== null || isHidden()) return;
    away = false;
    shownSince = clock();
    armPassing();
  }
  document.addEventListener("visibilitychange", function () {
    if (isHidden()) hidden(); else shown();
  });
  window.addEventListener("pagehide", hidden);
  window.addEventListener("pageshow", shown);
  if (shownSince !== null) armPassing();
})();
