// The product's name as people see it (Phase 8, S7; N706): a page's title is "<what is on screen> - <the name>",
// never an organisation's name (titles stay in the browser's history).
export const PRODUCT = "Phishing Risk Console";
export const titleOf = (what) => (what ? `${what} - ${PRODUCT}` : PRODUCT);
