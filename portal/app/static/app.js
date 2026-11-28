/* A transition file (Phase 8, item 1b) - NOT one of the page's scripts; it can be removed some releases after
   Phase 8. Before Phase 8 the portal's page was this one script, and its files carried no Cache-Control: a
   browser may still hold that OLD index.html by its own guess, which asks for /app.js. This answers it with one
   thing: a reload, which revalidates the document and brings the new index.html - that page never asks for
   /app.js, so this cannot loop. A mark in the tab's sessionStorage ('1') makes it reload at most once, even if
   an old copy came back; a mark of another shape counts as none. A browser that keeps nothing reloads once. */
(() => {
  const MARK = 'portal_upgrade_reloaded';
  try {
    if (sessionStorage.getItem(MARK) === '1') return;
    sessionStorage.setItem(MARK, '1');
  } catch (e) { /* storage blocked: one reload all the same */ }
  location.reload();
})();
