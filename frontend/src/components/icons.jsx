import React from "react";

// The console's icons (Phase 8, S6; N705): drawn for the console as inline SVG lines on a 24-unit grid, in the
// text colour, from this one fixed map - nothing fetched, no text glyph read aloud. Each is hidden from screen
// readers and out of the Tab order: the words beside it (or the control's own name) say what it is.
const Lines = ({ children, className = "icon" }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    {children}
  </svg>
);

export const ICONS = {
  overview: <><rect x="4" y="4" width="7" height="7" rx="1" /><rect x="13" y="4" width="7" height="7" rx="1" />
    <rect x="4" y="13" width="7" height="7" rx="1" /><rect x="13" y="13" width="7" height="7" rx="1" /></>,
  people: <><circle cx="9" cy="8" r="3" /><path d="M3.5 19.5c0-3 2.5-5.5 5.5-5.5s5.5 2.5 5.5 5.5" />
    <circle cx="16.5" cy="9" r="2.5" /><path d="M16 14.1c2.6.3 4.5 2.5 4.5 5.4" /></>,
  trends: <path d="M4 4v16h16M7.5 15l3.5-4 3 2.5 5-6" />,
  manage: <><rect x="5" y="5" width="14" height="16" rx="1.5" /><path d="M9 3.5h6v3H9zM8.5 11h7M8.5 15h7" /></>,
  organisations: <path d="M4 20.5V6l7-2.5v17M11 9.5l9 2.5v8.5M2.5 20.5h19M7 9h1M7 13h1M7 17h1M15 14.5h1M15 17.5h1" />,
  review: <path d="M10 6.5h10M10 12h10M10 17.5h10M4 6.5l1.3 1.3 2.2-2.6M4 12l1.3 1.3 2.2-2.6M4 17.5l1.3 1.3 2.2-2.6" />,
  // Phase 9c (S4): a calculator, an envelope, a key
  calculation: <><rect x="5" y="3.5" width="14" height="17" rx="1.5" />
    <path d="M8.5 7.5h7M8.5 12h1M11.5 12h1M14.5 12h1M8.5 16h1M11.5 16h1M14.5 16h1" /></>,
  simulations: <><rect x="3.5" y="6" width="17" height="12" rx="1.5" /><path d="m4 7 8 6 8-6" /></>,
  aiprovider: <><circle cx="8" cy="12" r="3.5" /><path d="M11.5 12h9M17.5 12v3M20.5 12v2.5" /></>,
  account: <><circle cx="12" cy="8" r="3.8" /><path d="M4.5 20.5c0-4.1 3.4-7.3 7.5-7.3s7.5 3.2 7.5 7.3" /></>,
  signout: <path d="M10 4H5.5v16H10M14 8l4 4-4 4M8.5 12H18" />,
  export: <path d="M12 3.5v11M7.5 10.5 12 15l4.5-4.5M5 20h14" />,
  recompute: <path d="M19.5 12A7.5 7.5 0 1 1 17.3 6.7M19.5 4v4.5H15" />,
  menu: <path d="M4 6.5h16M4 12h16M4 17.5h16" />,
  chevron: <path d="m14.5 6-6 6 6 6" />,
  close: <path d="m6.5 6.5 11 11M17.5 6.5l-11 11" />,
  search: <><circle cx="10.5" cy="10.5" r="6" /><path d="m15 15 5 5" /></>,
  alert: <path d="M12 4 3 19.5h18ZM12 10v4.5M12 17.2v.1" />,
  bell: <><path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15Z" /><path d="M10 20.5a2 2 0 0 0 4 0" /></>,
  check: <><circle cx="12" cy="12" r="8.5" /><path d="m8.3 12.3 2.5 2.5 4.9-5.2" /></>,
};

export function Icon({ name, className }) {
  const lines = ICONS[name];
  return lines ? <Lines className={className}>{lines}</Lines> : null;
}

// The product mark (N702): the same drawing in both apps, in the text colour; the product's name is written beside it.
export function Mark({ className = "mark" }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M12 3 21.5 20h-19Z" />
      <circle cx="12.8" cy="9.3" r="0.9" />
      <path d="M12.8 10.2v5a2.4 2.4 0 0 1-4.8 0v-1.3l1.2 1" />
    </svg>
  );
}
