import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  downloadEmployeesCsv, forgetThisAccount, getSession, keepSessionDetails, keepTyped, listOrganisations, logout,
  pendingQuestion, recompute, setSession, typedFor,
} from "./api.js";
import { focusIsStill, useLatest } from "./hooks.js";
import { holdInert } from "./modality.js";
import { confirmedBySignIn, isCovered, isLeft, questionClosed, screenReplaced, showingAccount } from "./away.js";
import { linkInAddress, takeLinkToken } from "./link.js";
import { POLL_MS, useSessionWatch } from "./sessionWatch.js";
import { accountMark, readRoute, routeHash } from "./route.js";
import { useShell } from "./shell.js";
import { orgLabels } from "./orgNames.js";
import { localDate, localTime } from "./time.js";
import AccountLink from "./components/AccountLink.jsx";
import AuthCard from "./components/AuthCard.jsx";
import ConfirmNetwork from "./components/ConfirmNetwork.jsx";
import DrawFailed from "./components/DrawFailed.jsx";
import Entrance from "./components/Entrance.jsx";
import EmployeeDrawer from "./components/EmployeeDrawer.jsx";
import Manage from "./components/Manage.jsx";
import Organisations from "./components/Organisations.jsx";
import Overview from "./components/Overview.jsx";
import People from "./components/People.jsx";
import ReviewList from "./components/ReviewList.jsx";
import ScoreCalculation from "./components/ScoreCalculation.jsx";
import SecurityPanel from "./components/SecurityPanel.jsx";
import Simulations from "./components/Simulations.jsx";
import StillThere from "./components/StillThere.jsx";
import CommandPalette from "./components/CommandPalette.jsx";
import AlertsBell, { forgetOldAlerts } from "./components/AlertsBell.jsx";
import AIProvider from "./components/AIProvider.jsx";
import Toasts from "./components/Toasts.jsx";
import Announce from "./components/Announce.jsx";
import Trends from "./components/Trends.jsx";
import ThemeSwitch from "./components/ThemeSwitch.jsx";
import { Icon, Mark } from "./components/icons.jsx";
import { PRODUCT, titleOf } from "./product.js";
import { ended } from "./sentence.js";
import TwoStepPanel from "./components/TwoStepPanel.jsx";
import { codesLeftText } from "./twoStep.js";

// The super administrator belongs to no organisation: they choose one (the
// top bar's picker or the Organisations view - Gate 1 Q1). Its id - not a
// secret - is remembered in this browser for the next visit.
const ORG_KEY = "phish_org";
const ENDS_SOON_MIN = 15;     // "Signed in until" shows the minutes left from here on
// how long the lines a move brings wait for a view's name that waits for the list of organisations (F56c-3, N1946)
const LINES_WAIT_MS = 5000;
// a line that waits for the view's name (R56b-2): no words while a wait `holds` - but a line already said is neither
// taken back by a later wait nor said a second time when it ends: the same text stays as it was (F57-3 (b), N2182)
function useHeldLine(text, holds) {
  const said = useRef("");
  if (!holds) said.current = text;
  return holds && text !== said.current ? "" : text;
}
// the K of Ctrl+K on every keyboard layout (R-8): a layout that writes Latin letters by its letter (Dvorak's K, never
// its T, which sits where QWERTY's K is); one that writes none - Arabic, Hebrew, Russian, Greek - by the key's place
const isKeyK = (e) => (/^[a-z]$/i.test(e.key ?? "") ? e.key.toLowerCase() === "k" : e.code === "KeyK");
const SIGN_OUT_BUSY = "Signing out did not finish - the server is busy. Try again in a moment.";
const SIGN_OUT_UNCONFIRMED = "You are signed out here, but the server did not confirm it - the sign-in "
  + "ends by itself after 30 minutes without use.";

// The views: what each is called - its h1 in the top bar, the page's title and its button - the line under its name,
// and who may open it (Phase 8, S7; the code review's lead 10: ONE list for the sidebar and the command palette;
// route.js keeps a copy of its ids, which routeLists.test.js holds equal - R-12, R-13). `inOrg`: only while an
// organisation is open; `roles`: only those (none: everyone); `own`: the person's own page - its button is in the
// account block, not in the navigation. The navigation lists the others in this order. Phase 9c's three (S4, N3116):
// the calculation beside the scores it explains, the runs beside Manage, the AI provider beside Organisations - both
// of the install's, not an organisation's.
const MANAGERS = ["super_admin", "org_admin", "operator"];
const PAGES = {
  overview: { name: "Overview", line: "Risk across the organisation at a glance", inOrg: true },
  people: { name: "People", line: "Each person's scores, band and department", inOrg: true },
  trends: { name: "Trends", line: "How risk moves over time", inOrg: true },
  calculation: { name: "How this score is calculated", line: "Each step's points, the tiers, the decay and the weights",
                 inOrg: true },
  simulations: { name: "Simulations", line: "Small runs: the draft, the demo inbox, the live trace and the calculation",
                 inOrg: true, roles: MANAGERS },
  manage: { name: "Manage", line: "Campaigns, people and settings", inOrg: true, roles: MANAGERS },
  organisations: { name: "Organisations", line: "Open an organisation to work in", roles: ["super_admin"] },
  aiprovider: { name: "AI provider", line: "The Claude key, the model, the caps and who may use it",
                roles: ["super_admin"] },
  review: { name: "To review", line: "Sign-ins and changes worth a look", roles: ["super_admin", "org_admin"] },
  account: { name: "Account", line: "Your two-step sign-in and your security", own: true },
};
const allowed = (id, role) => !PAGES[id].roles || PAGES[id].roles.includes(role);
// The address (Phase 8, R1b - route.js reads and writes it): the view an address opens for this person - one they may
// open, else the Overview - and the address written, the page's own path kept
const routedView = (route, role) => (route && allowed(route.view, role) ? route.view : "overview");
// ... and that view's settings (R1d: People's filters and sort, Trends' weeks, Manage's tab) - none for another view
const routedSettings = (route, role) => (route && allowed(route.view, role) ? route.settings : {});
// ... and an organisation it names that is not on the super administrator's list, never opened (R1b2): said in the
// notice line - seen, and heard once from its region (R1b3: the picker's hidden polite line had it alone)
const notOnList = (shown) => ended("The organisation in the address is not on your list"
  + (shown ? ` - showing ${shown}` : ""));
