import React from "react";

// IPinfo's credit line (Phase 7b, N210, plan section 8): its free data's
// licence (CC BY-SA 4.0) REQUIRES it wherever an answer of the lookup service
// is shown - these words, with a link to its site.
export default function IpinfoCredit() {
  return <p className="dim credit">IP address data is powered by <a href="https://ipinfo.io">IPinfo</a></p>;
}
