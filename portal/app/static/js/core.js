/* Awareness & Remediation Portal - single-page app (vanilla JS), part 1 of 4: core.js.
   The page's code is four plain scripts that index.html loads in this order into one global scope (Phase 8, item
   12): core.js, employee.js, admin.js, start.js - what runs as a file loads may use only the ones before it; what
   runs later (a click, an answer, the clock) may use any of the four. This one is `App`: the
   requests (api), the page's messages and live regions, the shell (the rail, the fold, the phone's drawer, the
   focus), the sign-in's watch and "Still there?", the code dialog, and what the two kinds of pages share. */
// A random token per page load: every action attribute the app builds
// carries it, and the click listener ignores any that doesn't.
const NONCE = Array.from(crypto.getRandomValues(new Uint8Array(12)),
                         (b) => b.toString(16).padStart(2, '0')).join('');

const App = (() => {
  // Signed in = a session on the server (Phase 6a-2): its token is in an
  // httpOnly cookie no script can read. Nothing about it is kept here - the
  // keys below held the old 12-hour tokens and are wiped at load.
  const LEGACY = ['portal_emp_token', 'portal_admin_token', 'portal_admin_meta'];
  // empUser / admin: the account THIS tab shows (sent as X-Portal-As)
  const state = { mode: null, empUser: null, admin: null, until: null };
  const $ = (id) => document.getElementById(id);
  const view = () => $('view');

  function esc(s){ return (s==null?'':String(s)).replace(/[&<>"']/g,c=>(
    {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
  // A value the page puts into a class name: one the style sheet knows, or
  // none (6c review FX6 / S6) - a risk band is stored as PhishAwareness sent
  // it; escaped, an unknown one could still add any class of this page.
  const BANDS=['Low','Moderate','High','Critical'];
  const STATUSES=['onboarding','active','remediation','flagged','departed'];
  const bandClass=(b)=>BANDS.includes(b) ? b : '';
  const statusClass=(s)=>STATUSES.includes(s) ? s : '';

  // The toasts (A-2, N1512 - the user's answer of 30 Nov: every message stays until it is dismissed). A toast says
  // "done" alone (RP4's rule): what a person must act on stays in a line (say). No clock: each comes on the stack
  // (#toasts, at the window's foot, the newest first) with a Dismiss named with its words, and stays until that is
  // pressed or its caller takes it away (untoast - "Syncing..." when the sync answers); at most three - a fourth pushes
  // the oldest out; the account leaving the tab takes them all (toastsGo, N1751). Its words are said once by ONE
  // persistent live region (#toast, for a screen reader only - the stack is no region: its buttons are no news),
  // emptied first, the words put in a moment later, as say() does - the same words twice are said twice. The region
  // holds the newest toast's words while that toast is shown. Returns the toast's number (none: 0).
  // F8 takes the focus to the newest toast's Dismiss (A56-2 - the console's A-4; bindToasts), and only that button
  // says so (aria-keyshortcuts - keyNewest). A screen reader hears it before it is needed (the console's A-7, N1918 -
  // the attribute is read only once the focus is on the button): the first toast said since the tab last moved on (an
  // account leaving or entering - toastsGo; the portal's stack is kept across pages, N1750, where the console's is
  // drawn anew for each view) says "Press F8 to reach Dismiss." after its words - never each toast (N1959). A toast
  // gone before it was said does not use the words up, nor one said while F8 cannot reach its Dismiss: a modal dialog
  // open - nobody hears it -, or the phone's open drawer (N1970).
  const TOASTS_MOST=3, F8_SAID='Press F8 to reach Dismiss.';
  let toastSeq=0, f8Said=false;
  // F8 reaches the newest Dismiss: no modal dialog holds the page, and the phone's open drawer has not made the stack
  // inert - the key asks the same (bindToasts); nor while the page is covered (G1 - the cover)
  const f8Reaches=()=>!$('toasts').closest('[inert]') && !document.querySelector('dialog[open]') && !away;
  function sentenceOf(msg){ if(f8Said || !f8Reaches()) return msg; f8Said=true; return msg+' '+F8_SAID; }
  function toast(msg){
    if(!msg) return 0;
    const t=$('toast'), id=++toastSeq; clearTimeout(t._s);
    t.textContent=''; t._said=id;
    t._s=setTimeout(()=>{ t.textContent=sentenceOf(msg); },100);
    const el=document.createElement('div'), words=document.createElement('span'), x=document.createElement('button');
    el.className='toast'; el.dataset.toast=String(id);
    words.textContent=msg;
    x.type='button'; x.className='ghost toast-x'; x.setAttribute('aria-label','Dismiss: '+msg);
    const mark=document.createElement('span'); mark.setAttribute('aria-hidden','true'); mark.textContent='×';
    x.append(mark); el.append(words, x);
    const stack=$('toasts');
    stack.prepend(el);
    while(stack.children.length>TOASTS_MOST) toastOut(stack.lastElementChild);
    keyNewest();
    clearOfToasts(toastRoom());
    return id;
  }
  // the newest toast's Dismiss - the one F8 reaches - alone says the key
  function keyNewest(){
    [...$('toasts').querySelectorAll('.toast-x')].forEach((x, i)=>{
      if(i===0) x.setAttribute('aria-keyshortcuts','F8'); else x.removeAttribute('aria-keyshortcuts');
    });
  }
  // A toast that comes over the control that has the focus (A56-3 - the console's N1719): the room and each control's
  // margin act when a control TAKES the focus; one that has it already, in the band the stack now covers, is scrolled
  // clear of it - the least move, its own margin above the stack - and the focus stays. Only a control of the page
  // (#view), only one in the window (scrolled away, the person reads elsewhere: left there), only while the stack lies
  // over the page (room kept). No pointer press moves the page: a toast is not one (N1750).
  function clearOfToasts(room){
    const el=document.activeElement;
    if(!room || !el || !view().contains(el) || typeof el.scrollIntoView!=='function') return;
    const r=el.getBoundingClientRect();
    if(r.top<window.innerHeight && r.bottom>window.innerHeight-room) el.scrollIntoView({block:'nearest'});
  }
  function untoast(id){ const el=id ? $('toasts').querySelector(`[data-toast="${id}"]`) : null; if(el) toastOut(el); }
  function toastsGo(){ for(const el of [...$('toasts').children]) toastOut(el); f8Said=false; }
  // What a change did, said once its account had left the tab (C-3: its page's re-read met the end, another account,
  // a Sign out or a link page): said ONLY on the end screen the server's end drew - "You are signed out", where the
  // person who made the change still is (N1817, the security review's S56b-2 - it narrows N1805). Anywhere else it is
  // not said at all: after an explicit Sign out (the start page - logout()'s own rule, N1751: the next person at this
  // computer is not shown what this account did), on a link page, on "Signed in to another account" (the browser is
  // another person's now), on the card "Your sign-in could not be checked", while a sign-in's steps are on screen, and
  // under any account in the tab (N1805). The page knows that screen by what is drawn (N1957): its card's mark, which
  // only ended() draws and every other screen replaces. Said, it goes when the tab moves on: a sign-in begun
  // (signInAgain), an account entering (enter, bind).
  const END_SCREEN='signed-out';
  function toastLeft(msg){
    return state.admin || state.empUser || !view().querySelector('#'+END_SCREEN) ? 0 : toast(msg);
  }
  // A toast goes - its Dismiss, its caller, a fourth that pushes it out. Its words leave the region if they are the
  // ones it says. The focus that was on it goes back where it came into the stack from, or - that gone, or never there
  // - to the screen's h1 (into the open drawer): never to the page body (the console's rule - A-14, T8). By a pointer
  // (`byPointer`: it went down on that very Dismiss - bindToasts, N1969) the page does not move under it: back without
  // scrolling - and, that gone or never there, the h1 without scrolling: never the page body either (F57-2, the
  // console's N1948 - a press misjudged as a pointer's lost its place there).
  let toastFrom=null;
  function toastOut(el, byPointer=false){
    const t=$('toast'), held=el.contains(document.activeElement);
    if(t._said===Number(el.dataset.toast)){ clearTimeout(t._s); t.textContent=''; t._said=0; }
    el.remove();
    keyNewest();
    toastRoom();
    if(!held) return;
    const back=toastFrom; toastFrom=null;
    if(back){ back.focus({preventScroll:byPointer}); if(document.activeElement===back) return; }
    regain(byPointer);
  }
  // While toasts are shown the page keeps room for them at its foot, and a control of the page scrolled into view
  // stops above them (WCAG 2.4.11 - N1752, the console's B4-3 / N1516): from the stack's top to the window's foot, and
  // 10 px of air - the style sheet's --toast-room. None shown: none kept. Measured when one comes or goes, and when
  // the window is resized (its words wrap anew). A window too short to show the page and the stack (A56-1 - the
  // sheet's line, A-9's 480 px) draws the stack in the page's flow, where it covers nothing: none kept there either.
  function toastRoom(){
    let inFlow=false;
    try{ inFlow=window.matchMedia('(max-height: 480px)').matches; }catch(e){ inFlow=false; }
    const s=$('toasts'), r=s.children.length && !inFlow ? s.getBoundingClientRect() : null;
    const room=r && r.height ? Math.ceil(window.innerHeight-r.top)+10 : 0;
    document.documentElement.style.setProperty('--toast-room', room+'px');
    return room;
  }
  // A pointer that went down for a screen reader's press, as React Aria knows them (`isVirtualPointerEvent` - the
  // console's virtualPointer): one of no size - but on Android, where a finger's touch can have none - or TalkBack's
  // 1 x 1 "mouse" with no pressure (F57-2)
  const virtualPointer=(ev)=>(ev.width===0 && ev.height===0 && !/Android/i.test(navigator.userAgent || ''))
    || (ev.width===1 && ev.height===1 && ev.pressure===0 && ev.detail===0 && ev.pointerType==='mouse');
  function bindToasts(){
    const s=$('toasts');
    s.addEventListener('focusin', (ev)=>{ if(!s.contains(ev.relatedTarget)) toastFrom=ev.relatedTarget; });
    // A Dismiss pressed by a pointer: one that went down on that very button before its click (A56c-3, N1969). The
    // click's count alone told a mouse's press from a key's - and some screen readers' presses carry one too (NVDA or
    // JAWS with Firefox): those go the keyboard's way back. TalkBack's double-tap sends a pointerdown of its own - a
    // virtual one: it counts as none (F57-2, the console's N1947), so its press goes the keyboard's way back too. A key
    // pressed meanwhile makes it a key's.
    let downOn=null;
    s.addEventListener('pointerdown', (ev)=>{ downOn=virtualPointer(ev) ? null : ev.target.closest('.toast-x'); });
    s.addEventListener('keydown', ()=>{ downOn=null; });
    s.addEventListener('click', (ev)=>{
      const x=ev.target.closest('.toast-x');
      if(x) toastOut(x.closest('.toast'), x===downOn);
    });
    window.addEventListener('resize', toastRoom);
    // F8 alone: the focus to the newest toast's Dismiss (A56-2) - from anywhere in the page not held out of reach: the
    // phone's open drawer makes the stack inert (drawer), a modal dialog holds the page. No toast: the key is the
    // browser's. Its way back is the Dismiss's own: by keyboard, where F8 was pressed (toastFrom)
    document.addEventListener('keydown', (ev)=>{
      if(ev.key!=='F8' || ev.ctrlKey || ev.altKey || ev.shiftKey || ev.metaKey) return;
      const x=s.querySelector('.toast-x');
      if(!x || !f8Reaches()) return;
      ev.preventDefault(); x.focus();
    });
  }

  // A cookie's value - the production name (__Host-) first.
  function cookie(name){
    for(const n of ['__Host-'+name, name]){
      const hit=document.cookie.split('; ').find((c)=>c.startsWith(n+'='));
      if(hit) return decodeURIComponent(hit.slice(n.length+1));
    }
    return '';
  }

  // Every request goes with the session cookie; a change also with the CSRF
  // value the server bound to that session, and with the account this tab
  // shows - the server refuses it (409) if the browser is now signed in to
  // another one. A 401 that says why shows the signed-out screen (unless
  // `quiet`: the caller handles it); the error comes back marked `handled`.
  // `asTab:false` - for whoever is signed in here, not this tab's account.
  // `csrf`: the value to send instead of the session's (a sign-in's second
  // step sends the proof of the sign-in this page began - Emp below).
  // `as`: the account to name instead of this tab's (a sign-in the page had
  // left, finished late, is signed out as itself - Emp.unwanted, review C1).
  // `pause:false`: never paused for the account's code (the code's own request
  // - it is the answer, and would wait for itself). `oneTimeCode`: the request
  // carries a code of two-step sign-in (a step-up) - after a pause it is NOT
  // sent again (Phase 7a, N125): the code that answered the pause has used
  // that code's time (each code works once, never an earlier one after a
  // later), so it would be refused as wrong and counted on the account's
  // lock. It fails with the code 'not_resent', for the next code.
  // `pressed`: the control whose click (or form) started the request - start.js marks it for the click's own moment
  // (pressing); a refusal of it is said under that control too (fail - the re-review's A-1), so it goes with the
  // request, also when the request goes again after the code.
  // `file`: the answer is a document to save - it comes back as a Blob; a refusal as every other's.
  async function api(path, {method='GET', body=null, form=null, quiet=false, asTab=true, csrf=null, as=null,
                            pause=true, oneTimeCode=false, file=false, pressed=pressedNow}={}){
    const admin=path.startsWith('/api/portal/admin/');
    const asked=epoch;
    const place=++sentPlace;          // its place among the requests sent (FX68's twin)
    const before=confirms;            // the right codes heard before this request went (FX16)
    const opt={ method, headers:{}, credentials:'same-origin' };
    if(method!=='GET'){ opt.headers['X-CSRF-Token']=csrf!=null ? csrf : cookie(admin?'portal_admin_csrf':'portal_csrf'); }
    const who = as!=null ? as : !asTab ? null : admin ? (state.admin&&state.admin.id) : (state.empUser&&state.empUser.id);
    if(who){ opt.headers['X-Portal-As']=who; }
    if(form){ opt.body=form; }
    else if(body!=null){ opt.headers['Content-Type']='application/json'; opt.body=JSON.stringify(body); }
    let r; try{ r=await fetch(path,opt); }catch(e){ if(e && typeof e==='object') e.pressed=pressed; throw e; }
    if(file && r.ok){ const blob=await r.blob(); if(asked===epoch) wentThrough(place); return blob; }
    const txt=await r.text();
    let data; try{ data=txt?JSON.parse(txt):{}; }catch(e){ data={detail:txt}; }
    if(!r.ok){
      const d=data&&data.detail;
      const msg = typeof d==='string' ? d
        : (d && Array.isArray(d.password)) ? d.password.join(' ')
        : Array.isArray(d) ? d.map((x)=>((x.loc||[]).slice(-1)[0]||'')+': '+x.msg).join('; ')
        : ('HTTP '+r.status);
      const err=new Error(msg); err.status=r.status; err.detail=d; err.pressed=pressed;
      err.code=data&&data.code; err.where=data&&data.where;
      // a refused code (Phase 6c): the tries this sign-in has left, or until
      // when a locked account's codes are not checked
      err.triesLeft=data&&Number.isInteger(data.tries_left) ? data.tries_left : null;
      err.until=data&&typeof data.until==='string' ? data.until : null;
      // Block stopped a sign-in whose code was a recovery code: it is used up (Phase 7b, N645 - C1; at the top
      // level of the 403 `needs_approval`, beside detail and code) - `true` itself, nothing else
      err.recoveryUsed=!!data && data.recovery_used===true;
      // not an end either (Phase 7b, N192): Block refused this network - said in the
      // line while this tab shows the account the request was for
      if(r.status===401 && err.code===OUTSIDE_COUNTRY){
        err.message=outsideText(d);
        if(asked===epoch && (admin ? state.admin : state.empUser)) outsideSaid(err.message, place);
        throw err;
      }
      // not an end: the request waits for the account's code for this network,
      // then goes again (Phase 7a, N19) - never for an account the tab has left
      // meanwhile: nothing more is said about that one
      if(r.status===401 && err.code==='confirm_again' && pause){
        if(asked!==epoch){ err.handled=true; throw err; }
        const notResent=()=>{ const no=new Error(CODE_FIRST); no.status=428; no.code='not_resent'; return no; };
        // sent before the last right code: that code covers it - once more, nothing
        // asked (FX16; sent again it counts from now, so a second pause asks); a
        // step-up's code has had its time used: not sent (N125)
        if(confirms!==before){
          if(oneTimeCode) throw notResent();
          return api(path, {method, body, form, quiet, asTab, csrf, as, file, pressed});
        }
        // a plain read may be the one asked again when the tab is shown (FX16 - shownAgain, which reads JSON)
        const probe = method==='GET' && !oneTimeCode && !file ? {path, opt} : null;
        await paused(admin?'admin':'employee', msg, probe);
        if(probe && probe.data!==undefined) return probe.data;       // its own answer, got when the tab was shown
        if(oneTimeCode) throw notResent();
        return api(path, {method, body, form, quiet, asTab, csrf, as, file, pressed});
      }
      // an end (or another account) said for a sign-in the tab has left meanwhile
      // - signed out, or another sign-in since: nothing more is said about it,
      // and the next one goes on (FX37)
      if(!quiet && r.status===401 && err.code){
        if(asked===epoch) ended(admin?'admin':'employee', {detail:msg, code:err.code, where:err.where});
        err.handled=true;
      }
      if(!quiet && r.status===409 && err.code==='other_account'){
        if(asked===epoch) otherAccount(admin?'admin':'employee');
        err.handled=true;
      }
      throw err;
    }
    if(asked===epoch) wentThrough(place);  // a request went through: the network is let in (N192)
    return data;
  }

  // An answer of the wrong shape - a proxy's sign-in page, an older or broken
  // server (Phase 7a, FX29): the page says it could not be loaded.
  const UNREADABLE='The portal sent an answer this page cannot read.';
  // (a null answer throws here - inside the callers' try, so it is "could not be loaded" too)
  const allLists=(d, keys)=>keys.every((k)=>Array.isArray(d[k]));

  // A request's answer kept for the sign-in that asked (FX37): `now()` reads
  // the page's sign-in counter (Emp's and Adm's forget() move it on). The pair
  // for .then(): an answer - or a refusal - that comes once the counter has
  // moved is thrown as handled (signed out: that screen says so), so the
  // callers' own sign-out path drops it - nothing drawn, said or thrown.
  function only(now){
    const run=now(), late=()=>now()!==run;
    const gone=()=>{ const e=new Error('Signed out.'); e.handled=true; return e; };
    return [(d)=>{ if(late()) throw gone(); return d; },
            (e)=>{ if(late() && e) e.handled=true; throw e; }];
  }

  // A failed request's sentence - unless the signed-out screen already says it. A person must act on it: it stays
  // in the alert line until the next message - it was a 2.6 s toast (RP4's rule, item 5). No answer at all: the
  // page's own words, never the browser's ("Failed to fetch" - N1013's rule).
  const refused=(e)=>e.status ? e.message : 'The portal did not answer - try again.';
  function fail(e){ if(!e.handled){ say(refused(e),'alert'); under(e.pressed, refused(e)); } }
  // ... of a change: when its page was left before the answer came (`here()` false), it names the change - "Not
  // synced: <the refusal's own sentence>" (F1 point 10b, N648's pattern); on its own page as before. Under the control
  // pressed too (A-1) - a page left has taken its controls with it, so nothing comes into the page shown
  function failNamed(e, here, what){
    if(e.handled) return;
    const text=here() ? refused(e) : what+refused(e);
    say(text,'alert'); under(e.pressed, text);
  }
  // A refusal is said where the person looks (the re-review's A-1, N1754): the alert line is at the page's top -
  // often a screen or more above the control pressed (a long form's foot, a table's row, a phone), where a sighted
  // keyboard or mouse user, or a magnifier zoomed on the form, never sees it. So a refusal of a change is said under
  // that control too (`at`: the control whose press started the request - App.api keeps it), while it is still in the
  // page: in sight, the focus left where it is. The page moves only to bring that line into view once the refusal is
  // said (say - A56-8, B5-4), and only while the person is there (N1829 - under). The line is no live region - the
  // alert line is the one heard; the next message takes it away (say), as the page drawn again does.
  let pressedNow=null;
  function pressing(el){ pressedNow=el; }
  // Only under a control of the page (#view - F56c-2 = A56c-6): a dialog's opener is the focus it found, and where a
  // click gives a button no focus (Safari, Firefox on macOS) that is the page BODY - a line after it went into <html>,
  // outside the layout and every landmark, and the page was scrolled to its end to show it. The body, anything outside
  // the view (the top bar, the rail, main itself, a dialog), a control gone: the alert line alone (N1967).
  // at least a part of it in the window
  const inWindow=(el)=>{ const r=el.getBoundingClientRect(); return r.top<window.innerHeight && r.bottom>0; };
  function under(at, text){
    if(!at || !view().contains(at)) return;   // nor when no press started it (a page's own read)
    const line=document.createElement('p'); line.className='small refusal-under'; line.textContent=text;
    // Is the person there? Its control in the window when the refusal comes - judged now, before the alert line's
    // words move the page (that move is the page's, not the person's - B5-4; N1968): only then is the line brought
    // into view (lineInSight). One who scrolled away meanwhile - a slow answer, a dialog closed anyway - is not pulled
    // back: the alert line says it, the line waits under the control (N1829 - A56c-5; a toast's rule, clearOfToasts)
    line._near=inWindow(at);
    at.insertAdjacentElement('afterend', line);
  }
  // The same line where the caller names the control itself (A56-6 - beside fail / failNamed, which take the one a
  // request's press marked): a change's failure that is no refusal of its request (Test connection's "the test
  // failed" - a 200), and one that comes once its dialog has closed - under the button that opened it, where the
  // focus went back (N1960). In the alert line too, as before. `at` none - a page left: the alert line alone.
  function sayUnder(at, text){ say(text,'alert'); under(at, text); }
  // the control whose click is being handled - for the click's own moment, as api() takes it (start.js marks it)
  const controlPressed=()=>pressedNow;

  // --- a network outside the trusted countries (Phase 7b, N192) ----------------
  // Under Block the portal refuses a request of a running sign-in from such a
  // network: a 401 `outside_country`, which is NOT an end - nothing is signed
  // out, the request fails with the server's sentence (its caller says it as
  // it says any refusal), and the next request from a trusted network simply
  // works. The sentence stays in ONE alert line (#outside) until a request of
  // this account goes through, or the account leaves this tab - set once, not
  // again at each refusal (each would be read out again).
  const OUTSIDE_COUNTRY='outside_country';
  const OUTSIDE_SENTENCE='This network is outside the countries your organisation trusts. An administrator must '
    +'approve it. Your administrators have been told.';
  const outsideText=(d)=>typeof d==='string' && d.trim() ? d : OUTSIDE_SENTENCE;
  // The line follows the newest request that answered (FX68's twin - the console's FX68 and RQ1): each request
  // has its place in the order they were sent; a refusal of one sent before the latest that went through is old
  // news (the network was let in by then), and one that went through takes the line away only when it was sent
  // after the latest refused - answers may come back in another order.
  let sentPlace=0, refusedPlace=0, passedPlace=0;
  function outsideSaid(text, place){
    if(place<=passedPlace) return;
    refusedPlace=Math.max(refusedPlace, place);
    const p=$('outside'); if(p && p.textContent!==text) p.textContent=text;
  }
  function wentThrough(place){
    passedPlace=Math.max(passedPlace, place);
    if(place>refusedPlace) outsideOver();
  }
  function outsideOver(){ const p=$('outside'); if(p && p.textContent) p.textContent=''; }

  // --- the code again on a network the sign-in has not used (Phase 7a, N19) ----
  // The portal pauses a request from such a network: a 401 `confirm_again`,
  // NOT an end - the sign-in goes on once the account's code for that network
  // has come. Every request paused meanwhile waits on ONE question, the code
  // dialog; a right code sends each of them again (a paused request did
  // nothing on the server). It is over when the tab's account changes - a
  // sign-out, an ended session (the 5th wrong code's too), another account, a
  // new sign-in: the waiting requests end quietly (that screen says why). An
  // employee's code is checked by the portal, an administrator's by
  // PhishAwareness. There is nothing to cancel to - every request waits for
  // the code - so Escape does nothing; "Sign out" is the other way out (a
  // recovery code works at the next sign-in).
  const CODE_HINT='After 5 wrong codes from this network, this sign-in ends. No phone at hand? Sign out, then '
    +'sign in again with a recovery code.';
  // a step-up that was paused (`oneTimeCode`, N125) - never answered: not sent
  const CODE_FIRST='This network needed your code first, so nothing was changed - type the next code your app '
    +'shows.';
  const STILL_NEEDED='Your code is still needed - everything waits for it.';
  // An Escape keydown on one of the page's modal dialogs (Phase 7a, FX20): the
  // page's own answer `act`, and no close request. Chrome and Edge hold a
  // dialog's `cancel` only once per click or key typed - a second Escape in a
  // row closed it anyway (their close watcher); a cancelled keydown never asks
  // to close. `cancel` stays for a close request that comes another way.
  const escapeKey=(act)=>(ev)=>{ if(ev.key==='Escape'){ ev.preventDefault(); act(); } };
  // confirms: the right codes this page has heard (its own, or one another tab
  // typed - shownAgain): a request sent before the latest that comes back
  // paused is covered by it (FX16).
  let pause=null, epoch=0, confirmFrom=null, confirms=0;
  // `probe`: a paused plain read ({path, opt}); the latest is what is asked again
  // when the tab is shown (shownAgain).
  function paused(kind, sentence, probe=null){
    if(!pause){
      let resolve, reject;
      const promise=new Promise((yes, no)=>{ resolve=yes; reject=no; });
      pause={kind, promise, resolve, reject, busy:false, probe:null, probing:false};
      askCode(kind, sentence);
    }
    if(probe) pause.probe=probe;            // the latest paused read
    return pause.promise;
  }
  // The question is answered: the dialog goes, the focus goes back, every
  // paused request goes again. On a page covered (G1's R5 - the cover): the focus stays on the cover - where the cover
  // gives it back is this question's opener - and the sign-in is asked at once: the code typed here, or the probe's
  // yes (shownAgain), has let it through - not at the watch's next minute. The cover says its checking sentence again,
  // with its heading's focus, as "Try again" does (N2413): the question now on its way is the one it speaks of
  function pauseOver(p){
    confirms+=1;
    if(pause!==p) return;
    pause=null;
    say('');
    const d=$('confirm-dlg');
    if(d&&d.open) d.close();
    if(away){
      if(awayFrom && d && d.contains(awayFrom)) awayFrom=confirmFrom;
      $('away-h').focus();
      if(!awayLeft) awayWords(AWAY_ASKING, false);
    }
    else if(confirmFrom&&confirmFrom.isConnected) confirmFrom.focus();
    p.resolve();
    if(away) askNow();
  }
  // A second tab of the same sign-in (FX16): the code typed there ends the
  // pause for the sign-in, not here. Shown again while its question waits, the
  // page asks ONE paused plain read again: a 200 - the question is over here
  // too (that answer is the read's own; the others go again); paused still -
  // the question stays; an end - the signed-out screen says why.
  async function shownAgain(){
    const p=pause;
    if(!p || !p.probe || p.probing || document.visibilityState!=='visible') return;
    p.probing=true;
    // taken once, before it goes (FX38): a read paused meanwhile becomes the
    // latest probe - it must not be handed this one's answer
    const probe=p.probe;
    const asked=epoch, place=++sentPlace;  // a request too: its place (FX68's twin)
    let r=null, data={};
    try{
      r=await fetch(probe.path, probe.opt);
      const txt=await r.text();
      try{ data=txt?JSON.parse(txt):{}; }catch(e){ data={detail:txt}; }
    }catch(e){ r=null; }                 // no answer: the question stays
    p.probing=false;
    if(!r || pause!==p || asked!==epoch) return;
    // went through: as any request that did (FX89 - the console's N586)
    if(r.ok){ probe.data=data; wentThrough(place); pauseOver(p); return; }
    // Block refused this network (Phase 7b, N192): no end - the question stays
    if(r.status===401 && data && data.code===OUTSIDE_COUNTRY){ outsideSaid(outsideText(data.detail), place); return; }
    if(r.status===401 && data && data.code && data.code!=='confirm_again'){
      ended(p.kind, {detail: typeof data.detail==='string' ? data.detail : '', code:data.code, where:data.where});
    }
  }
  document.addEventListener('visibilitychange', shownAgain);
  function endPause(){
    epoch+=1;
    outsideOver();                         // nothing said for the account this tab leaves (N192)
    const over=pause;
    pause=null;
    const d=$('confirm-dlg');
    if(d&&d.open) d.close();
    if(over){ const e=new Error('Signed out.'); e.status=401; e.handled=true; over.reject(e); }
  }
  function codeDialog(){
    let d=$('confirm-dlg');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='confirm-dlg'; d.className='card';
    d.setAttribute('aria-labelledby','confirm-h');
    d.setAttribute('aria-describedby','confirm-p');
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); });
    d.addEventListener('keydown', escapeKey(()=>{}));
    // closed anyway - a close request the page could not hold (FX20): while the
    // code is still needed it comes back at once and says so; else every
    // request would wait with no question to answer. Not when the cover moves it above itself (G1's R5 - raise; a
    // browser says `close` later, when it is open again)
    d.addEventListener('close',()=>{ if(pause && !d.open && !restacking){ modal(d); $('cc').focus(); say(STILL_NEEDED); } });
    document.body.appendChild(d);
    return d;
  }
  // The field's pattern takes any character ("[\s\S]", not "." - which never matches U+2028 or U+2029): only an
  // empty field or one of spaces only is "missing"; everything else reaches completeCode (A1 - N655, review R1-Q2).
  function askCode(kind, sentence){
    const d=codeDialog();
    d.innerHTML=`<h2 id="confirm-h">Type your code to go on</h2>
      <p id="confirm-p">${esc(sentence)}</p>
      <form data-n="${NONCE}" data-submit="App.confirmCode" novalidate>
        <label for="cc">Code from your authenticator app</label>
        <input id="cc" type="text" maxlength="64" required pattern="[\\s\\S]*[^ ][\\s\\S]*" autocomplete="one-time-code" inputmode="numeric" data-missing="Enter the code from your authenticator app." aria-describedby="cc-hint cc-error">
        <p class="small field-error" id="cc-error"></p>
        <p class="small muted" id="cc-hint">${kind==='admin'?'PhishAwareness checks it. ':''}${CODE_HINT}</p>
        <p class="small muted" id="confirm-status" role="status"></p>
        <p class="small" id="confirm-err" role="alert"></p>
        <div class="row"><button type="submit" class="primary">Go on</button>
        <button type="button" class="ghost" data-n="${NONCE}" data-act="App.logout">Sign out</button></div>
      </form>`;
    confirmFrom=document.activeElement;
    modal(d); $('cc').focus();
  }
  // A COMPLETE code (Phase 7b, A1 - N643, N644, N652): what the server's own check (both apps' totp.normalise)
  // reads as the authenticator's code - at most 64 characters that, with every white-space character dropped
  // (exactly Python's 29, what str.split() drops - not U+FEFF, U+200B or U+180E), are 6 decimal digits of any
  // script (the browser's own list of them). The class is written in escapes only: a page test reads this
  // line's bytes (spa-tests/confirm-complete-code.test.js).
  const completeCode=(value)=>value.length<=64 && /^\p{Nd}{6}$/u.test(value.replace(/[\u0009-\u000d\u001c-\u001f\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/g, ''));
  const NOT_A_CODE='Type the 6 digits your authenticator app shows now.';
  // Right: every paused request goes again. A wrong code is said at the
  // field and emptied (each code works once) - after no answer, or a busy
  // PhishAwareness, too: the code may have been used before the answer was
  // lost (as the reset's, S2 / FX4). The 5th wrong code from the network ends
  // the sign-in: the signed-out screen says so (api - not quiet). Not a
  // complete code (A1): nothing is sent and no try is counted - it is said at
  // the field, as a refused code is, and the entry stays; the field's mark
  // goes at the next send (checkFields). The empty field: its own words, as
  // before (checkFields).
  async function confirmCode(){
    const p=pause;
    if(!p || p.busy) return;
    const f=$('cc'), from=document.activeElement;
    const code=f.value.trim();             // what is sent - as before
    if(!completeCode(code)){ fieldProblem(f, NOT_A_CODE, from); return; }
    p.busy=true;
    say('Checking your code...');          // the dialog's own status line
    try{
      await api(p.kind==='admin'?'/api/portal/admin/auth/session/confirm':'/api/portal/auth/session/confirm',
                {method:'POST', body:{code}, pause:false});
    }catch(e){
      p.busy=false;
      if(pause!==p || e.handled) return;     // signed out meanwhile, or that screen says why
      say('');
      if(e.code==='wrong_code' || e.status===503 || !e.status) f.value='';
      refusedAt(f, e, refusalText(e), from);
      return;
    }
    p.busy=false;
    pauseOver(p);
  }

  // Messages go into the page's persistent live regions (announced because
  // only their text changes); a new message replaces the old ones. Both are
  // emptied first and the message is set a moment later, so the same sentence
  // twice is announced twice; a newer message (or a clear) cancels a waiting one.
  let sayLater=null;
  function say(text, kind='status'){
    clearTimeout(sayLater);
    $('say').textContent=''; $('oops').textContent='';
    for(const line of document.querySelectorAll('.refusal-under')) line.remove();    // what was refused before (A-1)
    // a status while a modal dialog is open: in that dialog's own status line
    // (the page behind it is inert - 6c review A5)
    const top=topModal(), box=kind==='status' && top ? top.querySelector('[role="status"]') : null;
    if(box) box.textContent='';
    if(text){ sayLater=setTimeout(()=>{ (box || $(kind==='alert'?'oops':'say')).textContent=text; lineInSight(); },100); }
  }
  // The line under the control pressed (A-1) is brought into view once the refusal is said (A56-8 - the fifth browser
  // look's B5-4): the alert line's words, set just now, can push the page down - where the browser does not anchor the
  // scroll (seen at 1440 x 900) the line ended under the window's foot, the focus on the button, nothing in sight. The
  // least move - none while it is in sight - above the toasts and below the phone's bar (its margins); the focus stays.
  // Only when its control was in the window when the refusal came (N1829 - under): one scrolled away is left there.
  function lineInSight(){
    const line=document.querySelector('.refusal-under');
    if(line && line._near && typeof line.scrollIntoView==='function') line.scrollIntoView({block:'nearest'});
  }
  // The modal dialogs in the order they were opened: showModal puts each above
  // the ones before it, and only the top one is read (6c review A5).
  const modals=[];
  function modal(d){
    d.showModal();
    const i=modals.indexOf(d); if(i>=0) modals.splice(i,1);
    modals.push(d);
  }
  function topModal(){
    for(let i=modals.length-1; i>=0; i--) if(modals[i].open) return modals[i];
    return null;
  }
  // The control a click was on, for that click's own turn of the page's work (N2107 - the console's A56b-6, F56c-1 and
  // F57-1): Safari on a Mac and an iPhone, and Firefox on macOS, give a clicked or tapped button no focus - the focus
  // stays on the page body, or goes to the nearest ancestor that can take it (main, a table's box, a dialog) - and a
  // dialog kept THAT as its opener: closed, the person's place was lost, and a refusal after it was closed anyway had
  // no control to be said under (under - N1967). A click is heard first (the document's capture phase - bindShell) and
  // its nearest control kept until the page's next task: a dialog the click's own handler opens takes it; one opened
  // later - a request's answer (the code to go on), a timer ("Still there?") - takes nothing from it.
  const CONTROLS='button, a[href], input, select, textarea, summary, [tabindex]';
  let clicked=null;
  function noteClick(ev){
    const control=ev.target instanceof Element ? ev.target.closest(CONTROLS) : null;
    clicked=control;
    setTimeout(()=>{ if(clicked===control) clicked=null; }, 0);
  }
  // A dialog's opener: where the focus is - but the control this turn's click was on when the focus sits on the page
  // body (or nowhere) or on an ancestor of it (Chrome's focused button contains itself: the same)
  function opener(){
    const now=document.activeElement;
    return clicked && clicked.isConnected && (!now || now.contains(clicked)) ? clicked : now;
  }

  // A form's fields, checked before it is sent (the forms are novalidate: the
  // browser's own bubbles are not read reliably). Each problem goes into its
  // field's #<id>-error and marks it invalid; the first one is announced and
  // focused (review RF12). The words are ours, in English: the browser's own
  // message is in the browser's language inside a lang=en page (re-review A4).
  function problemWith(f){
    // only spaces in a field that must hold something is "missing" too
    if(f.validity.valueMissing || (f.required && !f.value.trim())) return f.dataset.missing || 'Fill in this field.';
    if(f.validity.typeMismatch && f.type==='email') return 'Enter an address like name@company.com.';
    // a day before the field's first or after its last (its min / max): its own words (Phase 7b, FX34's W6)
    if(f.validity.rangeUnderflow || f.validity.rangeOverflow) return f.dataset.range || 'Check this field.';
    return 'Check this field.';
  }
  function checkFields(form){
    let first=null;
    for(const f of form.querySelectorAll('input')){
      const bad=f.willValidate && !f.checkValidity();
      const box=document.getElementById(f.id+'-error');
      if(box) box.textContent = bad ? problemWith(f) : '';
      if(bad) f.setAttribute('aria-invalid','true'); else f.removeAttribute('aria-invalid');
      if(bad && !first) first=f;
    }
    if(!first) return true;
    shout(problemWith(first));
    first.focus();
    return false;
  }
  // An alert. While a modal dialog is open it goes into the TOP dialog's alert
  // region: the page behind a modal is inert, its live regions are not read
  // (review B1, 6c review A5) - emptied first, the text a moment later, like
  // say(). `seen: false` - shown already (a field's error): heard, not seen
  // twice (6c review A3).
  let shoutLater=null;
  function shout(text, {seen=true}={}){
    const top=topModal(), box=top && top.querySelector('[role="alert"]');
    if(!box){ say(text,'alert'); return; }
    box.classList.toggle('sr-only', !seen);
    clearTimeout(shoutLater); box.textContent='';
    shoutLater=setTimeout(()=>{ box.textContent=text; },100);
  }
  // Modal dialogs other than "Still there?" (the reset of an employee's
  // two-step sign-in): closed when the screen behind them goes - a signed-
  // out screen under a modal could not be reached. The cover is its own code's (G1 - uncover). Emptied too, open or
  // not: a dialog closed kept its words in the page - an employee's address, a device and its network - for the next
  // person at this computer (the final security review, screens-4). Whatever opens one writes it anew
  function closeDialogs(){
    for(const d of document.querySelectorAll('dialog')){
      if(d.id==='still' || d.id==='away') continue;
      if(d.open) d.close();
      d.replaceChildren();
    }
  }

  // The server refused what a field holds (Phase 6c: a code): said in the
  // field's #<id>-error, the field marked invalid, the sentence announced -
  // and the focus back in the field, unless it was moved elsewhere while the
  // answer was on its way (`from`: where it was when the request was sent).
  function fieldProblem(f, text, from){
    const box=document.getElementById(f.id+'-error');
    if(box) box.textContent=text;
    f.setAttribute('aria-invalid','true');
    shout(text, {seen:false});
    backTo(f, from);
  }
  function backTo(f, from){
    const now=document.activeElement;
    if(!from || now===from || now===document.body || now===null) f.focus();
  }
  // A refused code: only a wrong one is a problem with what the field holds
  // (fieldProblem). Anything else - no answer, busy, locked, an account that
  // is not this administrator's to reset - is said in the alert line, and the
  // field is not marked: nothing in it is wrong (6c review A3, WCAG 3.3.1; an
  // earlier mark went when the form was sent - checkFields).
  function refusedAt(f, e, text, from){
    if(e.code==='wrong_code'){ fieldProblem(f, text, from); return; }
    shout(text);
    backTo(f, from);
  }

  // --- what the screens of two-step sign-in share (Phase 6c) -------------------
  const WRONG_RECOVERY_CODE='That recovery code is not right - check it and type it again.';
  // The sentence for a refused code: the server's own, plus what the page
  // knows - how many tries this sign-in still has, or from when (the time,
  // with the date when that is not today) a locked account's codes are checked
  // again. `recovery`: a recovery code was typed - the server's sentence speaks
  // of the authenticator app. No answer at all: said so.
  function refusalText(e, {recovery=false}={}){
    if(!e.status) return 'The portal did not answer - try again.';
    if(e.code==='wrong_code'){
      const said=recovery ? WRONG_RECOVERY_CODE : e.message;
      if(e.triesLeft===null) return said;
      return said+' '+(e.triesLeft===1 ? '1 try' : e.triesLeft+' tries')+' left.';
    }
    if(e.code==='locked' && e.until && !isNaN(Date.parse(e.until))){
      const today=day(e.until)===day(new Date().toISOString());
      return e.message+' Try again after '+(today ? clock(e.until) : when(e.until))+'.';
    }
    return e.message;
  }
  // Block stopped a sign-in once its password and code were right (Phase 7b, N190): the server's sentence -
  // and, when the code typed was a RECOVERY code (N645 - C1: `recovery_used: true` on the 403 `needs_approval`),
  // that it is used up, after one space in the same alert. Both sign-ins (Emp.signInOver, Adm.doLogin). A
  // server sentence with no words: that one alone.
  const RECOVERY_USED_UP='The recovery code you typed is used up and will not work again.';
  function stoppedText(e){
    if(e.code!=='needs_approval' || e.recoveryUsed!==true) return e.message;
    return e.message.trim() ? e.message+' '+RECOVERY_USED_UP : RECOVERY_USED_UP;
  }
  // Is what was typed an authenticator app's code - six digits (any script's,
  // spaces aside), as the server tells the two kinds apart?
  const looksLikeAppCode=(typed)=>/^\p{Nd}{6}$/u.test(typed.replace(/\s/g,''));
  // How many recovery codes are left - from two down, with the advice.
  function codesLeftText(n){
    const count = n===0 ? 'no recovery codes' : n===1 ? '1 recovery code' : n+' recovery codes';
    return 'You have '+count+' left.'+(n<=2 ? ' Make new ones under "Two-step sign-in" - without one, a lost '
      +'phone locks you out until an administrator resets your two-step sign-in.' : '');
  }
  // A QR code drawn from the server's rows of modules ("1" = dark; app/
  // accounts/qr.py): nothing is loaded, so the content security policy lets
  // it show. Always dark on light, inside the light border of four modules a
  // reader needs (the rows come without it) - G30.
  const QR_NAME="QR code with this account's key for the authenticator app - the same key is written below";
  function qrSvg(rows){
    const B=4, size=rows.length+2*B;
    let d='';                         // one rectangle per run of dark modules
    rows.forEach((row,y)=>{
      let x=0;
      while(x<row.length){
        if(row[x]!=='1'){ x+=1; continue; }
        let w=1;
        while(row[x+w]==='1') w+=1;
        d+=`M${x+B} ${y+B}h${w}v1h-${w}z`;
        x+=w;
      }
    });
    return `<svg class="qr" role="img" aria-label="${esc(QR_NAME)}" viewBox="0 0 ${size} ${size}" shape-rendering="crispEdges">`
      +`<rect width="${size}" height="${size}" fill="#fff"/><path d="${d}" fill="#000"/></svg>`;
  }
  // The key as the authenticator app needs it: the QR code to scan, and the
  // same key as text (in groups of four) with "Copy key" - `id`: the key's
  // element, `act`: the copy action. A value shown once: its box is marked (`once` - G1b, Emp.dropOnce).
  function keyHtml(k, id, act){
    return `<div class="once" data-once="key">${qrSvg(k.qr)}
      <p class="small muted">Cannot scan it? Type this key into the app instead (time-based, 6 digits):</p>
      <p class="key-row"><code class="key" id="${id}">${esc(k.secret)}</code>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="${act}">Copy key</button></p></div>`;
  }
  async function copyKey(secret){
    try{ await navigator.clipboard.writeText(secret.replace(/\s/g,'')); say('Key copied.'); }
    // no clipboard (a page not served over HTTPS), or the browser refused
    catch(e){ say('Could not copy it - select the key and copy it yourself.'); }
  }
  // Recovery codes, shown once (the server keeps only their hashes): listed,
  // copied, or saved as a text file.
  const CODES_FILE='awareness-portal-recovery-codes.txt';
  const REVOKE_AFTER_MS=60000;          // how long the file's address outlives the click
  // A value shown once: its box is marked (`once` - G1b, Emp.dropOnce).
  function codesHtml(codes, prefix){
    return `<div class="once" data-once="codes"><p>Each of these codes signs you in once when you cannot use your authenticator app. They are shown only now - keep them somewhere safe, not on the phone that has the app.</p>
      <ul class="codes" role="list" aria-label="Recovery codes">${codes.map((c)=>`<li><code>${esc(c)}</code></li>`).join('')}</ul>
      <div class="row"><button type="button" class="ghost" data-n="${NONCE}" data-act="${prefix}.copyCodes">Copy</button>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="${prefix}.downloadCodes">Download as a text file</button></div></div>`;
  }
  async function copyCodes(codes){
    try{ await navigator.clipboard.writeText(codes.join('\n')); say('Copied.'); }
    catch(e){ say('Could not copy them - select the codes and copy them yourself.'); }
  }
  function downloadCodes(codes, email){
    const text=[`Awareness Portal recovery codes for ${email}`,
      `Made on ${day(new Date().toISOString())}. Earlier codes of this account no longer work.`, '',
      ...codes, '', 'Each code signs you in once when you cannot use your authenticator app.',
      'Keep this file somewhere safe - not on the phone that has the app.', ''].join('\r\n');
    saveFile(CODES_FILE, new Blob([text],{type:'text/plain'}));
  }
  // A file the page hands to the browser to save: the recovery codes, a policy's document
  function saveFile(name, blob){
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url; a.download=name;
    document.body.appendChild(a); a.click(); a.remove();
    // a browser may fetch the file after the click - and the page cannot know
    // whether it was saved (a blocked download): it says what it did
    setTimeout(()=>URL.revokeObjectURL(url), REVOKE_AFTER_MS);
    say(`Download started - check that ${name} was saved.`);
  }

  // The product's name, in one place for the page's code (the tidy step): each screen's title ends with it, the two
  // sign-in cards open with it; index.html's three copies (its <title>, the phone bar, the rail) say the same -
  // product-name.test.js keeps them so. "Awareness Portal", the shorter name, is the server's: the authenticator app
  // lists the account under it - the set-up's steps and the recovery codes' file name it so -, and the emails use it.
  const PRODUCT='Awareness & Remediation Portal';
  // Each screen names itself in the tab title (review RF24).
  function title(t){
    document.title = t ? t+' - '+PRODUCT : PRODUCT;
  }

  // A new screen: the focus goes to its h1 - the screen's name - so a screen reader reads it (N706). `still`: without
  // scrolling (after a pointer's press - toastOut, F57-2)
  function focusHeading(still=false){
    const h=view().querySelector('h1');
    if(!h) return;
    h.setAttribute('tabindex','-1');
    if(still) h.focus({preventScroll:true}); else h.focus();
  }
  // Content of the page's own - a lesson's, a policy's: an administrator's HTML, sanitised by the server - drawn under
  // the screen's h1: its headings are shifted so its top level is `top` and no level is skipped (agent D's finding
  // after item 6a; the seeded lessons open at h3). Every level it uses keeps its order, a step apart, and no heading
  // is more than one below the one before it. Each heading is re-made at its level with its own attributes and
  // children moved in - nothing of the content is parsed again.
  function shiftHeadings(root, top){
    const hs=[...root.querySelectorAll('h1,h2,h3,h4,h5,h6')];
    const used=[...new Set(hs.map((h)=>Number(h.tagName[1])))].sort((a,b)=>a-b);
    let before=top-1;
    for(const h of hs){
      const level=Math.min(6, top+used.indexOf(Number(h.tagName[1])), before+1);
      before=level;
      const n=document.createElement('h'+level);
      for(const a of h.attributes) n.setAttribute(a.name, a.value);
      while(h.firstChild) n.appendChild(h.firstChild);
      h.replaceWith(n);
    }
  }
  // The focus is nowhere a person can be (RP3): on the page body - the button pressed went with the page drawn
  // again - or inside a part gone inert (the phone's drawer closed over it).
  function focusLost(){
    const at=document.activeElement;
    return at===document.body || !!(at && at.closest('[inert]'));
  }
  // Where the focus is, as a mark the rail drawn again leaves alone (N1014): on one of the rail's page buttons it is
  // that page - its button is made again with the rail -, anywhere else the element itself
  function focusMark(){
    const at=document.activeElement, b=at && at.closest ? at.closest('#sideNav button') : null;
    return b ? 'page:'+b.dataset.args : at;
  }
  // The focus was lost (focusLost): it goes where the person can be - with the phone's drawer open, into the drawer,
  // on its marked page (the page behind it is inert: its h1 cannot take the focus); else the screen's h1 (N1014 c) -
  // `still`: without scrolling (focusHeading)
  function regain(still=false){ if(drawerOpen()) intoDrawer(); else focusHeading(still); }

  // What a change said that went through, leading a failure that came after it (N1011): said first, as a sentence
  // of its own - then the failure. No lead: the failure alone.
  function leading(lead, rest){ return lead ? (/[.!?]$/.test(lead) ? lead : lead+'.')+' '+rest : rest; }

  // A table wider than a phone scrolls inside its own box (.table-scroll; 7a browser check D3, WCAG 1.4.10): the box
  // is a region a keyboard can reach and scroll, named by the heading above it (`by`: its id) - or, with none, by
  // its own words (`label`). The box's opening tag, in one place for every table of the page (the tidy step); the
  // page closes it after its table.
  function scrollBox({by, label}){
    return `<div class="table-scroll" role="region" ${by ? `aria-labelledby="${esc(by)}"` : `aria-label="${esc(label)}"`}`
      +' tabindex="0">';
  }

  // Times and dates in the page's language (lang=en; British, as its words),
  // never the browser's locale - read aloud in the wrong language (review C4)
  const clock=(iso)=>new Date(iso).toLocaleTimeString('en-GB', {hour:'2-digit', minute:'2-digit'});
  const when=(iso)=>new Date(iso).toLocaleString('en-GB',
    {day:'numeric', month:'long', year:'numeric', hour:'2-digit', minute:'2-digit'});
  const day=(iso)=>new Date(iso).toLocaleDateString('en-GB', {day:'numeric', month:'short', year:'numeric'});

  function setChrome(){
    $('modeLabel').textContent = state.mode==='employee' ? 'Employee'
      : state.mode==='admin' ? 'Administrator' : '';
    const signedIn = (state.mode==='employee'&&state.empUser)||(state.mode==='admin'&&state.admin);
    if(!signedIn){ rail(''); if(drawerOpen()) drawer(false); }    // no account's pages, no open drawer (Phase 8, items 5b, 8)
    $('logoutBtn').classList.toggle('hidden', !signedIn);
    // the account block is the group "Your account" only while there is an account: at the start page it holds the
    // theme switch alone, and a screen reader would hear an account group with no account in it (RP11)
    const account=document.querySelector('.account');
    if(signedIn){ account.setAttribute('role','group'); account.setAttribute('aria-label','Your account'); }
    else{ account.removeAttribute('role'); account.removeAttribute('aria-label'); }
    $('who').textContent = state.mode==='employee'&&state.empUser ? state.empUser.email
      : state.mode==='admin'&&state.admin ? state.admin.email : '';
    // the 8-hour end: 30 idle minutes end a sign-in sooner (review C5). Said in the rail's account block and in the
    // phone bar - never out of sight (N1001): on a phone the account block is in the closed drawer
    const ends = signedIn&&state.until ? clock(state.until) : '';
    endsBy($('until'), ends); endsBy($('untilBar'), ends);
  }
  // "Sign-in ends by <time> at the latest" in three parts, so that the folded rail can show the time alone - the
  // style sheet clips the words around it for the eye; a screen reader still hears the whole sentence (N1001)
  function endsBy(el, time){
    const part=(cls, text)=>{ const s=document.createElement('span'); s.className=cls; s.textContent=text; return s; };
    el.replaceChildren(...(time
      ? [part('until-words', 'Sign-in ends by '), part('until-time', time), part('until-words', ' at the latest')] : []));
  }

  // The shell's own controls are index.html's (Phase 8, item 5a), bound once at load as Sign out is. The skip
  // link moves the focus to the main part by script - the address is where account links arrive (#link=). The
  // theme switch shows what js/theme.js shows - also when the system changes it - and changes it (N707).
  function bindShell(){
    $('skipLink').addEventListener('click', (ev)=>{ ev.preventDefault(); $('main').focus(); });
    document.addEventListener('click', noteClick, true);     // a dialog's opener (N2107 - opener)
    bindToasts();                         // the toasts' stack is index.html's too (N1512)
    bindCover();                          // and the cover (G1)
    const sw=$('themeBtn'), prefs=window.PortalPrefs;
    if(!prefs) return;
    const shown=(theme)=>sw.setAttribute('aria-checked', String(theme!=='light'));
    shown(prefs.theme()); prefs.onTheme(shown);
    sw.addEventListener('click', ()=>prefs.choose(prefs.theme()==='light' ? 'dark' : 'light'));
    // the fold (item 7; N719, which replaces N708): its name says what it will do - and so does its tooltip - as
    // the console's; no toggle (no aria-pressed)
    const fold=$('railToggle');
    const named=(on)=>{
      const words=on ? 'Expand sidebar' : 'Collapse sidebar';
      fold.setAttribute('aria-label', words); fold.title=words;
      railTips();
    };
    named(prefs.folded()); prefs.onFold(named);
    fold.addEventListener('click', ()=>prefs.chooseFold(!prefs.folded()));
  }

  // The phone's drawer (Phase 8, item 8 - BW2): 760 px or narrower, the rail opens over the page from the menu
  // button. Closed, it is inert - Tab and a screen reader never reach what is off the screen; open, nothing outside
  // it is in reach (B2-1) - but the page's messages, which stay heard (RS2) - Tab goes round inside it, and the focus
  // is in it, on the page shown. "Close menu", Escape, the shade, the menu button, a page chosen there, a sign-out
  // and a wider screen close it. Wider, nothing of this applies.
  let phone=null;
  try{ phone=window.matchMedia('(max-width: 760px)'); }catch(e){ phone=null; }
  const onPhone=()=>!!(phone && phone.matches);
  const drawerOpen=()=>document.querySelector('.shell').classList.contains('drawer-open');
  function drawer(open){
    const on=!!open && onPhone();
    document.querySelector('.shell').classList.toggle('drawer-open', on);
    $('menuBtn').setAttribute('aria-expanded', String(on));
    $('rail').toggleAttribute('inert', onPhone() && !on);
    $('skipLink').toggleAttribute('inert', on);     // its target's page is out of reach meanwhile (item 8b)
    document.querySelector('.phone-bar').toggleAttribute('inert', on);    // Menu lies under the drawer (B2-1)
    // the page itself, not main: main holds the page's messages, whose changes an inert region would never say
    $('view').toggleAttribute('inert', on);
    $('toasts').toggleAttribute('inert', on);       // and the toasts' Dismiss buttons - their words stay heard (N1512)
    $('scrim').hidden=!on;
    if(on) intoDrawer();
  }
  // the focus into the open drawer: on the page shown, else its first button (Close menu)
  function intoDrawer(){
    const first=$('rail').querySelector('#sideNav [aria-current="page"]') || $('rail').querySelector('button');
    if(first) first.focus();
  }
  // The drawer's Tab stops: its buttons that are drawn - neither the button nor what holds it has no box (on a phone
  // the fold button is not drawn; at the start page Sign out is not)
  function drawn(el){
    for(let n=el; n; n=n.parentElement) if(window.getComputedStyle(n).display==='none') return false;
    return true;
  }
  const drawerStops=()=>[...$('rail').querySelectorAll('button')].filter(drawn);
  function bindDrawer(){
    $('menuBtn').addEventListener('click', ()=>{
      const was=drawerOpen();
      drawer(!was);
      if(was) $('menuBtn').focus();
    });
    $('drawerClose').addEventListener('click', ()=>{ drawer(false); $('menuBtn').focus(); });
    // Tab and Shift+Tab go round inside the open drawer (B2-1): all else is inert, so past its last stop the browser
    // would take the focus out of the page
    $('rail').addEventListener('keydown', (ev)=>{
      if(ev.key!=='Tab' || !drawerOpen()) return;
      const all=drawerStops(), first=all[0], last=all[all.length-1];
      if(document.activeElement!==(ev.shiftKey ? first : last)) return;
      ev.preventDefault(); (ev.shiftKey ? last : first).focus();
    });
    $('scrim').addEventListener('click', ()=>{ drawer(false); $('menuBtn').focus(); });
    // a page chosen in the drawer: it closes - the page's own focus move follows (focusPage)
    $('sideNav').addEventListener('click', (ev)=>{ if(drawerOpen() && ev.target.closest('button')) drawer(false); });
    // Escape closes the drawer - unless a dialog is open over it ("Still there?" comes by the clock): that Escape is
    // the dialog's alone, which closes or holds it by its own rule, and the drawer stays open behind it (D2's finding)
    document.addEventListener('keydown', (ev)=>{
      if(ev.key!=='Escape' || !drawerOpen() || document.querySelector('dialog[open]')) return;
      ev.preventDefault(); drawer(false); $('menuBtn').focus();
    });
    if(phone){
      const width=()=>{ drawer(false); railTips(); };     // a drawer, or a folded rail with its tooltips
      if(phone.addEventListener) phone.addEventListener('change', width); else if(phone.addListener) phone.addListener(width);
    }
    drawer(false);
  }
  // After a page change: the focus on the new page's h1 - its name - on a wide screen as on a phone, where the
  // drawer has closed (N706; item 8); the rail marks the page shown (aria-current). Unless the person moved it while
  // the page was read (N1014 b): `mark` is where it was when the page was chosen (focusMark) - still there, or lost,
  // it goes to the h1; elsewhere - the person put it there, or the page did (a card that says it could not load
  // focuses its own h1) - it stays.
  function focusPage(mark){ if(focusLost() || focusMark()===mark) focusHeading(); }

  // The head of the two sign-in cards (Phase 8, item 9): the product's mark (N702) and name above the card's own
  // heading - its words escaped, whoever calls it (Omar's version put its argument into the page as it came).
  function authHead(title){
    return `<div class="card-brand"><span class="mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" `
      +`stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">`
      +`<path d="M12 3 21.5 20h-19Z"/><circle cx="12.8" cy="9.3" r="0.9"/><path d="M12.8 10.2v5a2.4 2.4 0 0 1-4.8 0v-1.3l1.2 1"/>`
      +`</svg></span><span class="name">${esc(PRODUCT)}</span></div><h1>${esc(title)}</h1>`;
  }

  // The rail's icons (Phase 8, item 7 - N705): drawn for this page, from this fixed map only; unseen by screen
  // readers - the words beside them are the buttons' names.
  const ICON_PATHS={
    training:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M10 9.5v5l4-2.5z"/>',
    policies:'<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    history:'<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    'two-step':'<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M10 12l1.5 1.5L14 11"/>',
    security:'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    overview:'<path d="M5 20V11M10 20V5M15 20v-7M20 20v-4"/>',
    employees:'<circle cx="9" cy="8" r="3"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17" cy="9" r="2.5"/><path d="M16 14.2c2.9.4 5 2.8 5 5.8"/>',
    modules:'<path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4M4 16l8 4 8-4"/>',
    ticketing:'<path d="M4 7h16v3a2 2 0 0 0 0 4v3H4v-3a2 2 0 0 0 0-4z"/>',
    settings:'<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
    activity:'<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="5" cy="6" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="18" r="1"/>',
  };
  const icon=(key)=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
    +'stroke-linejoin="round" aria-hidden="true" focusable="false">'
    +(Object.prototype.hasOwnProperty.call(ICON_PATHS, key) ? ICON_PATHS[key] : '<circle cx="12" cy="12" r="3"/>')+'</svg>';

  // The rail's pages (Phase 8, item 5b): drawn by the page that has them - the employee's dashboard, the
  // administrator's pages - as the same real buttons the page's own tab bar had; gone whenever no one is signed
  // in (setChrome). '' empties and hides the navigation.
  // A redraw is never felt by the focus (N1014 a): on one of its buttons, the focus goes to that page's button drawn
  // again - or, when that page is gone, to the page shown. (In a phone's closed drawer - inert - the focus is lost
  // whatever: the page that drew the rail takes it to its h1.)
  function rail(buttons){
    const nav=$('sideNav'), at=document.activeElement;
    const on=at && at!==nav && nav.contains(at) ? at.closest('button') : null, was=on ? on.dataset.args : null;
    nav.innerHTML=buttons;
    nav.hidden=!buttons;
    railTips();
    if(was===null) return;
    const same=[...nav.querySelectorAll('button')].find((b)=>b.dataset.args===was) || nav.querySelector('[aria-current="page"]');
    if(same) same.focus();
  }
  // Folded - wider than a phone - the rail shows only icons: each page button and each control of "Your account" has
  // its own name as its tooltip (B2-6, as the console's); open, or as the phone's drawer, the words are on the screen
  // and no tooltip repeats them.
  function railTips(){
    const prefs=window.PortalPrefs, on=!!(prefs && prefs.folded()) && !onPhone();
    for(const b of document.querySelectorAll('#sideNav button, #themeBtn, #logoutBtn')){
      const count=b.querySelector('.pill');            // the policies to acknowledge (RP9): ", 2 to acknowledge"
      if(on) b.title=b.querySelector('.label').textContent.trim()+(count?count.textContent.replace(/\s+/g,' ').trimEnd():'');
      else b.removeAttribute('title');
    }
  }

  // A lesson's or a policy's own content wider than its box - a table on a phone - scrolls inside it (RP8). The
  // keyboard must reach that scroll in every browser (Safari puts no scrolling box in the Tab order of its own): so
  // while what it holds is wider, the box is a Tab stop and a region named by what it belongs to (`data-label`: the
  // id of that name), as each table's box; while it fits, nothing - no Tab stop that leads nowhere (RP8b). Measured
  // when it is drawn (the page that draws it calls this), and again when its width can change (bindWide). A box with
  // the focus keeps its stop until the focus leaves it.
  function wideStops(root){ for(const box of root.querySelectorAll('.lesson[data-label]')) wideStop(box); }
  function wideStop(box){
    if(document.activeElement===box){ box.addEventListener('focusout', ()=>wideStop(box), {once:true}); return; }
    if(box.scrollWidth>box.clientWidth){
      box.setAttribute('tabindex','0'); box.setAttribute('role','region'); box.setAttribute('aria-labelledby', box.dataset.label);
    }else{ for(const a of ['tabindex','role','aria-labelledby']) box.removeAttribute(a); }
  }
  // ... the window's width changes, the rail folds or opens (the page's column with it), the page's fonts come
  function bindWide(){
    window.addEventListener('resize', ()=>wideStops(view()));
    if(window.PortalPrefs) window.PortalPrefs.onFold(()=>wideStops(view()));
    if(document.fonts && document.fonts.ready) document.fonts.ready.then(()=>wideStops(view()));
    bindTableSight();
  }
  // A control in a table's box (.table-scroll), or in a lesson's wide box, that takes the focus is brought WHOLLY into
  // the box's sight, its focus ring with it: the box alone scrolls, just enough, never the page (the eighth look's
  // B8-LB-2 - the console's B7-1 cure: a browser does not scroll a control that is partly in view; at 736 px a "View"
  // was left with 26 of its 60 px in the box). A pointer's press moves nothing - what was pressed is where the person
  // put it. Told by the PRESS (the manager's rule for both apps), never by a timer after pointerdown nor by how the
  // browser draws the focus: a focus that comes while a press is on its way - from its pointerdown until its click, its
  // pointercancel, or a moment after its pointerup when no click comes - is the press's; a key press ends that at once;
  // any other focus is the keyboard's or a script's. A finger's tap gives the focus between its pointerup and its
  // click: still the press's.
  const RING=4;                        // the focus ring outside a control: 2 px of outline, 2 px of offset (portal.css)
  const PRESS_ENDS_MS=1000;            // a press whose pointerup brings no click is over this long after it
  let tablePress=false, tablePressEnds=null;
  function tablePressOver(){ tablePress=false; clearTimeout(tablePressEnds); tablePressEnds=null; }
  // how far the box must scroll for `el` to be wholly in its sight - 0 when it is; one wider than the box: its start
  function tableSight(box, el){
    const v=box.getBoundingClientRect(), left=v.left+box.clientLeft, right=left+box.clientWidth;
    const r=el.getBoundingClientRect();
    if(r.width+2*RING>box.clientWidth || r.left-RING<left) return r.left-RING-left;
    if(r.right+RING>right) return r.right+RING-right;
    return 0;
  }
  function tableFocus(ev){
    const el=ev.target;
    if(tablePress || !(el instanceof Element)) return;
    const box=el.closest('.table-scroll, .lesson[data-label]');
    if(!box || box===el) return;
    const move=tableSight(box, el);
    if(move) box.scrollLeft+=move;
  }
  function bindTableSight(){
    document.addEventListener('pointerdown', ()=>{ clearTimeout(tablePressEnds); tablePressEnds=null; tablePress=true; },
      true);
    document.addEventListener('pointerup', ()=>{
      clearTimeout(tablePressEnds); tablePressEnds=setTimeout(tablePressOver, PRESS_ENDS_MS);
    }, true);
    for(const type of ['click','pointercancel','keydown']) document.addEventListener(type, tablePressOver, true);
    document.addEventListener('focusin', tableFocus);
  }

  // The tab now shows this account (a sign-in, or the server's answer at load). No toast said before it stays: what a
  // change of the sign-in before did is never on screen under this one (N1805).
  function bind(mode, s){
    toastsGo();
    endPause();                       // a question for the last sign-in's code is over
    leftOver(mode);                   // this browser's session of this kind is this tab's now: one left is gone (N654)
    if(mode==='employee'){ state.empUser={...(state.empUser||{}), id:s.id, email:s.email}; }
    else{ state.admin={...(state.admin||{}), id:s.id, email:s.email, role:s.role, tenant_id:s.tenant_id}; }
    state.until=s.signed_in_until;
    setChrome(); startWatch(mode);
  }

  // Only the server's yes signs this browser out (it says yes with no session
  // too): otherwise the session and its cookie stay, and the next person at
  // this computer would be let in as this one - so the tab stays signed in
  // and says so (review CR-M1). The session signed out is the one watched (a
  // link page leaves the account it took the tab from - linkTakesOver).
  async function logout(){
    const mode=watch ? watch.mode : state.mode;
    say('Signing out...');
    try{ await api(mode==='admin'?'/api/portal/admin/auth/logout':'/api/portal/auth/logout',{method:'POST',quiet:true}); }
    catch(e){
      // the browser is now another account's: nothing was signed out (CR-L2)
      if(e.status===409 && e.code==='other_account'){ otherAccount(mode); return; }
      problem(e.status===503 ? e.message : 'Could not sign out - try again.');
      return;
    }
    // nothing of the account stays: no dialog over the start page (the reset
    // of an employee's two-step sign-in, opened under "Still there?"), and
    // nothing it held (6c review C3 / C4) - nor a question for its code, nor its toasts (N1751: they stay until
    // dismissed, and the next person at this computer is not shown what this account did) - nor, later, what a change
    // of its answers once it has gone: the start page is no end screen, so toastLeft says nothing there (N1817)
    stopWatch(); endPause(); closeDialogs(); toastsGo();
    if(mode==='employee'){ state.empUser=null; } else if(mode==='admin'){ state.admin=null; }
    Emp.forget(); Adm.forget();
    state.mode=null; setChrome(); landing(); say('Signed out.');
  }

  // --- a session that ended, and another account in this browser ---------------
  function whereText(w){
    return 'That sign-in was at '+(w.at?when(w.at):'an unknown time')
      +(w.browser?' from '+w.browser:'')+(w.network?' (network '+w.network+')':'')+'.';
  }
  // The account's toasts go with its pages (N1751) - what a change did, said once the screen is up (C-3), comes after
  function ended(kind, body){
    const was=kind==='admin' ? state.admin : state.empUser;       // whom this tab showed (nobody: a page load)
    stopWatch(); endPause(); closeDialogs(); toastsGo();
    if(kind==='admin'){ state.admin=null; Adm.forget(); } else { state.empUser=null; Emp.forget(); }
    state.mode=kind; setChrome(); title('Signed out');
    const w=body.where;
    const said = body.code==='signed_in_elsewhere' && w ? whereText(w) : '';
    const where = said ? `<p>${esc(said)}</p>` : '';
    // "Forgot password?" for a newer sign-in elsewhere - and for a "This
    // wasn't me" whose link could not be sent (FX27)
    const forgot = kind==='employee' && (body.code==='signed_in_elsewhere' || body.forgot===true)
      ? ` <button type="button" class="ghost" data-n="${NONCE}" data-act="App.signInAgain" data-args='["employee","forgot"]'>Forgot password?</button>` : '';
    view().innerHTML = `
      <div class="card auth-card" id="${END_SCREEN}">
        <h1>You are signed out</h1>
        <p>${esc(body.detail)}</p>${where}
        <button type="button" class="primary" data-n="${NONCE}" data-act="App.signInAgain" data-args='["${kind}"]'>Sign in again</button>${forgot}
      </div>`;
    uncover(false);                   // a page covered (G1's R4): only now, its own screen in the page (change 10)
    focusHeading(); say(said ? body.detail+' '+said : body.detail, 'alert');   // all the screen says (C7)
    // said: now this browser forgets that sign-in (its cookies) - or this
    // screen, with where the newer sign-in came from, returns at every visit
    // for hours (a shared computer). A newer sign-in made meanwhile in
    // another tab is left alone (?ended=1; review CR-L5). It names the account this tab showed: the cookies of
    // another account's ended session are not its to remove (the final security review, po-auth-4)
    api(kind==='admin'?'/api/portal/admin/auth/logout?ended=1':'/api/portal/auth/logout?ended=1',
        {method:'POST', quiet:true, as:was && was.id}).catch(()=>{});
  }
  // "Sign in" (the end screen, the card "Your sign-in could not be checked") is a choice too: a check still on its way
  // ("Try again" on that card) is not this screen's - its answer draws, says and takes nothing (C-2, 16 (b)'s rule).
  // A sign-in begun: what a change did, said once its account had left, goes with the screen that said it (N1805).
  // Every way to a sign-in form from a screen that is not one comes here - the end screen's "Forgot password?"
  // (`tab`), a link page's "Go to sign in" and the form after its "Save my password" (N1952); the forms' own tabs do
  // not (what they said for a form left stays - 16 (a))
  function signInAgain(kind, tab='login'){
    entered+=1; toastsGo();
    if(kind==='admin') Adm.authScreen(); else Emp.authScreen(tab);
  }

  // The browser is now signed in to another account of this kind: nothing
  // was done here; the way on is that account's own screens, where it signs
  // out (review C6) - asked as whoever it is now (the tab shows no one).
  function otherAccount(kind){
    stopWatch(); endPause(); closeDialogs(); toastsGo();
    state.empUser=null; state.admin=null;
    // the tab has left those sign-ins: nothing they held stays, and an answer for them still on its way
    // lands nowhere - not on the screens of the account it goes on as (FX12; FX37's guard)
    Emp.forget(); Adm.forget();
    setChrome(); title('Another account');
    view().innerHTML = `
      <div class="card auth-card">
        <h1>Signed in to another account</h1>
        <p>This browser is now signed in to another account - nothing was done here. You can continue as that account, and sign out from its screens.</p>
        <button type="button" class="primary" data-n="${NONCE}" data-act="App.enter" data-args='["${kind}", true]'>Continue as that account</button>
      </div>`;
    uncover(false);                   // a page covered (G1's R4): only now, its own screen in the page (change 10)
    focusHeading(); say('This browser is now signed in to another account.','alert');
  }

  // --- a sign-in this tab left that went through, and whose sign-out did not work (N654 - review R1-Q1) -------
  // A late yes of a sign-in the tab left (the start page, a link page) is signed out at once, quietly, as that
  // account (Adm.unwanted, Emp.unwanted). When that sign-out is refused or unanswered, the browser keeps a session
  // nobody chose - it is never used silently: the sign-out is tried again (10 s, then 1 minute, then 5 minutes
  // later, and once more just past the session's idle end); while it stands, nothing of it is drawn and ONE alert
  // line (#left-in) says so, set once, until it is signed out or opened; the next "I'm an administrator" / "I'm an
  // employee" tries it first (enter), and so does the next load of the page in this tab (a marker in
  // sessionStorage, read by leftAtLoad - said only when that try does not work). The record means that SESSION, not
  // its account (review R2-F2): a try goes only while the browser's session of that kind is still it - after a
  // newer sign-in (the server then ends the older session: sessions.issue) or a sign-out it is not this browser's
  // any more, and a try would sign out THAT session. What still stands: another tab of this browser knows nothing
  // of it (sessionStorage is the tab's; the session's cookie is the browser's), and the server ends it by itself at
  // its idle end.
  const LEFT_IN={
    admin:'A sign-in you left went through, and signing it out again did not work: this browser is signed in to '
      +'it. Choose "I\'m an administrator" and sign out there.',
    employee:'A sign-in you left went through, and signing it out again did not work: this browser is signed in '
      +'to it. Choose "I\'m an employee" and sign out there.',
  };
  // the last try: just past the idle end - 30 minutes after the session's last request (the portal's
  // sessions.IDLE: a session ends at most a minute sooner, never later), counted from the try before it (R2-Q1)
  const LEFT_IDLE_MS=30*60000;
  const LEFT_AGAIN_MS=[10000, 60000, 300000, LEFT_IDLE_MS+60000];
  const LEFT_KEY='portal_left_signed_in';
  // kind -> {as: the account, session: what tells its session apart, tries: later tries made, timer,
  //          said: the line says it}
  const leftIn={};
  // What tells the session apart without keeping its secret (R2-F2): a SHA-256 of its CSRF cookie's value as the
  // late yes set it - in memory and in the marker, never the value. That value is the server's HMAC of the
  // session's id (security.csrf_value): one per session, the same in each of its answers.
  const leftSession=(kind)=>sha256(cookie(kind==='admin'?'portal_admin_csrf':'portal_csrf'));
  const SESSION_TAG=/^[0-9a-f]{64}$/;
  // SHA-256 (FIPS 180-4) of a text's UTF-8 bytes, in hex - only to tell sessions apart. Here, and not crypto.subtle:
  // that one answers later, and only in a secure context. A page test checks it against node:crypto.
  const SHA_K=[
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
  function sha256(text){
    const bytes=new TextEncoder().encode(text), size=((bytes.length+72)>>6)<<6;
    const m=new Uint8Array(size), dv=new DataView(m.buffer), w=new Uint32Array(64);
    m.set(bytes); m[bytes.length]=0x80;
    dv.setUint32(size-8, Math.floor(bytes.length/0x20000000)); dv.setUint32(size-4, (bytes.length*8)>>>0);
    const h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
    const rot=(x, r)=>(x>>>r)|(x<<(32-r));
    for(let o=0; o<size; o+=64){
      for(let i=0; i<16; i+=1) w[i]=dv.getUint32(o+i*4);
      for(let i=16; i<64; i+=1){
        const x=w[i-15], y=w[i-2];
        w[i]=(w[i-16]+(rot(x,7)^rot(x,18)^(x>>>3))+w[i-7]+(rot(y,17)^rot(y,19)^(y>>>10)))>>>0;
      }
      let [a,b,c,d,e,f,g,k]=h;
      for(let i=0; i<64; i+=1){
        const t1=(k+(rot(e,6)^rot(e,11)^rot(e,25))+((e&f)^(~e&g))+SHA_K[i]+w[i])>>>0;
        const t2=((rot(a,2)^rot(a,13)^rot(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
        k=g; g=f; f=e; e=(d+t1)>>>0; d=c; c=b; b=a; a=(t1+t2)>>>0;
      }
      [a,b,c,d,e,f,g,k].forEach((x, i)=>{ h[i]=(h[i]+x)>>>0; });
    }
    return h.map((x)=>x.toString(16).padStart(8,'0')).join('');
  }
  function leftKept(){
    const kept={}; for(const k of Object.keys(leftIn)) kept[k]={as:leftIn[k].as, session:leftIn[k].session};
    try{
      if(Object.keys(kept).length) sessionStorage.setItem(LEFT_KEY, JSON.stringify(kept));
      else sessionStorage.removeItem(LEFT_KEY);
    }catch(e){ /* storage blocked: the next load cannot try it first - the line still says it */ }
  }
  function leftLine(){
    const p=$('left-in'); if(!p) return;
    const text=['admin','employee'].filter((k)=>leftIn[k] && leftIn[k].said).map((k)=>LEFT_IN[k]).join(' ');
    if(p.textContent!==text) p.textContent=text;
  }
  // `value`: that session's CSRF value, read when the late yes came (before its quiet sign-out was sent). `codes`: the
  // yes of a set-up a page covered for good had left, its recovery codes never shown (Emp.unwanted): while it stands,
  // the cover says this browser is still signed in to it (N2419); with no session of it here, the codes' sentence alone
  function leftSignedIn(kind, as, value, codes=false){
    if(!value){ if(codes) codesNeverShown(); return; }   // no such cookie: this browser holds no session of it
    if(leftIn[kind]) clearTimeout(leftIn[kind].timer);
    leftIn[kind]={as, session:sha256(value), tries:0, timer:null, said:true, codes};
    leftKept(); leftLine(); leftLater(kind);
    if(codes) codesNeverShown(true);
  }
  function leftLater(kind){
    const l=leftIn[kind], ms=l ? LEFT_AGAIN_MS[l.tries] : undefined;
    if(ms===undefined) return;
    l.timer=setTimeout(async ()=>{
      l.tries+=1;
      if(!await signOutLeft(kind) && leftIn[kind]===l) leftLater(kind);
    }, ms);
  }
  // true: no session of it stands in this browser any more - signed out; this browser is another account's now
  // (409); or its session of that kind is not the one left (R2-F2) - then nothing is sent
  async function signOutLeft(kind){
    const l=leftIn[kind]; if(!l) return true;
    if(leftSession(kind)!==l.session){ leftOver(kind); return true; }
    try{ await api(kind==='admin'?'/api/portal/admin/auth/logout':'/api/portal/auth/logout',{method:'POST', quiet:true, as:l.as}); }
    catch(e){ if(e.status!==409) return false; }
    leftOver(kind); return true;
  }
  function leftOver(kind){
    const l=leftIn[kind]; if(!l) return;
    clearTimeout(l.timer); delete leftIn[kind];
    leftKept(); leftLine();
    // a set-up's (N2419): this browser is not signed in to it any more - a later try signed it out, a newer sign-in
    // took its place, or it was signed out elsewhere. The cover that says it still is (only that one: a cover gone and
    // a later cover never hear of it) now says the codes' sentence alone, once
    if(l.codes && leftCodes==='in') codesNeverShown();
  }
  function leftAtLoad(){
    let kept=null;
    try{ kept=JSON.parse(sessionStorage.getItem(LEFT_KEY)||'null'); }catch(e){ kept=null; }
    if(!kept || typeof kept!=='object') return;
    for(const kind of ['admin','employee']){
      const k=kept[kind];
      if(k && typeof k==='object' && typeof k.as==='string' && k.as && typeof k.session==='string'
         && SESSION_TAG.test(k.session)) leftIn[kind]={as:k.as, session:k.session, tries:0, timer:null, said:false};
    }
    leftKept();                            // another shape (one written before R2-F2 too) is not kept
    // tried first: the line says it only when that try does not work (review R2-F4)
    for(const kind of Object.keys(leftIn)){
      const l=leftIn[kind];
      signOutLeft(kind).then((done)=>{ if(!done && leftIn[kind]===l){ l.said=true; leftLine(); leftLater(kind); } });
    }
  }

  // A link page takes the tab over (#link=... - an activation, a confirmation, a reset; 7b re-review O1,
  // FX100 - N629): the account the tab showed is left completely, its sign-in kept in the browser - its
  // watch stops ("Still there?" with it), a question for its code, its dialogs and the outside line go, and
  // an answer for it still on its way lands nowhere (the epoch moves; Adm's counter too - Emp's moves in
  // linkPage, FX65): an end heard for it never replaces the link's form. The header names no one - the
  // link's form is no page of that account (its "Save my password" signs out the employee session here).
  function linkTakesOver(){
    entered+=1;                            // a choice's check still on its way: its answer is not the link's (16 b)
    fresh=true;                            // its own page may show a page left for good (the cover, S58-2)
    stopWatch(); endPause(); closeDialogs(); toastsGo();
    state.empUser=null; state.admin=null;
    Adm.forget();
  }

  // --- "Still there?" (WCAG 2.2.1): two minutes before the idle end --------------
  // Asking "am I still signed in?" never counts as activity, and the lesson
  // heartbeat does not either; the times are the server's (its clock may differ).
  const WARN_MS=2*60*1000;
  // One watch, one chain of polls (review C8): a single timer, and every
  // answer numbered - one from before a later poll or "Stay" is old, ignored.
  let watch=null, lastFocus=null;
  function startWatch(mode){ stopWatch(); watch={mode, timer:null, asked:0}; poll(); }
  function stopWatch(){ if(watch&&watch.timer) clearTimeout(watch.timer); watch=null; closeStill(); }
  function later(w, ms){ clearTimeout(w.timer); w.timer=setTimeout(poll, ms); }
  const sessionPath=(mode)=>mode==='admin'?'/api/portal/admin/auth/session':'/api/portal/auth/session';
  // A page covered (G1 - the cover, below): the cover's number as the question is SENT (the review's change 2) - only
  // the server's own yes (change 3: of its shape - any other 200 is no answer) to a question carrying the number of
  // now shows the page again; no usable answer is said on the cover (R6)
  async function poll(){
    const w=watch; if(!w) return;
    const asked=++w.asked, no=awayNo;
    // a covered page's question with no answer for 10 seconds: the cover says so, with "Try again" (N2403) - it only
    // says: the question stays on its way, its 200 still shows the page; "Try again" asks a new one. Nothing while the
    // code question waits (N2413 - the reviews' F59r-2): the server has answered - it asks for the code; the question
    // that goes when it is over has 10 seconds of its own (pauseOver asks a new one)
    clearTimeout(awayWait);
    if(away) awayWait=setTimeout(()=>{ if(away && no===awayNo && !pause) awayFailed(AWAY_NO_ANSWER); }, AWAY_WAIT_MS);
    let s;
    try{
      s=await api(sessionPath(w.mode),{quiet:true});
      if(!sessionShaped(s)) throw new Error(UNREADABLE);
    }
    catch(e){
      if(watch!==w || asked!==w.asked) return;
      clearTimeout(awayWait);
      // Block refused this network (Phase 7b, N192): no end - the watch goes by
      // its last answer (its ends, "Still there?") and asks again
      if(e.status===401 && e.code===OUTSIDE_COUNTRY){
        awayFailed(e.message);
        if(w.offset===undefined) later(w, 30000); else timed(w);
        return;
      }
      if(e.status===401){ ended(w.mode,{detail:e.message, code:e.code||'signed_out', where:e.where}); return; }
      if(e.status===409){ otherAccount(w.mode); return; }
      awayFailed(AWAY_NO_ANSWER);
      later(w, 30000); return;                         // no answer now: ask again soon
    }
    if(watch!==w || asked!==w.asked) return;
    clearTimeout(awayWait);
    if(no===awayNo) uncover(true);
    heard(w, s);
  }
  // A tab restored from the back-forward cache, or shown again, asks about its sign-in at once (RS5 - the console's
  // session watch asks when it is shown): by its timer alone, a sign-in ended meanwhile left its pages on the screen
  // for up to a minute for whoever pressed Back. A restore may bring both events: the later answer is the one heard.
  // While the code question waits, shownAgain asks its paused read again instead - nothing more is sent. (No
  // sign-in watched: poll asks nothing.) A restore is covered first: the cover, below.
  function askNow(){ if(!pause) poll(); }
  document.addEventListener('visibilitychange', ()=>{ if(document.visibilityState==='visible') awayStill(); });

  // --- the cover (Phase 8, Gate 2's G1 - the user's choice of 6 Dec: the manager's N2300-N2305 and N2308, with the
  // security review of that plan, its changes 1-3, 6-10 and 13) --------------------------------------------------
  // A browser gives a page back from its back-forward cache - Back or Forward after another site - as it was, scripts
  // and data, without asking the server: an account's pages were shown on the browser's word alone (the sixth look saw
  // it with the server stopped). Now at EVERY pagehide while a sign-in is watched (an employee's or an administrator's
  // pages - nothing else runs the watch), the handler itself puts data-away on <html> - no await, no timer, no request
  // before it - and the page's own sheet hides everything but the cover and the code to go on: the page enters the
  // cache covered. Back with `persisted`, it is covered again (a page whose pagehide did not run), the return numbered
  // and the sign-in asked at once; only the server's own 200 to a question asked since the cover was last set shows the
  // page again (poll), the focus where it was. An end, another account, a sign-out, a link: their own screen replaces
  // the account's pages, then the cover goes. No answer, or Block's refusal: the cover stays and says so, with "Try
  // again". The code to go on alone shows above it - it holds nothing of the account and is the only way to the 200.
  // The cover hides; it does not erase (the cached page keeps its data). Nothing new on the server, and no unload
  // listener (it would keep the page out of the cache).
  const AWAY_H='Checking your sign-in', AWAY_AGAIN='Try again';
  const AWAY_ASKING='This page is hidden until the server confirms that you are still signed in.';
  const AWAY_NO_ANSWER='The server did not answer, so your sign-in could not be checked. This page stays hidden until '
    +'it is.';
  const AWAY_ASK_MS=500;               // a pagehide that led nowhere (N2308): a page still running asks after this
  // A screen of a sign-in not finished, or a link's page, with a value shown once on it (G1b - N2306: the set-up's key,
  // a link's token and the passwords typed there): no session can confirm it, so once covered it is never shown again -
  // also after a pagehide that led nowhere. Its cover says so, and Start again starts afresh
  const LEFT_H='This page was left', LEFT_AGAIN='Start again';
  const LEFT_SAID='It is not shown again after you have left it. Start again to go on.';
  // ... by the kind of page left (N2402 - the review's F58r-8): a link's page goes on from the e-mail's link, not from
  // Start again (it leads to the start page)
  const LEFT_LINK='It is not shown again after you have left it. To go on, open the link in your e-mail again.';
  const LEFT_CHECKING='Checking your sign-in...';     // Start again's question on its way (F58r-5 - resume's own words)
  // ... a set-up whose yes came after its page was covered for good and was signed out (S58-2): the account HAS two-step
  // sign-in now, with recovery codes nobody saw - the cover says so (N2412 - the security review's S59-2)
  const LEFT_CODES='It is not shown again after you have left it. Two-step sign-in was set up, but its recovery codes '
    +'were never shown: sign in again and make new ones on the Two-step sign-in page.';
  // ... and while that quiet sign-out has not worked - refused or not answered, tried again (leftSignedIn): this browser
  // is still signed in to the account. The page's own line (#left-in) says so, hidden under the cover - the cover says
  // it too (N2419 - the security review's S59b-3, the fronts' F59b-4), until a later try works: then LEFT_CODES
  const LEFT_CODES_IN='It is not shown again after you have left it. Two-step sign-in was set up, but its recovery '
    +'codes were never shown, and signing it out again did not work: this browser is still signed in to that account. '
    +'Sign in again, make new ones on the Two-step sign-in page, then sign out.';
  const AWAY_WAIT_MS=10000;            // a question of the cover not answered in this time: the cover says so
  // away: covered; awayNo: the cover's number, moved each time it is set (change 2); awayFrom: the focus when it was
  // set, read before the page is hidden (a hidden element loses it); restacking: the code question moved above it
  let away=false, awayNo=0, awayFrom=null, awayTimer=null, awayLater=null, restacking=false, awayLeft=false;
  // fresh: a fresh start since the cover was last set - "Start again", or a link pasted (its own page in the place of
  // the one left): only ITS screens show a page left for good again (the security review's S58-2); a new cover ends it.
  // startTimer: Start again's question on its way - until its screen shows the page, or for 10 s at most (F58r-5).
  // awayLine: the first line put where a value shown once was, at a return (Emp.dropOnce - F58r-1). leftKind: the kind
  // of the page covered for good ('link', 'set-up' - Emp.onceUnfinished), for its sentence. awayWait: the 10 seconds of
  // a covered page's session question (poll - N2403), cleared when it is answered, when the cover goes or is set again
  // leftCodes: the cover for good now speaks of a set-up's codes never shown (N2412) - 'in' while this browser is still
  // signed in to it (its sign-out has not worked - N2419), 'out' when it is not - until the cover goes ('')
  let fresh=false, startTimer=null, awayLine=null, leftKind='', awayWait=null, leftCodes='';
  const leftSaid=()=>leftCodes==='in' ? LEFT_CODES_IN : leftCodes ? LEFT_CODES
    : leftKind==='link' ? LEFT_LINK : LEFT_SAID;
  // The server's own answer to "am I signed in?" (change 3): its three times, each a date. Any other 200 - a proxy's
  // sign-in page a redirect led to (api() reads a body that is no JSON as {detail}) - is no answer: nothing to show the
  // page on, and heard() could compute nothing from it - it asked again at once, in a loop
  const sessionShaped=(s)=>!!s && typeof s==='object'
    && ['now','idle_until','signed_in_until'].every((k)=>typeof s[k]==='string' && !isNaN(Date.parse(s[k])));
  // Set in the pagehide and pageshow handlers themselves (R1, R2): the focus read first, then the attribute - nothing
  // said. No sign-in watched: nothing to hide (false)
  // ... and a screen of a sign-in not finished, or a link's page (G1b): covered for good (awayLeft) - its cover's words
  // set while it is not drawn yet, so the page is cached with them and nothing is said. Covered for good, it is LEFT
  // for its answers too (S58-2): Emp.leftAway - an answer on its way for its sign-in or its link draws nothing
  function coverNow(){
    const left=!watch && Emp.onceUnfinished();
    if(!watch && !left && !away) return false;
    if(left) leftKind=left;
    if(!away){
      awayFrom=document.activeElement;
      if(left){ awayText(true, true); $('away-p').textContent=leftSaid(); }
    }
    away=true; awayNo+=1; fresh=false; clearTimeout(startTimer); startTimer=null; clearTimeout(awayWait);
    if(left) awayLeft=true;
    document.documentElement.setAttribute('data-away','');
    if(awayLeft) Emp.leftAway();
    return true;
  }
  // Every pagehide, whatever `persisted` says. A page still running after it (the pagehide led nowhere - N2308) asks in
  // a moment - only asks: a frozen page's timer does not fire, and pageshow clears it.
  // The cover takes the focus as it is set (N2416 - the eighth look's B8-LN-1: at a return a screen reader met the
  // hidden page's focused control before the cover; the plan review's change 8, "nothing moved at pagehide", withdrawn
  // for this): raised here, its heading focused - the code question keeps it when it shows above and holds it. The place
  // the focus had is read first (coverNow) and given back at the uncover; a pagehide that led nowhere needs no later move
  window.addEventListener('pagehide', ()=>{
    if(!coverNow()) return;
    raise();
    clearTimeout(awayTimer); awayTimer=setTimeout(()=>{ if(away) awayStill(); }, AWAY_ASK_MS);
  });
  // ... and when the tab is shown again: a covered page asks - only asks; one left for good says so (G1b)
  function awayStill(){ if(away && awayLeft) leftShown(); else askNow(); }
  // Back: what was shown once goes first - at the return, in the handler, whatever the server answers (G1b - N2310:
  // not at pagehide, which may have led nowhere)
  window.addEventListener('pageshow', (ev)=>{
    if(!ev.persisted) return;
    clearTimeout(awayTimer);
    if(!coverNow()) return;
    awayLine=Emp.dropOnce() || awayLine;
    if(awayLeft){ leftShown(); return; }
    awayWords(AWAY_ASKING, false);
    raise();
    askNow();
  });
  function leftShown(){ awayWords(leftSaid(), true, true); raise(); }
  // Emp.unwanted: the yes of the set-up this cover left was heard, and this browser is not signed in to it (signed out
  // quietly, or a newer sign-in took its place): its sentence now, said once on the cover's own line - heading, button
  // and focus unchanged; while Start again's question is on its way, said when its words come back (N2412).
  // `stillIn`: its sign-out did not work - this browser is still signed in to it (leftSignedIn - N2419); when a later
  // try works, leftOver says the sentence without it, once
  function codesNeverShown(stillIn=false){
    if(!away || !awayLeft) return;
    leftCodes=stillIn ? 'in' : 'out';
    if(startTimer===null) awayWords(leftSaid(), true, true);
  }
  // The cover in the top layer, above every modal dialog open (change 7: each makes all outside it inert - the cover's
  // heading and "Try again" too); the code to go on above the cover (R5), opened again after it - its own close
  // handler held off meanwhile. The focus there (change 8)
  function raise(){
    const d=$('away'), code=$('confirm-dlg');
    if(!d.open){
      d.showModal();
      if(code && code.open){ restacking=true; try{ code.close(); }finally{ restacking=false; } modal(code); }
    }
    awayFocus();
  }
  // ... the code question's field when that question shows (unless the focus is in it already), else the heading -
  // unless the focus is on the cover already, on what it shows (N2410: only a focus neither in the cover nor in the code
  // question is moved - a hidden "Try again" counts as neither: the browser takes the focus off it)
  function awayFocus(){
    const code=$('confirm-dlg'), at=document.activeElement, again=$('awayAgain');
    if(code && code.open){ if(!code.contains(at)) $('cc').focus(); return; }
    if(at===$('away-h') || (at===again && !again.classList.contains('hidden'))) return;
    $('away-h').focus();
  }
  // The cover's sentence, heard: its own polite live region (no status line - say() never writes there), emptied and
  // set a moment later, as say() does. `again`: "Try again" shown
  function awayWords(text, again, left=false){
    awayText(left, again);
    clearTimeout(awayLater); $('away-p').textContent='';
    awayLater=setTimeout(()=>{ $('away-p').textContent=text; }, 100);
  }
  // ... its heading and its button: the cover's own (checking), or a page's left for good (G1b). Written only when they
  // change (N2417 - each heard once): the same words written again are a name change of the focused heading, which a
  // screen reader says again. (The dialog is named by the product's line above the heading - index.html - so the
  // dialog and its focused heading do not both say the heading's words.)
  function awayText(left, again){
    put($('away-h'), left ? LEFT_H : AWAY_H);
    put($('awayAgain'), left ? LEFT_AGAIN : AWAY_AGAIN);
    $('awayAgain').classList.toggle('hidden', !again);
  }
  function put(el, text){ if(el.textContent!==text) el.textContent=text; }
  // No usable answer (R6): the cover stays and says why, with "Try again" - said once, not again at each question.
  // Nothing while the code question shows, whatever the reason (N2413 - the fronts' F59b-3): the server has answered
  // with that question, and the watch's own timer may still ask meanwhile - the failure of a question sent then (503,
  // no answer, Block's refusal) is no news under it; when it is over, pauseOver says the checking words and asks again
  function awayFailed(text){
    if(!away || pause || ($('away-p').textContent===text && !$('awayAgain').classList.contains('hidden'))) return;
    raise();
    awayWords(text, true);
  }
  // "Try again": asked at once - the button goes meanwhile, the focus to the heading (never the page body). No sign-in
  // left to ask about (a link pasted, its check not answered): the start page - what a fresh load shows here (the
  // review's change 10; the page never reloads itself - review C6)
  function awayAgain(){
    if(!away) return;
    if(awayLeft){ startAgain(); return; }
    if(!watch){ landing(); return; }
    $('away-h').focus();
    awayWords(AWAY_ASKING, false);
    askNow();
  }
  // Start again (G1b): what is left of that page goes first, under the cover (after a pagehide that led nowhere it is
  // still there), then what a fresh load does: a sign-in in the middle is taken up where it is - the set-up with the
  // key the server keeps for it -, else the start page. The cover goes only once one of THOSE screens is drawn in its
  // place (landing; the sign-in's screens - Emp), never before (the manager's rule for G1b, F58-2).
  // While the server is asked, the cover says so as "Try again" does (F58r-5): the heading takes the focus, the button
  // goes, its own line says "Checking your sign-in..." - a press meanwhile does nothing. No answer within 10 seconds:
  // the page's words and Start again are back (never no button); pressed then, the first question is left - its answer
  // draws nothing (Emp.leftAway)
  function startAgain(){
    if(startTimer!==null) return;
    fresh=true;
    Emp.dropOnce();
    if(!Emp.unfinished()){ landing(); return; }
    Emp.leftAway();
    $('away-h').focus();
    awayWords(LEFT_CHECKING, false, true);
    startTimer=setTimeout(()=>{ startTimer=null; if(away && awayLeft) leftShown(); }, AWAY_WAIT_MS);
    Emp.resume();
  }
  // The cover goes: the server's yes (`back` - the focus where it was: an element still in the page and not in a
  // closed dialog, else where a lost focus goes), or a screen drawn in the account's place, which takes the focus
  // itself (R4, change 10). Its words back to index.html's, unheard - it is hidden by then.
  // A page left for good (G1b) goes only for a screen of a fresh start - Start again's own, or a link pasted in its
  // place: never for the server's yes, nor for a screen that an answer on its way draws (S58-2)
  function uncover(back){
    if(!away) return;
    if(awayLeft && (back || !fresh)) return;
    // ... and the server's yes only while the page is shown (N2405 - the review's S58-3): a page hidden - on its way into
    // the cache, still running (N2308's question) - stays covered; shown again it asks (visibilitychange), and that 200
    // shows it
    if(back && document.visibilityState!=='visible') return;
    away=false; awayLeft=false; leftCodes=''; fresh=false; clearTimeout(awayTimer); clearTimeout(awayLater);
    clearTimeout(startTimer); startTimer=null; clearTimeout(awayWait);
    document.documentElement.removeAttribute('data-away');
    const d=$('away'); if(d.open) d.close();
    $('away-h').textContent=AWAY_H; $('away-p').textContent=AWAY_ASKING;
    $('awayAgain').textContent=AWAY_AGAIN; $('awayAgain').classList.add('hidden');
    const to=awayFrom, line=awayLine; awayFrom=null; awayLine=null;
    if(!back) return;
    // a value shown once dropped at this return: the line in its place takes the focus, WHATEVER had it - scrolled into
    // view, heard (F58r-1, N2407: each screen puts its own focus outside what it drops - its heading, "I have saved
    // them", the new app's form - so "back where it was" left the line unheard); the open phone drawer keeps the focus
    // (the page behind is inert). No line: back where it was, else where a lost focus goes
    if(line && line.isConnected && !drawerOpen()) line.focus(); else awayBack(to);
  }
  function awayBack(to){
    const box=to && to.closest ? to.closest('dialog') : null;
    if(to && to!==document.body && to.isConnected && !(box && !box.open)) to.focus({preventScroll:true});
    if(to && to!==document.body && document.activeElement===to) return;
    regain();
  }
  // While covered, keys reach only the cover and the code to go on (change 6): a hidden dialog's Escape and Tab, F8,
  // the drawer's Escape - no handler of the page hears them. Their default is cancelled only where it could press, type
  // into or change something hidden - an element of the page that kept the focus, never the body or <html>: with the
  // focus there F5 and Ctrl+R reload (N2404 - the review's F58r-4). Tab alone does its own everywhere: the browser moves
  // the focus into what is shown
  function awayKey(ev){
    if(!away) return;
    const t=ev.target, code=$('confirm-dlg');
    if(t instanceof Node && ($('away').contains(t) || (code && code.open && code.contains(t)))) return;
    ev.stopImmediatePropagation();
    if(ev.key!=='Tab' && t instanceof Element && t!==document.body && t!==document.documentElement) ev.preventDefault();
  }
  for(const type of ['keydown','keyup','keypress']) window.addEventListener(type, awayKey, true);
  // The cover's own controls - index.html's, bound once at load (bindShell): Escape does nothing; closed from outside
  // while covered (a close request the page could not hold - FX20), it is back at once
  function bindCover(){
    const d=$('away');
    d.addEventListener('cancel', (ev)=>{ ev.preventDefault(); });
    d.addEventListener('keydown', escapeKey(()=>{}));
    d.addEventListener('close', ()=>{ if(away && !d.open) raise(); });
    $('awayAgain').addEventListener('click', awayAgain);
  }
  // The server's word on the session (a poll's or a keepalive's answer): its
  // ends by the server's clock, and whether "Still there?" is asked.
  function heard(w, s){
    w.offset=Date.parse(s.now) - Date.now();
    w.idleUntil=Date.parse(s.idle_until); w.until=Date.parse(s.signed_in_until);
    state.until=s.signed_in_until; setChrome();
    timed(w);
  }
  function timed(w){
    const left=Math.min(w.idleUntil, w.until) - (Date.now()+w.offset);
    if(left<=WARN_MS){
      // the 8-hour end, once the user was told, is not asked again (review A2)
      if(w.idleUntil<=w.until || w.told!==w.until) openStill(w);
      later(w, Math.max(1000, Math.min(30000, left)));
    }
    else {
      // closed by an answer, not by the user: say why (review C1)
      if(($('still')||{}).open){ closeStill(); say('You are still signed in - the portal was used in another tab.'); }
      later(w, Math.min(60000, left-WARN_MS));
    }
  }
  function stillDialog(){
    let d=$('still');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='still'; d.className='card';
    d.setAttribute('role','alertdialog');
    d.setAttribute('aria-labelledby','still-h');
    d.setAttribute('aria-describedby','still-p');
    d.innerHTML=`<h2 id="still-h">Still there?</h2><p id="still-p"></p>
      <p class="small" id="still-err" role="alert"></p>
      <div class="row"><button type="button" class="primary" id="still-stay" data-n="${NONCE}" data-act="App.stay">Stay signed in</button>
      <button type="button" class="primary" id="still-ok" data-n="${NONCE}" data-act="App.keepWorking">Keep working</button>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="App.logout">Sign out</button></div>`;
    // Escape = the first choice: stay signed in - or, at the 8-hour end that
    // nothing extends, keep working
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); if(d.dataset.end==='idle') stay(); else keepWorking(); });
    document.body.appendChild(d);
    return d;
  }
  // The idle end first: "Still there?" - staying extends it. The 8-hour end
  // first: it only tells (nothing extends it), and the first, focused choice
  // keeps the user working - never "Sign out" (review A2).
  // Not while the page is covered (G1's change 7): it opens once the server's yes has shown the page again (poll)
  function openStill(w){
    if(away) return;
    const d=stillDialog();
    const idleFirst=w.idleUntil<=w.until, was=d.dataset.end;
    d.dataset.end = idleFirst ? 'idle' : 'absolute';
    $('still-h').textContent = idleFirst ? 'Still there?' : 'Your sign-in ends at '+clock(w.until-w.offset);
    $('still-p').textContent = idleFirst
      ? 'You have not used the portal for a while. You will be signed out at '+clock(w.idleUntil-w.offset)+' unless you stay.'
      : 'A sign-in lasts at most 8 hours and cannot be extended. Save your work - then sign in again to go on.';
    $('still-stay').classList.toggle('hidden', !idleFirst);
    $('still-ok').classList.toggle('hidden', idleFirst);
    if(!d.open){
      clearTimeout(errLater); $('still-err').textContent='';     // a problem from last time is over
      lastFocus=document.activeElement; modal(d); $(idleFirst?'still-stay':'still-ok').focus();
    }
    // the other case now (another tab's activity): its first choice, not a hidden button (C1)
    else if(was!==d.dataset.end){ $(idleFirst?'still-stay':'still-ok').focus(); }
  }
  // A choice in "Still there?" that fails is said INSIDE the dialog while it
  // is open: the page behind a modal is inert, its live regions are not read
  // (review B1). Like say(): emptied first, the text a moment later.
  let errLater=null;
  function problem(text){
    const d=$('still');
    if(!(d&&d.open)){ say(text,'alert'); return; }
    const p=$('still-err');
    p.classList.remove('sr-only');        // a field's refusal heard here before is not this (A3 / A5)
    clearTimeout(errLater); p.textContent='';
    errLater=setTimeout(()=>{ p.textContent=text; },100);
  }
  // Told about the 8-hour end: the dialog goes and does not come back (no
  // keepalive - it could not move that end).
  function keepWorking(){
    if(watch) watch.told=watch.until;
    closeStill();
  }
  // ... on a page covered (G1), nothing of the page takes the focus: where the cover gives it back is where this would
  function closeStill(){
    const d=$('still');
    if(!(d&&d.open)) return;
    d.close();
    if(away){ if(awayFrom && d.contains(awayFrom)) awayFrom=lastFocus; }
    else if(lastFocus&&lastFocus.focus) lastFocus.focus();
  }
  // One "Stay" at a time (Escape is no busy button), and its answer only for
  // the watch that asked: signed out meanwhile, it says nothing (review C8).
  async function stay(){
    const w=watch; if(!w || w.staying) return;
    w.staying=true;
    let s;
    try{
      s=await api(w.mode==='admin'?'/api/portal/admin/auth/session/keepalive':'/api/portal/auth/session/keepalive',
                  {method:'POST', quiet:true});
      if(!sessionShaped(s)) throw new Error(UNREADABLE);      // not the server's own answer: none (G1's change 3)
    }catch(e){
      w.staying=false;
      if(watch!==w) return;
      if(e.status===401 && e.code!==OUTSIDE_COUNTRY){
        ended(w.mode,{detail:e.message, code:e.code||'signed_out', where:e.where}); return;
      }
      if(e.status===409){ otherAccount(w.mode); return; }
      // an Escape the browser did not hold closed the dialog: back, to say it -
      // unless an answer meanwhile closed it (another tab: nothing to stay for; RR-1)
      if(!$('still').open){
        if(Math.min(w.idleUntil, w.until) - (Date.now()+w.offset) > WARN_MS) return;
        openStill(w);
      }
      if($('still').dataset.end!=='idle') return;     // the 8-hour notice: Stay is no choice there
      // Block refused this network (Phase 7b, N192): no end - its sentence as it is (from a
      // trusted network Stay works)
      problem(e.code===OUTSIDE_COUNTRY ? e.message
        : (e.status ? e.message : 'The portal did not answer.')+' Choose "Stay signed in" again.');
      return;
    }
    w.staying=false;
    if(watch!==w) return;
    ++w.asked;                            // a poll on its way asked before this
    closeStill(); say('You are still signed in.');
    heard(w, s);
    // answered on a page covered meanwhile (G1): sent before the page was left, it shows nothing - and the question of
    // the return is one it dropped (++asked): asked again at once (the review's change 2)
    if(away) askNow();
  }

  function landing(){
    // the start page holds no sign-in: one still on its way is left there (Phase 7b, F1 point 1 - N651, FX131's
    // rule N641) - the employee's run dropped, the administrator's counter moved: a late yes is signed out at once,
    // quietly, as that administrator (Adm.unwanted) or not taken (the employee's password step signs nobody in),
    // a late refusal is not said - nothing of it is drawn over this page (after Sign out, at load: none on its way).
    // Nor an address typed on the employee's card: the next "I'm an employee" - maybe the next person - finds the
    // field empty (N1822)
    Emp.drop(); Emp.unfill(); Adm.forget();
    entered+=1;                            // a choice's check still on its way: its answer is not this page's (16 b)
    state.mode=null; setChrome(); say(''); title('');
    // each choice is named by everything it shows - its title, then the line under it - as a button is by its words
    // (the fifth browser look's B5-5, WCAG 2.5.3: named by the title alone, the line as its description, a speech
    // user saying a word of the line was not understood); the spans keep their ids (N1962)
    view().innerHTML = `
      <div class="card start-card">
      <h1 class="center choose-heading">How would you like to continue?</h1>
      <div class="choose">
        <button type="button" class="card" data-n="${NONCE}" data-act="App.enter" data-args='["employee"]'>
          <span class="choose-title" id="choose-emp-t">I'm an employee</span>
          <span class="muted" id="choose-emp-d">Do your training, take exams, and acknowledge policies.</span>
        </button>
        <button type="button" class="card" data-n="${NONCE}" data-act="App.enter" data-args='["admin"]'>
          <span class="choose-title" id="choose-adm-t">I'm an administrator</span>
          <span class="muted" id="choose-adm-d">Manage training, policies, results and escalations.</span>
        </button>
      </div>
      </div>`;
    uncover(false);                   // a page covered (G1's R4): the code question's Sign out - only now
    // the focus never falls to the page body: after Sign out, "Back to the
    // start page" or at load it is on this heading (re-review A2)
    focusHeading();
  }

  // Signed in already? The server says (the cookie is not readable here).
  // The latest choice is the one answered (item 16 (b)): "I'm an employee" then "I'm an administrator" (the start
  // page's other card is no busy button) while the first check is on its way - the first answer, coming last, drew
  // its card or its pages over the later choice. `entered` counts the choices; the start page and a link page move
  // it too (landing, linkTakesOver): an earlier choice's answer draws, says and takes nothing.
  // `other`: "Continue as that account", pressed on a tab that showed somebody else. That account's sign-in may have
  // ended meanwhile; why, when and from where it signed in again is for its own tab (the final security review,
  // po-auth-4): the form, one sentence, and its cookies left for that tab to hear the rest
  const ENDED_THERE="That account's sign-in in this browser has ended. Sign in to go on.";
  let entered=0;
  async function enter(mode, other=false){
    const n=++entered, latest=()=>n===entered;
    toastsGo();                            // the tab moves on: what was said once an account had left goes (N1805)
    // a sign-in this tab left whose sign-out did not work (N654): tried once more first - signed out (or not this
    // browser's any more): the sign-in form below, as if nothing was left; still not: that session's pages, as any
    // signed-in session's (the line has told about it). Its record goes then, or when the check finds that session
    // ended - when nothing could be checked, it stays: the line, the marker, the tries (review R2-F3)
    if(leftIn[mode]) await signOutLeft(mode);
    if(!latest()) return;
    state.mode=mode; setChrome();
    let s=null, over=false;
    try{
      s=await api(sessionPath(mode),{quiet:true});
      if(!sessionShaped(s)) throw new Error(UNREADABLE);      // not the server's own answer: none (G1's change 3)
    }
    catch(e){
      if(!latest()) return;
      if(e.handled) return;           // asked for the code, then signed out meanwhile: that screen is up
      // Block refuses this network (Phase 7b, N192): no end - it cannot be checked from here
      if(e.status===401 && e.code===OUTSIDE_COUNTRY){ notChecked(mode, e, other); return; }
      over=e.status===401 && !!e.code && e.code!=='signed_out';
      if(over && !other){
        leftOver(mode); ended(mode,{detail:e.message, code:e.code, where:e.where}); return;
      }
      if(e.status!==401){ notChecked(mode, e, other); return; }
    }
    if(!latest()) return;
    if(!s){
      leftOver(mode); if(mode==='employee'){ Emp.signIn(); } else { Adm.authScreen(); }
      if(over) say(ENDED_THERE);
      return;
    }
    bind(mode, s);                         // its pages: the record goes (bind)
    if(mode==='employee'){ Emp.dashboard().then((ok)=>{ if(ok) focusHeading(); }); }
    // (false: the overview's card took the focus itself - or another page was chosen meanwhile, FX132)
    else { const still=Adm.mine(); Adm.home().then((shown)=>{ if(still() && shown!==false) focusHeading(); }); }
  }

  // No usable answer to "am I signed in?" (busy, no answer): neither the
  // sign-in form nor the dashboard - say so, with a way on (review C2).
  function notChecked(mode, e, other){
    const text=e.status ? e.message : 'The portal did not answer.';
    title('Sign-in not checked');
    view().innerHTML = `
      <div class="card auth-card">
        <h1>Your sign-in could not be checked</h1>
        <p>${esc(text)}</p>
        <button type="button" class="primary" data-n="${NONCE}" data-act="App.enter" data-args='["${mode}", ${other}]'>Try again</button>
        <button type="button" class="ghost" data-n="${NONCE}" data-act="App.signInAgain" data-args='["${mode}"]'>Sign in</button>
      </div>`;
    focusHeading(); say(text,'alert');
  }

  function boot(){
    for(const k of LEGACY){ try{ localStorage.removeItem(k); }catch(e){ /* storage blocked */ } }
    leftAtLoad();                          // a sign-in this tab left before the load: its sign-out tried first (N654)
    Emp.givenUpAtLoad();                   // ... and one it gave up, not heard: not taken up, given up again (16 e)
    // a reload in the middle of a sign-in takes it up where it was (Phase 6c)
    if(Emp.takeLink()){ Emp.linkPage(); } else if(Emp.unfinished()){ Emp.resume(); } else { landing(); }
  }

  // --- where a network was (Phase 7b, N195, N205, N339 - the console's N390, N391): the Activity review's
  // entries and the employee's own Security page (N410) say it alike ---------------------------------------
  // The countries' English names by ISO 3166-1 alpha-2 code: the portal's app/countries/names.py,
  // written here by a script - a page test checks they are the same (change it there first).
  const COUNTRY_NAMES={
    AD:"Andorra", AE:"United Arab Emirates", AF:"Afghanistan", AG:"Antigua and Barbuda", AI:"Anguilla",
    AL:"Albania", AM:"Armenia", AO:"Angola", AQ:"Antarctica", AR:"Argentina", AS:"American Samoa", AT:"Austria",
    AU:"Australia", AW:"Aruba", AX:"Åland Islands", AZ:"Azerbaijan", BA:"Bosnia and Herzegovina",
    BB:"Barbados", BD:"Bangladesh", BE:"Belgium", BF:"Burkina Faso", BG:"Bulgaria", BH:"Bahrain", BI:"Burundi",
    BJ:"Benin", BL:"Saint Barthélemy", BM:"Bermuda", BN:"Brunei", BO:"Bolivia",
    BQ:"Bonaire, Sint Eustatius and Saba", BR:"Brazil", BS:"Bahamas", BT:"Bhutan", BV:"Bouvet Island",
    BW:"Botswana", BY:"Belarus", BZ:"Belize", CA:"Canada", CC:"Cocos (Keeling) Islands",
    CD:"Democratic Republic of the Congo", CF:"Central African Republic", CG:"Congo", CH:"Switzerland",
    CI:"Côte d'Ivoire", CK:"Cook Islands", CL:"Chile", CM:"Cameroon", CN:"China", CO:"Colombia",
    CR:"Costa Rica", CU:"Cuba", CV:"Cabo Verde", CW:"Curaçao", CX:"Christmas Island", CY:"Cyprus",
    CZ:"Czechia", DE:"Germany", DJ:"Djibouti", DK:"Denmark", DM:"Dominica", DO:"Dominican Republic", DZ:"Algeria",
    EC:"Ecuador", EE:"Estonia", EG:"Egypt", EH:"Western Sahara", ER:"Eritrea", ES:"Spain", ET:"Ethiopia",
    FI:"Finland", FJ:"Fiji", FK:"Falkland Islands", FM:"Micronesia", FO:"Faroe Islands", FR:"France", GA:"Gabon",
    GB:"United Kingdom", GD:"Grenada", GE:"Georgia", GF:"French Guiana", GG:"Guernsey", GH:"Ghana", GI:"Gibraltar",
    GL:"Greenland", GM:"Gambia", GN:"Guinea", GP:"Guadeloupe", GQ:"Equatorial Guinea", GR:"Greece",
    GS:"South Georgia and the South Sandwich Islands", GT:"Guatemala", GU:"Guam", GW:"Guinea-Bissau", GY:"Guyana",
    HK:"Hong Kong", HM:"Heard Island and McDonald Islands", HN:"Honduras", HR:"Croatia", HT:"Haiti", HU:"Hungary",
    ID:"Indonesia", IE:"Ireland", IL:"Israel", IM:"Isle of Man", IN:"India", IO:"British Indian Ocean Territory",
    IQ:"Iraq", IR:"Iran", IS:"Iceland", IT:"Italy", JE:"Jersey", JM:"Jamaica", JO:"Jordan", JP:"Japan", KE:"Kenya",
    KG:"Kyrgyzstan", KH:"Cambodia", KI:"Kiribati", KM:"Comoros", KN:"Saint Kitts and Nevis", KP:"North Korea",
    KR:"South Korea", KW:"Kuwait", KY:"Cayman Islands", KZ:"Kazakhstan", LA:"Laos", LB:"Lebanon", LC:"Saint Lucia",
    LI:"Liechtenstein", LK:"Sri Lanka", LR:"Liberia", LS:"Lesotho", LT:"Lithuania", LU:"Luxembourg", LV:"Latvia",
    LY:"Libya", MA:"Morocco", MC:"Monaco", MD:"Moldova", ME:"Montenegro", MF:"Saint Martin", MG:"Madagascar",
    MH:"Marshall Islands", MK:"North Macedonia", ML:"Mali", MM:"Myanmar", MN:"Mongolia", MO:"Macao",
    MP:"Northern Mariana Islands", MQ:"Martinique", MR:"Mauritania", MS:"Montserrat", MT:"Malta", MU:"Mauritius",
    MV:"Maldives", MW:"Malawi", MX:"Mexico", MY:"Malaysia", MZ:"Mozambique", NA:"Namibia", NC:"New Caledonia",
    NE:"Niger", NF:"Norfolk Island", NG:"Nigeria", NI:"Nicaragua", NL:"Netherlands", NO:"Norway", NP:"Nepal",
    NR:"Nauru", NU:"Niue", NZ:"New Zealand", OM:"Oman", PA:"Panama", PE:"Peru", PF:"French Polynesia",
    PG:"Papua New Guinea", PH:"Philippines", PK:"Pakistan", PL:"Poland", PM:"Saint Pierre and Miquelon",
    PN:"Pitcairn", PR:"Puerto Rico", PS:"Palestine", PT:"Portugal", PW:"Palau", PY:"Paraguay", QA:"Qatar",
    RE:"Réunion", RO:"Romania", RS:"Serbia", RU:"Russia", RW:"Rwanda", SA:"Saudi Arabia",
    SB:"Solomon Islands", SC:"Seychelles", SD:"Sudan", SE:"Sweden", SG:"Singapore",
    SH:"Saint Helena, Ascension and Tristan da Cunha", SI:"Slovenia", SJ:"Svalbard and Jan Mayen", SK:"Slovakia",
    SL:"Sierra Leone", SM:"San Marino", SN:"Senegal", SO:"Somalia", SR:"Suriname", SS:"South Sudan",
    ST:"São Tomé and Príncipe", SV:"El Salvador", SX:"Sint Maarten", SY:"Syria", SZ:"Eswatini",
    TC:"Turks and Caicos Islands", TD:"Chad", TF:"French Southern Territories", TG:"Togo", TH:"Thailand",
    TJ:"Tajikistan", TK:"Tokelau", TL:"Timor-Leste", TM:"Turkmenistan", TN:"Tunisia", TO:"Tonga",
    TR:"Türkiye", TT:"Trinidad and Tobago", TV:"Tuvalu", TW:"Taiwan", TZ:"Tanzania", UA:"Ukraine",
    UG:"Uganda", UM:"United States Minor Outlying Islands", US:"United States", UY:"Uruguay", UZ:"Uzbekistan",
    VA:"Holy See", VC:"Saint Vincent and the Grenadines", VE:"Venezuela", VG:"British Virgin Islands",
    VI:"United States Virgin Islands", VN:"Viet Nam", VU:"Vanuatu", WF:"Wallis and Futuna", WS:"Samoa", XK:"Kosovo",
    YE:"Yemen", YT:"Mayotte", ZA:"South Africa", ZM:"Zambia", ZW:"Zimbabwe"
  };
  const NO_COUNTRY='none', UNKNOWN_COUNTRY='unknown';
  // A country as the page says it: "France (FR)" - the special codes as the server's name_of says them, the
  // table's OWN names only (a code that is a name every object has is no country), else the code as itself
  // (the re-review's O2, FX79 - the console's N589).
  const SAID_NAMES={private:'a private network', [UNKNOWN_COUNTRY]:'an unknown country'};
  const own=(o, k)=>Object.prototype.hasOwnProperty.call(o, k);
  // A country entry's words by how it came (W1, the manager's N508): `table[kind][how]` - "session" or "late" -
  // else '' (the kind's own words: "sign_in", none, any other kind)
  const howOf=(table, r)=>!!r && own(table, r.kind) && own(table[r.kind], r.how) ? table[r.kind][r.how] : '';
  const countryName=(code)=>own(SAID_NAMES, code) ? SAID_NAMES[code]
    : own(COUNTRY_NAMES, code) ? COUNTRY_NAMES[code]+' ('+code+')' : String(code);
  // Names in a row: "A", "A and B", "A, B and C".
  const countryNames=(names)=>names.length<2 ? names.join('')
    : names.slice(0,-1).join(', ')+' and '+names[names.length-1];
  // The lookup service's answer, when it differs from the registries' - then IPinfo's credit line shows.
  const lookupSaid=(c)=>!!(c && c.lookup) && c.lookup.code!==NO_COUNTRY && c.lookup.code!==(c.files && c.files.code);
  // Where an entry's network was, in words ('' when nothing is known) - the server's place names.
  function whereOf(c){
    if(lookupSaid(c)){
      const placed='the lookup service places it in '+c.lookup.name;
      return c.files ? 'Where: registered in '+c.files.name+'; '+placed+'.' : 'Where: '+placed+'.';
    }
    return c && c.files ? 'Where: '+c.files.name+'.' : '';
  }
  // The countries that were outside the trusted ones at a country entry ('' for any other).
  function outsideOf(c){
    const out=(c && c.outside) || [];
    return out.length ? 'Outside the trusted countries: '+countryNames(out.map((p)=>p.name))+'.' : '';
  }
  // IPinfo's credit line: its free data's licence (CC BY-SA 4.0) REQUIRES it wherever an answer of the
  // lookup service is shown - these words, with a link to its site (N210, the plan's section 8).
  const CREDIT_HTML='<p class="small muted credit">IP address data is powered by <a href="https://ipinfo.io">IPinfo</a></p>';

  return { UNREADABLE, allLists, state, api, only, cookie, fail, failNamed, sayUnder, controlPressed, esc, bandClass, statusClass, toast, untoast, toastLeft, say, pressing, checkFields, title, PRODUCT, focusHeading, focusLost, focusMark, regain, leading, scrollBox, shiftHeadings, view, setChrome, bindShell, bindDrawer, bindWide, wideStops, focusPage, rail, icon, authHead, bind, when, day,
           clock, fieldProblem, refusedAt, refusalText, stoppedText, modal, opener, looksLikeAppCode, codesLeftText, keyHtml, copyKey, codesHtml, copyCodes,
           downloadCodes, saveFile, logout, landing, enter, boot, signInAgain, stay, keepWorking, stopWatch, linkTakesOver, confirmCode, ended,
           uncover, codesNeverShown,
           leftSignedIn, leftOver, sha256,
           escapeKey, COUNTRY_NAMES, NO_COUNTRY, UNKNOWN_COUNTRY, countryName, countryNames, lookupSaid, whereOf,
           outsideOf, CREDIT_HTML, howOf };
})();


