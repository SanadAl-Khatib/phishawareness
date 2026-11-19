import React from "react";

// IPinfo's credit line (Phase 7b, N210, plan section 8): its free data's
// licence (CC BY-SA 4.0) REQUIRES it wherever an answer of the lookup service
// is shown - these words, with a link to its site. The setting page passes
// the server's own words and link (the lookup's state, N389): the last word -
// the provider's name - is the link.
export default function IpinfoCredit({ credit = "IP address data is powered by IPinfo", url = "https://ipinfo.io" }) {
  const cut = credit.lastIndexOf(" ") + 1;
  return <p className="dim credit">{credit.slice(0, cut)}<a href={url}>{credit.slice(cut)}</a></p>;
}
