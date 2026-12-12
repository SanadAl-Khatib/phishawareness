// Phase 8, F4: a CSV the console writes itself (People's selected rows). Each cell is made safe as the backend's export
// makes it (backend/app/api/manage/roster.py `_csv_safe` - csv.test.js reads its table): a cell beginning with = + - @,
// a tab or a carriage return would be read by a spreadsheet as a formula, so it is prefixed with a quote and stays text.
// Then quoted as RFC 4180 says - a cell holding a quote, a comma or a line break is wrapped in quotes, its quotes
// doubled - and every line ends with CRLF.
export const RISKY = new Set(["=", "+", "-", "@", "\t", "\r"]);

export function safe(value) {
  if (value === null || value === undefined) return "";
  const text = String(value);
  return text && RISKY.has(text[0]) ? `'${text}` : text;
}

export function cell(value) {
  const text = safe(value);
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export const csvOf = (header, rows) => [header, ...rows].map((row) => `${row.map(cell).join(",")}\r\n`).join("");
