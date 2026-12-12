import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { getEmployees } from "../api.js";
import { csvOf } from "../csv.js";
import { saveFile } from "../download.js";
import { useSettings } from "../hooks.js";
import { toasts } from "../notify.js";
import { canKeep, readView, writeView } from "../peopleView.js";
import ScrollBox from "./ScrollBox.jsx";
import { BandChip } from "./shared.jsx";
import Skeleton from "./Skeleton.jsx";

const COLS = [
  { key: "name",           label: "Name",       sortVal: (r) => (r.full_name || "").toLowerCase() },
  { key: "department",     label: "Department", sortVal: (r) => (r.department || "").toLowerCase() },
  { key: "seniority",      label: "Role",       sortVal: (r) => r.seniority_level || "" },
  { key: "hrs",            label: "HRS",        num: true, sortVal: (r) => r.hrs },
  { key: "band",           label: "Band",       sortVal: (r) => r.hrs },
  { key: "susceptibility", label: "Susceptibility", num: true, sortVal: (r) => r.susceptibility_index },
  { key: "org_risk",       label: "Org-risk",   num: true, sortVal: (r) => r.org_risk },
  { key: "campaigns",      label: "Campaigns",  num: true, sortVal: (r) => r.campaigns_scored },
];

// People's first look (R1d: what its address leaves out) - every department, band and role, by HRS, highest first;
// a column's own first direction: words A to Z, numbers highest first
const FIRST_SORT = "hrs";
const firstDir = (key) => (key === "name" || key === "department" || key === "seniority" ? "asc" : "desc");
// what People's address keeps: only what differs from its first look - never the search text (G9: a name or an email
// may be in it)
function kept({ dept, band, role, sort, dir }) {
  const out = {};
  if (dept) out.dept = dept;
  if (band) out.band = band;
  if (role) out.role = role;
  if (sort !== FIRST_SORT) out.sort = sort;
  if (dir !== firstDir(sort)) out.dir = dir;
  return out;
}
// the chosen rows' file (F4): these columns, in the order shown
const CSV_HEAD = ["Name", "Department", "Role", "HRS", "Band", "Susceptibility", "Org risk", "Campaigns"];
const csvRow = (r) => [r.full_name, r.department, r.seniority_level, r.hrs, r.hrs_band, r.susceptibility_index,
  r.org_risk, r.campaigns_scored];
const SAY_AFTER_MS = 800;                     // the count is said once the choosing pauses

// a department or a role the address names is a choice only when the page offers it: these people have it, and
// there is more than one to choose from
const offered = (list, value) => list.length > 1 && list.includes(value);