const SAID_AGAIN_MS = 100;          // ... said again: its region emptied this long first (hooks.js useSaid's 100 ms)
// The tab's history (R-1 with N1135; R56-1 with N1803): each entry the console stamps carries its place in it (`at`),
// counted in one numbering (`run`), and the console knows the entry it shows (`shownAt`, `run`, `shownHref`) and the
// history's length as it last saw it (`knownLength`). A move it refuses - under a dialog or a question - is UNDONE: the
// browser is sent back, or forward, to the entry shown, and no entry is written over (written over, the entry Back had
// reached was lost: after the dialog, Back went nowhere, then left the console) - but for an entry whose side the
// console cannot know: the shown address is written over that ONE entry, never a guess (N1803, `undoMove`). Places are
// counted only within one run: an entry whose side the console cannot know starts a run of its own, and nothing is
// counted across two runs.
let shownAt = 0;
let run = null;
let shownHref = null;
let knownLength = null;
// ... and the account each entry is written for (N1562): the mark of the account signed in now (route.js accountMark;
// null while nobody is) goes into every entry the console writes - an entry of ANOTHER account is never opened for
// this one (applyRoute: written over, as an address that is no route); one with no mark is nobody's
let whoNow = null;
const foreignTo = (mark) => {
  const who = window.history.state?.who;
  return typeof who === "string" && mark !== null && who !== mark;
};
// the address a page opens on: none of it when its entry is another account's than the one stored now (N1562)
function ownRoute() {
  const stored = getSession();
  return stored && foreignTo(accountMark(stored.email)) ? null : readRoute(window.location.hash);
}
// the state of the entry the last move left the browser on (most moves come twice: popstate, then hashchange) - none
// once the console writes an entry of its own: the next event is a new move, even back onto that entry
let handled = null;
const newRun = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
// the entry the browser is on, as the console stamped it - {at, run} - else null
function stampOf() {
  const state = window.history.state;
  return Number.isInteger(state?.at) && typeof state?.run === "string" ? state : null;
}
// ... an entry with no stamp is NEW - an address typed in, which the browser put right after the entry shown, cutting
// what came after it - when the history's length changed: a Back or Forward never changes it (every move is heard, so
// one change is one entry). One the console never stamped otherwise - an older build's, or one made while no console
// listened - lies on a side nobody can know
const isNew = () => window.history.length !== knownLength;
function writeAddress(hash, push) {
  const url = `${window.location.pathname}${window.location.search}${hash}`;
  if (push) {
    shownAt += 1;
    window.history.pushState({ at: shownAt, run, who: whoNow }, "", url);
  } else window.history.replaceState({ at: shownAt, run, who: whoNow }, "", url);
  shownHref = url;
  knownLength = window.history.length;
  handled = null;
}
// ... the entry the browser is on is the one shown now: a stamped one gives its run and place; a new one takes the next
// place; any other starts a run of its own (a page's start; an entry whose side is not known)
function settleHere() {
  const stamped = stampOf();
  if (stamped) {
    shownAt = stamped.at;
    run = stamped.run;
  } else {
    if (run !== null && isNew()) shownAt += 1;
    else {
      run = newRun();
      shownAt = 1;
    }
    window.history.replaceState({ at: shownAt, run, who: whoNow }, "");
  }
  shownHref = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  knownLength = window.history.length;
}
// ... a move refused, undone - false when there was none to undo (the entry shown: an undo's own landing; never go(0),
// which reloads). An entry of the run shown is gone back or forward to exactly; a new one - an address typed in - is
// stamped with the next place and undone by one step back (closed, Forward opens it: nothing lost, N1710); one whose
// side is not known is never undone by a guess: the shown address is written over that ONE entry, and nothing moves
// (N1803 - a guess went further back, out of the console, or into a loop)
function undoMove() {
  const stamped = stampOf();
  if (stamped?.run === run) {
    if (stamped.at === shownAt) return false;
    window.history.go(shownAt - stamped.at);
  } else if (!stamped && isNew()) {
    window.history.replaceState({ at: shownAt + 1, run, who: whoNow }, "");
    knownLength = window.history.length;
    window.history.go(-1);
  } else window.history.replaceState({ at: shownAt, run, who: whoNow }, "", shownHref);
  return true;
}
// ... and the Overview's line for a department viewer, whose Overview is their department's - not "across the
// organisation" (RA9)
const DEPARTMENT_OVERVIEW = "Risk across the department at a glance";
// the key hint beside Search (F8): a Mac's Command key, else Ctrl
const MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || "");

// The skip link: the focus goes to the page's content; the address is left as it is (N709) - its own
// `#main-content` never reaches the address (the click's default is prevented), and route.js reads it as no route.
function skipToContent(e) {
  e.preventDefault();
  // the view's name: a ring the eye can follow, and it says where the content starts (FR1, RA7) - `main` took the
  // focus with no ring, and the place was lost; `main` itself only where a view has no name yet
  const content = document.getElementById("main-content");
  (content?.querySelector("h1") || content)?.focus();
}

// The page's title names what is on screen (WCAG 2.4.2; N706).
function PageTitle({ text }) {
  useEffect(() => { document.title = text; }, [text]);
  return null;
}

// The organisation the super administrator last opened: rememberOrg writes only
// an id, never an empty one - an empty one is none, and removed (E2b, N900).
function rememberedOrg() {
  try {
    const id = localStorage.getItem(ORG_KEY);
    if (id !== "") return id;
    localStorage.removeItem(ORG_KEY);
  } catch { /* storage unavailable: just not remembered */ }
  return null;
}
function rememberOrg(id) {
  try {
    if (id) localStorage.setItem(ORG_KEY, id);
    else localStorage.removeItem(ORG_KEY);
  } catch { /* storage unavailable: just not remembered */ }
}

// The whole console, inside its one safety net (the user's Gate 2 answer E2,
// N649): an error while a page is drawn shows DrawFailed's card, never a blank
// page. `initialLink`: the token of an emailed account link this page was
// opened with (main.jsx takes it out of the address first - link.js).
export default function App({ initialLink = null }) {
  return <DrawFailed><Console initialLink={initialLink} /></DrawFailed>;
}

