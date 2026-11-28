import React from "react";

// IPinfo's credit line (Phase 7b, N210, plan section 8): its free data's
// licence (CC BY-SA 4.0) REQUIRES it wherever an answer of the lookup service
// is shown - these words, with a link to its site. The setting page passes
// the server's own words and link (the lookup's state, N389): the last word -
// the provider's name - is the link. The server's link only when it is an
// https: address - React 18 renders a javascript: URL as it is (review FX51,
// X1) -, else IPinfo's own.
const SITE = "https://ipinfo.io";
function safe(url) {
  try {
    return new URL(url).protocol === "https:" ? url : SITE;
  } catch {
    return SITE;                    // not an address on its own (no scheme, not text)
  }
}
export default function IpinfoCredit({ credit = "IP address data is powered by IPinfo", url = SITE }) {
  const cut = credit.lastIndexOf(" ") + 1;
  return <p className="dim credit">{credit.slice(0, cut)}<a href={safe(url)}>{credit.slice(cut)}</a></p>;
}
