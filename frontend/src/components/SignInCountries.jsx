import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { NOT_RESENT, getSignInCountries, saveSignInCountries } from "../api.js";
import { focusIsStill, useLatest, useSaid } from "../hooks.js";
import { localDateTime } from "../time.js";
import { refusalText } from "../twoStep.js";
import CountryPicker from "./CountryPicker.jsx";
import IpinfoCredit from "./IpinfoCredit.jsx";

// Manage -> Settings: the organisation's sign-in countries (Phase 7b,
// N185-N187, N194, N208, N209; step 8 item 2). Administrators only (the server
// refuses anyone else). Off, Alert or Block; the trusted countries (1 to 30,
// found by name or code); the organisation's time zone (an IANA name: its days
// end at midnight there); the lookup tick - it cannot be ticked when this
// server has no lookup service (one line says why; a box ticked before stays
// free to untick). Around them: the country data's date - a red line when
// there is none (N184) -, "your address now" by the registries' files and,
// with the tick saved, the lookup's remembered answer; the lookup's state (its
// last answer, yesterday's questions it could not be asked - N208) under its
// credit line; with a portal, whether it has read the setting since its last
// change (FX18, N501). A save needs YOUR code (a step-up, never sent again after a
// pause). Every refusal is said in the server's words, the focus on it - a
// 409 keeps the code (it was not used); a refused code is the field's, empty
// and focused for the next (FX43); the lookup service's refusal of your own
// address is said in the page's words, with the country it gave (FX33, N502).
// After a save: what it did, and its warning (N209).
export const TITLE = "Sign-in countries";
const MODES = [
  { key: "off", label: "Off", desc: "Sign-ins are not checked by country." },
  { key: "alert", label: "Alert",
    desc: "A sign-in from outside these countries goes on. The person and the administrators are emailed, "
      + "and it is listed on \"To review\"." },
  // who is emailed, as it is: the person too, as under Alert (sign_in_watch.outside_country - review FX135)
  { key: "block", label: "Block",
    desc: "A sign-in from outside these countries is stopped, and so is a session used from outside them. "
      + "The person and the administrators are emailed; an administrator can allow it on \"To review\"." },
];
const CHOOSE_ONE = "Choose at least one country.";
const ZONE_FIRST = "Type your organisation's time zone - an IANA name, such as Europe/Paris.";
// the time zone is picked from the form's list, and a refusal of it is said in plain words (review FX32)
const notListed = (zone) => `${zone} is not on the list of time zones. Pick one from the list, such as Europe/Paris.`;
const zoneRefused = (zone) => `This server does not know the time zone ${zone}. Pick another from the list - a city `
  + "with the same time will do. Nothing was saved.";
const CODE_FIRST = "Type the code your authenticator app shows now.";
const SAVED = "Saved. The other administrators are told by email.";
const PORTAL_FOLLOWS = "The portal follows the change within 5 minutes.";    // with a portal only (N501, FX18)
const UNCHANGED = "Nothing was changed - the setting was already this.";
// With the tick, the lookup service placed YOUR address outside the countries chosen - though the registry files
// (and "Your address now") put it inside: its own refusal, said with its country (review FX33, N502). Without the
// country in the answer, the server's sentence is said.
const LOOKUP_OUTSIDE = "own_network_outside_lookup";
const lookupOutside = (country) => `The lookup service places your own address now in ${country} - outside the `
  + `countries you chose, so this setting would stop you too. Add ${country}, or save it from inside one of them. `
  + "Nothing was saved.";
const NO_DATA = "This server has no country data yet, so Alert and Block cannot be saved: they would check nothing.";
// ... with Alert or Block saved: it checks nothing until data comes - the check is skipped (N184, review FX34)
const noDataSaved = (label) => `This server has no country data yet, so the saved ${label} checks nothing until it `
  + "has some: sign-ins go on as with Off. Alert and Block cannot be saved until then.";
const INSTALL_OFF = "This server has the check switched off for every organisation (SIGN_IN_COUNTRIES=off): what "
  + "you save here applies once its operator switches it on again.";
const INSTALL_UNKNOWN = "This server's switch (SIGN_IN_COUNTRIES) has a value it does not know, so it is taken as "
  + "on: what you save here applies. Its operator sets it to on or off.";
const PRIVATE_HINT = "If you are not on the server's own network, this server may not see real addresses - its "
  + "operator checks FORWARDED_ALLOW_IPS.";
const TICK_HINT = "Only each network's first address is sent, at most once a day. When it does not answer in "
  + "time, the registry files decide.";
const NO_SERVICE = "This server has no lookup service set up, so this cannot be ticked - its operator sets "
  + "COUNTRY_LOOKUP and its key.";
