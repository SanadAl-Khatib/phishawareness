import React, { useEffect, useId, useRef, useState } from "react";
import { getEmployees, listCampaigns } from "../api.js";
import Announce from "./Announce.jsx";
import Dialog from "./Dialog.jsx";

const MOST = { organisations: 5, people: 6, campaigns: 5 };
const SAY_AFTER_MS = 500;                     // the number of results, once the typing settles
const AND = new Intl.ListFormat("en-GB", { type: "conjunction" });

// Phase 8, F8: the command palette - on our Dialog (one dialog stack, the focus kept inside and given back, Escape),
// its title for a screen reader only. One field, a combobox over a listbox in groups: Go to (`views` - those this
// role may open now, Account too), Organisations (a super administrator's), People and Campaigns (read when it
// opens, never before; a failed read said in the list). A case-blind "contains" over a name - a person's department
// and job title too. The arrows move the active option, Enter opens it; each result's `act` is App's. Nothing typed is
// kept anywhere.
export default function CommandPalette({ views, organisations, tenantId, canManage, onPerson, onCampaign, onClose }) {
  const ids = useId();
  const [query, setQuery] = useState("");
  const [people, setPeople] = useState(null);
  const [peopleErr, setPeopleErr] = useState("");
  const [campaigns, setCampaigns] = useState(null);
  const [campaignsErr, setCampaignsErr] = useState("");
  const [active, setActive] = useState(0);
  const [said, setSaid] = useState("");
  const typed = useRef(false);

  // read when it opens - for the organisation it opened on - and never again: another organisation closes it (App),
  // and a read for that one would land in a palette that is going
  const [opened] = useState(() => ({ tid: tenantId, manages: canManage }));
  useEffect(() => {
    let live = true;
    if (opened.tid) {
      getEmployees(opened.tid).then((r) => live && setPeople(r)).catch((e) => live && setPeopleErr(e.message));
      if (opened.manages) {
        listCampaigns(opened.tid).then((r) => live && setCampaigns(r))
          .catch((e) => live && setCampaignsErr(e.message));
      }
    }
    return () => { live = false; };
  }, [opened]);

  const q = query.trim().toLowerCase();
  const has = (...texts) => texts.some((t) => (t || "").toLowerCase().includes(q));
  const groups = [
    { key: "views", name: "Go to", items: views.filter((v) => has(v.name)).map((v) => ({ id: `v-${v.id}`, text: v.name,
      act: v.act })) },
    organisations && { key: "organisations", name: "Organisations", items: organisations.filter((o) => has(o.name))
      .slice(0, MOST.organisations).map((o) => ({ id: `o-${o.id}`, text: o.name, act: o.act })) },
    tenantId && { key: "people", name: "People", failed: Boolean(peopleErr),
      note: peopleErr ? `Couldn't load people: ${peopleErr}` : people === null ? "Loading people..." : "",
      items: (people || []).filter((p) => has(p.full_name, p.department, p.job_title)).slice(0, MOST.people)
        .map((p) => ({ id: `p-${p.employee_id}`, text: p.full_name,
                       detail: [p.department, p.job_title].filter(Boolean).join(" - "),
                       act: () => onPerson({ id: p.employee_id, name: p.full_name }) })) },
    tenantId && canManage && { key: "campaigns", name: "Campaigns", failed: Boolean(campaignsErr),
      note: campaignsErr ? `Couldn't load campaigns: ${campaignsErr}` : campaigns === null ? "Loading campaigns..." : "",
      items: (campaigns || []).filter((c) => has(c.name)).slice(0, MOST.campaigns)
        .map((c) => ({ id: `c-${c.id}`, text: c.name, detail: (c.attack_vector || "").replace(/_/g, " "),
                       act: onCampaign })) },
  ].filter(Boolean);
  const options = groups.flatMap((g) => g.items);
  // what the field searches, where the eye looks (A-11): this palette's own groups - pages always, organisations for a
  // super administrator, people while an organisation is open, campaigns for Manage's roles - and its name: the words
  // it shows (A-5, WCAG 2.5.3; the dialog keeps its own). Joined as the console's own English words are written
  // ("pages, people and campaigns"), not in the viewer's language
  const searches = `Search ${AND.format(groups.map((g) => (g.key === "views" ? "pages" : g.name.toLowerCase())))}`;
  const at = options.length ? Math.min(active, options.length - 1) : -1;
  const current = at >= 0 ? options[at] : null;
  const optionId = (item) => `${ids}-${item.id}`;
  // the active option always in sight (A-3): the focus stays in the field, so the browser never scrolls the list for
  // it - brought into view as it changes, by the least scroll that shows it (the WAI-ARIA authoring guide's combobox)
  const activeId = current ? optionId(current) : null;
  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView?.({ block: "nearest" });
  }, [activeId]);

  // the number of results, said once the typing settles - never before anything is typed
  useEffect(() => {
    if (!typed.current) return undefined;
    const n = options.length;
    const later = setTimeout(() => setSaid(`${n} result${n === 1 ? "" : "s"}`), SAY_AFTER_MS);
    return () => clearTimeout(later);
  }, [query, options.length]);

  // a result opened: the palette closes, and App does what it names
  const open = (item) => {
    if (!item) return;
    onClose();
    item.act();
  };

  const keys = (e) => {
    if (!options.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((at + 1) % options.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((at - 1 + options.length) % options.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      open(current);
    }
  };

  return (
    <Dialog title="Search the console" hideTitle closeOutside className="palette" onCancel={onClose}>
      {/* a way out by touch (B4-5, N1517): Close beside the field, and a tap outside the palette */}
      <div className="palette-head">
        {/* the field's words are its label (A56b-4): on a wider screen read by screen readers only - the placeholder
            shows them whole -, on a phone shown above the field, whole as they wrap, the placeholder hidden there */}
        <label htmlFor={`${ids}-field`} className="palette-label">{searches}</label>
        <input id={`${ids}-field`} className="input palette-field" role="combobox" aria-expanded="true"
               placeholder={searches} aria-controls={`${ids}-list`} aria-autocomplete="list"
               aria-activedescendant={activeId ?? undefined}
               value={query} onKeyDown={keys}
               onChange={(e) => {
                 typed.current = true;
                 setQuery(e.target.value);
                 setActive(0);
               }} />
        <button type="button" className="btn palette-close" onClick={onClose}>Close</button>
      </div>
      <div id={`${ids}-list`} role="listbox" aria-label="Results" className="palette-list">
        {groups.filter((g) => g.items.length).map((g) => (
          <div key={g.key} role="group" aria-labelledby={`${ids}-g-${g.key}`}>
            <div id={`${ids}-g-${g.key}`} className="palette-group" role="presentation">{g.name}</div>
            {g.items.map((item) => {
              const chosen = current && current.id === item.id;
              return (
                <div key={item.id} id={optionId(item)} role="option" aria-selected={chosen ? "true" : "false"}
                     className={`palette-option${chosen ? " active" : ""}`}
                     onMouseDown={(e) => e.preventDefault()}
                     onClick={() => open(item)}>
                  <span>{item.text}</span>{item.detail && <span className="faint"> - {item.detail}</span>}
                </div>
              );
            })}
          </div>
        ))}
      </div>
      {/* a read that failed, or is on its way - and nothing found: said in the list's place, not as an option. A failed
          read is said too, once, as it fails - its note is a status region (A-6): the focus stays in the field, so a
          note the eye sees there is never read; a read on its way is not said (noise at every opening) */}
      {groups.filter((g) => g.note).map((g) => (g.failed
        ? <Announce key={g.key} role="status" className="palette-note" text={g.note} />
        : <p key={g.key} className="palette-note">{g.note}</p>))}
      {!options.length && <p className="palette-note">No matches</p>}
      <div className="sr-only" aria-live="polite">{said}</div>
    </Dialog>
  );
}