// Phase 8, P1: People by keyboard - a person opens from a real button in the name cell (a click elsewhere on the
// row opens them too, the focus first on that button: it is where the focus comes back); a column sorts from a
// button in its header, which says how it is sorted (aria-sort); the search field and the filters have labels.
export default function People({ tenantId, onSelect, refreshKey, settings: given, onSettings }) {
  const ids = useId();
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [query, setQuery] = useState("");
  const search = useRef(null);
  // the filters and the sort: App's - its address keeps them (R1d) - or People's own, drawn alone
  const [current, setSettings] = useSettings(given, onSettings);
  // the saved view (F3): People opened with no setting in its address opens on it, and the address follows; an
  // address that names any is shown as it is - a shared link is never mixed with an older saved view
  const [saved] = useState(() => (Object.keys(current).length ? null : readView(tenantId)));
  const [opening, setOpening] = useState(saved !== null);
  useEffect(() => {
    if (!saved) return;
    setSettings(saved);
    setOpening(false);
  }, [saved, setSettings]);
  const settings = opening ? saved : current;
  // ... and what is shown is the view kept - for this organisation, on this browser (if it keeps anything)
  const [keeps] = useState(canKeep);
  useEffect(() => { writeView(tenantId, settings); }, [tenantId, settings]);
  // the rows chosen (F4): their ids - kept across a sort and a refresh; a filter the person changes clears them
  const [picked, setPicked] = useState(() => new Set());
  const allBox = useRef(null);
  const touched = useRef(false);              // nothing is said of the count before the person chooses
  const [counted, setCounted] = useState("");

  useEffect(() => {
    let live = true;
    setErr("");
    setRows(null);
    getEmployees(tenantId)
      .then((r) => live && setRows(r))
      .catch((e) => live && setErr(e.message));      // a read left behind says nothing (as on Trends, N751)
    return () => { live = false; };
  }, [tenantId, refreshKey]);

  const departments = useMemo(
    () => (rows ? [...new Set(rows.map((r) => r.department))].sort() : []),
    [rows]
  );
  const seniorities = useMemo(
    () => (rows ? [...new Set(rows.map((r) => r.seniority_level).filter(Boolean))].sort() : []),
    [rows]
  );
  const dept = settings.dept && offered(departments, settings.dept) ? settings.dept : "";
  const seniority = settings.role && offered(seniorities, settings.role) ? settings.role : "";
  const band = settings.band || "";
  const sortKey = settings.sort || FIRST_SORT;
  const sortDir = settings.dir || firstDir(sortKey);
  const change = (next) => setSettings(kept({ dept, band, role: seniority, sort: sortKey, dir: sortDir, ...next }));
  // a choice the page does not offer is dropped from the address once these people are read - in place
  const unoffered = rows !== null && ((settings.dept || "") !== dept || (settings.role || "") !== seniority);
  useEffect(() => {
    if (unoffered) setSettings(kept({ dept, band, role: seniority, sort: sortKey, dir: sortDir }));
  }, [unoffered, dept, band, seniority, sortKey, sortDir, setSettings]);

  const sorted = useMemo(() => {
    if (!rows) return [];
    const col = COLS.find((c) => c.key === sortKey) || COLS[3];
    return [...rows].sort((a, b) => {
      const va = col.sortVal(a), vb = col.sortVal(b);
      const cmp = va < vb ? -1 : va > vb ? 1 : 0;
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [rows, sortKey, sortDir]);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return sorted.filter(
      (r) =>
        (!dept || r.department === dept) &&
        (!band || r.hrs_band === band) &&
        (!seniority || r.seniority_level === seniority) &&
        (!q ||
          (r.full_name || "").toLowerCase().includes(q) ||
          (r.job_title || "").toLowerCase().includes(q))
    );
  }, [sorted, dept, band, seniority, query]);
  // the chosen that are still there, in the order shown - a hidden one too (put back by an Undo)
  const chosen = useMemo(() => sorted.filter((r) => picked.has(r.employee_id)), [sorted, picked]);
  const shownChosen = shown.filter((r) => picked.has(r.employee_id)).length;
  const allShown = shown.length > 0 && shownChosen === shown.length;
  // the column's box is mixed while some of the rows shown are chosen
  useEffect(() => {
    if (allBox.current) allBox.current.indeterminate = shownChosen > 0 && !allShown;
  });
  // the count is said by one polite region once the choosing pauses - not at every click
  useEffect(() => {
    if (!touched.current) return undefined;
    const said = setTimeout(() => setCounted(chosen.length ? `${chosen.length} selected` : "None selected"),
      SAY_AFTER_MS);
    return () => clearTimeout(said);
  }, [chosen.length]);
  const pick = (next) => {
    touched.current = true;
    setPicked(next);
  };
  const choose = (id) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    pick(next);
  };
  const chooseShown = () => {
    const next = new Set(picked);
    for (const r of shown) {
      if (allShown) next.delete(r.employee_id);
      else next.add(r.employee_id);
    }
    pick(next);
  };
  // a selection cleared - by the person, or by a filter they changed: a toast, and its Undo puts it back (F5); from
  // the bar, the focus to the column's box (the bar goes)
  const clearSelection = ({ focus = false } = {}) => {
    if (!picked.size) return;
    const before = picked;
    pick(new Set());
    if (focus) allBox.current?.focus();
    toasts.selectionCleared(() => pick(before));
  };
  const filter = (next) => {
    clearSelection();
    change(next);
  };
  const exportChosen = () => {
    saveFile("selected_people.csv", new Blob([csvOf(CSV_HEAD, chosen.map(csvRow))], { type: "text/csv;charset=utf-8" }));
    toasts.exported(chosen.length);
  };

  // the filters and the search text go, the sort stays - a toast says so, and its Undo puts them back (F3, F5); the
  // button goes with the filters: the focus to the search field
  // ... the selection with them, under this one toast: its Undo puts both back (F4)
  const clearFilters = () => {
    const before = { settings, query, picked };
    setSettings(kept({ dept: "", band: "", role: "", sort: sortKey, dir: sortDir }));
    setQuery("");
    if (picked.size) pick(new Set());
    search.current?.focus();
    toasts.filtersCleared(() => {
      setSettings(before.settings);
      setQuery(before.query);
      pick(before.picked);
    });
  };
  const filtered = Boolean(dept || band || seniority || query.trim());
  const saving = keeps && Object.keys(kept({ dept, band, role: seniority, sort: sortKey, dir: sortDir })).length > 0;

  const clickSort = (key) => {
    if (key === sortKey) change({ dir: sortDir === "asc" ? "desc" : "asc" });
    else change({ sort: key, dir: firstDir(key) });
  };

  // said: the skeleton's "Loading people..." went with its region (A-7)
  if (err) return <div className="center-msg" role="alert">Couldn't load people: {err}</div>;
  // drawn as its table while read - and said (F6)
  if (!rows) return <Skeleton words="Loading people..." rows={7} className="panel" />;

  const sortLabel = COLS.find((c) => c.key === sortKey)?.label || "HRS";
  const open = (r) => onSelect({ id: r.employee_id, name: r.full_name });

  return (
    <div className="panel fade-in">
      {/* "No matching people." as typing filters the table - said, not only seen (FR1, RA6) */}
      <div className="sr-only" role="status">{shown.length ? "" : "No matching people."}</div>
      <div className="sr-only people-count" aria-live="polite">{counted}</div>
      <div className="panel-head">
        {/* not the view's name again, and the sort in words, not "(desc)" (RA9) */}
        <h2 id={`${ids}-head`}>All people - sorted by {sortLabel} ({sortDir === "asc" ? "ascending" : "descending"})</h2>
        <div className="filters">
          <label className="sr-only" htmlFor={`${ids}-q`}>Search by name or job title</label>
          <input
            id={`${ids}-q`}
            ref={search}
            className="input"
            placeholder="Search by name or job title"
            value={query}
            onChange={(e) => {
              clearSelection();
              setQuery(e.target.value);
            }}
            style={{ width: 210 }}
          />
          {departments.length > 1 && (<>
            <label className="sr-only" htmlFor={`${ids}-dept`}>Department</label>
            <select id={`${ids}-dept`} className="select" value={dept} onChange={(e) => filter({ dept: e.target.value })}>
              <option value="">All departments</option>
              {departments.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </>)}
          {seniorities.length > 1 && (<>
            <label className="sr-only" htmlFor={`${ids}-role`}>Role</label>
            <select id={`${ids}-role`} className="select" value={seniority}
                    onChange={(e) => filter({ role: e.target.value })}>
              <option value="">All roles</option>
              {seniorities.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </>)}
          <label className="sr-only" htmlFor={`${ids}-band`}>Band</label>
          <select id={`${ids}-band`} className="select" value={band} onChange={(e) => filter({ band: e.target.value })}>
            <option value="">All bands</option>
            {["Low", "Moderate", "High", "Critical"].map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
          {saving && (
            <span className="view-note">
              Saved view<span className="sr-only"> - kept for this organisation on this browser</span>
            </span>
          )}
          {filtered && <button type="button" className="link-btn" onClick={clearFilters}>Clear filters</button>}
        </div>
      </div>
      {/* the bar keeps its place - drawn while nobody is chosen too, its buttons not usable yet - so the first box
          ticked and the last unticked never move the rows under the pointer (A-10, N1353) */}
      <div className="bulk-bar">
        <span>{chosen.length ? `${chosen.length} selected` : "None selected"}</span>
        <button type="button" className="btn btn-sm" disabled={!chosen.length} onClick={exportChosen}>
          Export selected</button>
        <button type="button" className="btn-ghost btn-sm" disabled={!chosen.length}
                onClick={() => clearSelection({ focus: true })}>Clear selection</button>
      </div>
      {/* the table scrolls in a named box the keyboard reaches (T1) */}
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={`${ids}-head`}>
        <table className="table">
          <thead>
            <tr>
              <th scope="col" className="pick">
                <input type="checkbox" ref={allBox} aria-label="Select all shown" checked={allShown}
                       onChange={chooseShown} />
              </th>
              {COLS.map((c) => (
                <th
                  key={c.key}
                  scope="col"
                  aria-sort={sortKey === c.key ? (sortDir === "asc" ? "ascending" : "descending") : "none"}
                  style={c.num ? { textAlign: "right" } : undefined}
                >
                  <button type="button" className="th-btn" onClick={() => clickSort(c.key)}>
                    {c.label}
                    <span className="sort-mark" aria-hidden="true">
                      {sortKey === c.key ? (sortDir === "asc" ? "▲" : "▼") : ""}
                    </span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.employee_id} className="acts" onClick={(e) => {
                // a mouse's click anywhere on the row: the focus first on the row's button - where it comes back
                e.currentTarget.querySelector(".name-btn")?.focus();
                open(r);
              }}>
                {/* choosing never opens the person */}
                <td className="pick" onClick={(e) => e.stopPropagation()}>
                  <input type="checkbox" aria-label={`Select ${r.full_name}`} checked={picked.has(r.employee_id)}
                         onChange={() => choose(r.employee_id)} />
                </td>
                <td className="name">
                  <button type="button" className="name-btn" aria-haspopup="dialog">{r.full_name}</button>
                </td>
                <td className="dim">{r.department}</td>
                <td className="role-cell">{r.seniority_level || "-"}</td>
                <td className="num">{r.hrs}</td>
                <td><BandChip band={r.hrs_band} /></td>
                <td className="num dim">{r.susceptibility_index}</td>
                <td className="num">{r.org_risk}</td>
                <td className="num dim">{r.campaigns_scored}</td>
              </tr>
            ))}
            {!shown.length && (
              <tr><td colSpan={9} className="faint" style={{ textAlign: "center", padding: 30 }}>No matching people.</td></tr>
            )}
          </tbody>
        </table>
      </ScrollBox>
    </div>
  );
}