// the IANA names this browser knows - and "UTC", which some leave out (Chrome's list has none); none: an old browser
const ZONES = typeof Intl.supportedValuesOf === "function"
  ? [...new Set([...Intl.supportedValuesOf("timeZone"), "UTC"])] : [];

// the viewer's own time zone - a first answer when none is saved yet
function browserZone() {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; }
}
// The form's list of time zones (FX32): the browser's names, the saved zone and the viewer's own - either may be a
// name the browser's list spells another way (Asia/Kolkata for its Asia/Calcutta).
const zoneNames = (saved, list = ZONES) => [...new Set([...list, saved, browserZone()].filter(Boolean))];
// The zone to send: the list's own spelling of what was typed, whatever its case - null when it is not on the list.
// A browser with no list of names sends it as typed: the server checks it.
export function pickZone(typed, saved, list = ZONES) {
  const name = typed.trim();
  if (!list.length) return name;
  const key = name.toLowerCase();
  return zoneNames(saved, list).find((z) => z.toLowerCase() === key) ?? null;
}
// A refusal of the save in the page's words where the server's would not do (FX32, FX33) - else the server's.
function refusal(ex, zone) {
  if (ex.code === LOOKUP_OUTSIDE && ex.secondName) return lookupOutside(ex.secondName);
  if (ex.fields.includes("time_zone")) return zoneRefused(zone);
  return refusalText(ex);
}
// A yes the page could not read (api.js SAVE_UNREAD, or no JSON at all - review FX67): the save may have gone
// through, so its code was used - spent, as a wrong one is, but not wrong
const unread = (ex) => ex.status >= 200 && ex.status < 300;
// a file's date (YYYY-MM-DD) as the console writes dates - the same day wherever the viewer is
export const dayOf = (ymd) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" })
  .format(new Date(`${ymd}T00:00:00Z`));

function dataLine(data) {
  const line = `Country data: the internet registries' files of ${dayOf(data.date)}.`;
  return data.is_old ? `${line} They are more than 7 days old - still used, but this server may not be getting `
    + "new ones: its log says why." : line;
}
// What the lookup service says of your address now, with the tick saved (N402) - only what is true (review FX74,
// RF3): with nothing remembered, "no answer yet" only where it will be asked - a network the files put inside, and
// under Block one they put outside (asked at a sign-in, N325). Never asked: a private network (said so), an
// address this server cannot place or see, any while it has no service, one outside under Alert (null: no line).
// With this server's switch off nothing is said of it at all - no sign-in or running session asks it then, and a
// remembered answer is not said either (review FX91, RF2-2 - N627, the portal card's rule: FX75, N613).
function secondLine(c) {
  if (c.install_off) return null;
  const a = c.your_address;
  if (a.second === "none") return "The lookup service names no country for it.";
  if (a.second) return `The lookup service places it in ${a.second_name}.`;
  if (a.country === "private") return "The lookup service is never asked about a private network.";
  const inside = c.countries.some((x) => x.code === a.country);
  return a.country && c.lookup.service && (inside || c.mode === "block")
    ? "The lookup service has no answer for it yet." : null;
}
// With this server's switch off (`off`) only that the service is set up, and when it last answered: no sign-in or
// running session asks it then, so neither "not answered yet" nor yesterday's count would be true (review FX109 -
// N627 completed, N728). The questions it could not be asked are sign-ins' and running sessions' alike: the
// registry files decided for both (the user's Gate 2 answer F1, point 9 - N646).
function lookupLines(lk, off) {
  const last = lk.last_answer ? `Its last answer came ${localDateTime(lk.last_answer)}.` : "It has not answered yet.";
  if (off) return `The lookup service (${lk.provider}) is set up on this server.${lk.last_answer ? ` ${last}` : ""}`;
  const n = lk.not_asked_yesterday;
  const missed = n ? `Yesterday (UTC) it could not be asked ${n} ${n === 1 ? "time" : "times"} - those sign-ins `
    + "and signed-in sessions were checked with the registry files only."
    : "Yesterday (UTC) it could be asked every time.";
  return `The lookup service (${lk.provider}): ${last} ${missed}`;
}
// Whether the portal has read the setting since its last change (N501, review FX18 - F5): said only when the
// organisation has a portal token and the setting was ever saved - else null.
function portalLine(c) {
  if (!c.portal_token || !c.updated_at) return null;
  const read = c.portal_read_at;
  if (read && Date.parse(read) >= Date.parse(c.updated_at)) {
    return `The portal last read this setting on ${localDateTime(read)}.`;
  }
  const before = read ? ` - it last read it on ${localDateTime(read)}` : "";
  return `The portal has not read this setting since it was last changed${before}. It reads it every 5 minutes; `
    + "if it still has not after that, the portal's log says why.";
}

