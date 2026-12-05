/* Part 4 of 4: start.js - the page starts: the one delegated listener for clicks and forms (every action is a
   `data-act` the page built, with this load's token), the shell's bindings, the boot. Uses App, Emp and Adm. */
document.addEventListener('DOMContentLoaded', App.boot);


// One delegated listener instead of inline onclick handlers, so the
// Content-Security-Policy can forbid inline script (audit M15). Only the
// portal's own App / Emp / Adm functions can be called this way.
const ACTIONS = { App, Emp, Adm };
// The page's own function an action names (Phase 8, item 14): "<App|Emp|Adm>.<name>" - two parts, each a name the
// object holds itself. The table and the three objects are plain objects: a name they only inherit
// ("constructor.assign" is Object.assign, "Adm.propertyIsEnumerable" a builtin) is no action of the page. None: null.
function actionOf(name) {
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const parts = String(name).split('.');
  if (parts.length !== 2 || !own(ACTIONS, parts[0])) return null;
  const target = ACTIONS[parts[0]];
  return own(target, parts[1]) && typeof target[parts[1]] === 'function' ? { target, fn: parts[1] } : null;
}
document.getElementById('logoutBtn').addEventListener('click', () => App.logout());
App.bindShell();                          // the skip link, the theme switch and the fold (Phase 8, items 5a, 7)
App.bindDrawer();                         // the phone's drawer (item 8)
App.bindWide();                           // a lesson's box, its content wider than it, reached by Tab (RP8b)
document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-act]');
  // only elements this page built carry this load's random token, so
  // injected markup cannot trigger an action (Phase 3b security review)
  if (!el || el.dataset.n !== NONCE) return;
  const act = actionOf(el.dataset.act);
  if (!act) return;
  if (el.getAttribute('aria-disabled') === 'true') return;       // busy (Phase 5c)
  // the control pressed, for the click's own moment: a refusal of the request it starts is said under it (A-1)
  App.pressing(el);
  let out;
  try { out = act.target[act.fn](...(el.dataset.args ? JSON.parse(el.dataset.args) : [])); }
  finally { App.pressing(null); }
  if (out && typeof out.then === 'function' && el.tagName === 'BUTTON') {
    el.setAttribute('aria-disabled', 'true');
    out.finally(() => el.removeAttribute('aria-disabled'));
  }
});
// Forms (the account screens) are sent here - Enter in a field submits, like
// its button. Never a real form post; the same NONCE and busy rules as clicks;
// the fields are checked before anything is sent (review RF12).
document.addEventListener('submit', (ev) => {
  ev.preventDefault();
  const form = ev.target;
  if (form.dataset.n !== NONCE || !form.dataset.submit) return;
  const act = actionOf(form.dataset.submit);
  if (!act) return;
  const btn = form.querySelector('button[type="submit"]');
  if (btn && btn.getAttribute('aria-disabled') === 'true') return;      // busy
  if (!App.checkFields(form)) return;
  App.pressing(btn || form);              // its refusal is said under the form's button (A-1)
  let out;
  try { out = act.target[act.fn](); } finally { App.pressing(null); }
  if (out && typeof out.then === 'function' && btn) {
    btn.setAttribute('aria-disabled', 'true');
    out.finally(() => btn.removeAttribute('aria-disabled'));
  }
});
// a link pasted into a tab that is already open changes only the fragment
window.addEventListener('hashchange', () => { if (Emp.takeLink()) Emp.linkPage(); });
