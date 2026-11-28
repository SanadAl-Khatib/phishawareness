// What the sign-in screens of Phase 7a share - the Security page and the
// administrators' "To review" list: where a sign-in came from, in words, as
// far as the server knows it (nothing made up).
import { NAMES } from "./countryNames.js";

const APPS = { console: "Console", portal_admin: "Portal admin pages" };

export const appOf = (row) => APPS[row.app] || row.app;
// `start`: the words begin a sentence
export const browserOf = (row, start = false) => row.browser || (start ? "Unknown browser" : "unknown browser");
export const networkOf = (row) => (row.network ? `network ${row.network}` : "unknown network");
// an event's count, when there was more than one (heavy guessing: how many wrong passwords)
export const timesOf = (row) => (row.count > 1 ? ` (${row.count} times)` : "");

// --- where a network is (Phase 7b, N195, N205, N339) ---
// A country as the screens say it, as the server's name_of does (backend countries/names.py): "France (FR)", "a
// private network", "an unknown country" (review FX79: an allowance on an unknown-country entry keeps
// ["unknown"]) - a code the table does not hold, as itself; a property name of plain objects reads nothing inherited.
const SAID = new Map([["private", "a private network"], ["unknown", "an unknown country"]]);
export const countryName = (code) => SAID.get(code)
  ?? (Object.prototype.hasOwnProperty.call(NAMES, code) ? `${NAMES[code]} (${code})` : code);
// Names in a row: "France (FR)", "France (FR) and Germany (DE)", "France (FR), Germany (DE) and Italy (IT)".
export function countryNames(names) {
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}
const NO_COUNTRY = "none";              // the lookup service names no country for the network
// Does an event's `country` (the backend's EventCountry) say the lookup service's answer - one that
// differs from the registries'? Then the page carries IPinfo's credit line (IpinfoCredit).
export const lookupSaid = (country) => !!country?.lookup && country.lookup.code !== NO_COUNTRY
  && country.lookup.code !== country.files?.code;
// Where an event's network was, in words ("" when nothing is known): the registries' answer, and the
// lookup service's when it differs.
export function whereOf(country) {
  if (lookupSaid(country)) {
    const placed = `the lookup service places it in ${country.lookup.name}`;
    return country.files ? `Where: registered in ${country.files.name}; ${placed}.` : `Where: ${placed}.`;
  }
  return country?.files ? `Where: ${country.files.name}.` : "";
}
// The countries that were outside the trusted ones at a country event ("" for any other).
export function outsideOf(country) {
  const outside = country?.outside || [];
  return outside.length ? `Outside the trusted countries: ${countryNames(outside.map((p) => p.name))}.` : "";
}