export default function SignInCountries({ tenantId }) {
  const [cfg, setCfg] = useState(null);
  const [loadErr, setLoadErr] = useState("");
  const [mode, setMode] = useState("off");
  const [chosen, setChosen] = useState([]);
  const [zone, setZone] = useState("");
  const [ticked, setTicked] = useState(false);
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [byLookup, setByLookup] = useState(false);  // the refusal said shows the lookup service's answer (FX33)
  const [busy, setBusy] = useState(false);
  const [picker, setPicker] = useState(0);        // a new picker after each answer: its boxes are the saved ones
  const [said, say] = useSaid();
  const heading = useRef(null);
  const problem = useRef(null);
  // a refused code is the code field's (review FX43, N460): emptied and focused for the next one - marked
  // after a wrong one; after a code the code to go on used up, once that question's dialog has gone
  const field = useRef(null);
  const [codeWrong, setCodeWrong] = useState(false);
  const [again, setAgain] = useState(0);
  useEffect(() => { if (again) field.current?.focus(); }, [again]);
  const latest = useLatest();
  const id = useId();

  const show = useCallback((c) => {
    setCfg(c);
    setMode(c.mode);
    setChosen(c.countries.map((x) => x.code));
    setZone(c.time_zone || browserZone());
    setTicked(c.second_source);
    setPicker((n) => n + 1);
  }, []);

  // the setting read - again by "Try again" (review FX134): what was said of a failure goes first
  const load = useCallback(() => {
    const current = latest();
    setLoadErr("");
    getSignInCountries(tenantId).then((c) => current() && show(c))
      .catch((e) => current() && setLoadErr(e.message));
  }, [tenantId, latest, show]);
  useEffect(() => { load(); }, [load]);

  async function save(e) {
    e.preventDefault();
    if (busy) return;
    const from = document.activeElement;
    setErr("");
    setByLookup(false);
    setCodeWrong(false);
    say("");
    const on = mode !== "off";
    const picked = pickZone(zone, cfg.time_zone);       // from the form's list - null when not on it (FX32)
    const first = on && !chosen.length ? CHOOSE_ONE : on && !zone.trim() ? ZONE_FIRST
      : on && !picked ? notListed(zone.trim()) : !code.trim() ? CODE_FIRST : "";
    if (first) {
      setErr(first);
      problem.current?.focus();
      return;
    }
    setBusy(true);
    let c;
    try {
      c = await saveSignInCountries(tenantId, { mode, countries: chosen, time_zone: picked,
                                                second_source: ticked, code: code.trim() });
    } catch (ex) {
      setBusy(false);
      setErr(refusal(ex, picked));
      setByLookup(ex.code === LOOKUP_OUTSIDE);
      const spent = ex.code === "wrong_code" || ex.code === NOT_RESENT || unread(ex);     // each code works once
      if (spent) setCode("");
      if (ex.code === "wrong_code") setCodeWrong(true);
      if (ex.code === NOT_RESENT) setAgain((n) => n + 1);
      if (focusIsStill(from)) (spent ? field : problem).current?.focus();
      return;
    }
    const changed = c.changed;        // this save wrote it - not another administrator's meanwhile (N503, FX49)
    setBusy(false);
    setCode("");
    show(c);
    say(changed ? [SAVED, c.portal_token && PORTAL_FOLLOWS, c.warning].filter(Boolean).join(" ") : UNCHANGED);
  }

  // Not read yet - or its read failed, said as the console's other failed reads are (the review list's, the
  // Security panel's - the browser check's W49-2, review FX134): in an alert region on the page while it loads (a
  // role that came with its words was not always read out), its words said once, with "Try again" - it goes when
  // pressed: the focus is handed to the heading first.
  if (!cfg) {
    return (
      <div className="panel">
        <div className="panel-head"><h2 ref={heading} tabIndex={-1}>{TITLE}</h2></div>
        <div role="alert" className={loadErr ? "banner banner-error" : undefined}>
          {loadErr && `Couldn't load the sign-in countries: ${loadErr}`}
        </div>
        <div className="panel-body">
          {loadErr ? (
            <button type="button" className="btn btn-xs" onClick={() => { heading.current?.focus(); load(); }}>
              Try again
            </button>
          ) : <p className="center-msg"><span className="spinner" />Loading...</p>}
        </div>
      </div>
    );
  }
  const on = mode !== "off";
  const lk = cfg.lookup;
  const address = cfg.your_address;
  const second = cfg.second_source;               // the server gives its answer only with the tick saved
  const lookupLine = second && secondLine(cfg);     // null: the service is never asked about it (FX74)
  // IPinfo's credit line wherever an answer of the service shows - the refusal that names its country too
  const credit = lk.service || (lookupLine && address.second && address.second !== "none") || byLookup;
  const portal = portalLine(cfg);
  return (
    <div className="panel">
      {/* the same heading as while it loads: after "Try again" the focus stays on it - focusable (FX134) */}
      <div className="panel-head"><h2 tabIndex={-1}>{TITLE}</h2></div>
      <div className="panel-body">
        <p className="faint int-intro">
          Check which country each sign-in comes from - to the console, the portal&apos;s administrator pages and
          the portal. The country is where the network&apos;s address was registered: the internet
          registries&apos; files.
        </p>
        {cfg.install_off && <p className="banner banner-info flush">{INSTALL_OFF}</p>}
        {cfg.install_switch_unknown && <p className="banner banner-error flush">{INSTALL_UNKNOWN}</p>}
        <div className="countries-facts">
          {cfg.data.has_data ? <p>{dataLine(cfg.data)}</p> : (
            <p className="banner banner-error flush">
              {cfg.mode === "off" ? NO_DATA : noDataSaved(MODES.find((m) => m.key === cfg.mode).label)}
            </p>
          )}
          <p>
            Your address now: {address.name || "not known"}.
            {lookupLine && <> {lookupLine}</>}
          </p>
          {address.country === "private" && <p className="field-hint">{PRIVATE_HINT}</p>}
          {lk.service && <p>{lookupLines(lk, cfg.install_off)}</p>}
          {credit && <IpinfoCredit credit={lk.credit} url={lk.credit_url} />}
          {cfg.updated_by && <p className="dim">Last changed by {cfg.updated_by}, {localDateTime(cfg.updated_at)}.</p>}
          {portal && <p>{portal}</p>}
        </div>
        <form onSubmit={save} aria-labelledby={`${id}-title`}>
          {/* a group of choices, not a field: the Scoring model's cards (FX31) */}
          <fieldset className="countries-modes">
            <legend id={`${id}-title`}>When a sign-in comes from outside the trusted countries</legend>
            <div className="set-modes">
              {MODES.map((m) => (
                <label key={m.key} className={`set-mode ${mode === m.key ? "sel" : ""}`}>
                  <input type="radio" name={`${id}-mode`} value={m.key} checked={mode === m.key}
                         onChange={() => setMode(m.key)} />
                  <span>
                    <span className="set-mode-label">{m.label}</span>
                    <span className="faint set-mode-desc">{m.desc}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          {on && (
            <CountryPicker key={picker} legend="The trusted countries (1 to 30)" chosen={chosen} onChange={setChosen} />
          )}
          {on && (
            <div className="field">
              <label htmlFor={`${id}-zone`}>Your organisation&apos;s time zone</label>
              <input id={`${id}-zone`} className="input mono" list={`${id}-zones`} maxLength={64} value={zone}
                     autoComplete="off" spellCheck={false} onChange={(e) => setZone(e.target.value)}
                     aria-describedby={`${id}-zone-hint`} />
              <datalist id={`${id}-zones`}>
                {zoneNames(cfg.time_zone).map((z) => <option key={z} value={z} />)}
              </datalist>
              <div id={`${id}-zone-hint`} className="field-hint">
                Pick it from the list - an IANA name, such as Europe/Paris. Your organisation&apos;s days end at
                midnight there - a device trusted for the day, and &quot;Allow until&quot;.
              </div>
            </div>
          )}
          {on && (
            <div className="field">
              <label className="check">
                <input type="checkbox" checked={ticked} disabled={!lk.service && !ticked}
                       onChange={(e) => setTicked(e.target.checked)} aria-describedby={`${id}-tick-hint`} />
                {" "}Also check with {lk.provider} - the network part of each new address is sent to it.
              </label>
              <div id={`${id}-tick-hint`} className="field-hint">{lk.service ? TICK_HINT : NO_SERVICE}</div>
            </div>
          )}
          <div className="field">
            <label htmlFor={`${id}-code`}>Your code from your authenticator app</label>
            <input id={`${id}-code`} ref={field} className="input mono" maxLength={64} inputMode="numeric"
                   autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)}
                   aria-invalid={codeWrong || undefined}
                   aria-describedby={codeWrong ? `${id}-code-hint ${id}-err` : `${id}-code-hint`} />
            <div id={`${id}-code-hint`} className="field-hint">
              Saving needs your own code, so a session left open cannot change this.
            </div>
          </div>
          {/* live regions present from the start: what appears in them is announced */}
          <div role="alert" id={`${id}-err`} ref={problem} tabIndex={-1}
               className={err ? "banner banner-error flush" : undefined}>
            {err}
          </div>
          <div role="status" className={said ? "banner banner-ok flush" : undefined}>{said}</div>
          <div className="form-actions">
            <button className="btn btn-primary" aria-disabled={busy || undefined}>
              {busy ? "Saving..." : "Save sign-in countries"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