function Console({ initialLink }) {
  const [session, setSess] = useState(getSession());
  const [link, setLink] = useState(initialLink);
  const [arrival, setArrival] = useState(null);   // {email, notice} after a link was used
  const [ended, setEnded] = useState(null);       // {code, detail, where, email}: the server ended the session
  const [orgId, setOrgId] = useState(rememberedOrg);
  const [orgs, setOrgs] = useState(null);         // the super admin's organisations
  const [orgsErr, setOrgsErr] = useState("");
  const [sampleOff, setSampleOff] = useState(false);   // "Load sample data" answered 404
  const [leaving, setLeaving] = useState(false);       // the server is ending the session
  // the view the person chose (showView, the one setter) - at first the one the address names (R1b)
  const [view, setView] = useState(() => routedView(ownRoute(), getSession()?.role));
  // the view's settings (R1d): its own choices, which its address keeps - the view says when they change; a move to a
  // view starts it with none (its first look), an address opens it with those it names
  const [settings, setSettings] = useState(() => routedSettings(ownRoute(), getSession()?.role));
  const [choice, setChoice] = useState(null);     // picked in the top bar, not opened yet
  const [selected, setSelected] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [recomputing, setRecomputing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [notice, setNotice] = useState("");
  // this sign-in was made with a recovery code: how many the account has left (said once)
  const [codesLeft, setCodesLeft] = useState(null);
  // The Account view holds the page while new recovery codes are on screen
  // or a change is on its way (TwoStepPanel): the earlier codes no longer
  // work and the new ones are shown once - another view or organisation
  // opens only afterwards, and the panel says why (review FX2). Signing out
  // stays possible.
  const [held, setHeld] = useState(false);
  const [palette, setPalette] = useState(false);       // the command palette is open (F8)
  // a department viewer's Campaign alerts entry asks for the Overview's campaigns panel (F9): its heading takes the
  // focus once drawn. ONE ask (C-1 = A-2 = R-2): the Overview says when it has used it, and any other move drops it -
  // no later Overview, nor the next account at this tab, moves the focus by itself
  const [campaignsFocus, setCampaignsFocus] = useState(false);
  const [heldAsks, setHeldAsks] = useState(0);
  // The server holds this sign-in's requests until the owner's code for the
  // network they come from (Phase 7a, N19 - api.js paused()): {id, sentence}
  // of the question while the code is asked for, else null.
  const [confirming, setConfirming] = useState(null);
  // the shell (shell.js - the code review's RC8): the rail that folds, the phone's drawer behind Menu, the widths
  // they follow, the drawer's focus and keys
  const { phone, drawerOpen, setNavOpen, sidebar, menuButton, movedOn, drawerKeys, folded, tips, foldWords,
          toggleNav } = useShell();
  // A focus move waiting for the next render: the buttons of the note about
  // recovery codes remove themselves when used - the focus goes to what they
  // were about, not to the page body (review FX4).
  const accountTitle = useRef(null);
  const pageTitle = useRef(null);     // the view's h1 (Phase 8, S7)
  const accountEntry = useRef(null);
  const orgsView = useRef(null);      // the Organisations view's panel (R-5)
  // what earlier versions kept of Campaign alerts on this browser goes as the console loads - signed in or not,
  // every organisation's: what an account was shown is the server's now (N1404)
  useEffect(() => { forgetOldAlerts(); }, []);
  const focusNext = useRef(null);
  useEffect(() => {
    const el = focusNext.current?.();
    if (el) {
      el.focus();
      focusNext.current = null;
    }
  });
  // a view's name that waits for the list of organisations (`nameOnceKnown` below): while it waits, the lines that
  // came with the move take no words - they are said once the name took the focus or the wait ended without it,
  // after the heading (R56b-2 = A56b-2)
  const [nameWaits, setNameWaits] = useState(false);
  const [waitNo, setWaitNo] = useState(0);          // each wait's own number: a wait begun while one holds is new
  const [, setFocusMoves] = useState(0);
  // a focus the person moves draws nothing by itself: while the name waits, each move draws, so the wait is tried
  // at once - dropped there (N1819), its lines said. And the lines wait for the name LINES_WAIT_MS only, from this
  // wait's start (F56c-3, the manager's N1830, N1946): a list that never answers - the reads have no time limit - kept
  // them unsaid; then they are said, the heading still "Organisations", while the FOCUS still waits for the list (its
  // ask stays: the name takes it when the list comes, if the person left it where it was - N1819). A second wait begun
  // while the first still holds starts its own LINES_WAIT_MS (F57-3 (a), N2181 - `waitNo`)
  useEffect(() => {
    if (!nameWaits) return undefined;
    const moved = () => setFocusMoves((n) => n + 1);
    document.addEventListener("focusin", moved);
    const saidAnyway = setTimeout(() => setNameWaits(false), LINES_WAIT_MS);
    return () => {
      document.removeEventListener("focusin", moved);
      clearTimeout(saidAnyway);
    };
  }, [nameWaits, waitNo]);
  // THE one setter of the view (the code review's RC8 / RC9: "tab" meant the view, the sidebar's buttons and the
  // browser's tab): a move the person asks for names where the focus goes once it is drawn - the view's name (N706)
  // - and is a new entry in the history (`push`, R1b); a sign-in opens the view its address names - the person's own
  // move: its name takes the focus too (B4-9: the form and the button pressed went with it, the focus to the body).
  // `campaigns`: this move is a Campaign alerts entry's (above) - every other drops that ask
  const pushNext = useRef(false);
  const showView = (id, { focus = null, push = false, settings: chosen = {}, campaigns = false } = {}) => {
    setView(id);
    setSettings(chosen);
    setCampaignsFocus(campaigns);
    focusNext.current = focus;
    pushNext.current = push;
  };
  const latestOrgs = useLatest();
  const shownLink = useRef(link);     // the link page on screen now (read after an await)
  shownLink.current = link;
  const signedIn = useRef(session);   // the account on screen now (read by the 401 listener)
  signedIn.current = session;
  // Moves on with every change of account or organisation: a Recompute or
  // Export still running for the last one then lands nowhere (review FX5).
  const scope = useRef(0);
  const isSuper = session?.role === "super_admin";
  // The organisation the address names (R1b2): a super administrator's - opened once their list says it is there,
  // else not opened and said in the notice line (`orgRefused` keeps the picker's polite line from saying it too)
  const askedOrg = useRef(ownRoute()?.org ?? null);
  const [orgRefused, setOrgRefused] = useState(false);
  // ... and a second such address in a row is said again (chat 53's known point): its sentence is the same, so the
  // notice's region would not change - it is emptied a moment and filled again (useSaid's way), the line on screen
  // staying as it is
  const noticeNow = useRef(notice);
  noticeNow.current = notice;
  const [refusedAgain, setRefusedAgain] = useState(0);
  const [hushed, setHushed] = useState(false);
  useEffect(() => {
    if (!refusedAgain) return undefined;
    setHushed(true);
    const timer = setTimeout(() => setHushed(false), SAID_AGAIN_MS);
    return () => clearTimeout(timer);
  }, [refusedAgain]);
  function refuseOrg(text) {
    setOrgRefused(true);
    if (noticeNow.current === text) setRefusedAgain((n) => n + 1);
    setNotice(text);
  }
  const orgsArrived = useRef(null);

  const orgIdNow = useRef(orgId);
  orgIdNow.current = orgId;
  const viewNow = useRef(view);       // the view chosen, as the list's answer finds it (R56-2)
  viewNow.current = view;
  // a super administrator's view that needs an organisation is not known while their list is read - the heading says
  // "Organisations" until the list opens one (R56-4 = A56-10): a sign-in's focus waits for the list, then goes to the
  // view's name - or to "Organisations" once the list could not be read; so does an address's (N1914, applyRoute)
  const awaitsList = (id) => isSuper && orgs === null && !orgsErr && !!PAGES[id]?.inOrg;
  const listAwaited = useRef(false);
  listAwaited.current = awaitsList(view);
  // ... a new ask each time, given only where the person left the focus (R56b-1 = A56b-1, N1819): it keeps where the
  // focus was at its first try - once the console had drawn the move: the page body after a sign-in, Menu after the
  // phone's drawer closed (N1920) - and a focus the person puts anywhere else meanwhile (Tab, a control pressed)
  // drops it for good: the view's name never takes the focus from where they went (the house's focusIsStill rule, as
  // R-5's `inView` below); the page body is no place chosen
  const nameOnceKnown = () => {
    let left;
    const ask = () => {
      if (left === undefined) left = document.activeElement;
      if (!focusIsStill(left)) {
        focusNext.current = null;
        setNameWaits(false);
        return null;
      }
      if (listAwaited.current) return null;
      setNameWaits(false);        // given: its lines are drawn after this focus (the heading may have it already)
      return pageTitle.current;
    };
    ask.waitsForList = true;
    setWaitNo((n) => n + 1);
    setNameWaits(true);
    return ask;
  };
  // ... the ask ends the wait itself, given or dropped (above); another move that replaced it ends it at the first draw
  // with no such ask left (a view chosen meanwhile, the list's R-5 move, another account - "information from earlier
  // draws": a move always draws)
  if (nameWaits && !focusNext.current?.waitsForList) setNameWaits(false);
  const loadOrgs = useCallback(() => {
    const current = latestOrgs();
    setOrgsErr("");
    return listOrganisations()
      .then((list) => {
        if (!current()) return;
        // the focus in the Organisations view ("Try again" put it on its panel): a list that opens an organisation -
        // the address's, or the remembered one - replaces that view, so the focus goes to the view's name, never to
        // the page body (R-5); a focus the person took elsewhere meanwhile is left where it is - and so is one in
        // Organisations chosen as the view, which stays ("Create and invite", "Load sample data", "Try again" there:
        // the focus on the button pressed - R56-2)
        const inView = !!orgsView.current?.contains(document.activeElement);
        const waiting = focusNext.current;     // a sign-in's focus, waiting for this list (R56-4)
        setOrgs(list);
        const opened = orgsArrived.current?.(list);
        if (inView && viewNow.current !== "organisations"
            && (opened || list.some((o) => o.id === orgIdNow.current))) {
          focusNext.current = () => pageTitle.current;
        } else if (waiting && !focusNext.current) focusNext.current = waiting;   // the address's opening dropped it
      })
      .catch((e) => current() && setOrgsErr(e.message));
  }, [latestOrgs]);
  // not while an account link page shows: that page may be someone else's
  useEffect(() => { if (isSuper && link === null) loadOrgs(); }, [isSuper, link, loadOrgs]);

  function moveOn() {
    scope.current += 1;
    focusNext.current = null;         // a focus move asked for the last account / view is not this one's (RR2)
    setChoice(null);                  // a choice not opened belongs to the last account / view
    setRecomputing(false);
    setExporting(false);
  }

  // A sign-in was finished (Entrance): `s` is the profile; what its second
  // step said besides comes apart from it and is not kept.
  function handleSession(s, { recoveryCodesLeft = null } = {}) {
    confirmedBySignIn();    // the server has just answered for this account: its console is not covered (S58-1)
    moveOn();
    setSession(s);
    setSess(s);
    setArrival(null);
    setEnded(null);
    setOrgs(null);
    setOrgsErr("");        // a list that could not be read was the last sign-in's
    setSampleOff(false);
    // a deep link waits for the sign-in (R1b) - its settings with it (R1d), its organisation for the list (R1b2) -
    // unless this tab's address was written for ANOTHER account, whose sign-in the server ended here (U-2, N1128): the
    // next account starts on the Overview, with nothing of it; the same account goes on where it was (a page opened
    // fresh on a link has no account before it: followed)
    // (N1562: nor an entry written for another account - the page's own, whatever screen came between)
    const route = (ended?.email && ended.email !== s.email) || foreignTo(accountMark(s.email)) ? null
      : readRoute(window.location.hash);
    showView(routedView(route, s.role), { focus: nameOnceKnown(), settings: routedSettings(route, s.role) });
    askedOrg.current = route?.org ?? null;
    setOrgRefused(false);
    setNotice("");     // never show the previous session's error
    setCodesLeft(recoveryCodesLeft);
    setConfirming(null);   // a question for the last session's code is over (api.js ended it)
  }

  // A link was used: its account signs in next (Gate 1 Q2 - Phase 6 puts
  // 2FA enrolment here). Whoever was signed in at this browser is signed out
  // first, so the new account never inherits their session - and sign-in is
  // offered only once that sign-out has finished (its answer clears cookies).
  async function linkDone(email) {
    const finished = link;
    if (session) {
      moveOn();
      setLeaving(true);             // "Signing out": no Cancel, no sign-in until it has ended
      setSess(null);
      setSelected(null);
      // a busy server keeps that session for now: it is forgotten here all the
      // same - the link's account signs in next, and the cookie is replaced then
      if (await logout() === "busy") setSession(null);
      setLeaving(false);
    }
    if (shownLink.current !== finished) return;    // another link came meanwhile: its page stays
    setArrival({ email, notice: "Your password is set - sign in with it." });
    setLink(null);
  }

  // An account link's page cancelled - its Cancel, a damaged link's "Go to sign in": the console drawn again; the focus
  // goes to the view's name, as the console's other screens give it (the eighth look's B8-LB-1 - it was left on the
  // page body) - not where a dialog came back with the console (it takes its own, B6-1), nor under a cover set again
  // (S58-1: the cover's heading has it); with nobody signed in, the sign-in's own card takes it
  function linkCancelled() {
    setLink(null);
    focusNext.current = () => {
      focusNext.current = null;
      return document.querySelector('[role="dialog"]') || isCovered() ? null : pageTitle.current;
    };
  }

  // An organisation opened - by the picker's Open (on its Overview) or by the address (on the view it names, R1b2):
  // remembered, and whatever ran for the last one lands nowhere (FX5)
  function openOrg(id) {
    moveOn();
    setOrgId(id);
    rememberOrg(id);
    setSelected(null);
    setNotice("");
    setOrgRefused(false);
  }
  function pick(id) {
    openOrg(id);
    // an organisation opened: the focus says where (N706)
    showView("overview", { focus: () => pageTitle.current, push: true });
  }
  // the list has arrived: an organisation the address named opens if it is on it - else nothing opens, and that is said
  // - the remembered one too (R-9 c: one gone from the list opened nothing, and nothing said so); the address's settings
  // were the refused organisation's: they go with it (R-9 d - People opens the shown one's own saved view, untouched).
  // True when it opened the address's organisation (R-5)
  orgsArrived.current = (list) => {
    const asked = askedOrg.current;
    askedOrg.current = null;
    if (!asked || session?.role !== "super_admin") return false;
    if (list.some((o) => o.id === asked)) {
      if (asked !== orgId) openOrg(asked);
      return true;
    }
    refuseOrg(notOnList(list.find((o) => o.id === orgId)?.name));
    setSettings({});
    return false;
  };

  // Sign-in is offered again only once the server has answered: a late answer
  // would clear the NEXT account's cookies (review FX3). What happened is said
  // (review FX20, api.js logout).
  async function signOut() {
    const was = session;
    writeAddress("", false);        // the next sign-in at this browser starts on the Overview (R1b)
    moveOn();
    setLeaving(true);
    setSess(null);
    setSelected(null);
    setNotice("");
    const outcome = await logout(); // clears the httpOnly session cookie server-side
    setLeaving(false);
    if (outcome === "busy") {               // the session is still on: back to it
      setSess(was);
      setNotice(SIGN_OUT_BUSY);
    } else if (outcome === "other_account") {
      setEnded({ code: "other_account", detail: "", where: null, email: was.email || "" });
    } else if (outcome === "unconfirmed") {
      setArrival({ email: was.email || "", notice: SIGN_OUT_UNCONFIRMED });
    }
  }

  // The server ended the session (api.js: a 401, with why): the signed-out
  // screen says so. While signing out - or once signed out - a late 401 says
  // nothing new: the person asked for it.
  useEffect(() => {
    const onExpire = (e) => {
      const was = signedIn.current;
      if (!was) return;
      scope.current += 1;           // an Export still on its way is not saved for whoever sits here next
      setSess(null);
      setSelected(null);
      setNotice("");
      setEnded({ ...(e.detail || { code: "signed_out", detail: "", where: null }), email: was.email || "" });
    };
    window.addEventListener("phish-unauthorized", onExpire);
    return () => window.removeEventListener("phish-unauthorized", onExpire);
  }, []);

  // Block refused this network (api.js outsideSaid() - Phase 7b, N192): no
  // end - the server's sentence is said until a request goes through again.
  const [outside, setOutside] = useState("");
  useEffect(() => {
    const onOutside = (e) => setOutside(e.detail?.sentence || "");
    const onBack = () => setOutside("");
    window.addEventListener("phish-outside-country", onOutside);
    window.addEventListener("phish-outside-over", onBack);
    return () => {
      window.removeEventListener("phish-outside-country", onOutside);
      window.removeEventListener("phish-outside-over", onBack);
    };
  }, []);

  // A request waits for the owner's code (api.js paused()): asked for over
  // the console until it comes - or the session ends.
  useEffect(() => {
    const onPause = (e) => {
      if (signedIn.current) setConfirming({ id: e.detail?.id, sentence: e.detail?.sentence || "" });
    };
    // answered in another tab of this account (api.js shownAgain(), FX16)
    const onOver = (e) => setConfirming((now) => (now && now.id === e.detail?.id ? null : now));
    window.addEventListener("phish-confirm-again", onPause);
    window.addEventListener("phish-confirm-over", onOver);
    return () => {
      window.removeEventListener("phish-confirm-again", onPause);
      window.removeEventListener("phish-confirm-over", onOver);
    };
  }, []);
  // ... and once it is over while the page is still covered (Phase 8, G1 - N2410): the focus to the cover, never to the
  // control under it its dialog gave it back to (away.js) - after that dialog's own give-back (its clean-up runs first)
  const questionShown = useRef(false);
  useEffect(() => {
    if (confirming !== null) questionShown.current = true;
    else if (questionShown.current) {
      questionShown.current = false;
      questionClosed();
    }
  }, [confirming]);

  // This browser now answers for another account (signed in in another tab -
  // one session cookie per browser): this page stops showing the old one. The
  // stored profile is the other tab's now - it stays.
  function otherAccount() {
    forgetThisAccount();            // what the signed-out screen asks is no longer the old account's
    moveOn();
    setSess(null);
    setSelected(null);
    setNotice("");
    setEnded({ code: "other_account", detail: "", where: null, email: signedIn.current?.email || "" });
  }

  // How long the session lasts, and "Still there?" - while signed in to a
  // console that can show something.
  // (not while an account link's page shows: no console to keep - review FX24)
  const consoleShown = !!session && link === null
    && !(session.role === "dept_viewer" && !session.department_scope);
  // The organisation on show: the account's own - or the super admin's pick,
  // once the list confirms it still exists (a stale id opens nothing).
  const org = isSuper ? (orgs || []).find((o) => o.id === orgId) || null : null;
  const orgNames = orgLabels(isSuper && orgs ? orgs : []);      // two of one name are told apart (F-c, R11-3)
  const tid = isSuper ? (org ? org.id : null) : session?.tenant_id ?? null;
  // the two lines a later wait could take back (F57-3 (b)); "Showing <organisation>" cannot: a later wait begins only
  // while the list is not known - no organisation is shown then
  const codesLine = useHeldLine(codesLeft !== null
    ? `You signed in with a recovery code. ${codesLeftText(codesLeft)}` : "", nameWaits);
  const orgsFailure = useHeldLine(orgsErr, nameWaits);
  // "account" is the person's own (their two-step sign-in, their Security page) and "review" the
  // administrators' "To review" list (Phase 7a, N20 - the super admin's spans organisations):
  // neither needs an organisation open
  const canReview = allowed("review", session?.role);
  // ... and "aiprovider" the install's AI provider, the super administrator's (Phase 9c, S4): it needs none either
  const canAI = allowed("aiprovider", session?.role);
  // the view on show: the one chosen - or, with no organisation open, the list of them (a super administrator's)
  const shown = view === "account" || (view === "review" && canReview) || (view === "aiprovider" && canAI) ? view
    : tid ? view : "organisations";
  // the phone drawer is closed whenever the console is not shown - a sign-out (its button is in the drawer), a 401, a
  // link's page: the next sign-in in this tab starts with the page live, its first words heard (FR1, RR1). Menu is
  // gone then, so no focus moves.
  useEffect(() => { if (!consoleShown) setNavOpen(false); }, [consoleShown, setNavOpen]);   // (a state setter: stable)
  // A page given back from the browser's back-forward cache (Phase 8, G1 - away.js): leaving covers it only while it
  // shows an account's screens - said before paint (the security review's change 9); and once another screen has
  // taken their place - signed out, another account, no department, a link's page - the cover goes: that screen is
  // in the page by now and holds nothing of the account (R4, change 10). It confirms nothing (S58-1): the account's
  // screens drawn again from memory before the server's 200 - a link's Cancel, a sign-out answered busy - are
  // covered again by `showingAccount(true)`, here, before paint
  // the account the history's entries are written for from now (N1562) - before any is written (layout, before paint)
  useLayoutEffect(() => {
    whoNow = session ? accountMark(session.email) : null;
  }, [session]);
  useLayoutEffect(() => {
    showingAccount(consoleShown);
    if (!consoleShown) screenReplaced();
    return () => showingAccount(false);
  }, [consoleShown]);
  // the page behind the open drawer, held as every dialog holds what is behind it (modality.js): one letting go never
  // frees what another still keeps. So the code question, open over the drawer when a wider window closes it, keeps
  // the page out of reach until it is answered (FR1, RR4) - and a person's drawer under the code question stays modal
  // once that is answered (X1, N1016)
  const skipLink = useRef(null);
  const workspace = useRef(null);
  useLayoutEffect(() => {
    if (!drawerOpen) return undefined;
    return holdInert([skipLink.current, workspace.current]);
  }, [drawerOpen]);
  // the same account's fresher details (a new or removed department): shown and kept
  function newDetails(fresh) {
    setSess(fresh);
    keepSessionDetails(fresh);
  }
  const watch = useSessionWatch(consoleShown ? session : null, otherAccount, newDetails);
  // A question first heard while the console did not show (a sign-out the
  // server answered busy, a page not mounted yet) is asked once it shows: the
  // requests waiting on it would otherwise wait for good (FX16).
  useEffect(() => {
    if (!consoleShown) return;
    const waiting = pendingQuestion();
    if (waiting) setConfirming((now) => (now && now.id === waiting.id ? now : waiting));
  }, [consoleShown]);

  // "Still there?" that goes away by itself (another tab or window kept the
  // session) is explained, politely; one the person answered is not (FX15).
  // Only an answer that moved the idle end LATER says so: a question that got
  // no answer once the idle end has passed closes the dialog too (re-review L3).
  const [stillNote, setStillNote] = useState("");
  const stayedHere = useRef(false);
  const wasAsking = useRef(false);
  const askedUntil = useRef(null);          // the idle end the dialog was shown for
  const times = useRef(null);
  times.current = watch.times;
  useEffect(() => {
    if (watch.warning) {
      setStillNote("");
      askedUntil.current = times.current?.idle ?? null;
    } else if (wasAsking.current && !stayedHere.current && signedIn.current
               && times.current?.idle > askedUntil.current) {
      setStillNote("You are still signed in - the console was used in another tab or window.");
    }
    wasAsking.current = watch.warning;
    stayedHere.current = false;
  }, [watch.warning]);
  // ... it belongs to the sign-in it was said for: it goes once the console stops showing - a sign-out, the server's
  // end, another account, an account link's page - never said again to the next sign-in in this tab, another
  // account's too, or after the link's page is cancelled (R56b-5, N1820; its region is drawn with the console)
  useEffect(() => { if (!consoleShown) setStillNote(""); }, [consoleShown]);
  // The address follows what is shown (R1b): a move the person asked for is a new entry in the history, anything
  // else replaces the current one. Written while the console shows - and for a super administrator once their list
  // of organisations is read: until then the organisation, and so the view, is not known - but for a view that needs
  // no organisation (To review, Account, Organisations - R-9 b: with the list's read failed, every move the person
  // could still make was kept out of the history, and Back left the console). Written only when one of those changed
  // (R-10: written after EVERY render, one that came between the address's change and its hashchange - a later task -
  // wrote the old address over the new, and the Back or the address typed in was lost without a word).
  const addressKnown = consoleShown && !(isSuper && orgs === null && PAGES[view].inOrg);
  // the entry the browser is on is counted from the page's start - signed in or not (R56-1: an entry made while the
  // console did not show had no place) - before the address is written there; every move after it is (below)
  useEffect(() => { settleHere(); }, []);
  useEffect(() => {
    const push = pushNext.current;
    pushNext.current = false;
    if (!addressKnown) return;
    const hash = routeHash({ view: shown, org: isSuper ? tid : null, settings });
    if (window.location.hash !== hash) writeAddress(hash, push);
  }, [addressKnown, isSuper, shown, tid, settings]);
  // Back and Forward - and an address typed in - open what they name, as a move does; never over a question ("Still
  // there?", the code to go on), over any dialog open (R-4, N1135: a person's drawer, the command palette, a view's
  // own - the view would change behind it, or go with what was typed in it) or a page the Account view holds: the
  // move is undone (R-1 - the entry it reached is kept; one whose side the console cannot know is written over - N1803),
  // and the held page says why. While the console does not show (signed out, an account link's page, a viewer with no
  // department) the move is only counted (R56-1): the sign-in reads the address when it is done - but an account link's
  // page Cancelled within a sign-in shows the old view again, and the address effect writes ITS address over the entry
  // the moves reached (an older limit, R56b-4).
  const applyRoute = useRef(null);
  applyRoute.current = (route) => {
    if (!consoleShown) {
      settleHere();
      return;
    }
    if (watch.warning || confirming !== null || held || document.querySelector('[role="dialog"]')) {
      if (undoMove() && held) setHeldAsks((n) => n + 1);
      return;
    }
    settleHere();
    const here = routeHash({ view: shown, org: isSuper ? tid : null, settings });
    // an entry written while ANOTHER account was signed in on this tab (N1562): never opened for this one - the view on
    // show stays, and the console's own address is written over that entry, as for an address that is no route (R-10)
    if (foreignTo(whoNow)) {
      if (addressKnown && window.location.hash !== here) writeAddress(here, false);
      else if (addressKnown) window.history.replaceState({ ...window.history.state, who: whoNow }, "");
      return;
    }
    // an address that is no route ("#x" typed in, or none after Back to the page's first entry): the console's own
    // again, at once (R-10 - no later render writes it any more)
    if (!route) {
      if (addressKnown && window.location.hash !== here) writeAddress(here, false);
      return;
    }
    const asked = routedView(route, session.role);
    const wanted = routedSettings(route, session.role);
    // another organisation (a super administrator's): opened if it is on their list, on the view the address names
    if (isSuper && route.org && route.org !== tid) {
      // ... their list not read yet, or its read failed: not judged - it waits for the list, as at the sign-in (R-9 a;
      // a "Try again" that reads it opens it); the address is left as it is. Its view's name takes the focus once the
      // list says the view, as the sign-in's does - never while the heading still says "Organisations" (N1914); the
      // phone's drawer, closed by the move, gives the focus to Menu meanwhile - never to the page body (N1920)
      if (orgs === null) {
        askedOrg.current = route.org;
        if (drawerOpen) {
          movedOn.current = !awaitsList(asked);
          setNavOpen(false);
        }
        showView(asked, { focus: nameOnceKnown(), settings: wanted });
        return;
      }
      if (!orgs.some((o) => o.id === route.org)) {
        refuseOrg(notOnList(org?.name));
        writeAddress(here, false);
        return;
      }
      openOrg(route.org);
      if (drawerOpen) {
        movedOn.current = true;
        setNavOpen(false);
      }
      showView(asked, { focus: () => pageTitle.current, settings: wanted });
      return;
    }
    // the view on show: other settings are followed, the focus left where it is (R1d); else the address is the
    // console's own again
    if (asked === shown) {
      if (routeHash({ view: shown, settings: wanted }) !== routeHash({ view: shown, settings })) setSettings(wanted);
      else if (window.location.hash !== here) writeAddress(here, false);
      return;
    }
    if (drawerOpen) {
      movedOn.current = true;
      setNavOpen(false);
    }
    showView(asked, { focus: () => pageTitle.current, settings: wanted });
  };
  // ONE handler for every move, in this order (R-10): a link pasted into a tab where the console is already open
  // changes only the #fragment - no reload, so main.jsx does not see it: taken here first (out of the address; its entry
  // counted as an address typed in), and its page shows - the empty address it leaves is no route to put back; anything
  // else is a route, or the console's own again. Heard at popstate - every Back, Forward and address typed in, also
  // between two entries with the same address, which bring no hashchange (R56-1) - and at hashchange; each move once:
  // its second event finds the entry it handled (`handled`)
  const loadingAfresh = useRef(false);
  useEffect(() => {
    const onMoved = () => {
      if (loadingAfresh.current) return;
      if (window.history.state !== null && window.history.state === handled) return;
      // a page left for good shows nothing again (Phase 8, G1b): a link pasted into it is not lost (N2409 - the fronts'
      // F59r-5) - the page loads afresh with the link still in the address, and its own page shows there (main.jsx
      // takes it), as the portal's does; it is never kept in the browser's storage
      if (isLeft() && linkInAddress()) {
        loadingAfresh.current = true;
        window.location.reload();
        return;
      }
      const token = takeLinkToken();
      if (token !== null) {
        settleHere();
        setArrival(null);          // the previous link's "password is set" note is over
        // the search closes: what was typed in it is not kept, and it does not come back in front, empty, after the
        // link's Cancel (B6-1, N2183) - a dialog comes back as it was, or not at all
        setPalette(false);
        setLink(token);
      } else applyRoute.current(readRoute(window.location.hash));
      handled = window.history.state;
    };
    // a page the browser gives back from its back-forward cache: no move was heard while it was away, but the
    // history's length may have changed behind it (another site's entry after the console's, the forward entries
    // cut) - read again before any move is judged; else the first entry with no stamp reached next was taken as an
    // address typed in, and under a dialog undone by a guess (R56b-3)
    const onShown = (e) => {
      if (e.persisted) knownLength = window.history.length;
    };
    window.addEventListener("popstate", onMoved);
    window.addEventListener("hashchange", onMoved);
    window.addEventListener("pageshow", onShown);
    return () => {
      window.removeEventListener("popstate", onMoved);
      window.removeEventListener("hashchange", onMoved);
      window.removeEventListener("pageshow", onShown);
    };
  }, []);
  // The command palette (F8): Ctrl+K - Cmd+K on a Mac - opens it anywhere in the console, and closes it; never over
  // another dialog, "Still there?" or the code question. "Still there?", another organisation or account, a sign-out
  // close it.
  useEffect(() => {
    if (!consoleShown) return undefined;
    function onKey(e) {
      if (!isKeyK(e) || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
      if (palette) {
        e.preventDefault();
        setPalette(false);
        return;
      }
      if (watch.warning || confirming !== null || document.querySelector('[role="dialog"]')) return;
      e.preventDefault();
      setNavOpen(false);
      setPalette(true);
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [consoleShown, palette, watch.warning, confirming, setNavOpen]);
  useEffect(() => { if (watch.warning) setPalette(false); }, [watch.warning]);
  useEffect(() => { setPalette(false); }, [tid, session?.email]);

  async function stayHere() {
    stayedHere.current = true;
    try {
      await watch.stay();
    } catch (e) {
      stayedHere.current = false;
      throw e;
    }
  }

  if (leaving) {
    return (
      <AuthCard title="Signing out">
        <div className="center-msg" role="status"><span className="spinner" />Signing out...</div>
      </AuthCard>
    );
  }
  if (link !== null) {
    // keyed by the token: another link pasted meanwhile gets a fresh page -
    // nothing checked, typed or on its way for the previous one carries over
    return <AccountLink key={link} token={link} onDone={linkDone} onCancel={linkCancelled} />;
  }
  if (!session) return <Entrance onSession={handleSession} arrival={arrival} ended={ended} />;
  // The server refuses every request of a department viewer without a
  // department (fail closed, Phase 5b-1) - say why instead of a screen of refusals.
  if (session.role === "dept_viewer" && !session.department_scope) {
    return (
      // said with the heading, where the focus goes, which it describes - once; no live region (BD50-1's way, J2)
      <AuthCard title="No department yet" describedBy="no-department-text">
        <div id="no-department-text" className="banner banner-info flush">
          This account has no department yet - ask your administrator to set one, then sign in again.
        </div>
        {notice && <div className="banner banner-error flush" role="alert">{notice}</div>}
        <button className="primary-btn" onClick={signOut}>Sign out</button>
      </AuthCard>
    );
  }

  const canRecompute = MANAGERS.includes(session.role);
  const canManage = allowed("manage", session.role);

  // A 401 signs the user out (api.js); anything else is shown here - these
  // two actions have no view of their own to report into (audit H18).
  async function doRecompute() {
    if (recomputing) return;        // busy: aria-disabled, so it keeps the focus - a second press is refused (RA15)
    const mine = scope.current;
    setRecomputing(true);
    setNotice("");
    try {
      await recompute(tid);
      if (scope.current !== mine) return;
      setSelected(null);
      setRefreshKey((k) => k + 1); // re-fetch the active view
    } catch (e) {
      if (scope.current === mine && e.status !== 401) setNotice(`Recompute failed: ${e.message}`);
    } finally {
      if (scope.current === mine) setRecomputing(false);
    }
  }

  async function doExport() {
    if (exporting) return;          // as doRecompute
    const mine = scope.current;
    setExporting(true);
    setNotice("");
    try {
      await downloadEmployeesCsv(tid, () => scope.current === mine);
    } catch (e) {
      if (scope.current === mine) setNotice(`Export failed: ${e.message}`);
    } finally {
      if (scope.current === mine) setExporting(false);
    }
  }

  // "Signed in until": the 8-hour end - the sign-in's own until the server's
  // first answer - with the minutes left in the last quarter of an hour
  // (that end cannot be moved; staying helps only against the idle end).
  const until = watch.times?.signedInUntil || session.signed_in_until || null;
  const leftMs = Date.parse(until) - (watch.times?.skew || 0) - Date.now();
  const endsSoon = Number.isFinite(leftMs) && Math.floor(leftMs / 60_000) <= ENDS_SOON_MIN;
  // whole minutes as they will be when the next answer comes (at most a
  // minute on): shown until then, the number never promises more (FX13)
  const minutesShown = Math.max(0, Math.floor((leftMs - POLL_MS) / 60_000));

  // another view or organisation: not while the Account view holds the page - `true` when it went ahead (a Campaign
  // alerts entry refused gives the focus back to the bell: A-14)
  function unlessHeld(go) {
    if (held) {
      setHeldAsks((n) => n + 1);
      return false;
    }
    go();
    return true;
  }
  const stillThere = watch.warning && confirming === null;
  const page = PAGES[shown] ? shown : "overview";
  const { name: pageName, line: viewLine } = PAGES[page];
  const pageLine = page === "overview" && session.department_scope ? DEPARTMENT_OVERVIEW : viewLine;
  const context = org?.name || session.department_scope || "";
  // a deliberate move to another view: the focus goes to its title, which says where the person now is (N706)
  // THE way to move to a view - the sections' tabs and Account (FR1, RC8: Account's handler was a copy of this one,
  // so a fix made in one was missed in the other)
  const go = (id) => {
    // the view already open is no move - nothing to refuse: its name takes the focus at once, and none is left
    // waiting for a later render (RR2); from the phone drawer, the drawer closes and the focus goes to the name
    if (id === shown) {
      if (!drawerOpen) {
        pageTitle.current?.focus();
        return;
      }
      movedOn.current = true;
      focusNext.current = () => pageTitle.current;
      setNavOpen(false);
      return;
    }
    // a move the Account view refuses (its codes are on screen) closes the phone drawer first: the panel's "save
    // first" is set in a page that is live again, and the focus goes back to Menu (FR1, RR3 - FX2 on phones)
    if (held && drawerOpen) setNavOpen(false);
    unlessHeld(() => {
      showView(id, { focus: () => pageTitle.current, push: true });
      if (drawerOpen) {
        movedOn.current = true;
        setNavOpen(false);
      }
    });
  };
  // the command palette's "Go to" (R-11): the view on show is no move - its name takes the focus once the palette's
  // close is drawn (while the palette is open the page is inert, and its close gives the focus back where it was
  // opened from); another view is a move, as `go`'s
  const paletteGo = (id) => {
    if (id === shown) focusNext.current = () => pageTitle.current;
    else go(id);
  };
  // the navigation's views, from PAGES: those this person may open now - with an organisation open or not
  const listed = Object.keys(PAGES).filter((id) => !PAGES[id].own && (!PAGES[id].inOrg || tid)
    && allowed(id, session.role));
  // the sections and Account are links to their addresses (R1c, G10: one can be opened in a new tab, or copied): a
  // plain click moves here, through `go`; a click with a key held, or with another button, is the browser's own - a
  // new tab or window at that address, the console here left as it is
  const hrefOf = (id) => routeHash({ view: id, org: isSuper ? tid : null });
  const follow = (id) => (e) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    go(id);
  };
  const tabLink = (id) => (
    <a key={id} className={`tab ${shown === id ? "active" : ""}`} aria-current={shown === id ? "page" : undefined}
       href={hrefOf(id)} title={tips ? PAGES[id].name : undefined} onClick={follow(id)}>
      <Icon name={id} /><span className="label">{PAGES[id].name}</span>
    </a>
  );
  return (
    <>
      {/* "Still there?" is modal: nothing behind it is reachable (React 18 has no
          `inert` prop - "" sets the attribute). It waits while the code to go on
          is asked for: its "Stay" would wait for that code too, behind it. */}
      <div className={`shell${folded ? " nav-folded" : ""}`} inert={stillThere ? "" : undefined}>
        {/* first in the page: it moves the focus to the content and leaves the address alone (N709) */}
        <a className="skip-link" href="#main-content" onClick={skipToContent} ref={skipLink}>
          Skip to content</a>
        {/* the banner: the product, the navigation and the person's own things (axe: all content in landmarks) */}
        <header className={`sidebar${drawerOpen ? " open" : ""}`} id="app-nav" ref={sidebar} onKeyDown={drawerKeys}>
          {/* a way out a touch screen reader can reach - no Escape on a phone, the scrim hidden, Menu inert: first in
              the drawer, only while the sidebar is one; the focus goes back to Menu (FR1, RA3) */}
          {phone && (
            <button type="button" className="drawer-close" onClick={() => setNavOpen(false)}>
              <Icon name="close" /><span>Close menu</span>
            </button>
          )}
          <div className="brandmark">
            <Mark />
            <div className="brand-copy">
              <div className="title">{PRODUCT}</div>
              <div className="subtitle">Risk scoring &amp; analytics</div>
            </div>
          </div>
          {/* its name says what it will do - the same words as its tooltip, no pressed state (the manager's N719, which
              replaces N708's constant name: on a folded rail "Collapse sidebar" misled) */}
          <button type="button" className="rail-toggle" aria-label={foldWords} title={foldWords} onClick={toggleNav}>
            <Icon name="chevron" />
          </button>
          {/* named as the portal's navigation is (N1120) */}
          <nav className="tabs" aria-label="Pages">
            {listed.map(tabLink)}
          </nav>
          {/* what is the person's own, under one name - tests and screen readers find it there wherever the
              layout puts it (Phase 8, S1) */}
          <div className="account" role="group" aria-label="Your account">
            <div className="account-user">
              <div className="avatar" aria-hidden="true">{(session.email || "?").slice(0, 2)}</div>
              <div className="who">
                <div className="email">{session.email}</div>
                <div className="role">
                  {(session.role || "").replace("_", " ")}
                  {session.department_scope ? ` - ${session.department_scope}` : ""}
                </div>
              </div>
            </div>
            <a className={`ghost-btn${shown === "account" ? " active" : ""}`} ref={accountEntry}
               href={hrefOf("account")} aria-current={shown === "account" ? "page" : undefined}
               title={tips ? PAGES.account.name : undefined} onClick={follow("account")}>
              <Icon name="account" /><span className="label">{PAGES.account.name}</span>
            </a>
            <ThemeSwitch title={tips ? "Dark mode" : undefined} />
            <button className="ghost-btn" onClick={signOut} title={tips ? "Sign out" : undefined}>
              <Icon name="signout" /><span className="label">Sign out</span>
            </button>
          </div>
        </header>

        {/* the content, from the view's name on: the skip link and a returning focus land here */}
        {/* a click outside the open drawer closes it; Escape does the same from the keyboard */}
        {drawerOpen && <div className="scrim" aria-hidden="true" onClick={() => setNavOpen(false)} />}
        <main className="workspace" id="main-content" tabIndex={-1} ref={workspace}>
        {/* printed only (F7): what is printed - not a heading (the view's h1 is), hidden from a screen reader */}
        <div className="print-head" aria-hidden="true">
          {[PRODUCT, pageName, isSuper ? org?.name : null, localDate(new Date().toISOString())].filter(Boolean)
            .join(" - ")}
        </div>
        <div className="topbar">
          {/* its word shown beside the icon, as the portal page's - the place sentence's "Menu, then Account" is what
              the eye sees (B4-6, N1518); the word is its name */}
          <button type="button" className="menu-btn" aria-expanded={drawerOpen}
                  aria-controls="app-nav" ref={menuButton} onClick={() => setNavOpen(true)}>
            <Icon name="menu" /><span>Menu</span>
          </button>
          <PageTitle text={titleOf(pageName)} />
          <div className="page-head">
            {/* the view's name: it takes the focus when the person moves to the view, never on the first draw */}
            <h1 className="page-title" ref={pageTitle} tabIndex={-1}>{pageName}</h1>
            <div className="page-sub">{context ? `${context} - ${pageLine}` : pageLine}</div>
          </div>
          <div className="actions">
          {/* the command palette's door (F8): its keys named for a screen reader, shown as a hint beside it */}
          <button type="button" className="ghost-btn search-btn" aria-keyshortcuts="Control+K Meta+K"
                  onClick={() => {
                    setNavOpen(false);
                    setPalette(true);
                  }}>
            <Icon name="search" /><span>Search</span>
            <kbd className="key-hint" aria-hidden="true">{MAC ? "\u2318K" : "Ctrl K"}</kbd>
          </button>
          {/* Campaign alerts (F9): with an organisation open; an entry opens Manage's Campaigns - a department
              viewer's the Overview's campaigns panel (the user's answer of 29 Nov) */}
          {tid && (
            <AlertsBell key={`${tid}|${session.email}`} tenantId={tid} round={refreshKey}
                        hold={palette || watch.warning || confirming !== null || selected !== null}
                        onEntry={() => unlessHeld(() => (canManage
                          ? showView("manage", { focus: () => pageTitle.current, push: shown !== "manage" })
                          : showView("overview", { push: shown !== "overview", campaigns: true })))} />
          )}
          {isSuper && (
            <div className="org-pick">
              {/* choosing does not switch - arrowing through the list would open each one
                  (WCAG 3.2.2): Open does, and the switch is announced */}
              <label htmlFor="org-picker">Organisation</label>
              <select id="org-picker" className="select" value={choice ?? (org ? org.id : "")}
                      disabled={!orgs?.length} onChange={(e) => setChoice(e.target.value)}>
                <option value="">{orgs ? "Choose..." : orgsErr ? "Could not load" : "Loading..."}</option>
                {(orgs || []).map((o) => <option key={o.id} value={o.id}>{orgNames.get(o.id)}</option>)}
              </select>
              {/* aria-disabled, not disabled: it is disabled right after use, while focused */}
              <button className="btn btn-xs" aria-label="Open organisation"
                      aria-disabled={!choice || choice === (org ? org.id : "") || undefined}
                      onClick={() => {
                        if (choice && choice !== (org ? org.id : "")) unlessHeld(() => pick(choice));
                      }}>
                Open</button>
              {/* the organisation open, said as it changes - quiet while the notice line says the address's was not
                  opened (R1b3): its sentence names the one shown, and is heard once */}
              <span className="sr-only" aria-live="polite">{!orgRefused && org && !nameWaits
                ? `Showing ${orgNames.get(org.id)}` : ""}</span>
            </div>
          )}
          {/* busy: aria-disabled, never disabled - a disabled button drops the keyboard focus (RA15, FX9's rule) */}
          {tid && (
            <button className="ghost-btn" onClick={doExport} aria-disabled={exporting || undefined}
                    title="Export risk scores as CSV">
              {exporting ? <><span className="spinner" />Exporting...</> : <><Icon name="export" />Export</>}
            </button>
          )}
          {tid && canRecompute && (
            <button className="ghost-btn" onClick={doRecompute} aria-disabled={recomputing || undefined}
                    title="Recompute scores from the latest events">
              {recomputing ? <><span className="spinner" />Recomputing...</> : <><Icon name="recompute" />Recompute</>}
            </button>
          )}
          {/* in the top bar at every width: a folded rail or a closed drawer never hides it (N703) */}
          {until && (
            <div className={`until${endsSoon ? " soon" : ""}`}>
              Signed in until {localTime(until)}{endsSoon ? ` (${minutesShown} min left)` : ""}
            </div>
          )}
          </div>
        </div>

        <div className="main">
          {/* the seen copy, with its Dismiss button; SAID by the alert region outside the shell - never inside what
              goes inert while the phone drawer is open (X5, N1018, as the outside-country line) */}
          {notice && (
            <div className="banner banner-error">
              {notice}{" "}
              {/* the line goes with its button: a focus on it goes to the view's name - the line is about the page
                  (T8, FX4's rule) - never to the page body; a click that gave it no focus moves nothing */}
              <button className="btn-ghost btn-sm" aria-label="Dismiss error"
                      onClick={(e) => {
                        if (document.activeElement === e.currentTarget) focusNext.current = () => pageTitle.current;
                        setNotice("");
                      }}>Dismiss</button>
            </div>
          )}
          {/* not an end: it goes once a request from a trusted network goes through. Seen here; SAID by the alert
              region outside the shell (FX45, N462: on the page from the start, empty, unseen) - never inside what
              goes inert while the phone drawer is open (FR1, RS2) */}
          <div className={outside ? "banner banner-error" : undefined}>{outside}</div>
          {/* a plain live region (a view's own status region stays the only one), filled once it is in the page
              (Announce - it comes with the console's first draw after the sign-in, its words once the view's name
              took the focus - or the name's wait for the list of organisations ended without it (R56b-2): heard
              after the heading - B4-9);
              the sentence is SEEN at once - that copy is hidden from screen readers, which are told it once by the
              region (J2, N906); its buttons are not part of what is announced */}
          <div className={codesLeft !== null ? "banner banner-info" : undefined}>
            <span aria-hidden="true">{codesLeft !== null
              ? `You signed in with a recovery code. ${codesLeftText(codesLeft)}` : ""}</span>
            <Announce className="sr-only" text={codesLine} />
            {codesLeft !== null && (
              <>
                {" "}
                <button className="btn btn-xs"
                        onClick={() => {
                          setCodesLeft(null);
                          showView("account", { focus: () => accountTitle.current, push: true });
                        }}>
                  Open two-step sign-in</button>
                {" "}
                <button className="btn-ghost btn-sm" aria-label="Dismiss the note about recovery codes"
                        onClick={() => {
                          setCodesLeft(null);
                          focusNext.current = () => accountEntry.current;
                        }}>
                  Dismiss</button>
              </>
            )}
          </div>
          {shown === "account" && <TwoStepPanel email={session.email} onHold={setHeld} asked={heldAsks}
                                               titleRef={accountTitle} />}
          {shown === "account" && <SecurityPanel role={session.role} />}
          {shown === "review" && <ReviewList key={session.email} role={session.role} />}
          {shown === "aiprovider" && isSuper && <AIProvider key={session.email} />}
          {shown === "organisations" && isSuper && (
            <Organisations view={orgsView} orgs={orgs} error={orgsFailure} onReload={loadOrgs}
                           current={tid} onOpen={pick} sampleOff={sampleOff} onSampleOff={() => setSampleOff(true)} />
          )}
          {shown === "overview" && <Overview key={tid} tenantId={tid} refreshKey={refreshKey} focusCampaigns={campaignsFocus}
                                            onCampaignsShown={() => setCampaignsFocus(false)}
                                            canRecompute={canRecompute} />}
          {shown === "people" && <People key={tid} tenantId={tid} onSelect={setSelected} refreshKey={refreshKey}
                                         settings={settings} onSettings={setSettings} />}
          {shown === "trends" && (
            <Trends key={tid} tenantId={tid} refreshKey={refreshKey} settings={settings} onSettings={setSettings}
                    scope={session.role === "dept_viewer" ? session.department_scope : null} />
          )}
          {/* its settings (`person`, from a drawer's link) as Trends' (Phase 9c, S4 - TR-08) */}
          {shown === "calculation" && (
            <ScoreCalculation key={tid} tenantId={tid} refreshKey={refreshKey} settings={settings}
                              onSettings={setSettings} />
          )}
          {shown === "simulations" && allowed("simulations", session.role) && (
            <Simulations key={tid} tenantId={tid} role={session.role} email={session.email} />
          )}
          {shown === "manage" && canManage && <Manage key={tid} tenantId={tid} role={session.role} email={session.email}
                                                     settings={settings} onSettings={setSettings} />}
        </div>
        {/* the toasts (F5): in the workspace, so the phone's drawer, "Still there?" and every dialog put their Undo out
            of reach with the rest of the page; a move to another view, organisation or account takes them away - an
            Undo belongs to the page it was made on */}
        <Toasts key={`${shown}|${tid}|${session.email}`} />
        </main>

        {selected && tid && (
          <EmployeeDrawer
            tenantId={tid}
            employeeId={selected.id}
            name={selected.name}
            onClose={() => setSelected(null)}
            // the drawer's link to "How this score is calculated" for this person (Phase 9c, S4 - TR-08): the drawer
            // is a dialog, and while one is open the console puts back any change of the address - so the console
            // closes it, then shows the view with the person in its settings (its address `#/calculation?person=`)
            onCalculation={(personId) => unlessHeld(() => {
              setSelected(null);
              showView("calculation", { focus: () => pageTitle.current, push: true, settings: { person: personId } });
            })}
          />
        )}
        {palette && (
          <CommandPalette
            views={[...listed, "account"].map((id) => ({ id, name: PAGES[id].name, act: () => paletteGo(id) }))}
            // the organisation already open is not opened again - a Recompute running for it goes on (R-6): its act
            // is its Overview
            organisations={isSuper ? (orgs || []).map((o) => ({ id: o.id, name: orgNames.get(o.id),
              act: o.id === tid ? () => paletteGo("overview") : () => unlessHeld(() => pick(o.id)) })) : null}
            tenantId={tid} canManage={canManage && Boolean(tid)}
            // a person opens in their drawer - on People, a move from another view; People on show is left exactly
            // as it is: its filters, sort, saved view, search and chosen rows (C-2 = R-1, N1130)
            onPerson={(person) => unlessHeld(() => {
              if (shown !== "people") showView("people", { push: true });
              setSelected(person);
            })}
            onCampaign={() => unlessHeld(() => showView("manage", { focus: () => pageTitle.current,
                                                                     push: shown !== "manage" }))}
            onClose={() => setPalette(false)} />
        )}
        {confirming !== null && (
          // keyed by the question: the next one gets a fresh dialog, never this one's code or busy state (FX16) - but
          // what was typed for THIS question is given back when its dialog is drawn again (an account link's page took
          // the tab, then its Cancel): api.js keeps it with the question, in the page's memory only (the seventh look)
          <ConfirmNetwork key={confirming.id} sentence={confirming.sentence} typed={typedFor(confirming.id)}
                          onTyped={(code) => keepTyped(confirming.id, code)}
                          onConfirmed={() => setConfirming(null)} onSignOut={signOut} />
        )}
      </div>
      {/* said once as the last quarter of an hour starts - not every minute (a
          plain live region: a view's own status region stays the only one) */}
      {/* the network's security notice, said where nothing goes inert (FR1, RS2; its banner is in the page) */}
      <div className="sr-only" role="alert">{outside}</div>
      {/* ... and the console's own error line (a Recompute, an Export, a sign-out that failed - X5, N1018): a region of
          its own, so neither sentence is said again when the other comes (an alert is read whole) */}
      <div className="sr-only" role="alert">{hushed ? "" : notice}</div>
      <Announce className="sr-only still-signed-in" text={stillNote} />
      <Announce className="sr-only ends-soon"
                text={endsSoon ? `This sign-in ends at ${localTime(until)} - then you need to sign in again.` : ""} />
      {stillThere && (
        <StillThere idleUntil={watch.times.idleUntil} deadline={watch.times.idle - watch.times.skew}
                    signedInUntil={watch.times.signedInUntil} endsAt={watch.times.end - watch.times.skew}
                    onStay={stayHere} onSignOut={signOut} />
      )}
    </>
  );
}
