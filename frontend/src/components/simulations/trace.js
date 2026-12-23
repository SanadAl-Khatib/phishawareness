// The live trace's words (Phase 9c, R10-c) - no component, no request: what one person did, read from their line of the
// run's trace (simApi.js getTrace; sim_schemas.TracePersonOut), as the signals to draw, in the order they come. The
// depth is the server's (the engine's own score_campaign): nothing is added up here.
// `tone`: the step's own colour, as the Overview's funnel gives a click, a submission and a report theirs; `short`: its
// words in a line of everyone's, where they differ.
import { localClock, localDate } from "../../time.js";

export const STAY_SCORES_ABOVE_S = 10;                     // constants.DWELL_THRESHOLD_SECONDS - pinned by the test
const STEPS = [
  { key: "sent", at: "sent_at", words: "Sent", tone: "plain" },
  { key: "opened", at: "opened_at", words: "Opened", tone: "plain" },
  { key: "clicked", at: "clicked_at", words: "Clicked the link", tone: "mid" },
  { key: "stay", words: "Looked at the page", tone: "mid", form: true },
  { key: "focus", at: "field_focus_at", words: "Focused a field", tone: "hi", form: true },
  { key: "typed", at: "typed_at", words: "Typed without sending", short: "Typed", tone: "hi", form: true },
  { key: "submitted", at: "submitted_at", words: "Sent the form", tone: "crit", form: true },
  { key: "reported", at: "reported_at", words: "Reported", tone: "good" },
];
const stayed = (p) => p.longest_stay_s !== null && p.longest_stay_s !== undefined;
// anything past opening the email (constants.ENGAGEMENT_EVENTS): a report after it is partial credit, alone it protects
export const engaged = (p) => Boolean(p.clicked_at || p.field_focus_at || p.typed_at || p.submitted_at) || stayed(p);

function noteOf(key, p) {
  if (key === "stay" && stayed(p) && p.longest_stay_s <= STAY_SCORES_ABOVE_S) {
    return `scores above ${STAY_SCORES_ABOVE_S} s`;
  }
  if (key === "typed" && p.typed_at && p.submitted_at) return "counted in the sent form";
  if (key === "reported" && p.reported_at) {
    return engaged(p) ? "also engaged - partial credit" : "without engaging - protective credit";
  }
  return "";
}

// each signal the run's vector has: {key, words, short, tone, at, reached, note} - a link-only run's page has no form
export function signals(vector, p) {
  return STEPS.filter((s) => vector !== "link_only" || !s.form).map((s) => {
    const stay = s.key === "stay";
    const reached = stay ? stayed(p) : Boolean(p[s.at]);
    // the beacon tells the typing whenever the page is hidden: true until the form is sent, not after
    const sent = s.key === "typed" && reached && p.submitted_at;
    const words = stay && reached ? `Looked for ${p.longest_stay_s} s` : sent ? s.short : s.words;
    return { key: s.key, tone: s.tone, reached, at: stay ? null : p[s.at], note: noteOf(s.key, p), words,
             short: s.short || words };
  });
}

// The depth in points, of the most an email of this vector can come to: every step once, but for the typing - it scores
// only while the form is not sent (constants.SCORES_ONLY_WITHOUT). Held to constants.vector_max_depth - what the "reached
// N%" of a person's details is of - by the test here and by the backend's (test_deepest_depth.py).
const MOST = { form: 57, link: 17 };
export function pointsOf(vector, p) {
  const most = vector === "link_only" ? MOST.link : MOST.form;
  return { most, share: Math.round((100 * p.compromise_depth) / most),
           words: `${p.compromise_depth} of at most ${most} points`
             + (p.reported_at ? ", after the report's credit" : "") };
}

// when a signal came: the clock to the second - and its day, when that is not the send's
export function whenOf(at, sentAt) {
  const clock = localClock(at);
  return !clock || localDate(at) === localDate(sentAt) ? clock : `${localDate(at)}, ${clock}`;
}
