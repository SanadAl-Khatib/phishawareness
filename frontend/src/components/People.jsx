import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { getEmployees } from "../api.js";
import { useSettings } from "../hooks.js";
import { toasts } from "../notify.js";
import { canKeep, readView, writeView } from "../peopleView.js";
import { BandChip } from "./shared.jsx";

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

  const shown = useMemo(() => {
    if (!rows) return [];
    const q = query.trim().toLowerCase();
    const col = COLS.find((c) => c.key === sortKey) || COLS[3];
    const out = rows.filter(
      (r) =>
        (!dept || r.department === dept) &&
        (!band || r.hrs_band === band) &&
        (!seniority || r.seniority_level === seniority) &&
        (!q ||
          (r.full_name || "").toLowerCase().includes(q) ||
          (r.job_title || "").toLowerCase().includes(q))
    );
    out.sort((a, b) => {
      const va = col.sortVal(a), vb = col.sortVal(b);
      const cmp = va < vb ? -1 : va > vb ? 1 : 0;
      return sortDir === "asc" ? cmp : -cmp;
    });
    return out;
  }, [rows, dept, band, seniority, query, sortKey, sortDir]);

  // the filters and the search text go, the sort stays - a toast says so, and its Undo puts them back (F3, F5); the
  // button goes with the filters: the focus to the search field
  const clearFilters = () => {
    const before = { settings, query };
    setSettings(kept({ dept: "", band: "", role: "", sort: sortKey, dir: sortDir }));
    setQuery("");
    search.current?.focus();
    toasts.filtersCleared(() => {
      setSettings(before.settings);
      setQuery(before.query);
    });
  };
  const filtered = Boolean(dept || band || seniority || query.trim());
  const saving = keeps && Object.keys(kept({ dept, band, role: seniority, sort: sortKey, dir: sortDir })).length > 0;

  const clickSort = (key) => {
    if (key === sortKey) change({ dir: sortDir === "asc" ? "desc" : "asc" });
    else change({ sort: key, dir: firstDir(key) });
  };

  if (err) return <div className="center-msg">Couldn't load people: {err}</div>;
  if (!rows) return <div className="center-msg"><span className="spinner" />Loading people...</div>;

  const sortLabel = COLS.find((c) => c.key === sortKey)?.label || "HRS";
  const open = (r) => onSelect({ id: r.employee_id, name: r.full_name });

  return (
    <div className="panel fade-in">
      {/* "No matching people." as typing filters the table - said, not only seen (FR1, RA6) */}
      <div className="sr-only" role="status">{shown.length ? "" : "No matching people."}</div>
      <div className="panel-head">
        {/* not the view's name again, and the sort in words, not "(desc)" (RA9) */}
        <h2>All people - sorted by {sortLabel} ({sortDir === "asc" ? "ascending" : "descending"})</h2>
        <div className="filters">
          <label className="sr-only" htmlFor={`${ids}-q`}>Search by name or job title</label>
          <input
            id={`${ids}-q`}
            ref={search}
            className="input"
            placeholder="Search by name or job title"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ width: 210 }}
          />
          {departments.length > 1 && (<>
            <label className="sr-only" htmlFor={`${ids}-dept`}>Department</label>
            <select id={`${ids}-dept`} className="select" value={dept} onChange={(e) => change({ dept: e.target.value })}>
              <option value="">All departments</option>
              {departments.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </>)}
          {seniorities.length > 1 && (<>
            <label className="sr-only" htmlFor={`${ids}-role`}>Role</label>
            <select id={`${ids}-role`} className="select" value={seniority}
                    onChange={(e) => change({ role: e.target.value })}>
              <option value="">All roles</option>
              {seniorities.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </>)}
          <label className="sr-only" htmlFor={`${ids}-band`}>Band</label>
          <select id={`${ids}-band`} className="select" value={band} onChange={(e) => change({ band: e.target.value })}>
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
      <div className="panel-body scroll-x" style={{ padding: 0 }}>
        <table className="table">
          <thead>
            <tr>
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
              <tr><td colSpan={8} className="faint" style={{ textAlign: "center", padding: 30 }}>No matching people.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
