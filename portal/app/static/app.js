/* Awareness & Remediation Portal - single-page app (vanilla JS). */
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

  // The toast is a persistent live region too: it only fades (display:none would
  // take it out of the accessibility tree) and, like say(), gets its text a
  // moment after it was emptied.
  function toast(msg, ms=2600){
    const t=$('toast'); clearTimeout(t._h); clearTimeout(t._s);
    t.classList.add('off'); t.textContent='';
    t._s=setTimeout(()=>{ t.textContent=msg; t.classList.remove('off'); },100);
    t._h=setTimeout(()=>{ t.classList.add('off'); t.textContent=''; },100+ms);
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
  async function api(path, {method='GET', body=null, form=null, quiet=false, asTab=true, csrf=null, as=null,
                            pause=true, oneTimeCode=false}={}){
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
    const r=await fetch(path,opt);
    const txt=await r.text();
    let data; try{ data=txt?JSON.parse(txt):{}; }catch(e){ data={detail:txt}; }
    if(!r.ok){
      const d=data&&data.detail;
      const msg = typeof d==='string' ? d
        : (d && Array.isArray(d.password)) ? d.password.join(' ')
        : Array.isArray(d) ? d.map((x)=>((x.loc||[]).slice(-1)[0]||'')+': '+x.msg).join('; ')
        : ('HTTP '+r.status);
      const err=new Error(msg); err.status=r.status; err.detail=d;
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
          return api(path, {method, body, form, quiet, asTab, csrf, as});
        }
        // a plain read may be the one asked again when the tab is shown (FX16 - shownAgain)
        const probe = method==='GET' && !oneTimeCode ? {path, opt} : null;
        await paused(admin?'admin':'employee', msg, probe);
        if(probe && probe.data!==undefined) return probe.data;       // its own answer, got when the tab was shown
        if(oneTimeCode) throw notResent();
        return api(path, {method, body, form, quiet, asTab, csrf, as});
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

  // A failed request's sentence - unless the signed-out screen already says it.
  function fail(e){ if(!e.handled) toast(e.message); }
  // ... of a change: when its page was left before the answer came (`here()` false), it names the change - "Not
  // synced: <the refusal's own sentence>" (F1 point 10b, N648's pattern); on its own page as before
  function failNamed(e, here, what){ if(!e.handled) toast(here() ? e.message : what+e.message); }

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
  // paused request goes again.
  function pauseOver(p){
    confirms+=1;
    if(pause!==p) return;
    pause=null;
    say('');
    const d=$('confirm-dlg');
    if(d&&d.open) d.close();
    if(confirmFrom&&confirmFrom.isConnected) confirmFrom.focus();
    p.resolve();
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
    // request would wait with no question to answer
    d.addEventListener('close',()=>{ if(pause){ modal(d); $('cc').focus(); say(STILL_NEEDED); } });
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
    // a status while a modal dialog is open: in that dialog's own status line
    // (the page behind it is inert - 6c review A5)
    const top=topModal(), box=kind==='status' && top ? top.querySelector('[role="status"]') : null;
    if(box) box.textContent='';
    if(text){ sayLater=setTimeout(()=>{ (box || $(kind==='alert'?'oops':'say')).textContent=text; },100); }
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
  // out screen under a modal could not be reached.
  function closeDialogs(){
    for(const d of document.querySelectorAll('dialog[open]')) if(d.id!=='still') d.close();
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
  // element, `act`: the copy action.
  function keyHtml(k, id, act){
    return `${qrSvg(k.qr)}
      <p class="small muted">Cannot scan it? Type this key into the app instead (time-based, 6 digits):</p>
      <p class="key-row"><code class="key" id="${id}">${esc(k.secret)}</code>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="${act}">Copy key</button></p>`;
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
  function codesHtml(codes, prefix){
    return `<p>Each of these codes signs you in once when you cannot use your authenticator app. They are shown only now - keep them somewhere safe, not on the phone that has the app.</p>
      <ul class="codes" role="list" aria-label="Recovery codes">${codes.map((c)=>`<li><code>${esc(c)}</code></li>`).join('')}</ul>
      <div class="row"><button type="button" class="ghost" data-n="${NONCE}" data-act="${prefix}.copyCodes">Copy</button>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="${prefix}.downloadCodes">Download as a text file</button></div>`;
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
    const url=URL.createObjectURL(new Blob([text],{type:'text/plain'}));
    const a=document.createElement('a');
    a.href=url; a.download=CODES_FILE;
    document.body.appendChild(a); a.click(); a.remove();
    // a browser may fetch the file after the click - and the page cannot know
    // whether it was saved (a blocked download): it says what it did
    setTimeout(()=>URL.revokeObjectURL(url), REVOKE_AFTER_MS);
    say(`Download started - check that ${CODES_FILE} was saved.`);
  }

  // Each screen names itself in the tab title (review RF24).
  function title(t){
    document.title = t ? t+' - Awareness & Remediation Portal' : 'Awareness & Remediation Portal';
  }

  // A new screen: the focus goes to its heading, so a screen reader reads it.
  function focusHeading(){
    const h=view().querySelector('h2');
    if(h){ h.setAttribute('tabindex','-1'); h.focus(); }
  }

  // Times and dates in the page's language (lang=en; British, as its words),
  // never the browser's locale - read aloud in the wrong language (review C4)
  const clock=(iso)=>new Date(iso).toLocaleTimeString('en-GB', {hour:'2-digit', minute:'2-digit'});
  const when=(iso)=>new Date(iso).toLocaleString('en-GB',
    {day:'numeric', month:'long', year:'numeric', hour:'2-digit', minute:'2-digit'});
  const day=(iso)=>new Date(iso).toLocaleDateString('en-GB', {day:'numeric', month:'short', year:'numeric'});

  function setChrome(){
    $('modeLabel').textContent = state.mode==='employee' ? '- Employee'
      : state.mode==='admin' ? '- Administrator' : '';
    const signedIn = (state.mode==='employee'&&state.empUser)||(state.mode==='admin'&&state.admin);
    $('logoutBtn').classList.toggle('hidden', !signedIn);
    $('who').textContent = state.mode==='employee'&&state.empUser ? state.empUser.email
      : state.mode==='admin'&&state.admin ? state.admin.email : '';
    // the 8-hour end: 30 idle minutes end a sign-in sooner (review C5)
    $('until').textContent = signedIn&&state.until ? 'Sign-in ends by '+clock(state.until)+' at the latest' : '';
  }

  // The tab now shows this account (a sign-in, or the server's answer at load).
  function bind(mode, s){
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
    // nothing it held (6c review C3 / C4) - nor a question for its code
    stopWatch(); endPause(); closeDialogs();
    if(mode==='employee'){ state.empUser=null; } else if(mode==='admin'){ state.admin=null; }
    Emp.forget(); Adm.forget();
    state.mode=null; setChrome(); landing(); say('Signed out.');
  }

  // --- a session that ended, and another account in this browser ---------------
  function whereText(w){
    return 'That sign-in was at '+(w.at?when(w.at):'an unknown time')
      +(w.browser?' from '+w.browser:'')+(w.network?' (network '+w.network+')':'')+'.';
  }
  function ended(kind, body){
    stopWatch(); endPause(); closeDialogs();
    if(kind==='admin'){ state.admin=null; Adm.forget(); } else { state.empUser=null; Emp.forget(); }
    state.mode=kind; setChrome(); title('Signed out');
    const w=body.where;
    const said = body.code==='signed_in_elsewhere' && w ? whereText(w) : '';
    const where = said ? `<p>${esc(said)}</p>` : '';
    // "Forgot password?" for a newer sign-in elsewhere - and for a "This
    // wasn't me" whose link could not be sent (FX27)
    const forgot = kind==='employee' && (body.code==='signed_in_elsewhere' || body.forgot===true)
      ? ` <button class="ghost" data-n="${NONCE}" data-act="Emp.authScreen" data-args='["forgot"]'>Forgot password?</button>` : '';
    view().innerHTML = `
      <div class="card" style="max-width:440px;margin:6vh auto">
        <h2>You are signed out</h2>
        <p>${esc(body.detail)}</p>${where}
        <button class="primary" data-n="${NONCE}" data-act="App.signInAgain" data-args='["${kind}"]'>Sign in again</button>${forgot}
      </div>`;
    focusHeading(); say(said ? body.detail+' '+said : body.detail, 'alert');   // all the screen says (C7)
    // said: now this browser forgets that sign-in (its cookies) - or this
    // screen, with where the newer sign-in came from, returns at every visit
    // for hours (a shared computer). A newer sign-in made meanwhile in
    // another tab is left alone (?ended=1; review CR-L5).
    api(kind==='admin'?'/api/portal/admin/auth/logout?ended=1':'/api/portal/auth/logout?ended=1',
        {method:'POST', quiet:true}).catch(()=>{});      // the tab shows no account any more
  }
  function signInAgain(kind){ if(kind==='admin') Adm.authScreen(); else Emp.authScreen('login'); }

  // The browser is now signed in to another account of this kind: nothing
  // was done here; the way on is that account's own screens, where it signs
  // out (review C6) - asked as whoever it is now (the tab shows no one).
  function otherAccount(kind){
    stopWatch(); endPause(); closeDialogs();
    state.empUser=null; state.admin=null;
    // the tab has left those sign-ins: nothing they held stays, and an answer for them still on its way
    // lands nowhere - not on the screens of the account it goes on as (FX12; FX37's guard)
    Emp.forget(); Adm.forget();
    setChrome(); title('Another account');
    view().innerHTML = `
      <div class="card" style="max-width:440px;margin:6vh auto">
        <h2>Signed in to another account</h2>
        <p>This browser is now signed in to another account - nothing was done here. You can continue as that account, and sign out from its screens.</p>
        <button class="primary" data-n="${NONCE}" data-act="App.enter" data-args='["${kind}"]'>Continue as that account</button>
      </div>`;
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
  // `value`: that session's CSRF value, read when the late yes came (before its quiet sign-out was sent)
  function leftSignedIn(kind, as, value){
    if(!value) return;                     // no such cookie: this browser holds no session of it
    if(leftIn[kind]) clearTimeout(leftIn[kind].timer);
    leftIn[kind]={as, session:sha256(value), tries:0, timer:null, said:true};
    leftKept(); leftLine(); leftLater(kind);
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
    stopWatch(); endPause(); closeDialogs();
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
  async function poll(){
    const w=watch; if(!w) return;
    const asked=++w.asked;
    let s;
    try{ s=await api(sessionPath(w.mode),{quiet:true}); }
    catch(e){
      if(watch!==w || asked!==w.asked) return;
      // Block refused this network (Phase 7b, N192): no end - the watch goes by
      // its last answer (its ends, "Still there?") and asks again
      if(e.status===401 && e.code===OUTSIDE_COUNTRY){ if(w.offset===undefined) later(w, 30000); else timed(w); return; }
      if(e.status===401){ ended(w.mode,{detail:e.message, code:e.code||'signed_out', where:e.where}); return; }
      if(e.status===409){ otherAccount(w.mode); return; }
      later(w, 30000); return;                         // no answer now: ask again soon
    }
    if(watch!==w || asked!==w.asked) return;
    heard(w, s);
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
      <div class="row"><button class="primary" id="still-stay" data-n="${NONCE}" data-act="App.stay">Stay signed in</button>
      <button class="primary" id="still-ok" data-n="${NONCE}" data-act="App.keepWorking">Keep working</button>
      <button class="ghost" data-n="${NONCE}" data-act="App.logout">Sign out</button></div>`;
    // Escape = the first choice: stay signed in - or, at the 8-hour end that
    // nothing extends, keep working
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); if(d.dataset.end==='idle') stay(); else keepWorking(); });
    document.body.appendChild(d);
    return d;
  }
  // The idle end first: "Still there?" - staying extends it. The 8-hour end
  // first: it only tells (nothing extends it), and the first, focused choice
  // keeps the user working - never "Sign out" (review A2).
  function openStill(w){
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
  function closeStill(){
    const d=$('still');
    if(d&&d.open){ d.close(); if(lastFocus&&lastFocus.focus) lastFocus.focus(); }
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
  }

  function landing(){
    // the start page holds no sign-in: one still on its way is left there (Phase 7b, F1 point 1 - N651, FX131's
    // rule N641) - the employee's run dropped, the administrator's counter moved: a late yes is signed out at once,
    // quietly, as that administrator (Adm.unwanted) or not taken (the employee's password step signs nobody in),
    // a late refusal is not said - nothing of it is drawn over this page (after Sign out, at load: none on its way)
    Emp.drop(); Adm.forget();
    state.mode=null; setChrome(); say(''); title('');
    view().innerHTML = `
      <h2 class="center choose-heading">How would you like to continue?</h2>
      <div class="choose">
        <button type="button" class="card" aria-labelledby="choose-emp-t" aria-describedby="choose-emp-d" data-n="${NONCE}" data-act="App.enter" data-args='["employee"]'>
          <span class="choose-title" id="choose-emp-t">I'm an employee</span>
          <span class="muted" id="choose-emp-d">Do your training, take exams, and acknowledge policies.</span>
        </button>
        <button type="button" class="card" aria-labelledby="choose-adm-t" aria-describedby="choose-adm-d" data-n="${NONCE}" data-act="App.enter" data-args='["admin"]'>
          <span class="choose-title" id="choose-adm-t">I'm an administrator</span>
          <span class="muted" id="choose-adm-d">Manage training, policies, results and escalations.</span>
        </button>
      </div>`;
    // the focus never falls to the page body: after Sign out, "Back to the
    // start page" or at load it is on this heading (re-review A2)
    focusHeading();
  }

  // Signed in already? The server says (the cookie is not readable here).
  async function enter(mode){
    // a sign-in this tab left whose sign-out did not work (N654): tried once more first - signed out (or not this
    // browser's any more): the sign-in form below, as if nothing was left; still not: that session's pages, as any
    // signed-in session's (the line has told about it). Its record goes then, or when the check finds that session
    // ended - when nothing could be checked, it stays: the line, the marker, the tries (review R2-F3)
    if(leftIn[mode]) await signOutLeft(mode);
    state.mode=mode; setChrome();
    let s=null;
    try{ s=await api(sessionPath(mode),{quiet:true}); }
    catch(e){
      if(e.handled) return;           // asked for the code, then signed out meanwhile: that screen is up
      // Block refuses this network (Phase 7b, N192): no end - it cannot be checked from here
      if(e.status===401 && e.code===OUTSIDE_COUNTRY){ notChecked(mode, e); return; }
      if(e.status===401 && e.code && e.code!=='signed_out'){
        leftOver(mode); ended(mode,{detail:e.message, code:e.code, where:e.where}); return;
      }
      if(e.status!==401){ notChecked(mode, e); return; }
    }
    if(!s){ leftOver(mode); if(mode==='employee'){ Emp.signIn(); } else { Adm.authScreen(); } return; }
    bind(mode, s);                         // its pages: the record goes (bind)
    if(mode==='employee'){ Emp.dashboard().then((ok)=>{ if(ok) focusHeading(); }); }
    // (false: the overview's card took the focus itself - or another page was chosen meanwhile, FX132)
    else { const still=Adm.mine(); Adm.home().then((shown)=>{ if(still() && shown!==false) focusHeading(); }); }
  }

  // No usable answer to "am I signed in?" (busy, no answer): neither the
  // sign-in form nor the dashboard - say so, with a way on (review C2).
  function notChecked(mode, e){
    const text=e.status ? e.message : 'The portal did not answer.';
    title('Sign-in not checked');
    view().innerHTML = `
      <div class="card" style="max-width:440px;margin:6vh auto">
        <h2>Your sign-in could not be checked</h2>
        <p>${esc(text)}</p>
        <button class="primary" data-n="${NONCE}" data-act="App.enter" data-args='["${mode}"]'>Try again</button>
        <button class="ghost" data-n="${NONCE}" data-act="App.signInAgain" data-args='["${mode}"]'>Sign in</button>
      </div>`;
    focusHeading(); say(text,'alert');
  }

  function boot(){
    for(const k of LEGACY){ try{ localStorage.removeItem(k); }catch(e){ /* storage blocked */ } }
    leftAtLoad();                          // a sign-in this tab left before the load: its sign-out tried first (N654)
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

  return { UNREADABLE, allLists, state, api, only, cookie, fail, failNamed, esc, bandClass, statusClass, toast, say, checkFields, title, focusHeading, view, setChrome, bind, when, day,
           clock, fieldProblem, refusedAt, refusalText, stoppedText, modal, looksLikeAppCode, codesLeftText, keyHtml, copyKey, codesHtml, copyCodes,
           downloadCodes, logout, landing, enter, boot, signInAgain, stay, keepWorking, stopWatch, linkTakesOver, confirmCode, ended,
           leftSignedIn, leftOver,
           escapeKey, COUNTRY_NAMES, NO_COUNTRY, UNKNOWN_COUNTRY, countryName, countryNames, lookupSaid, whereOf,
           outsideOf, CREDIT_HTML, howOf };
})();


/* ---------------- Employee ---------------- */
const Emp = (() => {
  // pageRun: which sign-in the page's requests belong to (FX37) - forget()
  // moves it on, and an answer for an earlier one lands nowhere: taken as
  // handled (signed out - that screen says so), whatever it was
  let pageRun=0;
  const api=(p,o={})=>App.api(p,o).then(...App.only(()=>pageRun));
  // mine(): taken before an await - false after it when that sign-in has ended
  // meanwhile: what comes next (the focus too) is not this page's (RF3)
  const mine=()=>{ const run=pageRun; return ()=>run===pageRun; };
  // shownPage: the dashboard page chosen - moved on only when ANOTHER page is chosen (choose: a tab, a lesson, History,
  // "Back to my training" - Adm's FX132 way); the same page pressed again, or drawn again by a change's own re-read,
  // moves nothing (review R2-F5 - Adm's `again`). choose() tells whether the choice still holds: what it reads is
  // drawn only while no later page was chosen (R2-F6). drawnPage / drawnName: the choice whose page is drawn now
  // (render, a lesson's draw - drawn). onPage() taken where a change is pressed tells whether its page is still the
  // one chosen when the answer comes (F1 point 10b) - pressed while another page's choice is still reading, its page
  // is being left: false from the start, whenever the answer comes (review R3-F1).
  let shownPage=0, pageName=null, drawnPage=0, drawnName=null;
  const chosen=()=>{ const page=shownPage; return ()=>page===shownPage; };
  const onPage=()=>drawnPage===shownPage ? chosen() : ()=>false;
  function choose(name){ if(name!==pageName){ pageName=name; shownPage+=1; } return chosen(); }
  function drawn(name){ drawnPage=shownPage; drawnName=name; }
  // a change that holds the dashboard (the two-step section's): a page chosen meanwhile, still reading, is given up -
  // the page drawn stays the page (R3-F1): what that change answers (new codes, a new app's key) is shown only there
  function stay(){ if(drawnPage!==shownPage){ pageName=drawnName; shownPage+=1; drawn(drawnName); } }

  // Phase 5c: sign-up is roster-only (an email, then a link by email - audit
  // H3), "Forgot password?" sends a link, and the account link page sets the
  // password. `prefill` keeps the address between these screens.
  let prefill='';
  const TITLES={login:'Sign in', register:'Create your account', forgot:'Forgot your password?'};

  function authScreen(tab='login'){
    // leaving the sign-in form ("Forgot password?", "Create account") leaves a sign-in still on its way there - its
    // run is dropped, as at the start page (F1 point 1b - FX131's rule, N641): the password step's late yes is not
    // taken (it signs nobody in), a late refusal is not said. The sign-in form itself again leaves nothing.
    if(tab!=='login') drop();
    // the address typed so far goes to the next screen (review RF24)
    const typed=document.querySelector('#le,#re,#fe');
    if(typed) prefill=typed.value.trim();
    App.say(''); App.title(TITLES[tab]);
    // real buttons: the roster sign-up must be reachable by keyboard (re-review A1)
    const tabs = tab==='forgot' ? '' : `
        <div class="tabs" role="group" aria-label="Sign in or create an account">
          <button type="button" class="tab ${tab==='login'?'active':''}" aria-pressed="${tab==='login'}" data-n="${NONCE}" data-act="Emp.authScreen" data-args='["login"]'>Sign in</button>
          <button type="button" class="tab ${tab==='register'?'active':''}" aria-pressed="${tab==='register'}" data-n="${NONCE}" data-act="Emp.authScreen" data-args='["register"]'>Create account</button>
        </div>`;
    App.view().innerHTML = `
      <div class="card" style="max-width:440px;margin:6vh auto">
        <h2>${TITLES[tab]}</h2>${tabs}
        ${tab==='login'?loginForm():tab==='register'?registerForm():forgotForm()}
        <p class="small center" style="margin-top:14px"><button type="button" class="linkish" data-n="${NONCE}" data-act="${tab==='forgot'?'Emp.authScreen':'App.landing'}">${tab==='forgot'?'Back to sign in':'Back to the start page'}</button></p>
      </div>`;
    App.focusHeading();
  }
  // Each form is sent by the one submit listener: Enter works, the fields are
  // checked first and a problem goes into the field's #<id>-error (RF12).
  const emailField=(id)=>`<label for="${id}">Work email</label><input id="${id}" type="email" autocomplete="email" required data-missing="Enter your work email." aria-describedby="${id}-error" value="${App.esc(prefill)}" placeholder="you@company.com">
    <p class="small field-error" id="${id}-error"></p>`;
  const loginForm=()=>`<form data-n="${NONCE}" data-submit="Emp.doLogin" novalidate>
    ${emailField('le')}
    <label for="lp">Password</label><input id="lp" type="password" autocomplete="current-password" required data-missing="Enter your password." aria-describedby="lp-error">
    <p class="small field-error" id="lp-error"></p>
    <p class="small"><button type="button" class="linkish" data-n="${NONCE}" data-act="Emp.authScreen" data-args='["forgot"]'>Forgot password?</button></p>
    <button type="submit" class="primary" style="width:100%">Sign in</button></form>`;
  const registerForm=()=>`<form data-n="${NONCE}" data-submit="Emp.doRegister" novalidate>
    ${emailField('re')}
    <p class="small muted" id="re-hint">If this address is on your organisation's staff list, we email you a link to set your password. Your name and department come from that list.</p>
    <button type="submit" class="primary" style="width:100%" aria-describedby="re-hint">Email me a link</button></form>`;
  const forgotForm=()=>`<form data-n="${NONCE}" data-submit="Emp.doForgot" novalidate>
    ${emailField('fe')}
    <p class="small muted" id="fe-hint">We email a link to choose a new password if an account uses this address.</p>
    <button type="submit" class="primary" style="width:100%" aria-describedby="fe-hint">Email me a link</button></form>`;

  // The password (Phase 6c: the first of two steps - it signs nobody in).
  // Its answer is taken only for the sign-in on screen when it was sent (the
  // second steps' guard below): a link page opened meanwhile drops that run,
  // and nothing of it lands on the link's form (FX131, N641).
  async function doLogin(){
    prefill=$id('le').value.trim();
    App.say('Signing in...');            // announced while it runs (RF24)
    const r=run, n=++logins, body={email:prefill, password:$id('lp').value};
    loginsOut.add(n);
    let d=null, e=null;
    if(cancelsOut) await cancelsHeard();  // this tab's give-up on its way: its answer first (R2-F1) - 5 s at most
    if(r===run){
      try{ d=await App.api('/api/portal/auth/login',{method:'POST', body}); }
      catch(x){ e=x; }
    }
    loginsOut.delete(n);
    const p=d ? App.cookie(PENDING_CSRF) : '';
    if(d){
      newestBegun=Math.max(newestBegun, n);
      if(r!==run){ leftProofs.add(p); giveUps.push({n, proof:p}); }    // a sign-in the page left
    }
    settle();
    if(r!==run) return;
    if(e){ App.say(e.message,'alert'); return; }
    began(d, p);
  }
  // The password steps of this tab (review R2-F1), numbered as they are pressed: `loginsOut` those on their way,
  // `newestBegun` the newest whose yes came (its answer set the browser's unfinished-sign-in cookies - a sign-in
  // taken or left). A left one's give-up is answered with those cookies removed BY NAME, whatever sign-in they are
  // by then - it would end a newer sign-in the person did not leave: it is sent only while no newer step is on its
  // way and none has begun a sign-in since. Held while a newer one is on its way, it is sent once that one ends
  // without beginning a sign-in (a refusal, no answer) - and never once one began (its yes replaced the left one's
  // cookies). `leftProofs`: the left ones' - such cookies are no sign-in this tab takes up (unfinished). A password
  // step pressed while a give-up is on its way goes once that answer is in (cancels) - or after 5 seconds at most
  // (review R3-Q1: a request the browser holds open must not hold the sign-in; for that step the race R2-F1 closed
  // is open again: a give-up answered after its yes removes its cookies).
  let logins=0, newestBegun=0, giveUps=[], cancelsOut=0, cancels=Promise.resolve();
  const loginsOut=new Set(), leftProofs=new Set();
  const CANCEL_WAIT_MS=5000;
  function cancelsHeard(){
    let t=null;
    const late=new Promise((ok)=>{ t=setTimeout(ok, CANCEL_WAIT_MS); });
    return Promise.race([cancels, late]).finally(()=>clearTimeout(t));
  }
  function settle(){
    giveUps=giveUps.filter((g)=>{
      if(newestBegun>g.n) return false;                          // a newer sign-in began: nothing to give up
      for(const k of loginsOut) if(k>g.n) return true;           // a newer step on its way: wait for it
      giveUp(g.proof); return false;
    });
  }
  // The yes of a password step whose sign-in the page has left (the start page, "Forgot password?", "Create
  // account", a link page): the unfinished sign-in it made is given up at the server, quietly, as "Use another
  // account" does - with the proof that answer set (review R1-F1): a reload or the next "I'm an employee" does not
  // take it up again. Not heard: it ends by itself (its expires_at).
  function giveUp(proof){
    cancelsOut+=1;
    const out=App.api('/api/portal/auth/login/cancel',{method:'POST', quiet:true, asTab:false, csrf:proof})
      .catch(()=>{}).finally(()=>{ cancelsOut-=1; });
    cancels=Promise.all([cancels, out]);
  }

  // --- the second step of a sign-in (Phase 6c; decision "2FA") -----------------
  // The password was right: the code the person's authenticator app shows
  // comes next - or, for an account without one, setting it up. Nobody is
  // signed in until the server accepts it. The unfinished sign-in lives in a
  // cookie pair of its own; its CSRF value is kept here as the PROOF of the
  // sign-in this page began and goes with every second step - not whatever
  // the cookie holds when the call is made: another tab may have begun another
  // sign-in since, and a code typed here would be counted on THAT account. The
  // server refuses such a call (403 not_this_sign_in) and counts nothing (the
  // console's review FX14).
  const PENDING_CSRF='portal_pending_csrf';
  const OTHER_SIGN_IN='Another sign-in was started in this browser, so this one cannot go on - sign in again with your password.';
  const KEY_CHANGED='This key is no longer the one waiting - another sign-in to this account asked for a new one. '
    +'Delete the entry you just added in the app, scan the QR code shown now, and type the code the app then shows.';
  let step=null, proof=null, recovery=false, key=null, shown=null;
  // Is this browser in the middle of a sign-in? (Its CSRF cookie is readable
  // and lives exactly as long as the sign-in may.) Not one this tab left - its
  // give-up may still wait (R2-F1): never taken up here.
  const unfinished=()=>{ const c=App.cookie(PENDING_CSRF); return !!c && !leftProofs.has(c); };
  const second=(path, body=null)=>App.api(path,{method:'POST', body, quiet:true, asTab:false, csrf:proof||''});
  function signIn(){ if(unfinished()) resume(); else authScreen('login'); }

  // One sign-in at a time on this page (6c review C1). `run` is the sign-in
  // on screen - a new one when a sign-in begins, is given up or begins again;
  // each second step is sent for the run on screen then, and its answer is
  // taken only while that run still is: an answer for a sign-in the page has
  // left changes nothing here (a key that came after "Use another account"
  // threw on the password form and was kept). `run.out`: its requests on
  // their way - meanwhile nothing else is sent for it, and the other choices
  // say to wait: "Use another account" while a right code was on its way
  // showed the password form over a browser that code had just signed in
  // (its cookie set, the header naming the employee - CR-M1's class), and
  // "Use a recovery code" worded the code's refusal for the other kind.
  let run={out:0};
  const WAIT_ANSWER='Wait a moment - the portal has not answered yet.';
  function busy(){
    if(!run.out) return false;
    App.say(WAIT_ANSWER,'alert');
    return true;
  }
  // A second step for the sign-in on screen: {r, d} or {r, e} - `r` the run
  // it was sent for (compared with `run` once the answer is in).
  async function ask(path, body=null){
    const r=run;
    r.out+=1;
    try{ return {r, d: await second(path, body)}; }
    catch(e){ return {r, e}; }
    finally{ r.out-=1; }
  }
  // The sign-in on screen is over (given up, or begun again): nothing of it
  // stays, and an answer for it that comes later is not taken.
  function drop(){ step=null; proof=null; recovery=false; key=null; run={out:0}; }
  // A sign-in this page had left that the server finished after all (its
  // answer came late): the browser is now signed in to it under whatever the
  // page shows. It is signed out at once, quietly - the safer of the two: the
  // person chose not to go on with it, and showing its dashboard instead
  // would put an account they gave up in front of whoever uses this computer
  // next. Asked as THAT account (X-Portal-As): a newer sign-in in this
  // browser is never the one signed out (409 - nothing left to do). Only the
  // server's yes signs out (CR-M1): without it, the account is shown as what
  // it is - signed in, with its Sign out - and that is said.
  const NOT_LEFT='The sign-in you left was finished after all, and it could not be undone: this browser is signed '
    +'in to it. Choose "Sign out" if that is not what you want.';
  // `r`: the run it was sent for. One a link page left (r.link - FX131, N641)
  // is never drawn: not over the link's form, nor under it while the link is
  // still checked, its watch running there (FX100) - the browser stays signed
  // in to it, as to an account a link page took the tab from (N629); the
  // link's "Save my password" signs out whoever is signed in here.
  async function unwanted(d, r){
    const value=App.cookie('portal_csrf');                // its session's, as that answer set it (N654 - R2-F2)
    try{ await App.api('/api/portal/auth/logout',{method:'POST', quiet:true, as:d.user.id}); return; }
    catch(e){ if(e.status===409) return; }
    if(r.link){ App.leftSignedIn('employee', d.user.id, value); return; }    // never drawn - said, tried again (N654)
    await finishAuth(d, null, NOT_LEFT);
  }

  // What the password step answered ({next, expires_at, email}) - or, after a
  // reload, the server's word on the sign-in this browser is in the middle of.
  function began(d, p){
    drop();
    step=d; proof=p;
    App.say('');
    if(d.next==='set_up') setUp(); else codeStep();
  }
  // Until when it can be finished - the server ends it then (G24 / G46).
  const finishBy=()=>'Finish by '+App.clock(step.expires_at)+' - after that, sign in again with your password.';

  function codeStep(){
    App.title('Enter your code');
    const field = recovery
      ? `<label for="cs">Recovery code</label>
         <input id="cs" type="text" maxlength="64" required pattern=".*[^ ].*" autocomplete="off" autocapitalize="characters" spellcheck="false" data-missing="Enter one of your recovery codes." aria-describedby="cs-hint cs-error cs-deadline">
         <p class="small field-error" id="cs-error"></p>
         <p class="small muted" id="cs-hint">One of the codes you saved when you set up two-step sign-in. Each works once.</p>`
      : `<label for="cs">Code from your authenticator app</label>
         <input id="cs" type="text" maxlength="64" required pattern=".*[^ ].*" autocomplete="one-time-code" inputmode="numeric" data-missing="Enter the code from your authenticator app." aria-describedby="cs-error cs-deadline">
         <p class="small field-error" id="cs-error"></p>`;
    App.view().innerHTML = `
      <div class="card" style="max-width:440px;margin:6vh auto">
        <h2>Enter your code</h2>
        <p id="cs-intro" class="addr">Signing in as ${App.esc(step.email)}. ${recovery
          ? 'Type one of your recovery codes instead of the code from your authenticator app.'
          : 'Open your authenticator app and type the 6-digit code it shows for Awareness Portal.'}</p>
        <form data-n="${NONCE}" data-submit="Emp.doCode" novalidate>
          ${field}
          <p class="small muted" id="cs-deadline">${App.esc(finishBy())}</p>
          <button type="submit" class="primary" style="width:100%">Sign in</button>
        </form>
        <p class="small center step-links">
          <button type="button" class="linkish" data-n="${NONCE}" data-act="Emp.otherKind">${recovery?'Use your authenticator app':'Use a recovery code'}</button>
          <button type="button" class="linkish" data-n="${NONCE}" data-act="Emp.leave">Use another account</button></p>
      </div>`;
    App.focusHeading();
  }
  // The other kind of code: the focus goes to the field (the button pressed
  // is gone with the screen it was on).
  function otherKind(){
    if(busy()) return;
    recovery=!recovery;
    codeStep(); App.say(''); $id('cs').focus();
  }
  async function doCode(){
    if(busy()) return;
    const f=$id('cs'), from=document.activeElement;
    App.say('Checking...');
    const {r, d, e}=await ask('/api/portal/auth/login/code',{code:f.value});
    if(r!==run){ if(d) await unwanted(d, r); return; }
    if(e){ refused(e, f, from); return; }
    await finishAuth(d, d.recovery_codes_left);
  }
  // A second step the server refused. A sign-in that is over goes back to
  // the password, saying why; anything else is said at the field - and an
  // app's code is emptied (each works once: the next try is a new one), a
  // recovery code stays, to be corrected.
  function refused(e, f, from){
    const over=signInOver(e);
    if(over!==null){ startAgain(over); return; }
    const typedRecovery = recovery && f.id==='cs';
    const text=App.refusalText(e,{recovery:typedRecovery});
    if(e.code==='wrong_code' && !typedRecovery) f.value='';
    App.refusedAt(f, e, text, from);
  }
  // Is the sign-in over? Why, in words - it ended (start_again), another
  // sign-in took this browser's place (not_this_sign_in), or Block stopped it
  // (Phase 7b, N190: needs_approval - the server's sentence, which names no
  // country; the code is used - a recovery code said so, C1) - or null.
  const signInOver=(e)=>e.code==='start_again' ? e.message : e.code==='needs_approval' ? App.stoppedText(e)
    : e.code==='not_this_sign_in' ? OTHER_SIGN_IN : null;
  function startAgain(why){
    drop();
    authScreen('login');
    App.say(why,'alert');
  }
  // "Use another account": the sign-in is given up first - its answer clears
  // the cookies, so the password form is offered only once it is in (a
  // failure changes nothing: the sign-in ends by itself). Not while a step
  // of it is on its way, and nothing is sent for it meanwhile (C1); another
  // sign-in begun meanwhile is left on screen.
  async function leave(){
    if(busy()) return;
    const r=run;
    r.out+=1;                             // this run is over either way: never counted down
    try{ await App.api('/api/portal/auth/login/cancel',{method:'POST', quiet:true, asTab:false, csrf:proof||''}); }
    catch(e){ /* not heard: the sign-in ends by itself */ }
    if(r!==run) return;
    drop(); prefill='';
    authScreen('login');
  }

  // An account without an authenticator (decision "2FA": every account must
  // have one): the server gives the key - the same one however often this
  // sign-in asks; the person adds it to their app and proves it with a code
  // the app made. Then they are signed in and get their recovery codes.
  function setUp(){
    App.title('Set up two-step sign-in');
    App.view().innerHTML = `
      <div class="card" style="max-width:520px;margin:6vh auto">
        <h2>Set up two-step sign-in</h2>
        <p class="addr">Signing in as ${App.esc(step.email)}. Every account signs in with its password and a code from an authenticator app - this account has none yet. ${App.esc(finishBy())}</p>
        <div id="su-body"><p class="muted">Loading...</p></div>
        <p class="small center step-links"><button type="button" class="linkish" data-n="${NONCE}" data-act="Emp.leave">Use another account</button></p>
      </div>`;
    App.focusHeading();
    return loadKey();
  }
  async function loadKey(){
    const {r, d:k, e}=await ask('/api/portal/auth/totp/start');
    if(r!==run) return;                   // a sign-in the page has left (C1)
    if(e){
      const over=signInOver(e);
      if(over!==null){ startAgain(over); return; }
      const text=e.status ? e.message : 'The portal did not answer - try again.';
      const box=$id('su-body'), had=box.contains(document.activeElement);
      box.innerHTML = `<p>${App.esc(text)}</p>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Emp.retryKey">Try again</button>`;
      if(had) box.querySelector('button').focus();   // the focused field went with the box (review A6)
      App.say(text,'alert');
      return;
    }
    key=k;
    // after a key that was no longer waiting: only the key changes - the
    // field and what was said about it stay
    if($id('su')){ $id('su-key-area').innerHTML=App.keyHtml(k,'su-key','Emp.copyKey'); return; }
    $id('su-body').innerHTML = `
      <ol class="steps">
        <li>Install an authenticator app on your phone if you have none (for example Google Authenticator, Microsoft Authenticator or Aegis). Without a phone, a desktop authenticator app on your computer works too.</li>
        <li>In the app, add an account and scan this QR code. If the app still has an Awareness Portal entry from an earlier try that was not finished, delete it first - its codes do not work.
          <div id="su-key-area">${App.keyHtml(k,'su-key','Emp.copyKey')}</div></li>
        <li>Type the 6-digit code the app now shows for Awareness Portal.</li>
      </ol>
      <form data-n="${NONCE}" data-submit="Emp.doSetUp" novalidate>
        <label for="su">Code the app shows</label>
        <input id="su" type="text" maxlength="64" required pattern=".*[^ ].*" autocomplete="one-time-code" inputmode="numeric" data-missing="Enter the code the app shows." aria-describedby="su-error su-deadline">
        <p class="small field-error" id="su-error"></p>
        <p class="small muted" id="su-deadline">${App.esc(finishBy())}</p>
        <button type="submit" class="primary" style="width:100%">Finish setting up</button>
      </form>`;
  }
  // "Try again" goes when pressed: the focus is handed to the heading first
  function retryKey(){ App.focusHeading(); return loadKey(); }
  function copyKey(){ if(key) return App.copyKey(key.secret); }
  async function doSetUp(){
    if(busy()) return;
    const f=$id('su'), from=document.activeElement;
    App.say('Checking...');
    const {r, d, e}=await ask('/api/portal/auth/totp/confirm',{code:f.value});
    if(r!==run){ if(d) await unwanted(d, r); return; }
    if(e){
      if(e.code==='no_secret'){            // another sign-in asked for a key: show the one waiting now
        f.value=''; App.fieldProblem(f, KEY_CHANGED, from); loadKey(); return;
      }
      refused(e, f, from); return;
    }
    step=null; proof=null; key=null;
    App.say('');
    App.state.empUser=d.user;
    App.bind('employee', {id:d.user.id, email:d.user.email, signed_in_until:d.signed_in_until});
    // signed in - and the codes are shown this once: the dashboard waits
    // until the person says they have them (the user's decision of 2026-10-11)
    shown=d.recovery_codes;
    App.title('Save your recovery codes');
    App.view().innerHTML = `
      <div class="card" style="max-width:520px;margin:6vh auto">
        <h2>Save your recovery codes</h2>
        <p class="addr">Two-step sign-in is set up for ${App.esc(d.user.email)}.</p>
        ${App.codesHtml(shown,'Emp')}
        <div class="spacer"></div>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Emp.codesSaved">I have saved them</button>
      </div>`;
    App.focusHeading();
  }
  function copyCodes(){ if(shown) return App.copyCodes(shown); }
  function downloadCodes(){ if(shown) App.downloadCodes(shown, (App.state.empUser||{}).email||''); }
  async function codesSaved(){
    shown=null;
    if(await dashboard() && App.state.empUser){ App.focusHeading(); App.say('Signed in.'); }
  }

  // After a reload: the sign-in this browser is in the middle of - the proof
  // is the cookie, read BEFORE asking (another tab's password step may
  // replace it while the answer is on its way; the console's re-review RR3).
  // An answer that comes after "Sign in with your password" was chosen is
  // not taken (C1: it put the code step over the password form).
  async function resume(){
    App.state.mode='employee'; App.setChrome();
    const asked=App.cookie(PENDING_CSRF), r=run;
    App.say('Checking your sign-in...');
    let d;
    try{ d=await App.api('/api/portal/auth/login/state',{quiet:true, asTab:false}); }
    catch(e){
      if(r!==run) return;
      const over=signInOver(e);
      if(over!==null){ startAgain(over); return; }
      const text=e.status ? e.message : 'The portal did not answer.';
      App.title('Sign-in not checked');
      App.view().innerHTML = `
        <div class="card" style="max-width:440px;margin:6vh auto">
          <h2>Your sign-in could not be checked</h2>
          <p>${App.esc(text)}</p>
          <button class="primary" data-n="${NONCE}" data-act="Emp.resume">Try again</button>
          <button class="ghost" data-n="${NONCE}" data-act="Emp.leave">Sign in with your password</button>
        </div>`;
      App.focusHeading(); App.say(text,'alert');
      return;
    }
    if(r!==run) return;
    prefill=d.email||prefill;
    began(d, asked);
  }
  async function doRegister(){
    prefill=$id('re').value.trim();
    App.say('Sending...');
    try{
      const d=await App.api('/api/portal/auth/register',{method:'POST',body:{email:prefill}});
      App.say(d.message);
    }catch(e){ App.say(e.message,'alert'); }
  }
  async function doForgot(){
    prefill=$id('fe').value.trim();
    App.say('Sending...');
    try{
      const d=await App.api('/api/portal/auth/forgot',{method:'POST',body:{email:prefill}});
      App.say(d.message);
    }catch(e){ App.say(e.message,'alert'); }
  }
  // Signed in: the button stays busy until the dashboard is there, then the
  // focus goes to its heading (it fell to the page body - review RF13).
  // `left`: signed in with a recovery code - how many remain (6c). `why`: a
  // sign-in the page had left, not signed out (C1) - said instead.
  async function finishAuth(d, left=null, why=''){
    step=null; proof=null; recovery=false;
    App.say('');
    App.state.empUser=d.user;
    App.bind('employee', {id:d.user.id, email:d.user.email, signed_in_until:d.signed_in_until});
    if(await dashboard() && App.state.empUser){
      App.focusHeading();
      if(why) App.say(why,'alert');
      else App.say(left==null ? 'Signed in.' : 'Signed in with a recovery code. '+App.codesLeftText(left));
    }
  }

  // --- the account link page (activation, confirmation, reset) -------------
  // The token arrives in the URL fragment (#link=...), which the browser never
  // sends to a server; it is taken and removed from the address bar at once.
  let linkToken=null;
  const LINK_TITLES={activation:'Set up your account',
                     confirm:'Confirm your address and choose a new password',
                     reset:'Choose a new password'};
  function takeLink(){
    const h=location.hash||'';
    if(!h.startsWith('#link=')) return false;
    linkToken=h.slice(6);
    history.replaceState(null,'',location.pathname+location.search);
    return true;
  }
  async function linkPage(){
    // the link page takes the tab over: an answer for the account its pages showed lands nowhere (FX65 -
    // FX37's guard; forget() would drop the link's own token and the address the sign-in form gets) - and
    // the whole tab with it: that account's watch, its question, its dialogs, its header (FX100, N629) - and
    // a sign-in still on its way (FX131, N641): its run is dropped, marked as left for a link page - a late
    // answer of any of its steps is one for a sign-in the page has left (unwanted: signed out quietly, never
    // drawn), a refusal is not said
    pageRun+=1;
    run.link=true; drop();
    App.linkTakesOver();
    App.state.mode='employee'; App.setChrome();
    App.say('Checking your link...');    // "Try again" too (re-review A5)
    let info=null, failed=null;
    try{ info=await App.api('/api/portal/account/link/inspect',{method:'POST',body:{token:linkToken}}); }
    catch(e){ failed=e; }
    if(!info){
      // only a 400 means the link itself is no good; anything else (no
      // network, too many tries, a server error) may pass - the same link
      // can be tried again (review RF19)
      const dead=failed.status===400;
      App.title(dead?'Link cannot be used':'Link not checked');
      App.view().innerHTML = `
        <div class="card" style="max-width:440px;margin:6vh auto">
          <h2>${dead?'This link cannot be used':'The link could not be checked'}</h2>
          <p>${App.esc(failed.message)}</p>
          ${dead?'':`<button class="primary" data-n="${NONCE}" data-act="Emp.linkPage">Try again</button> `}
          <button class="${dead?'primary':'ghost'}" data-n="${NONCE}" data-act="Emp.authScreen" data-args='["login"]'>Go to sign in</button>
        </div>`;
      App.focusHeading(); App.say(failed.message,'alert'); return;
    }
    App.view().innerHTML = `
      <div class="card" style="max-width:440px;margin:6vh auto">
        <h2>${App.esc(LINK_TITLES[info.purpose]||'Choose a password')}</h2>
        <form data-n="${NONCE}" data-submit="Emp.doLink" novalidate>
        <label for="np-user">Account</label>
        <input id="np-user" type="email" autocomplete="username" readonly value="${App.esc(info.email)}">
        <label for="np1">New password</label>
        <input id="np1" type="password" autocomplete="new-password" required data-missing="Choose a new password." aria-describedby="np1-error np-problems np-hint">
        <p class="small field-error" id="np1-error"></p>
        <ul class="problems" id="np-problems"></ul>
        <p class="small muted" id="np-hint">At least 12 characters - a few unrelated words work well. Not your name, your organisation's name, or a password that has leaked.</p>
        <label for="np2">Repeat the password</label>
        <input id="np2" type="password" autocomplete="new-password" required data-missing="Type the new password again." aria-describedby="np2-error">
        <p class="small field-error" id="np2-error"></p>
        <div class="spacer"></div>
        <button type="submit" class="primary" style="width:100%">Save my password</button>
        </form>
      </div>`;
    prefill=info.email;
    App.title(LINK_TITLES[info.purpose]||'Choose a password');
    App.say('');                         // the check is over (final review #1)
    App.focusHeading();
  }
  async function doLink(){
    // each problem is tied to its field (aria-describedby) and marks it
    // invalid until the next try (review RF11)
    const p1=$id('np1'), p2=$id('np2'), pw=p1.value, again=p2.value;
    const list=$id('np-problems'), mismatch=$id('np2-error');
    list.textContent=''; mismatch.textContent='';
    p1.removeAttribute('aria-invalid'); p2.removeAttribute('aria-invalid');
    if(pw!==again){
      mismatch.textContent='The two passwords are not the same.';
      p2.setAttribute('aria-invalid','true');
      App.say(mismatch.textContent,'alert'); p2.focus(); return;
    }
    App.say('Saving...');
    try{
      const d=await App.api('/api/portal/account/link/complete',{method:'POST',body:{token:linkToken,password:pw}});
      linkToken=null; prefill=d.email;
      // a link wins over an open session: whoever was signed in here is signed
      // out (the server already ended this account's sessions) - and when
      // that could not be done, the page says so (review CR-M1)
      let out=true;
      try{ await App.api('/api/portal/auth/logout',{method:'POST',quiet:true,asTab:false}); }catch(e){ out=false; }
      if(out) App.leftOver('employee');  // whoever was signed in here is out - a sign-in this tab left too (N654)
      App.stopWatch(); App.state.empUser=null;
      App.setChrome();                 // the header no longer names them (RF19)
      authScreen('login');
      if(out){ App.say('Your password is set - sign in with it.'); }
      else{ App.say('Your password is set. This browser may still be signed in to the account that was open here - sign in now, or close the browser before you leave.','alert'); }
    }catch(e){
      if(e.status===422 && e.detail && Array.isArray(e.detail.password)){
        for(const text of e.detail.password){ const li=document.createElement('li'); li.textContent=text; list.appendChild(li); }
        p1.setAttribute('aria-invalid','true');
        App.say('Choose another password: '+e.detail.password.join(' '),'alert');
        p1.focus();
      } else { App.say(e.message,'alert'); }
    }
  }
  const $id=(i)=>document.getElementById(i);
  // a sign-out leaves nothing typed here for the next person at this
  // computer: the address and any link not used yet (review RF19) - nor
  // anything shown (6c review C4): a sign-in in the middle, the recovery
  // codes shown once and the new app's key (Emp.downloadCodes() from the
  // console still saved them), and the two-step page's state - a count
  // still on its way is not taken; nor a Security page action on its way
  // (FX13): End and Forget work at once after the next sign-in, and the old
  // answer does nothing to its page
  function forget(){ prefill=''; linkToken=null; drop(); shown=null; ts=idleTs(); tsAsked+=1; sec=null; secAsked+=1;
                     secBusy=false; secRun+=1; pageRun+=1; forgetFrom=null; }


  let cache={me:null,assignments:[],policies:[]};
  // cacheOld(): a change answered once its page was left (a policy acknowledged, a lesson's answers - F1 point 2b)
  // made what the pages draw from out of date: the next page chosen reads the dashboard again before it is drawn.
  // Counted (R3-F1): a read that began before such an answer does not make the data current again.
  let changedLeft=0, readAt=0;
  const cacheOld=()=>readAt!==changedLeft;

  async function dashboard(tab='training'){
    const here=choose(tab), at=changedLeft;       // its page is chosen now (R2-F6)
    try{
      const [me,assignments,policies]=await Promise.all([
        api('/api/portal/me'), api('/api/portal/assignments'), api('/api/portal/policies')]);
      App.state.empUser=me; App.setChrome();
      cache={me,assignments,policies}; readAt=at;
    }catch(e){
      if(e.handled) return false;      // signed out (or another account): that screen says so
      if(!here()) return false;        // another page chosen meanwhile: nothing drawn over it (R2-F6)
      // not a passing toast over the old screen: say it, and offer the way on
      // (re-review A3 - "Signed in." was announced over a failed load)
      App.title('Training not loaded');
      App.view().innerHTML = `
        <div class="card" style="max-width:440px;margin:6vh auto">
          <h2>Your training could not be loaded</h2>
          <p>${App.esc(e.message)}</p>
          <button class="primary" data-n="${NONCE}" data-act="Emp.retry" data-args='["${tab}"]'>Try again</button>
        </div>`;
      App.focusHeading(); App.say(e.message,'alert');
      return false;
    }
    if(!here()) return false;            // another page chosen meanwhile: the later choice wins (R2-F6)
    render(tab); return true;
  }

  function statusBanner(me){
    const s=me.status;
    const outstanding=me.outstanding_count, unacked=me.unacked_policies;
    if(me.needs_inperson) return `<div class="banner bad"><b>In-person awareness required.</b> Your risk has stayed elevated, so a ticket was raised for a face-to-face session. Keep completing training below.</div>`;
    if(s==='onboarding') return `<div class="banner info"><b>Welcome - finish your onboarding.</b> Complete the mandatory module below to activate your access baseline.</div>`;
    if(s==='remediation'||outstanding>0||unacked>0) return `<div class="banner warn"><b>Action needed.</b> You have ${outstanding} training item(s)${unacked?` and ${unacked} policy(ies) to acknowledge`:''}.</div>`;
    return `<div class="banner ok"><b>You're in good standing.</b> No outstanding training. Thanks for staying sharp.</div>`;
  }

  // The dashboard's pages - real buttons, the one shown marked (6c: the
  // two-step page joined them; a div was not reachable by keyboard).
  const PAGES=[['training','My training'],['policies','Policies'],['history','History'],
               ['two-step','Two-step sign-in'],['security','Security']];
  function render(tab){
    drawn(tab);                          // the page chosen is the page drawn (R3-F1)
    App.title(tab==='two-step' ? 'Two-step sign-in' : tab==='security' ? 'Security' : 'My training');
    App.say('');   // old messages stay behind (re-review A7)
    stopTimer();   // leaving a lesson: its dwell timer must not keep beating
    ts=idleTs();
    const me=cache.me;
    App.view().innerHTML = `
      <h2>My training dashboard</h2>
      ${statusBanner(me)}
      <div class="row" style="gap:14px;margin-bottom:8px">
        <div class="stat grow"><div class="l">Status</div><div class="n" style="font-size:1.2rem"><span class="badge status ${App.statusClass(me.status)}">${App.esc(me.status)}</span></div></div>
        <div class="stat grow"><div class="l">Current risk (PhishAwareness)</div><div class="n" style="font-size:1.2rem"><span class="badge ${App.bandClass(me.risk.band)}">${App.esc(me.risk.band)}</span> <span class="muted small">HRS ${App.esc(me.risk.hrs)}</span></div></div>
        <div class="stat grow"><div class="l">Outstanding</div><div class="n">${me.outstanding_count}</div></div>
      </div>
      <div class="tabs" role="group" aria-label="Your pages">
        ${PAGES.map(([k,l])=>`<button type="button" class="tab ${tab===k?'active':''}"${tab===k?' aria-current="page"':''} data-n="${NONCE}" data-act="Emp.tab" data-args='["${k}"]'>${l}${k==='policies'&&me.unacked_policies?` <span class="pill">${me.unacked_policies}</span>`:''}</button>`).join('')}
      </div>
      <div id="empbody"></div>`;
    if(tab==='training') renderTraining();
    else if(tab==='policies') renderPolicies();
    else if(tab==='two-step') renderTwoStep();
    else if(tab==='security') renderSecurity();
  }
  // A page of the dashboard - unless the two-step page holds it: then it
  // says why and stays. The button pressed went with the old page: the focus
  // goes to the one now marked.
  async function tab(name){
    const why=held();
    if(why){ App.say(why,'alert'); return; }
    const still=mine(), here=choose(name);
    if(name==='history') await showHistory(); else if(cacheOld()) await dashboard(name); else render(name);
    // signed out meanwhile: the focus is the next page's (RF3); another page chosen meanwhile: that one's (R2-F6)
    if(!still() || !here()) return;
    const on=document.querySelector('#view .tabs [aria-current="page"]');
    if(on) on.focus();
  }

  // --- the employee's own two-step sign-in (6c step 4's API; 6c Gate 1 Q1) -----
  // How many recovery codes are left; ten new ones (the earlier ones stop
  // working); and moving to another authenticator app - a new phone, or a
  // lost one: the new app's key is shown once a code proves who asks (the
  // current app's, or a recovery code), and a code the NEW app makes finishes
  // it. Every change is behind a code: a session alone - left open, or
  // stolen - changes nothing. One change at a time (G33 / G42). While a change
  // is on its way, and while new recovery codes are on screen, the page HOLDS
  // the dashboard: the earlier codes stopped working when the server answered
  // and the new ones are shown this once (the user's decision of 2026-10-11).
  const RENEWED='Your new recovery codes are in use - the earlier ones no longer work.';
  const REPLACED='Your new authenticator app is in use - the old one and the earlier recovery codes no longer work. Your other sign-ins were ended.';
  const SAVE_FIRST='Save your new recovery codes first - they are shown only this once. Then choose "I have saved them".';
  const WAIT='Your two-step sign-in is being changed - wait for the answer.';
  // The new app's key on screen holds the page too (6c review C2): leaving it
  // by another page sent nothing - the key waited half an hour for nobody,
  // and getting back took another step-up code: for a lost phone, another
  // recovery code (and its email). Holding loses nothing; giving it up
  // there would have cost that code - so it is finished, or given up with
  // Cancel (which tells the server at once).
  const FINISH_NEW_APP='Finish adding the new app, or choose "Cancel" to give it up - the key on screen is shown '
    +'only here, and starting again takes another code.';
  // The key on screen is not waiting any more (its time is up, it took its
  // last wrong code, or the change began again elsewhere): the first step
  // again, saying why (the console's review FX15).
  const KEY_GONE='The key you scanned is no longer waiting - its half hour is up, or this change was given up or begun again somewhere else. Delete the entry you just added in the app, then start again here.';
  const KEY_TRIED_OUT='That code is not right, and that was the last try for this key: it is no longer waiting. Delete the entry you just added in the app, then start again here.';
  // view: idle | renew | replace | new-app | codes
  const idleTs=()=>({view:'idle', working:false, left:null, loadErr:'', then:''});
  let ts=idleTs(), tsAsked=0;
  const held=()=>ts.working ? WAIT : ts.view==='codes' ? SAVE_FIRST : ts.view==='new-app' ? FINISH_NEW_APP : '';

  function renderTwoStep(){
    $id('empbody').innerHTML = `
      <div class="card">
        <h3 id="ts-title" tabindex="-1">Two-step sign-in</h3>
        <p>Signing in to this account takes your password and a code from your authenticator app. When the phone with the app is not at hand, a recovery code signs you in - each of them once.</p>
        <div id="ts-count"></div>
        <div id="ts-work"></div>
      </div>`;
    paintWork();
    return loadLeft();
  }
  // How many recovery codes are left - read again after every change (one
  // answer at a time: an older one is ignored). `quiet`: something was just
  // said - an alert would cut it off; a failure is shown in #ts-count (A7).
  async function loadLeft(quiet){
    const asked=++tsAsked, here=onPage();
    ts.left=null; ts.loadErr=''; paintCount();
    try{
      const d=await api('/api/portal/two-step');
      if(asked!==tsAsked) return;
      ts.left=d.recovery_codes_left;
    }catch(e){
      // another page chosen meanwhile: its failure is not said there (F1 point 2b)
      if(e.handled || asked!==tsAsked || !here()) return;
      ts.loadErr=e.status ? e.message : 'The portal did not answer.';
      if(!quiet) App.say('Could not check your recovery codes: '+ts.loadErr,'alert');
    }
    paintCount();
  }
  function paintCount(){
    const box=$id('ts-count'); if(!box) return;
    box.classList.toggle('hidden', ts.view==='codes');
    const text = Number.isInteger(ts.left) ? App.codesLeftText(ts.left)
      : ts.loadErr ? 'Could not check your recovery codes: '+ts.loadErr : 'Checking your recovery codes...';
    box.innerHTML = `<p id="ts-left">${App.esc(text)}</p>`
      +(ts.loadErr ? `<button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.tsReload">Try again</button>` : '');
  }
  // "Try again" goes when pressed: the focus is handed to the heading first
  // ... and what was said of the failure goes: a read that works leaves none in the alert box (FX87, N602's rule)
  function tsReload(){ $id('ts-title').focus(); App.say(''); return loadLeft(); }

  // A form that asks for one code before something is changed. `any`: a
  // recovery code is taken too (letter keys, nothing offered by the
  // browser). `keyArea`: the new app's key, above the field.
  function codeForm(o){
    // one-time-code for both: a password manager that keeps the app's codes may
    // fill the field; a recovery code is typed or pasted (6c review A9)
    const kind = o.any ? 'autocomplete="one-time-code" autocapitalize="characters" spellcheck="false"'
                       : 'autocomplete="one-time-code" inputmode="numeric"';
    return `<form data-n="${NONCE}" data-submit="${o.act}" novalidate aria-labelledby="${o.id}-title">
      <h4 id="${o.id}-title" tabindex="-1">${o.title}</h4>
      <p id="${o.id}-intro">${o.intro}</p>
      ${o.keyArea||''}
      <label for="${o.id}">${o.label}</label>
      <input id="${o.id}" type="text" maxlength="64" required pattern=".*[^ ].*" ${kind} data-missing="${o.missing}" aria-describedby="${o.id}-intro ${o.hint?o.id+'-hint ':''}${o.id}-error">
      <p class="small field-error" id="${o.id}-error"></p>
      ${o.hint?`<p class="small muted" id="${o.id}-hint">${App.esc(o.hint)}</p>`:''}
      <div class="row"><button type="submit" class="primary">${o.submit}</button>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.tsCancel">Cancel</button></div>
    </form>`;
  }
  function paintWork(){
    const box=$id('ts-work'); if(!box) return;
    paintCount();
    if(ts.view==='idle'){
      box.innerHTML = `<div class="row">
        <button type="button" class="ghost" id="ts-open-renew" data-n="${NONCE}" data-act="Emp.tsOpen" data-args='["renew"]'>Make new recovery codes</button>
        <button type="button" class="ghost" id="ts-open-replace" data-n="${NONCE}" data-act="Emp.tsOpen" data-args='["replace"]'>Change authenticator app</button></div>`;
    } else if(ts.view==='renew'){
      box.innerHTML = codeForm({id:'ts-renew', title:'Make new recovery codes', act:'Emp.tsRenew',
        intro:'New codes replace the ones you have now - those stop working.',
        label:'Code from your authenticator app', missing:'Enter the code from your authenticator app.',
        submit:'Make new codes'});
    } else if(ts.view==='replace'){
      box.innerHTML = codeForm({id:'ts-replace', title:'Change authenticator app', act:'Emp.tsStart', any:true,
        intro:'First show that it is you. Your current app keeps working until the new one is set up.',
        label:'Code from your current authenticator app, or a recovery code',
        missing:'Enter a code from your current app, or a recovery code.',
        hint:'Without the old phone, type one of your recovery codes - it is used up.', submit:'Continue'});
    } else if(ts.view==='new-app'){
      box.innerHTML = codeForm({id:'ts-confirm', title:'Add the new app', act:'Emp.tsConfirm',
        intro:'In the new app, add an account and scan this QR code. Your current app keeps working until you finish.',
        keyArea:App.keyHtml(key,'ts-key','Emp.copyKey'),
        label:'Code the new app shows', missing:'Enter the code the new app shows.',
        hint:'Finish by '+App.clock(key.until)+' - after that, the key no longer works and you start again.',
        submit:'Use this app'});
    } else if(ts.view==='codes'){
      box.innerHTML = `<h4 id="ts-codes" tabindex="-1">Save your new recovery codes</h4>
        ${App.codesHtml(shown,'Emp')}
        <div class="spacer"></div>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Emp.tsSaved">I have saved them</button>`;
    }
  }
  // A form opens with the focus in its field (its intro describes it).
  function tsOpen(which){
    if(ts.view!=='idle') return;
    ts.view=which; App.say('');
    paintWork();
    $id(which==='renew' ? 'ts-renew' : 'ts-replace').focus();
  }
  // Not heard while a code is being checked. The new app's key is given up
  // at once (else it waits for this session until its `until`; a cancel the
  // server did not hear: the key goes by itself then).
  function tsCancel(){
    if(ts.working){ App.say(WAIT,'alert'); return; }      // said, not silently ignored (A4)
    const from = ts.view==='renew' ? 'renew' : 'replace';
    if(ts.view==='new-app'){ api('/api/portal/two-step/replace/cancel',{method:'POST'}).catch(()=>{}); key=null; }
    ts.view='idle'; App.say('');
    paintWork();
    $id('ts-open-'+from).focus();
  }
  // A step-up the server refused (403 / 429 - never an ended session; a 401
  // has already shown the signed-out screen): said at the field. An app's
  // code works once - emptied; a recovery code (where one is taken) stays,
  // to be corrected, and is refused in its own words.
  function tsRefused(e, f, from, code, any){
    const recovery = any && !App.looksLikeAppCode(code);
    // sent before this network's code (N125): the next code is needed, whatever kind was typed
    if((e.code==='wrong_code' && !recovery) || e.code==='not_resent') f.value='';
    App.refusedAt(f, e, App.refusalText(e,{recovery}), from);
  }
  // A change: the dashboard is held until its answer has been taken in.
  async function during(path, f){
    stay();                              // its answer is shown only on this page (R3-F1)
    const from=document.activeElement, code=f.value;
    ts.working=true; App.say('Checking your code...');      // A4
    try{ const d=await api(path,{method:'POST', body:{code}, oneTimeCode:true}); App.say(''); return {d, from, code}; }
    catch(e){ return {e, from, code}; }
    finally{ ts.working=false; }
  }
  async function tsRenew(){
    const f=$id('ts-renew');
    const {d, e, from, code}=await during('/api/portal/two-step/recovery-codes', f);
    if(e){ if(!e.handled) tsRefused(e, f, from, code, false); return; }
    showNewCodes(d.recovery_codes, RENEWED);
  }
  async function tsStart(){
    const f=$id('ts-replace');
    const {d, e, from, code}=await during('/api/portal/two-step/replace/start', f);
    if(e){ if(!e.handled) tsRefused(e, f, from, code, true); return; }
    key=d; ts.view='new-app'; App.say('');
    paintWork();
    $id('ts-confirm-title').focus();      // the key comes first: in the field it would be passed by (FX5)
    loadLeft();                            // a recovery code may have begun it: one fewer (FX7)
  }
  async function tsConfirm(){
    const f=$id('ts-confirm');
    const {d, e, from, code}=await during('/api/portal/two-step/replace/confirm', f);
    if(e){
      if(e.handled) return;
      const gone = e.code==='no_secret' ? KEY_GONE : e.code==='wrong_code' && e.triesLeft===0 ? KEY_TRIED_OUT : '';
      if(!gone){ tsRefused(e, f, from, code, false); return; }
      key=null; ts.view='replace';
      paintWork();
      // the first step again: its field is new and empty, nothing wrong in it -
      // the heading first, then why (6c review A3)
      $id('ts-replace-title').focus(); App.say(gone,'alert');
      loadLeft(true);                      // what began it elsewhere may have spent one
      return;
    }
    showNewCodes(d.recovery_codes, REPLACED);
  }
  // New recovery codes: shown once, the dashboard held; then `then` is said.
  function showNewCodes(list, then){
    shown=list; ts.then=then; key=null; ts.view='codes';
    paintWork();
    $id('ts-codes').focus();
  }
  function tsSaved(){
    shown=null; ts.view='idle';
    paintWork();
    $id('ts-title').focus(); App.say(ts.then);
    loadLeft(true);
  }

  // --- the employee's own Security page (Phase 7a, N17; routes_security.py) ----
  // What signed in to the account in the last 90 days, from where: this
  // sign-in, the ones waiting for their code (someone typed the password -
  // End), the devices (Forget), the completed sign-ins and why each ended,
  // what the sign-in watch noticed and the wrong passwords per minute (Q5) -
  // and "This wasn't me", which takes every way in away, behind a dialog that
  // says what happens first; Forget asks first too (Gate 2 C3), End is one
  // click. None asks for a code of its own (N11): these only take access away -
  // on a network this sign-in has not used they wait for the code like every
  // request (Gate 2 A2). What the server sends goes into the page through esc() only.
  const NOTICED={
    new_device:'Signed in from a new device',
    new_network:'Signed in from a new network',
    copied_device:'Signed in with a device cookie copied from another browser',
    tries_used_up:'Your password was typed, then too many wrong codes',
    code_lock:'Code checks were locked after too many wrong codes',
    different_browser:'A sign-in was used from another browser and was ended',
    network_code_failed:'Wrong codes were typed from a new network - the sign-in was ended',
    wasnt_me:"You said a sign-in wasn't you",
    device_forgotten:'A device was forgotten',
    unfinished:'Your password was typed - then the sign-in stopped',
    network_paused:'Your sign-in was asked for the code on a new network',
    heavy_guessing:'Many wrong passwords within an hour',
    wasnt_me_mail_failed:'The link to choose a new password could not be sent',     // FX27
    outside_country:'Signed in from outside the countries your organisation trusts',       // Phase 7b (N410)
    blocked_country:'Stopped: a sign-in from outside the countries your organisation trusts',
  };
  const NOTICED_ELSE='Something about your sign-ins was noticed';        // a kind of a later version
  // where an event's network was, what was outside, IPinfo's credit line (Phase 7b, N410): App's words
  const {lookupSaid, whereOf, outsideOf, CREDIT_HTML}=App;
  const placeOf=(r)=>[whereOf(r.country), outsideOf(r.country)].filter(Boolean).map((x)=>' '+x).join('');
  // an unfinished sign-in the server says can still be completed (`waiting`, Gate 2 G2-F 2) has
  // not stopped - it stands under "Waiting for a code"; a row without the field reads as before
  const NOTICED_WAITING='Your password was typed - the sign-in is waiting for its code';
  // W1 (N508): a country event by how it came, in the owner's words (the Activity review's, with "the countries your
  // organisation trusts")
  const NOTICED_HOW={
    outside_country:{session:'Your signed-in account was used from outside the countries your organisation trusts',
      late:'Let in by the registry files, then placed outside the countries your organisation trusts by the lookup '
        +'service'},
    blocked_country:{session:'Your signed-in account was refused on a network outside the countries your organisation '
        +'trusts',
      late:'Let in by the registry files, then refused - the lookup service placed it outside the countries your '
        +'organisation trusts'},
  };
  const noticed=(r)=>(r.kind==='unfinished' && r.waiting===true ? NOTICED_WAITING
    : App.howOf(NOTICED_HOW, r) || NOTICED[r.kind] || NOTICED_ELSE);
  const ENDED={
    signed_out:'Signed out.',
    idle:'Ended after a while without activity.',
    expired:'Ended - a sign-in lasts a limited time.',
    signed_in_elsewhere:'Ended by a newer sign-in.',
    password_changed:'Ended - the password was changed.',
    access_changed:"Ended - the account's access was changed.",
    removed:'Ended - the account was closed.',
    two_step_required:'Ended - two-step sign-in became required.',
    different_browser:'Ended - it was used from another browser.',
    reported:"Ended - you said a sign-in wasn't you.",
    ended_by_owner:'Ended from this page.',
    network_code_failed:'Ended - wrong codes from a new network.',
  };
  const SEC_ENDED='That sign-in has ended.';
  const SEC_FORGOTTEN='That device is forgotten. Its next sign-in counts as a new device.';
  // a 404 with no words of its own (empty, only spaces): the page's own sentence of what is there now - never what
  // was done, which did not happen here (F1 point 3 - N651, FX103's model)
  const SEC_END_GONE='That sign-in is no longer waiting for a code.';
  const SEC_FORGET_GONE='That device is no longer on your list.';
  // a refusal - a 404 too - that comes once the Security page was left names the change (F1 point 10b, N648)
  const NOT_ENDED='Not ended: ', NOT_FORGOTTEN='Not forgotten: ', NOT_REPORTED='Not reported: ';
  const WASNT_POINTS=[
    'Every sign-in to your account ends - this one too.',
    'Your password stops working. A link to choose a new one goes to your email address - it works for 1 hour.',
    'Your unused recovery codes are cancelled.',
    'Every device is forgotten.',
    'Your administrators are told.',
  ];
  const WASNT_APP='Your authenticator app keeps working. Without it, an administrator must reset your two-step '
    +'sign-in before you can sign in again.';
  // the signed-out screen's words for the employee who pressed it here
  const REPORTED_HERE="You said a sign-in wasn't you, so every sign-in to your account has ended - this one too. "
    +'Check your email for the link to choose a new password; it works for 1 hour. Then sign in with your new '
    +'password and your authenticator app.';
  // ... when the server could not send the link (FX27, N128: the answer's
  // link "not_sent"): the report stands all the same - "Forgot password?"
  // sends another link to an account set aside (N42)
  const REPORTED_NOT_SENT="You said a sign-in wasn't you, so every sign-in to your account has ended - this one "
    +'too. The link to choose a new password could not be sent just now - use "Forgot password?" in a few '
    +'minutes. Then sign in with your new password and your authenticator app.';
  // what the server knows of where a row came from - nothing made up
  const browserOf=(r, start)=>r.browser || (start ? 'Unknown browser' : 'unknown browser');
  const networkOf=(r)=>r.network ? 'network '+r.network : 'unknown network';
  const timesOf=(r)=>r.count>1 ? ' ('+r.count+' times)' : '';
  // secRun: which sign-in's actions run (forget() moves it on)
  let sec=null, secAsked=0, secBusy=false, secRun=0, wasntBusy=false, wasntFrom=null;

  function renderSecurity(){
    sec=null;
    $id('empbody').innerHTML = `
      <div class="card security">
        <h3 id="sec-title" tabindex="-1">Security</h3>
        <p>What signed in to your account in the last 90 days, from where, and what was noticed.</p>
        <div class="sec-report"><p>If something here wasn't you, choose "This wasn't me".</p>
          <button type="button" class="danger" data-n="${NONCE}" data-act="Emp.askWasntMe">This wasn't me</button></div>
        <div id="sec-lists"><p class="muted">Loading...</p></div>
      </div>`;
    return loadSecurity();
  }
  // The lists - read again after every action (one answer at a time: an older
  // one is ignored). true: shown. `lead`: what an action said that went
  // through - or ended meanwhile (its 404) - before this read (secAct, FX130).
  async function loadSecurity(lead=''){
    const asked=++secAsked, here=onPage();
    let d;
    try{ d=await api('/api/portal/security'); }
    catch(e){
      // another page of the dashboard chosen meanwhile: nothing of it drawn or said (F1 point 2b)
      if(e.handled || asked!==secAsked || !here()) return false;
      return secFailed(e.status ? e.message : 'The portal did not answer.', lead);
    }
    if(asked!==secAsked) return false;
    // every list a list, every row drawn - or "could not be loaded" (FX29)
    try{
      if(!App.allLists(d, SEC_LISTS)) throw new Error(App.UNREADABLE);
      sec=d; paintSecurity();
    }catch(e){
      return secFailed(App.UNREADABLE, lead);
    }
    return true;
  }
  const SEC_LISTS=['sessions','unfinished','devices','sign_ins','events','wrong_passwords'];
  // `lead`: an End or a Forget went through (or its 404 said it ended meanwhile) before this read: the card
  // leads with it, and its one alert says it first, then the failed read - what was done is never lost behind
  // the failure (FX130: FX110's rule, the Activity review's way - activityFailed)
  function secFailed(why, lead=''){
    const text='Could not load your sign-ins: '+why;
    const box=$id('sec-lists');
    if(box) box.innerHTML = `${lead ? `<p>${App.esc(lead)}</p>` : ''}<p class="muted">${App.esc(text)}</p>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.secReload">Try again</button>`;
    App.say(lead ? lead+' '+text : text,'alert');
    return false;
  }
  // "Try again" goes when pressed: the focus is handed to the heading first
  // ... and what was said of the failure goes: a read that works leaves none in the alert box (FX87, N602's rule)
  function secReload(){ $id('sec-title').focus(); App.say(''); return loadSecurity(); }
  // `foot`: under the list (the credit line - N410)
  const secSection=(id, title, rows, empty, hint, item, foot='')=>`<section aria-labelledby="sec-h-${id}">
      <h4 id="sec-h-${id}">${title}</h4>${hint ? `<p class="small muted">${hint}</p>` : ''}
      ${rows.length ? `<ul class="sec-list" role="list">${rows.map(item).join('')}</ul>` : `<p class="small muted">${empty}</p>`}${foot}
    </section>`;
  // a row: what it is, where it came from - and its button, described by them
  const secItem=(id, title, detail, btn='')=>`<li class="sec-item"><div class="sec-what"${id ? ` id="${id}"` : ''}>`
    +`<b>${App.esc(title)}</b> <span class="small muted">${App.esc(detail)}</span></div> ${btn}</li>`;
  const secButton=(act, row, label, about)=>`<button type="button" class="ghost" data-n="${NONCE}" data-act="${act}" `
    +`data-args='["${App.esc(row.id)}"]' aria-describedby="${about}">${label}</button>`;
  function paintSecurity(){
    const box=$id('sec-lists');
    if(!box || !sec) return;
    const w=App.when;
    box.innerHTML = secSection('now', 'Signed in now', sec.sessions, 'No sign-in is running.',
        'This one ends when you sign out.',
        (r)=>secItem('', r.this_one ? 'This sign-in' : 'Another sign-in',
                     `${browserOf(r,true)}, ${networkOf(r)}. Signed in ${w(r.signed_in_at)}, last used ${w(r.last_seen_at)}.`))
      + secSection('wait', 'Waiting for a code', sec.unfinished, 'No sign-in is waiting for a code.',
        "The password was typed, the code not yet. If that wasn't you, someone knows your password: end it, then "
        +'choose "This wasn\'t me".',
        (r)=>secItem('sec-wait-'+App.esc(r.id), 'Waiting for the code',
                     `${browserOf(r,true)}, ${networkOf(r)}. Password typed ${w(r.started_at)}.`,
                     secButton('Emp.secEnd', r, 'End', 'sec-wait-'+App.esc(r.id))))
      + secSection('dev', 'Devices', sec.devices, 'No devices in the last 90 days.',
        'Browsers your account signed in from. A forgotten device counts as new at its next sign-in, and you get '
        +'an email about it.',
        (r)=>secItem('sec-dev-'+App.esc(r.id), browserOf(r,true),
                     `Last seen ${w(r.last_seen_at)}, ${networkOf(r)}. First seen ${w(r.first_seen_at)}.`,
                     secButton('Emp.askForget', r, 'Forget', 'sec-dev-'+App.esc(r.id))))
      + secSection('in', 'Sign-ins', sec.sign_ins, 'No sign-ins in the last 90 days.', '',
        (r)=>secItem('', w(r.at), `${browserOf(r,true)}, ${networkOf(r)}. `
                                  +`${r.ended ? ENDED[r.ended] || 'Ended.' : 'Still signed in.'}`))
      + secSection('seen', 'What was noticed', sec.events, 'Nothing was noticed in the last 90 days.', '',
        (r)=>secItem('', noticed(r)+timesOf(r), `${browserOf(r,true)}, ${networkOf(r)}. ${w(r.at)}.${placeOf(r)}`),
        sec.events.some((r)=>lookupSaid(r.country)) ? CREDIT_HTML : '')
      + secSection('wrong', 'Wrong passwords', sec.wrong_passwords, 'No wrong passwords in the last 90 days.',
        'Counted per minute. A few are usually typing slips; many can mean someone is guessing.',
        (r)=>secItem('', r.count===1 ? '1 wrong password' : r.count+' wrong passwords',
                     `From ${browserOf(r)}, ${networkOf(r)}. ${w(r.at)}.`));
  }
  // One action at a time. Done: the lists again - its row is gone, so the
  // focus goes to the page's heading - and what was done is said. A refusal
  // is said in the alert line; one that ended meanwhile (404) brings the
  // lists again too. `dlg` (Forget's, Gate 2 C3): closed when it is done or
  // gone (404); any other refusal is said in it (dlg.refused - false when it
  // was closed anyway: then in the alert line).
  async function secAct(path, done, gone, what, dlg=null){
    if(secBusy) return;
    secBusy=true;
    const run=secRun, here=onPage();
    try{ await api(path,{method:'POST'}); }
    catch(e){
      if(run!==secRun) return;          // signed out meanwhile: nothing of it is this sign-in's
      secBusy=false;
      if(e.handled) return;             // signed out (or another account): that screen says so
      const said=!e.status ? 'The portal did not answer - try again.'
        : e.status===404 && !e.message.trim() ? gone : e.message;     // no words: what is there now (F1 point 3)
      // the Security page left meanwhile (another page of the dashboard): named, once - nothing of the page is
      // read or drawn for it (F1 point 10b, N648)
      if(!here()){ if(dlg) dlg.close(); App.say(what+said,'alert'); return; }
      if(dlg){
        if(e.status!==404 && dlg.refused(said)) return;
        dlg.close();
      }
      // ended meanwhile: the lists again and the focus on the heading FIRST,
      // then the sentence - said before the focus moves, a screen reader
      // drops it (FX25, review A6); lists that cannot be read again: their
      // failure card leads with the sentence and its one alert says both (FX130)
      if(e.status===404){
        const shown=await loadSecurity(said);
        if(run!==secRun) return;        // signed out during the reload (RF3)
        const t=$id('sec-title'); if(t) t.focus();
        if(!shown) return;
      }
      App.say(said,'alert');
      return;
    }
    if(run!==secRun) return;
    secBusy=false;
    if(dlg) dlg.close();
    // the Security page left meanwhile: what was done is said, as before - nothing is read or drawn for a page not
    // shown (F1 point 2b)
    if(!here()){ App.say(done); return; }
    const shown=await loadSecurity(done);
    if(run!==secRun) return;            // signed out during the reload (RF3)
    const t=$id('sec-title'); if(t) t.focus();
    // lists that cannot be read again: their failure card leads with what was
    // done and its one alert says both (FX130) - nothing is said over it, the
    // sentence would empty the alert line (RF2)
    if(!shown) return;
    App.say(done);
  }
  const secEnd=(id)=>secAct('/api/portal/security/sessions/'+encodeURIComponent(id)+'/end', SEC_ENDED, SEC_END_GONE,
                             NOT_ENDED);
  const secForget=(id)=>secAct('/api/portal/security/devices/'+encodeURIComponent(id)+'/forget', SEC_FORGOTTEN,
                                SEC_FORGET_GONE, NOT_FORGOTTEN, forgetHooks);

  // Forget asks first (the user's Gate 2 answer C3 - N101 amended): a native
  // dialog, as "This wasn't me" - which device (the row's own words), what
  // happens (the device row goes, nothing else - routes_security.py
  // forget_device: a sign-in running on it goes on), that it cannot be
  // undone. Cancel comes first; Escape is Cancel - not while the Forget is on
  // its way (secBusy). Done or gone (404): it closes and secAct goes on as
  // for End; any other refusal (busy, no answer) is said in it, the focus on
  // it, and Yes can be pressed again.
  const FORGET_POINTS=[
    'Its next sign-in counts as a new device, and you get an email about it (at most one a day for the same '
      +'browser).',
    'A sign-in running on it now is not ended.',
  ];
  let forgetFrom=null, forgetId=null;
  function forgetDialog(){
    let d=$id('forget-dlg');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='forget-dlg'; d.className='card';
    d.setAttribute('aria-labelledby','forget-h');
    d.setAttribute('aria-describedby','forget-p');
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); closeForget(); });
    d.addEventListener('keydown', App.escapeKey(closeForget));        // FX20
    document.body.appendChild(d);
    return d;
  }
  function askForget(id){
    if(secBusy || !sec) return;          // one action at a time
    const r=sec.devices.find((x)=>x.id===id);
    if(!r) return;
    forgetId=id;
    const w=App.when, d=forgetDialog();
    d.innerHTML = `<h2 id="forget-h">Forget this device?</h2>
      <div id="forget-p"><p><b>${App.esc(browserOf(r,true))}</b> <span class="small muted">${App.esc(
          `Last seen ${w(r.last_seen_at)}, ${networkOf(r)}. First seen ${w(r.first_seen_at)}.`)}</span></p>
        <ul>${FORGET_POINTS.map((p)=>`<li>${p}</li>`).join('')}</ul>
        <p>This cannot be undone.</p></div>
      <p class="small muted" id="forget-status" role="status"></p>
      <p class="small" id="forget-err" role="alert" tabindex="-1"></p>
      <div class="row"><button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.closeForget">Cancel</button>
      <button type="button" class="danger" id="forget-yes" data-n="${NONCE}" data-act="Emp.doForget">Yes, forget it</button></div>`;
    forgetFrom=document.activeElement;
    App.modal(d);
    d.querySelector('button').focus();
  }
  function closeForget(){
    if(secBusy){ App.say('Wait a moment - the device is being forgotten.'); return; }
    const d=$id('forget-dlg');
    if(d && d.open) d.close();
    if(forgetFrom && forgetFrom.isConnected) forgetFrom.focus();
  }
  function forgetYes(busy){
    const b=$id('forget-yes');
    if(!b) return;
    b.textContent=busy ? 'Forgetting...' : 'Yes, forget it';
    if(busy) b.setAttribute('aria-disabled','true'); else b.removeAttribute('aria-disabled');
  }
  const forgetHooks={
    close(){ const d=$id('forget-dlg'); if(d && d.open) d.close(); },
    // said in the dialog, the focus on it; false: it was closed anyway (FX20)
    refused(said){
      const d=$id('forget-dlg'), p=$id('forget-err');
      if(!d || !d.open || !p) return false;
      App.say('');
      forgetYes(false);
      p.textContent='';
      setTimeout(()=>{ p.textContent=said; },100);
      p.focus();
      return true;
    },
  };
  function doForget(){
    if(secBusy || !forgetId) return;
    forgetYes(true);
    App.say('Forgetting...');            // the dialog's own status line
    return secForget(forgetId);
  }

  // "This wasn't me" (N9, Q3): a native dialog, as the portal's others. Cancel
  // comes first, so the focus starts on it - not on the button that cannot be
  // undone; Escape is Cancel - not while the report is on its way.
  function wasntDialog(){
    let d=$id('wasnt-dlg');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='wasnt-dlg'; d.className='card';
    d.setAttribute('aria-labelledby','wasnt-h');
    d.setAttribute('aria-describedby','wasnt-p');
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); closeWasntMe(); });
    d.addEventListener('keydown', App.escapeKey(closeWasntMe));        // FX20
    document.body.appendChild(d);
    return d;
  }
  function askWasntMe(){
    wasntBusy=false;
    const d=wasntDialog();
    d.innerHTML = `<h2 id="wasnt-h">Report a sign-in that wasn't you?</h2>
      <div id="wasnt-p"><p>This takes every way into your account away at once:</p>
        <ul>${WASNT_POINTS.map((p)=>`<li>${p}</li>`).join('')}</ul>
        <p>${WASNT_APP}</p></div>
      <p class="small muted" id="wasnt-status" role="status"></p>
      <p class="small" id="wasnt-err" role="alert" tabindex="-1"></p>
      <div class="row"><button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.closeWasntMe">Cancel</button>
      <button type="button" class="danger" data-n="${NONCE}" data-act="Emp.doWasntMe">Yes, it wasn't me</button></div>`;
    wasntFrom=document.activeElement;
    App.modal(d);
    d.querySelector('button').focus();
  }
  function closeWasntMe(){
    if(wasntBusy){ App.say('Wait a moment - your report is on its way.'); return; }
    const d=$id('wasnt-dlg');
    if(d && d.open) d.close();
    if(wasntFrom && wasntFrom.isConnected) wasntFrom.focus();
  }
  // Yes: the sign-in has ended (the answer cleared its cookies) - the
  // signed-out screen says what happened, in the portal's own words. A
  // refusal is said in the dialog and the focus goes to it.
  async function doWasntMe(){
    if(wasntBusy) return;
    wasntBusy=true;
    const here=onPage();
    App.say('Reporting...');              // the dialog's own status line
    let done;
    try{ done=await api('/api/portal/security/wasnt-me',{method:'POST'}); }
    catch(e){
      wasntBusy=false;
      if(e.handled) return;
      App.say('');
      const p=$id('wasnt-err'), said=e.status ? e.message : 'The portal did not answer - try again.';
      // closed anyway meanwhile (FX20): said in the page - in the closed dialog
      // it would be neither shown nor heard; named when the page was left too (F1 point 10b)
      if(!p || !$id('wasnt-dlg').open){ App.say(here() ? said : NOT_REPORTED+said,'alert'); return; }
      p.textContent='';
      setTimeout(()=>{ p.textContent=said; },100);
      p.focus();
      return;
    }
    wasntBusy=false;
    // an older server says nothing of the link: as when it was sent
    const notSent=!!done && done.link==='not_sent';
    App.ended('employee', {code:'reported', detail: notSent ? REPORTED_NOT_SENT : REPORTED_HERE, forgot: notSent});
  }

  function renderTraining(){
    const items=cache.assignments;
    const body=document.getElementById('empbody');
    if(!items.length){ body.innerHTML=`<div class="card muted">No training assigned. </div>`; return; }
    const order={assigned:0,in_progress:1,completed:2};
    items.sort((a,b)=>(order[a.status]-order[b.status]));
    body.innerHTML = items.map(a=>{
      const m=a.module||{}; const done=a.status==='completed';
      const reason={onboarding:'Onboarding',phishing_failure:'After a phishing failure',new_policy:'New policy',escalation:'Escalation',manual:'Assigned'}[a.reason]||App.esc(a.reason);
      return `<div class="card tight row between">
        <div>
          <div><b>${App.esc(m.title)}</b> <span class="pill">${App.esc(m.kind)}${m.level>1?' - L'+m.level:''}</span></div>
          <div class="small muted">${App.esc(m.description||'')}</div>
          <div class="small muted">Reason: ${reason} - ${done?('Completed - best '+Math.round(a.best_score*100)+'%'):(a.status==='in_progress'?'In progress':'Not started')}</div>
        </div>
        <div>${done?'<span class="badge Low">Done</span>':`<button class="primary" data-n="${NONCE}" data-act="Emp.openModule" data-args='["${a.id}"]'>${a.status==='in_progress'?'Continue':'Start'}</button>`}</div>
      </div>`;
    }).join('');
  }


  let _timer=null;
  function stopTimer(){ if(_timer){ clearInterval(_timer); _timer=null; } }

  // A lesson (Start, Continue, a last attempt's lesson again) is a choice of page: the later one wins - its answer
  // draws only while it is still the page chosen (F1 point 2b, FX132's rule on the employee's side).
  let lessonTitle='';                    // the lesson drawn - its result names it when the lesson was left
  async function openModule(aid){
    stopTimer();
    const here=choose('lesson:'+aid);
    let d;
    try{ d=await api('/api/portal/assignments/'+aid); }catch(e){ if(here()) App.fail(e); return; }
    if(!here()) return;                  // another page chosen meanwhile: nothing drawn or started (F1 point 2b)
    drawn('lesson:'+aid);
    const m=d.module;
    const embed = m.video_embed_url ? `<div class="videowrap"><iframe src="${App.esc(m.video_embed_url)}" allowfullscreen></iframe></div>` : '';
    const resource = m.resource_url ? `<p><a href="${App.esc(m.resource_url)}" target="_blank" rel="noopener">↗ Open the official resource (opens in a new tab)</a></p>` : '';
    App.view().innerHTML = `
      <p><a data-n="${NONCE}" data-act="Emp.dashboard" data-args='["training"]'><- Back to my training</a></p>
      <div class="card">
        <h2>${App.esc(m.title)} <span class="pill">${App.esc(m.kind)}${m.level>1?' - L'+m.level:''}</span></h2>
        ${embed}
        <div class="lesson">${m.lesson_html||''}</div>
        ${resource}
        <div class="row between">
          <div class="grow"><div class="progress"><i id="dwellbar"></i></div></div>
          <div class="small muted" id="dwelltxt"></div>
        </div>
        <p class="small muted">The exam unlocks after you've spent enough time on the lesson (this can't be skipped).</p>
      </div>
      <div id="examcard" class="card ${d.unlocked?'':'hidden'}"><h3>Knowledge check</h3>
        <div id="exam">${examHtml(d.questions)}</div>
        <div class="spacer"></div>
        <button class="primary" data-n="${NONCE}" data-act="Emp.submitExam" data-args='["${aid}",${d.questions.length}]'>Submit answers</button>
        <div id="examresult"></div>
      </div>`;
    lessonTitle=m.title;
    runDwell(aid, d.module.min_seconds, d.watched_seconds, here);
  }

  function examHtml(qs){
    return qs.map((q,i)=>`<div class="card tight" data-q="${i}">
      <div><b>${i+1}.</b> ${App.esc(q.text)}</div>
      ${q.choices.map((c,ci)=>`<label class="choice"><input type="radio" name="q${i}" value="${ci}"> <span>${App.esc(c)}</span></label>`).join('')}
    </div>`).join('');
  }

  // `here`: the lesson's page - a heartbeat's answer that comes once it was left draws and counts nothing (2b)
  function runDwell(aid,min,watched,here){
    const bar=document.getElementById('dwellbar'), txt=document.getElementById('dwelltxt');
    const paint=(w)=>{ const pct=Math.min(100,Math.round(w/min*100)); bar.style.width=pct+'%';
      txt.textContent = w>=min ? 'Lesson complete ✓' : `${w}/${min}s`;
      if(w>=min){ document.getElementById('examcard').classList.remove('hidden'); } };
    paint(watched);
    if(watched>=min){ return; }
    // The server credits only real elapsed time between heartbeats, so the
    // first one (seconds:0) just starts its clock. A hidden tab doesn't beat:
    // time away from the lesson isn't lesson time.
    let misses=0;
    const beat=async(seconds)=>{
      // the lesson is no longer on screen (navigated away, signed out): stop quietly
      if(!document.getElementById('dwellbar')){ stopTimer(); return; }
      try{
        const r=await api('/api/portal/assignments/'+aid+'/heartbeat',{method:'POST',body:{seconds}});
        if(!here()) return;
        misses=0; paint(r.watched_seconds);
        if(r.unlocked) stopTimer();
      }catch(e){
        if(!here()) return;
        if(++misses>=3){ stopTimer(); App.toast('Lesson timer paused - connection lost. Reopen the lesson to continue.'); }
      }
    };
    beat(0);
    _timer=setInterval(()=>{ if(!document.hidden) beat(3); },3000);
  }

  // a refusal that comes once the lesson was left names the change (F1 point 10b, N648); so does a result that did
  // not pass (2b)
  const NOT_SUBMITTED='Not submitted: ', NOT_PASSED='Not passed: ';
  async function submitExam(aid,n){
    const answers=[];
    for(let i=0;i<n;i++){ const sel=document.querySelector(`input[name="q${i}"]:checked`); answers.push(sel?parseInt(sel.value):-1); }
    if(answers.includes(-1)){ App.toast('Please answer every question.'); return; }
    const here=onPage(), title=lessonTitle;
    let r; try{ r=await api('/api/portal/assignments/'+aid+'/exam',{method:'POST',body:{answers}}); }
    catch(e){ App.failNamed(e, here, NOT_SUBMITTED); return; }
    const next = r.passed ? 'Nice work - the answers are highlighted above.'
      : r.restudy_required ? 'That was the last attempt for now - please study the lesson again before retrying.'
      : `${r.attempts_left} attempt${r.attempts_left===1?'':'s'} left before you'll need to study the lesson again.`;
    const score = `${r.correct}/${r.total} (${Math.round(r.score*100)}%, need ${Math.round(r.pass_threshold*100)}%).`;
    // the lesson left meanwhile (another page chosen): nothing is marked or drawn there and nothing comes later -
    // what the answers did is said, naming the lesson when they did not pass (F1 point 2b)
    if(!here()){
      changedLeft+=1;                    // a pass completes the module, a miss uses an attempt: the next page reads again
      if(r.passed) App.toast('Module completed!');
      else App.toast(NOT_PASSED+title+' - '+score+' '+next, 8000);
      return;
    }
    // The answer review only comes back once the module is passed; a failed
    // attempt reports the score and how many tries remain.
    (r.results||[]).forEach((res,i)=>{
      const block=document.querySelector(`[data-q="${i}"]`);
      block.querySelectorAll('.choice').forEach((ch,ci)=>{
        if(ci===res.correct_index) ch.classList.add('correct');
        const chosen=ch.querySelector('input').checked;
        if(chosen && ci!==res.correct_index) ch.classList.add('wrong');
      });
      if(res.explanation){ const p=document.createElement('div'); p.className='small muted'; p.style.marginTop='6px'; p.textContent='i '+res.explanation; block.appendChild(p); }
    });
    const rd=document.getElementById('examresult');
    rd.innerHTML = `<div class="banner ${r.passed?'ok':'bad'}" style="margin-top:14px">
      ${r.passed?'✓ Passed':'✗ Not passed'} - ${r.correct}/${r.total} (${Math.round(r.score*100)}%, need ${Math.round(r.pass_threshold*100)}%).
      ${next}</div>`;
    // later, only while the lesson is still the page shown (2b)
    if(r.passed){ App.toast('Module completed!'); setTimeout(()=>{ if(here()) dashboard('training'); },1400); }
    else if(r.restudy_required){ setTimeout(()=>{ if(here()) openModule(aid); },2500); }
  }


  function renderPolicies(){
    const body=document.getElementById('empbody');
    const pols=cache.policies;
    if(!pols.length){ body.innerHTML=`<div class="card muted">No policies published.</div>`; return; }
    body.innerHTML = pols.map(p=>`<div class="card">
      <div class="row between">
        <div><b>${App.esc(p.title)}</b> <span class="pill">v${App.esc(p.version)}</span></div>
        <div>${p.acknowledged?'<span class="badge Low">Acknowledged</span>':'<span class="badge High">Action needed</span>'}</div>
      </div>
      <div class="lesson">${p.body_html||''}${p.file_name?`<p class="muted small">Document: ${App.esc(p.file_name)}</p>`:''}</div>
      ${p.acknowledged?`<div class="small muted">Acknowledged ${App.when(p.acknowledged_at)}</div>`
        :`<button class="primary" data-n="${NONCE}" data-act="Emp.ackPolicy" data-args='["${p.id}"]'>I have read and agree</button>`}
    </div>`).join('');
  }

  // a refusal that comes once the Policies page was left names the change (F1 point 10b, N648)
  const NOT_ACKNOWLEDGED='Not acknowledged: ';
  async function ackPolicy(pid){
    const here=onPage();
    // its page left meanwhile: said (true wherever), nothing read or drawn there - the next page chosen reads the
    // dashboard again (F1 point 2b)
    try{ await api('/api/portal/policies/'+pid+'/ack',{method:'POST'}); App.toast('Policy acknowledged.');
      if(here()) dashboard('policies'); else changedLeft+=1; }
    catch(e){ App.failNamed(e, here, NOT_ACKNOWLEDGED); }
  }

  let histAsked=0;                       // History read again: only the newest read is drawn or said
  async function showHistory(){
    render('history');
    const here=chosen(), asked=++histAsked;      // (chosen in tab)
    const body=document.getElementById('empbody');
    body.innerHTML=`<div class="card muted">Loading...</div>`;
    try{
      const rows=await api('/api/portal/history');
      if(!here() || asked!==histAsked) return;    // another page chosen meanwhile: nothing drawn (F1 point 2b)
      body.innerHTML = rows.length? `<div class="card"><table><thead><tr><th>Module</th><th>Score</th><th>Result</th><th>When</th></tr></thead><tbody>
        ${rows.map(h=>`<tr><td>${App.esc(h.module)}</td><td>${Math.round(h.score*100)}%</td>
        <td>${h.passed?'<span class="badge Low">Pass</span>':'<span class="badge High">Fail</span>'}</td>
        <td class="small muted">${App.when(h.attempted_at)}</td></tr>`).join('')}
        </tbody></table></div>` : `<div class="card muted">No attempts yet.</div>`;
    }catch(e){ if(here() && asked===histAsked) App.fail(e); }
  }

  // "Try again" on the error card: the tab it was asked for, and the focus on
  // the dashboard's heading once it loads (final review #2)
  async function retry(tab='training'){ if(await dashboard(tab)) App.focusHeading(); }

  return { authScreen, doLogin, doRegister, doForgot, takeLink, linkPage, doLink, forget, drop,
           signIn, unfinished, resume, doCode, otherKind, leave, retryKey, copyKey, doSetUp, copyCodes,
           downloadCodes, codesSaved, tab, tsReload, tsOpen, tsCancel, tsRenew, tsStart, tsConfirm, tsSaved,
           secReload, secEnd, secForget, askForget, closeForget, doForget, askWasntMe, closeWasntMe, doWasntMe,
           dashboard, retry, render, openModule, submitExam, ackPolicy, showHistory };
})();


/* ---------------- Admin ---------------- */
const Adm = (() => {
  // pageRun: which sign-in the pages' requests belong to (FX37) - forget()
  // moves it on, and an answer for an earlier one lands nowhere: taken as
  // handled (signed out - that screen says so), whatever it was
  let pageRun=0;
  const api=(p,o={})=>App.api(p,o).then(...App.only(()=>pageRun));
  // mine(): taken before an await - false after it when that sign-in has ended
  // meanwhile: what comes next (the focus too) is not this page's (RF3)
  const mine=()=>{ const run=pageRun; return ()=>run===pageRun; };
  const $id=(i)=>document.getElementById(i);
  // shownPage: the administrator page shown - home() moves it on (FX132, N642 - the final review's O-1), and so does
  // a choice of view inside the Employees page: "View", "All employees" (F1 point 2, N651). A page's
  // answer (its draw into #admbody, its failure card, its toast) is taken only while the page that asked is
  // still the one shown - onPage() taken where a page's read begins, and where an action is pressed (its page
  // is read and drawn again only there): an answer for a page left draws, says and focuses nothing. pageRun
  // (a sign-out), actAsked (another list) and App's epoch stay as they are.
  let shownPage=0;
  const onPage=()=>{ const page=shownPage; return ()=>page===shownPage; };

  // A real form (Enter submits, labels name their fields, the same checks as
  // the employee screens - found in chat 11).
  function authScreen(){
    App.say(''); App.title('Administrator sign in');
    App.view().innerHTML = `
      <div class="card" style="max-width:460px;margin:6vh auto">
        <h2>Administrator sign in</h2>
        <p class="muted small">Use your <b>PhishAwareness</b> operator or administrator account - the portal checks it with PhishAwareness.</p>
        <form data-n="${NONCE}" data-submit="Adm.doLogin" novalidate>
        <label for="ae">Email</label><input id="ae" type="email" autocomplete="username" required data-missing="Enter your email." aria-describedby="ae-error" placeholder="operator@company.com">
        <p class="small field-error" id="ae-error"></p>
        <label for="ap">Password</label><input id="ap" type="password" autocomplete="current-password" required data-missing="Enter your password." aria-describedby="ap-error">
        <p class="small field-error" id="ap-error"></p>
        <label for="ac">Code from your authenticator app</label><input id="ac" type="text" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" required pattern=".*[^ ].*" data-missing="Enter the code from your authenticator app." aria-describedby="ac-hint ac-error">
        <p class="muted small" id="ac-hint">The six digits it shows now - or one of your recovery codes. Two-step sign-in is set up in the PhishAwareness console. Too many wrong codes pause the account for a while (15 minutes at first) - until then every sign-in here reads as incorrect.</p>
        <p class="small field-error" id="ac-error"></p>
        <div class="spacer"></div>
        <button type="submit" class="primary" style="width:100%">Sign in</button></form>
        <p class="small center" style="margin-top:14px"><button type="button" class="linkish" data-n="${NONCE}" data-act="App.landing">Back to the start page</button></p>
      </div>`;
    App.focusHeading();
  }

  // Its answer is taken only while the tab is still on this sign-in: a link
  // page opened meanwhile takes the tab over (Adm.forget moves the counter -
  // FX131, N641, the employee's run guard): a late yes is signed out quietly
  // as that administrator (unwanted), a late refusal is not said.
  async function doLogin(){
    App.say('Signing in...');
    const still=mine();
    try{
      // email, password and the second step (the authenticator's code or a
      // recovery code): which PhishAwareness verifies them is the portal's own
      // server-side setting, never something the browser picks
      const d=await App.api('/api/portal/admin/auth/login',{method:'POST',body:{
        email:$id('ae').value.trim(), password:$id('ap').value, code:$id('ac').value.trim()}});
      if(!still()){ await unwanted(d); return; }
      App.say('');
      App.bind('admin', {...d.admin, signed_in_until:d.signed_in_until});
      if(await home()!==false){ App.focusHeading(); App.say('Signed in.'); }
    }catch(e){
      if(!still()) return;
      // Block stopped it (Phase 7b, N190, N406): this sign-in has ended - its password
      // and the code go (the code is used: typed again it is refused); the address stays
      if(e.code==='needs_approval') for(const id of ['ap','ac']){ const f=$id(id); if(f) f.value=''; }
      App.say(App.stoppedText(e),'alert');           // a recovery code used up: said too (C1)
    }
  }
  // A sign-in the tab has left that the server finished after all (its answer came late): signed out at once,
  // quietly, as THAT administrator - the employee's way (Emp.unwanted, review C1); a newer sign-in of this
  // browser is never the one signed out (409). Never drawn: when it cannot be signed out, the browser stays
  // signed in to it, as to an account a link page took the tab from (N629).
  async function unwanted(d){
    const value=App.cookie('portal_admin_csrf');          // its session's, as that answer set it (N654 - R2-F2)
    try{ await App.api('/api/portal/admin/auth/logout',{method:'POST', quiet:true, as:d.admin.id}); }
    // not signed out (not another account's either - 409): never used silently - said, tried again (N654)
    catch(e){ if(e.status!==409) App.leftSignedIn('admin', d.admin.id, value); }
  }

  const TABS=[['overview','Overview'],['employees','Employees'],['policies','Policies'],
              ['modules','Modules'],['ticketing','Ticketing'],['settings','Settings'],['activity','Activity']];
  // Portal configuration and publishing are for organisation admins (H6);
  // operators run remediation. The server enforces it; this hides the controls.
  // 6c: so is the Activity list, and the reset of an employee's two-step sign-in.
  const canConfigure=()=>['org_admin','super_admin'].includes((App.state.admin||{}).role);
  const ORG_ADMIN_TABS=['ticketing','settings','activity'];

  // The pages are real buttons, the one shown marked (6c, P9 - they were
  // divs no keyboard could reach).
  function home(tab='overview'){
    shownPage+=1;                        // another page: what the page before asked for lands nowhere (FX132)
    if(!canConfigure()&&ORG_ADMIN_TABS.includes(tab)) tab='overview';
    App.say('');      // old messages stay behind (as the employee's - re-review A7)
    App.view().innerHTML = `
      <div class="tabs" role="group" aria-label="Administrator pages">${TABS.filter(([k])=>canConfigure()||!ORG_ADMIN_TABS.includes(k)).map(([k,l])=>`<button type="button" class="tab ${tab===k?'active':''}"${tab===k?' aria-current="page"':''} data-n="${NONCE}" data-act="Adm.tab" data-args='["${k}"]'>${l}</button>`).join('')}</div>
      <div id="admbody"><div class="card muted">Loading...</div></div>`;
    App.title((TABS.find(([k])=>k===tab)||[tab,'Overview'])[1]);
    return ({overview,employees,policies,modules,ticketing,settings,activity}[tab])();
  }
  // A page chosen: the button pressed went with the old page - the focus
  // goes to the one now marked, unless the page put it somewhere (a card
  // that says it could not load focuses its heading).
  async function tab(k){
    const still=mine();
    await home(k);
    if(!still()) return;                 // signed out meanwhile: the focus is the next page's (RF3)
    const now=document.activeElement;
    const on=document.querySelector('#view .tabs [aria-current="page"]');
    if(on && (!now || now===document.body)) on.focus();
  }


  // false: not loaded - said in a card of its own with a heading (the
  // focus goes there, not to the page body; review C3)
  async function overview(){
    const here=onPage();
    let o; try{ o=await api('/api/portal/admin/overview'); }
    catch(e){
      if(e.handled) return false;        // signed out (or another account): that screen says so
      if(!here()) return false;          // another page is shown now (FX132): nothing of this one
      $id('admbody').innerHTML = `
        <div class="card">
          <h2>The overview could not be loaded</h2>
          <p>${App.esc(e.message)}</p>
          <button class="primary" data-n="${NONCE}" data-act="Adm.retry">Try again</button>
        </div>`;
      App.focusHeading(); App.say(e.message,'alert');
      return false;
    }
    if(!here()) return false;
    const bs=o.by_status||{};
    const body=$id('admbody');
    body.innerHTML = `
      <div class="row between">
        <h2>Overview</h2>
        <button class="primary" data-n="${NONCE}" data-act="Adm.sync">↻ Run sync &amp; escalation now</button>
      </div>
      <div class="grid">
        <div class="stat"><div class="l">Employees</div><div class="n">${o.employees}</div></div>
        <div class="stat"><div class="l">Onboarding</div><div class="n">${bs.onboarding||0}</div></div>
        <div class="stat"><div class="l">Active</div><div class="n">${bs.active||0}</div></div>
        <div class="stat"><div class="l">In remediation</div><div class="n">${bs.remediation||0}</div></div>
        <div class="stat"><div class="l">Flagged (in-person)</div><div class="n" style="color:var(--critical)">${bs.flagged||0}</div></div>
        <div class="stat"><div class="l">Active modules</div><div class="n">${o.modules}</div></div>
      </div>
      <div class="card">
        ${(o.pending_escalations||[]).length?`<p class="small"><b>Waiting to be retried</b> (PhishAwareness or the ticket failed - see Recent tickets):
          ${o.pending_escalations.map(p=>App.esc(p.email)).join(', ')}</p>`:''}
        <h3>Flagged for in-person awareness</h3>
        ${(o.flagged||[]).length? `<table><thead><tr><th>Name</th><th>Email</th><th>Band</th><th>Since</th></tr></thead><tbody>
          ${o.flagged.map(f=>`<tr><td>${App.esc(f.full_name)}</td><td>${App.esc(f.email)}</td><td><span class="badge ${App.bandClass(f.band)}">${App.esc(f.band)}</span></td><td class="small muted">${f.elevated_since?App.day(f.elevated_since):'-'}</td></tr>`).join('')}
          </tbody></table>` : `<p class="muted">None - no one is stuck elevated. </p>`}
      </div>
      <div class="card">
        <h3>Recent tickets raised</h3>
        ${(o.recent_tickets||[]).length? `<table><thead><tr><th>Event</th><th>Employee</th><th>Result</th><th>When</th></tr></thead><tbody>
          ${o.recent_tickets.map(t=>`<tr><td>${App.esc(t.event)}</td><td>${App.esc(t.user_email||'-')}</td><td>${t.ok?'<span class="badge Low">sent</span>':'<span class="badge Critical">failed</span>'}${t.status_code?` <span class="small muted">${t.status_code}</span>`:''}</td><td class="small muted">${t.created_at?App.when(t.created_at):''}</td></tr>`).join('')}
          </tbody></table>` : `<p class="muted">No tickets raised yet.</p>`}
        <p class="small muted">Last sync: ${o.last_sync_at?App.when(o.last_sync_at):'never'}</p>
      </div>
      <p class="small muted">${OWN_SIGN_INS}</p>`;
  }
  // an administrator's own sign-ins are PhishAwareness's to list (Phase 7a, N5) - where
  // Security is there, in the backend's words (Gate 2, G2-F 1)
  const OWN_SIGN_INS='Your own sign-ins to these pages - the devices and networks your account used - are under '
    +'Security in the PhishAwareness console. In the console, open Account (top right): Security is on that page.';

  // "Try again" on that card: the button goes with it - the focus to the
  // overview's heading once it is there (re-review RR-2)
  async function retry(){
    const still=mine();
    // false: its own card said why (and took the focus) - or another page was chosen meanwhile, whose own
    // choice puts the focus (FX132)
    const shown=await home('overview');
    if(still() && shown!==false) App.focusHeading();
  }

  async function sync(){
    const btn=document.querySelector('[data-act="Adm.sync"]');
    const here=onPage();
    if(btn) btn.disabled=true;
    App.toast('Syncing with PhishAwareness...');
    try{ const r=await api('/api/portal/admin/sync',{method:'POST'});
      // who could not be synced, so "Synced 3" never hides a wrong organisation
      const also=[r.not_on_roster?`${r.not_on_roster} not on the staff list`:'',
                  r.unreachable?`PhishAwareness could not be asked about ${r.unreachable}`:'']
        .filter(Boolean).join('; ');
      App.toast(`Synced ${r.synced} employees, ${r.changed} change(s)`+(also?` - ${also}.`:'.'),
                also?8000:2600);
      if(here()) overview();             // the overview again - where it was pressed only (FX132)
    }catch(e){ App.failNamed(e, here, NOT_SYNCED); }      // its page left: named (F1 point 10b)
    finally{ if(btn) btn.disabled=false; }
  }


  async function employees(){
    shownPage+=1;                        // a choice of view: the later one wins (F1 point 2, N651)
    const here=onPage();
    let rows; try{ rows=await api('/api/portal/admin/employees'); }catch(e){ if(here()) App.fail(e); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    const body=$id('admbody');
    body.innerHTML = `<div class="card">
      <h2>Employees</h2>
      ${rows.length? `<table><thead><tr><th>Name</th><th>Status</th><th>Risk</th><th>Outstanding</th><th>In-person</th><th>Two-step sign-in</th><th></th></tr></thead><tbody>
        ${rows.map(u=>`<tr>
          <td><b>${App.esc(u.full_name)}</b><div class="small muted">${App.esc(u.email)} - ${App.esc(u.department)}</div></td>
          <td><span class="badge status ${App.statusClass(u.status)}">${App.esc(u.status)}</span></td>
          <td><span class="badge ${App.bandClass(u.band)}">${App.esc(u.band)}</span> <span class="small muted">${App.esc(u.hrs)}</span></td>
          <td>${u.outstanding}</td>
          <td>${u.needs_inperson?'<span class="badge Critical">yes</span>':'<span class="muted">-</span>'}</td>
          <td>${u.two_step?'Set up':'Not set up'}</td>
          <td><button class="ghost" data-n="${NONCE}" data-act="Adm.employeeDetail" data-args='["${u.id}"]'>View</button></td>
        </tr>`).join('')}
        </tbody></table>` : `<p class="muted">No employees have signed up yet.</p>`}
    </div>`;
  }

  // true: shown; false: not loaded (said); null: signed out, or another
  // account - that screen is up (6c review C5: the reset needs to know) -
  // or another page is shown now (FX132): nothing of this one. `again`: read
  // again after a change pressed on it (Assign, a reset) - no choice of view:
  // it moves no counter, so the change's own answer still finds its page
  async function employeeDetail(id, again=false){
    if(!again) shownPage+=1;             // a choice of view ("View"): the later one wins (F1 point 2, N651)
    const here=onPage();
    let u, mods; try{ [u,mods]=await Promise.all([api('/api/portal/admin/employees/'+id), api('/api/portal/admin/modules')]); }
    catch(e){ if(!here()) return null; App.fail(e); return e.handled ? null : false; }
    if(!here()) return null;
    shownEmp=u;
    const body=$id('admbody');
    body.innerHTML = `
      <p><a data-n="${NONCE}" data-act="Adm.employees"><- All employees</a></p>
      <div class="card">
        <div class="row between"><h2>${App.esc(u.full_name)}</h2><span class="badge status ${App.statusClass(u.status)}">${App.esc(u.status)}</span></div>
        <p class="muted">${App.esc(u.email)} - ${App.esc(u.job_title)} - ${App.esc(u.department)}</p>
        <div class="row">
          <div class="stat grow"><div class="l">Risk</div><div class="n" style="font-size:1.1rem"><span class="badge ${App.bandClass(u.band)}">${App.esc(u.band)}</span> ${App.esc(u.hrs)}</div></div>
          <div class="stat grow"><div class="l">Campaigns scored</div><div class="n">${u.campaigns_scored}</div></div>
          <div class="stat grow"><div class="l">Onboarded</div><div class="n" style="font-size:1.1rem">${u.onboarded?'Yes':'No'}</div></div>
          <div class="stat grow"><div class="l">In-person flag</div><div class="n" style="font-size:1.1rem">${u.needs_inperson?'<span style="color:var(--critical)">Raised</span>':'-'}</div></div>
          <div class="stat grow"><div class="l">Two-step sign-in</div><div class="n" style="font-size:1.1rem" id="emp-two-step">${u.two_step?'Set up':'Not set up'}</div></div>
        </div>
        ${mayReset(u)?`<div class="spacer"></div><button type="button" class="danger ghost" id="emp-reset" data-n="${NONCE}" data-act="Adm.askReset" data-args='["${App.esc(u.id)}"]'>Reset two-step sign-in</button>`:''}
      </div>
      <div class="card">
        <h3>Assign a module</h3>
        <div class="row"><select id="asgMod" class="grow">${mods.filter(m=>m.active).map(m=>`<option value="${App.esc(m.key)}">${App.esc(m.title)} (${App.esc(m.kind)}${m.level>1?' L'+m.level:''})</option>`).join('')}</select>
        <button class="primary" data-n="${NONCE}" data-act="Adm.assign" data-args='["${id}"]'>Assign</button></div>
      </div>
      <div class="card">
        <h3>Training record</h3>
        ${(u.assignments||[]).length? `<table><thead><tr><th>Module</th><th>Reason</th><th>Status</th><th>Best</th></tr></thead><tbody>
          ${u.assignments.map(a=>`<tr><td>${App.esc(a.module)}</td><td class="small muted">${App.esc(a.reason)}</td><td>${App.esc(a.status)}</td><td>${Math.round(a.best_score*100)}%</td></tr>`).join('')}
          </tbody></table>` : `<p class="muted">No assignments.</p>`}
      </div>`;
    return true;
  }

  // --- an employee's lost two-step sign-in (6c step 5b's API; Phase 6 Gate 1 Q6)
  // An organisation administrator resets it: the employee's authenticator and
  // recovery codes go, every sign-in of theirs ends, and they set it up again
  // at their next sign-in. The ADMINISTRATOR's own code comes with it -
  // checked by PhishAwareness on the admin's account (P2): a session alone,
  // left open or stolen, resets nobody. Operators see the status, not the
  // button; nobody resets an account with their own address (P3). A native
  // <dialog> (P7): the portal's "Still there?" is one too, and a later
  // showModal sits above it.
  let shownEmp=null, resetting=null, resetBusy=false, resetFrom=null;
  // Signed out, or the session ended (6c review C3 / C4): the employee shown
  // and the reset asked for are forgotten - nothing is sent for it, and an
  // answer still on its way changes nothing (the dialog went with the page).
  // actAsked moves on (FX36): an Activity answer still on its way belongs to
  // the sign-in that asked - it lands nowhere (the page's only call counter)
  function forget(){ shownEmp=null; resetting=null; marking=null; rvState='open'; rvEntries=[]; actAsked+=1;
                     pageRun+=1; allowing=null; removing=null; }
  const RESET_NO_ANSWER='The portal did not answer - try again with a new code: the one you typed may have been used.';
  const RESET_WAIT='Wait a moment - your code is being checked.';
  const sameAddress=(a)=>String(a||'').trim().toLowerCase()===String((App.state.admin||{}).email||'').trim().toLowerCase();
  const mayReset=(u)=>canConfigure() && !!u.two_step && !sameAddress(u.email);
  function resetDialog(){
    let d=$id('reset-dlg');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='reset-dlg'; d.className='card';
    d.setAttribute('aria-labelledby','reset-h');
    d.setAttribute('aria-describedby','reset-p');
    // Escape = Cancel - not while the code is being checked
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); closeReset(); });
    d.addEventListener('keydown', App.escapeKey(closeReset));          // FX20
    document.body.appendChild(d);
    return d;
  }
  function askReset(id){
    if(!shownEmp || shownEmp.id!==id || !mayReset(shownEmp)) return;
    resetting=shownEmp; resetBusy=false;
    const d=resetDialog();
    d.innerHTML = `<h2 id="reset-h">Reset two-step sign-in for ${App.esc(resetting.email)}?</h2>
      <p id="reset-p"><b>${App.esc(resetting.email)}</b> can no longer use their authenticator app or recovery codes, and is signed out everywhere. At their next sign-in they set two-step sign-in up again. They are told by email that you did this.</p>
      <form data-n="${NONCE}" data-submit="Adm.doReset" novalidate>
        <label for="rc">Code from your own authenticator app</label>
        <input id="rc" type="text" maxlength="64" required pattern=".*[^ ].*" autocomplete="one-time-code" inputmode="numeric" data-missing="Enter the code from your own authenticator app." aria-describedby="rc-hint rc-error">
        <p class="small field-error" id="rc-error"></p>
        <p class="small muted" id="rc-hint">It proves that it is you doing this - PhishAwareness checks it. A recovery code does not work here.</p>
        <p class="small muted" id="reset-status" role="status"></p>
        <p class="small" id="reset-err" role="alert"></p>
        <div class="row"><button type="submit" class="danger">Reset two-step sign-in</button>
        <button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.closeReset">Cancel</button></div>
      </form>`;
    resetFrom=document.activeElement;
    App.modal(d); $id('rc').focus();
  }
  // Cancel / Escape: not while the code is being checked - and said so (A4)
  function closeReset(){
    if(resetBusy){ App.say(RESET_WAIT); return; }
    const d=$id('reset-dlg');
    if(d && d.open) d.close();
    resetting=null;
    if(resetFrom && resetFrom.isConnected) resetFrom.focus();
  }
  async function doReset(){
    const who=resetting, f=$id('rc'), from=document.activeElement, here=onPage();
    if(!who || resetBusy) return;
    // Cancel stays pressable: closeReset says to wait (an aria-disabled button's
    // click is swallowed unheard by the page's click listener - re-review RR1)
    resetBusy=true;
    App.say('Checking your code...');    // the dialog's own status line (A4)
    try{ await api('/api/portal/admin/employees/'+encodeURIComponent(who.id)+'/reset-two-step',
                   {method:'POST', body:{code:f.value}, oneTimeCode:true}); }
    catch(e){
      if(resetting!==who) return;        // signed out meanwhile (C3)
      resetBusy=false;
      if(e.handled) return;              // signed out / another account: that screen (the dialog went with it)
      App.say('');
      // each code works once: the next try is a new one - after a wrong
      // code, and after a 503 or no answer too: PhishAwareness may have used
      // it before the answer was lost, and the same code again would be a
      // replay, counted as a wrong one on the admin's own account (S2 / FX4)
      const spent = e.code==='wrong_code' || e.code==='not_resent' || e.status===503 || !e.status;
      if(spent) f.value='';
      const text=e.status ? App.refusalText(e) : RESET_NO_ANSWER;
      // its page left meanwhile (the dialog closed anyway, another page chosen): said in the page shown now,
      // naming the change - nothing marked or focused there (F1 point 10, N648); its own page: as before
      if(!here()){ App.say(NOT_RESET+text,'alert'); return; }
      App.refusedAt(f, e, text, from);
      return;
    }
    if(resetting!==who) return;          // signed out meanwhile (C3)
    resetBusy=false;
    const d=$id('reset-dlg');
    if(d && d.open) d.close();
    resetting=null;
    // its page left meanwhile (the dialog closed anyway, another page chosen):
    // nothing of it is read, drawn, said or focused there (FX132)
    if(!here()) return;
    // the page read again (6c review C5): signed out meanwhile - that screen
    // says so, nothing is said over it; not read - the page says what is now
    // true itself, and the reset button goes (no second reset of the same)
    const read=await employeeDetail(who.id, true);
    if(read===null) return;
    if(!read){
      who.two_step=false;
      const now=$id('emp-two-step'); if(now) now.textContent='Not set up';
      const again=$id('emp-reset'); if(again) again.remove();
    }
    App.focusHeading();
    App.say('Two-step sign-in was reset for '+who.email+' - their sign-ins have ended, and they set it up again at their next sign-in.');
  }

  // --- the Activity list (6c Gate 1 Q2): what happened to employees' accounts
  const HAPPENED={
    two_step_set_up:'Set up two-step sign-in',
    recovery_codes_renewed:'Made new recovery codes',
    two_step_replaced:'Changed the authenticator app',
    reset_two_step:'Two-step sign-in reset',
    sign_in_tries_used_up:'A sign-in ended after too many wrong codes',
    step_up_refused:'A wrong code when changing two-step sign-in',
    new_app_tries_used_up:"A new app's key ended after too many wrong codes",
    two_step_locked:'Codes not checked for a while after too many wrong codes',
    // Phase 7a (browser check, N118): the Security page, the code to go on, the review list
    session_ended_by_owner:'Ended one of their sign-ins on the Security page',
    device_forgotten:'Forgot a device on the Security page',
    wasnt_me:"Said a sign-in wasn't them - every sign-in ended and the password stopped working",
    network_code_refused:'A wrong code to go on from a new network',
    sign_in_reviewed:'Marked an entry of the review list reviewed',
    // Phase 7b's own records (the re-review's O1, FX78): where from, to the end of which day - in happened()
    sign_in_allowed:'Allowed sign-ins from outside the trusted countries',
    sign_in_allowance_removed:'Withdrew an allowance to sign in from outside the trusted countries',
  };
  function happened(r){
    const d=(r.detail && typeof r.detail==='object') ? r.detail : {};
    if(r.action==='recovery_code_used'){
      // spent on a sign-in Block stopped (FX17's record {left, stopped: true}): no sign-in happened (RF1)
      return (d.stopped===true ? 'A recovery code was used up on a sign-in that was stopped'
              : d.at==='replace' ? 'Used a recovery code to begin changing the authenticator app'
              : 'Signed in with a recovery code')
        +(Number.isInteger(d.left) ? ' - '+d.left+' left' : '');
    }
    let text=HAPPENED[r.action]||String(r.action);
    // an allowance's record: where from and the day it lasts to the end of (the record's own day - FX78)
    if((r.action==='sign_in_allowed' || r.action==='sign_in_allowance_removed') && typeof d.until==='string'
       && /^\d{4}-\d{2}-\d{2}$/.test(d.until)){
      const where=d.scope==='any' ? 'any country'
        : countryNames((Array.isArray(d.countries) ? d.countries : []).map(countryName));
      text+=' -'+(where ? ' from '+where : '')+' until the end of '+dayWords(d.until);
    }
    if(r.action==='reset_two_step' && Number.isInteger(d.sessions_ended)){
      text+=' - '+d.sessions_ended+' sign-in'+(d.sessions_ended===1?'':'s')+' ended';
    }
    if(r.action==='two_step_locked' && typeof d.until==='string' && !isNaN(Date.parse(d.until))){
      const sameDay=App.day(d.until)===App.day(r.at);
      text+=' - until '+(sameDay ? App.clock(d.until) : App.when(d.until));
    }
    return text;
  }
  // who did it: the employee themself, or (a reset) the administrator
  const by=(r)=>r.actor_email && String(r.actor_email).toLowerCase()!==String(r.subject_email||'').toLowerCase()
    ? r.actor_email : 'the employee';
  // --- where a network was (Phase 7b): App's helpers - the employee's Security page says it too (N410) ------
  const {COUNTRY_NAMES, UNKNOWN_COUNTRY, countryName, countryNames, lookupSaid, whereOf, outsideOf, CREDIT_HTML}=App;
  // The organisation's own days (Phase 7b - FX34's W4 and W6, N469): "Allow until" counts them as the server does
  // (trusted_countries.today / end_of), by the organisation's time zone the review list says - UTC when it names
  // none, or one this browser does not know (the server's own rule). The viewer's zone counts for nothing.
  let rvZone='UTC';
  function zoneOf(name){
    if(typeof name!=='string' || !name) return 'UTC';
    try{ new Intl.DateTimeFormat('en-GB', {timeZone:name}); return name; }catch(e){ return 'UTC'; }
  }
  // the organisation's date at the instant `ms`, as a date field holds it ("2026-11-28")
  function orgDay(ms){
    const parts=new Intl.DateTimeFormat('en-GB', {timeZone:rvZone, year:'numeric', month:'2-digit', day:'2-digit'})
      .formatToParts(new Date(ms));
    const part=(type)=>parts.find((p)=>p.type===type).value;
    return part('year')+'-'+part('month')+'-'+part('day');
  }
  // a day `n` days on, and a day in words ("28 November 2026") - calendar days, whatever the zone
  const daysOn=(day, n)=>new Date(Date.parse(day+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
  const dayWords=(day)=>new Date(day+'T12:00:00Z').toLocaleDateString('en-GB',
    {day:'numeric', month:'long', year:'numeric', timeZone:'UTC'});
  // An active allowance in words (N394): it lasts to the end of a day of the organisation's - that day is named,
  // as the dialog and the emails name it (W4: the next midnight in the viewer's time read as another day).
  const allowedOf=(a)=>'Allowed from '+(a.scope==='any' ? 'any country'
    : countryNames((a.countries||[]).map(countryName)))+' until the end of '+dayWords(orgDay(Date.parse(a.until)-1))
    +' - by '+(a.granted_by || 'an administrator')+'.';

  // --- what waits for review (Phase 7a, N20 - the console's "To review" list):
  // what the sign-in watch put on the administrators' list about employees'
  // accounts in the last 90 days (a sign-in that stopped after the password,
  // the high-risk events - marked, heavy guessing), on the Activity page above
  // what happened; or the reviewed ones, with who, when and the note. Marking
  // one reviewed takes an optional note (a dialog).
  const ABOUT={
    new_device:'Signed in from a new device',
    new_network:'Signed in from a new network',
    copied_device:'Signed in with a device cookie copied from another browser',
    tries_used_up:'The password was typed, then too many wrong codes',
    code_lock:'Code checks were locked after too many wrong codes',
    different_browser:'A sign-in was used from another browser and was ended',
    network_code_failed:'Wrong codes were typed from a new network - the sign-in was ended',
    wasnt_me:"They said a sign-in wasn't them",
    device_forgotten:'A device was forgotten',
    unfinished:'The password was typed - then the sign-in stopped',
    network_paused:'A sign-in was asked for the code on a new network',
    heavy_guessing:'Many wrong passwords within an hour',
    wasnt_me_mail_failed:"They said a sign-in wasn't them - the link to choose a new password could not be sent",
    outside_country:'Signed in from outside the trusted countries',                  // Phase 7b (N391)
    blocked_country:'Stopped: a sign-in from outside the trusted countries',
  };
  const ABOUT_ELSE="Something about the account's sign-ins was noticed";    // a kind of a later version
  // the third list (Phase 7b, N214): the entries an allowance is active on, whatever their age
  const REVIEW_LISTS=[['open','Waiting for review'],['reviewed','Reviewed'],['allowed','Allowed']];
  const REVIEW_NONE={open:'Nothing waits for your review.', reviewed:'Nothing was reviewed in the last 90 days.',
                     allowed:'No allowance is active now.'};
  const MARKED='Marked as reviewed. It is on the Reviewed list now.';
  // a 404 with no words of its own: the page's (FX103 - never MARKED, which did not happen)
  const REVIEW_GONE='This entry no longer waits for your review.';
  const REVIEW_WAIT='Wait a moment - it is being marked.';
  let rvState='open', rvEntries=[], marking=null, markBusy=false, markFrom=null;
  // W1 (N508): a country entry says how it came - a running session's request, or the lookup service's late answer
  // after the registry files had let it through; a sign-in's own check keeps ABOUT's words (the emails' words; the
  // console's alike - agent C2's)
  const ABOUT_HOW={
    outside_country:{session:'A signed-in account was used from outside the trusted countries',
      late:'Let in by the registry files, then placed outside the trusted countries by the lookup service'},
    blocked_country:{session:'A signed-in account was refused on a network outside the trusted countries',
      late:'Let in by the registry files, then refused - the lookup service placed it outside the trusted countries'},
  };
  const aboutOf=(e)=>(App.howOf(ABOUT_HOW, e) || ABOUT[e.kind] || ABOUT_ELSE)+(e.count>1 ? ' ('+e.count+' times)' : '');
  const fromOf=(e)=>(e.browser || 'Unknown browser')+', '+(e.network ? 'network '+e.network : 'unknown network');
  // An entry's active allowances (Phase 7b, N394), each with Remove - described by its own words.
  const allowancesHtml=(e)=>(e.allowances||[]).length ? `<ul class="allowances" role="list">${e.allowances.map((a)=>
    `<li><span id="allowance-${App.esc(a.id)}">${App.esc(allowedOf(a))}</span> <button type="button" class="ghost" `
    +`data-n="${NONCE}" data-act="Adm.askRemove" data-args='["${App.esc(e.id)}","${App.esc(a.id)}"]' `
    +`aria-describedby="allowance-${App.esc(a.id)}">Remove</button></li>`).join('')}</ul>` : '';
  function reviewHtml(entries){
    const open=rvState==='open';
    // where its network was, and what was outside (Phase 7b, N391); "Allow until" on a sign-in
    // Block stopped - in every list: the server allows a reviewed entry too (N392)
    const item=(e)=>{
      const where=whereOf(e.country), out=outsideOf(e.country);
      return `<li class="sec-item"><div class="sec-what" id="rv-${App.esc(e.id)}">`
      +`<b>${App.esc(e.account)}</b>${e.high ? ' <span class="badge Critical">High risk</span>' : ''} `
      +`<span>${App.esc(aboutOf(e))}</span> <span class="small muted">${App.esc(fromOf(e))}. ${App.esc(App.when(e.at))}.</span>`
      +(where ? ` <span class="small muted">${App.esc(where)}</span>` : '')
      +(out ? ` <span class="small muted">${App.esc(out)}</span>` : '')
      +(e.reviewed_at ? ` <span class="small muted">Reviewed by ${App.esc(e.reviewed_by || 'an administrator')}, `
                        +`${App.esc(App.when(e.reviewed_at))}.${e.note ? ' Note: '+App.esc(e.note) : ''}</span>` : '')
      +`</div>${open ? ` <button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.askReview" `
                       +`data-args='["${App.esc(e.id)}"]' aria-describedby="rv-${App.esc(e.id)}">Mark reviewed</button>` : ''}`
      +(e.kind==='blocked_country' ? ` <button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.askAllow" `
                       +`data-args='["${App.esc(e.id)}"]' aria-describedby="rv-${App.esc(e.id)}">Allow until</button>` : '')
      +`${allowancesHtml(e)}</li>`;
    };
    return `<section id="rv" aria-labelledby="rv-h">
        <h3 id="rv-h" tabindex="-1">To review</h3>
        <p class="muted small">What the sign-in watch noticed about employees' accounts in the last 90 days. Look into each entry - ask the person whether it was them - then mark it reviewed.</p>
        <div class="row" role="group" aria-label="Which entries">${REVIEW_LISTS.map(([k,l])=>`<button type="button" class="tab${rvState===k?' active':''}" aria-pressed="${rvState===k}" data-n="${NONCE}" data-act="Adm.showReview" data-args='["${k}"]'>${l}</button>`).join('')}</div>
        ${entries.length ? `<ul class="sec-list" id="rv-list" role="list">${entries.map(item).join('')}</ul>`
          : `<p class="muted">${REVIEW_NONE[rvState] || REVIEW_NONE.open}</p>`}
        ${entries.some((e)=>lookupSaid(e.country)) ? CREDIT_HTML : ''}
      </section>`;
  }
  // the other list: the page again - the focus stays on the button pressed
  async function showReview(which){
    if(which===rvState) return;
    rvState=which;
    if(!await activity()) return;      // another list was asked for meanwhile: the focus stays there
    const on=document.querySelector(`#rv [data-args='["${which}"]']`);
    if(on) on.focus();
  }
  function reviewDialog(){
    let d=$id('review-dlg');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='review-dlg'; d.className='card';
    d.setAttribute('aria-labelledby','review-h');
    d.setAttribute('aria-describedby','review-p');
    // Escape = Cancel - not while it is being marked
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); closeReview(); });
    d.addEventListener('keydown', App.escapeKey(closeReview));         // FX20
    document.body.appendChild(d);
    return d;
  }
  function askReview(id){
    const e=rvEntries.find((x)=>x.id===id);
    if(!e || rvState!=='open') return;
    marking=e; markBusy=false;
    const d=reviewDialog();
    d.innerHTML = `<h2 id="review-h">Mark as reviewed?</h2>
      <p id="review-p">${App.esc(aboutOf(e))} - ${App.esc(e.account)}, ${App.esc(App.when(e.at))}.</p>
      <form data-n="${NONCE}" data-submit="Adm.doReview" novalidate>
        <label for="review-note">Note (optional)</label>
        <textarea id="review-note" rows="3" maxlength="500" aria-describedby="review-note-hint"></textarea>
        <p class="small muted" id="review-note-hint">What you found - for example, that you asked them and it was them. Up to 500 characters; the other administrators see it.</p>
        <p class="small muted" id="review-status" role="status"></p>
        <p class="small" id="review-err" role="alert" tabindex="-1"></p>
        <div class="row"><button type="submit" class="primary">Mark reviewed</button>
        <button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.closeReview">Cancel</button></div>
      </form>`;
    markFrom=document.activeElement;
    App.modal(d); $id('review-note').focus();
  }
  function closeReview(){
    if(markBusy){ App.say(REVIEW_WAIT); return; }
    const d=$id('review-dlg');
    if(d && d.open) d.close();
    marking=null;
    if(markFrom && markFrom.isConnected) markFrom.focus();
  }
  // Done - or reviewed by someone else meanwhile (404): the dialog goes, the
  // list comes again (the entry's button with it - the focus goes to the
  // list's heading) and what happened is said. Any other refusal is said in
  // the dialog, the focus goes to it and the note stays.
  async function doReview(){
    const e=marking, note=$id('review-note').value.trim(), here=onPage();
    if(!e || markBusy) return;
    markBusy=true;
    App.say('Marking...');                // the dialog's own status line
    let gone=null;
    try{ await api('/api/portal/admin/activity/review/'+encodeURIComponent(e.id)+'/reviewed',
                   {method:'POST', body: note ? {note} : {}}); }
    catch(x){
      markBusy=false;
      if(marking!==e || x.handled) return;   // signed out meanwhile: that screen
      if(x.status!==404){
        App.say('');
        const p=$id('review-err'), said=x.status ? x.message : 'The portal did not answer - try again.';
        // closed anyway meanwhile (FX20): said in the page, not in the closed dialog
        if(!$id('review-dlg').open){ App.say(named(here, NOT_MARKED, said),'alert'); return; }
        p.textContent='';
        setTimeout(()=>{ p.textContent=said; },100);
        p.focus();
        return;
      }
      gone=goneWords(x, REVIEW_GONE);
    }
    markBusy=false;
    if(marking!==e) return;
    App.say('');
    const d=$id('review-dlg');
    if(d && d.open) d.close();
    marking=null;
    // the lists again and what happened said, as after Allow until and Remove (FX110 - FX48's way): when they
    // cannot be read, their failure card leads with it and its one alert says both - nothing is said over it
    // (RF2), and a mark that went through never reads as one that failed
    await listAgain(gone || MARKED, gone!==null, here);
  }

  // A refusal said in a dialog: emptied, the text a moment later (announced), the focus on it - and shown,
  // whatever a wrong code heard there before left (refusedAt's "not seen twice" - FX43).
  function sayIn(id, text){
    const p=$id(id);
    p.classList.remove('sr-only');
    p.textContent='';
    setTimeout(()=>{ p.textContent=text; },100);
    p.focus();
  }
  // After a change: the lists again (the entry's buttons with them - the focus goes to the list's
  // heading) and what happened said - not when signed out meanwhile (FX37), nor over the lists'
  // failure card, which has said why (RF2) - and leads with what happened: an allowance, or its
  // removal, went through all the same (7b review R4, N465). `here`: the page the change was pressed
  // on - left meanwhile (its dialog closed anyway), or while the lists are read again: nothing is
  // read, drawn, said or focused (FX132 - activity() drops a read for a page left).
  async function listAgain(said, alert, here){
    if(!here()) return;
    const was=pageRun;
    const shown=await activity(said);
    if(was!==pageRun || !shown) return;
    const h=$id('rv-h'); if(h) h.focus();
    App.say(said, alert ? 'alert' : 'status');
  }
  // What a 404 ("gone meanwhile") says: its own words - or, when it has none (empty, only spaces), the dialog's
  // own sentence of what is there now (FX103). Never nothing, and never the dialog's success: it did not happen.
  const goneWords=(x, own)=>x.message.trim() ? x.message : own;
  // A refusal of a change whose page was left - its dialog closed anyway (FX20), another page chosen before the
  // answer came: said in the page shown now, naming what was refused, "<what>: <the refusal's own sentence>" (F1
  // point 10, N648). On its own page it is said as it comes - in the dialog, or in the page when the dialog was
  // closed anyway. Never dropped.
  const NOT_MARKED='Not marked as reviewed: ', NOT_ALLOWED='Not allowed: ', NOT_REMOVED='Not removed: ',
        NOT_RESET='Not reset: ';
  // ... and the pages' other changes (F1 point 10b): toasted, as before, through App.failNamed - Settings' code
  // refusals in the alert line
  const NOT_SYNCED='Not synced: ', NOT_ASSIGNED='Not assigned: ', NOT_PUBLISHED='Not published: ',
        NOT_RETIRED='Not retired: ', NOT_CREATED='Not created: ', NOT_SAVED='Not saved: ',
        TICKET_NOT_SENT='Test ticket not sent: ', NOT_TESTED='Connection not tested: ';
  const named=(here, what, said)=>here() ? said : what+said;

  // --- "Allow until" on a sign-in Block stopped (Phase 7b, N191, N212, N213 - the console's N392,
  // N393): the employee may sign in from outside the trusted countries until the end of a day -
  // from the countries that were outside then ("these", preselected: one step), chosen ones (a
  // picker, 1 to 30, the stopped ones ticked already) or all countries - which is Block switched
  // off for them, so it needs YOUR code (PhishAwareness checks it). The day: a week on unless changed,
  // from today to 30 days on - the organisation's own days (FX34's W6, N469: its time zone, from the
  // review list): the field offers only those, and a day typed outside them is said at the field in
  // the server's own words before anything is sent; the server checks again.
  // The entry is marked reviewed with it, with the note. Every refusal is said in the dialog, the
  // focus on it; a wrong code empties the field; gone meanwhile (404): the list again, said there.
  const ALLOW_TITLE='Allow sign-ins from outside the trusted countries?';
  const ALLOW_DAYS=7, ALLOW_FURTHEST=30, PICK_MAX=30, PICK_SHOWN=12;
  // a day out of range, in the server's words (routes_admin.BAD_DATE)
  const BAD_DATE="Pick a date from today to 30 days from now, by your organisation's own days.";
  const CHOOSE_ONE='Choose at least one country.';
  const ALLOWED_SAID='Allowed. While it lasts, the entry is on the Allowed list - with Remove.';
  // a 404 with no words of its own: the page's (FX103 - never ALLOWED_SAID, which did not happen)
  const ALLOW_GONE='This entry is no longer there to allow.';
  // a yes this page cannot read (7b re-review FX98 / FX99, N624 - the console's ALLOW_UNREAD, N621)
  const ALLOW_UNREAD="The server's answer could not be read, so this page cannot tell whether the allowance was "
    +'given. Look at the Allowed list to see it.';
  const ALLOW_WAIT='Wait a moment - it is being allowed.';
  const BY_NAME=Object.keys(COUNTRY_NAMES).sort((a,b)=>COUNTRY_NAMES[a].localeCompare(COUNTRY_NAMES[b]));
  let allowing=null, allowBusy=false, allowFrom=null, picked=[], listed=[];
  function allowDialog(){
    let d=$id('allow-dlg');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='allow-dlg'; d.className='card';
    d.setAttribute('aria-labelledby','allow-h');
    d.setAttribute('aria-describedby','allow-p');
    // Escape = Cancel - not while it is being allowed
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); closeAllow(); });
    d.addEventListener('keydown', App.escapeKey(closeAllow));         // FX20
    // the choice, a country's box, the search - this page's own listeners (no handler in the markup)
    d.addEventListener('change',(ev)=>{
      const t=ev.target;
      if(t.name==='allow-scope') allowScope(t.value);
      else if(t.name==='allow-country') pick(t.value, t.checked);
    });
    d.addEventListener('input',(ev)=>{ if(ev.target.id==='allow-find') findCountries(); });
    // Enter in the search finds - it never sends the form (7b review A5 / R1, N457): by HTML's implicit
    // submission it gave "Allow until" at once, with what was ticked so far. An IME's Enter is the IME's.
    d.addEventListener('keydown',(ev)=>{
      if(ev.key==='Enter' && ev.target.id==='allow-find' && !ev.isComposing) ev.preventDefault();
    });
    document.body.appendChild(d);
    return d;
  }
  function askAllow(id){
    const e=rvEntries.find((x)=>x.id===id);
    if(!e || e.kind!=='blocked_country') return;
    allowing=e; allowBusy=false;
    const outside=(e.country && e.country.outside) || [];
    // an unknown country cannot be chosen (N212): "these" covers it
    picked=outside.map((p)=>p.code).filter((code)=>code!==UNKNOWN_COUNTRY);
    listed=[...picked];
    const these=countryNames(outside.map((p)=>p.name)) || 'the countries it came from';
    const today=orgDay(Date.now());          // the organisation's (W6, N469)
    const choice=(value, label, on)=>`<label class="check"><input type="radio" name="allow-scope" value="${value}"`
      +`${on ? ' checked' : ''}> ${App.esc(label)}</label>`;
    const d=allowDialog();
    d.innerHTML = `<h2 id="allow-h">${ALLOW_TITLE}</h2>
      <p id="allow-p">${App.esc(aboutOf(e))} - ${App.esc(e.account)}, ${App.esc(App.when(e.at))}.</p>
      <form data-n="${NONCE}" data-submit="Adm.doAllow" novalidate>
        <fieldset class="field"><legend>Allow sign-ins from</legend>
          ${choice('these', 'These countries only: '+these, true)}${choice('chosen', 'Chosen countries')}${choice('any', 'All countries')}
        </fieldset>
        <div id="allow-more"></div>
        <label for="allow-date">Until the end of</label>
        <input id="allow-date" type="date" required min="${today}" max="${daysOn(today, ALLOW_FURTHEST)}" value="${daysOn(today, ALLOW_DAYS)}" data-missing="Pick the last day it allows." data-range="${App.esc(BAD_DATE)}" aria-describedby="allow-date-hint allow-date-error">
        <p class="small field-error" id="allow-date-error"></p>
        <p class="small muted" id="allow-date-hint">At most 30 days from today, by your organisation's own days.</p>
        <label for="allow-note">Note (optional)</label>
        <textarea id="allow-note" rows="2" maxlength="500" aria-describedby="allow-note-hint"></textarea>
        <p class="small muted" id="allow-note-hint">What you found - it goes with the entry, marked reviewed. The other administrators see it.</p>
        <p class="small muted" id="allow-status" role="status"></p>
        <p class="small" id="allow-err" role="alert" tabindex="-1"></p>
        <div class="row"><button type="submit" class="primary">Allow</button>
        <button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.closeAllow">Cancel</button></div>
      </form>`;
    allowFrom=document.activeElement;
    App.modal(d);
    d.querySelector('input[name="allow-scope"]:checked').focus();
  }
  // What a choice needs under it: the picker (chosen countries) or your code (all countries).
  function allowScope(value){
    const more=$id('allow-more');
    if(!more) return;
    if(value==='chosen'){
      more.innerHTML = `<fieldset class="field"><legend>The countries to allow (1 to 30)</legend>
          <ul class="plain-list" id="allow-listed" role="list">${listed.map(box).join('')}</ul>
          <label for="allow-find">Find a country by name or code</label>
          <input id="allow-find" type="search" maxlength="60" autocomplete="off" aria-describedby="allow-count">
          <p class="small muted" id="allow-found" aria-live="polite" aria-atomic="true"></p>
          <div id="allow-matches"></div>
          <p class="small muted" id="allow-count" aria-live="polite">${picked.length} chosen - at most ${PICK_MAX}.</p>
        </fieldset>`;
    } else if(value==='any'){
      more.innerHTML = `<label for="allow-code">Your code from your authenticator app</label>
        <input id="allow-code" type="text" maxlength="64" required pattern=".*[^ ].*" autocomplete="one-time-code" inputmode="numeric" data-missing="Type the code your authenticator app shows now." aria-describedby="allow-code-hint allow-code-error">
        <p class="small field-error" id="allow-code-error"></p>
        <p class="small muted" id="allow-code-hint">All countries switches Block off for this person until then, so it needs your own code.</p>`;
    } else {
      more.innerHTML='';
    }
  }
  // The picker (N393): the countries listed so far stay in place as boxes - ticked or not (a box
  // that vanished would take the focus with it); typing a name or a code shows at most 12 others;
  // one ticked there joins the list above and the focus goes back to the search; at 30 chosen the
  // rest cannot be ticked.
  const box=(code)=>{
    const on=picked.includes(code);
    return `<li><label class="check"><input type="checkbox" name="allow-country" value="${App.esc(code)}"`
      +`${on ? ' checked' : ''}${!on && picked.length>=PICK_MAX ? ' disabled' : ''}> ${App.esc(countryName(code))}</label></li>`;
  };
  function pick(code, on){
    picked = on ? [...picked.filter((c)=>c!==code), code] : picked.filter((c)=>c!==code);
    const count=picked.length+' chosen - at most '+PICK_MAX+'.';
    if(on && !listed.includes(code)){
      listed.push(code);
      $id('allow-listed').innerHTML=listed.map(box).join('');
      findCountries(false);
      $id('allow-find').focus();
      // the focus has left the ticked box: the count line names what was added (7b review A3, N455)
      $id('allow-count').textContent=countryName(code)+' added - '+count;
      return;
    }
    for(const b of $id('allow-dlg').querySelectorAll('input[name="allow-country"]')){
      b.disabled = !b.checked && picked.length>=PICK_MAX;
    }
    $id('allow-count').textContent=count;
  }
  // What the search found is said in its polite status line (7b review A3, N455): emptied, then said a moment
  // later - as say(): the same words again are heard again; a newer search cancels a waiting one. `said:
  // false` - after a tick, whose own words are in the count line: the line is only emptied. The line is
  // aria-live, not role="status" (FX94 - the console's N571): the dialog keeps ONE status line, #allow-status,
  // the one App.say() writes while the dialog is open ("Allowing...", the Escape sentence).
  const NONE_MATCHES='No other country matches that.';
  let foundLater=null;
  function findCountries(said=true){
    const f=$id('allow-find'), out=$id('allow-matches'), line=$id('allow-found');
    if(!f || !out || !line) return;
    clearTimeout(foundLater);
    line.textContent='';
    const typed=f.value.trim().toLowerCase();
    if(!typed){ out.innerHTML=''; return; }
    const all=BY_NAME.filter((code)=>!listed.includes(code)
      && (code.toLowerCase()===typed || COUNTRY_NAMES[code].toLowerCase().includes(typed)));
    const shown=all.slice(0, PICK_SHOWN);
    // role="list": an unbulleted list keeps its list role in Safari too (7b review A7, N459 - 7a's A5)
    out.innerHTML = shown.length ? `<ul class="plain-list" role="list">${shown.map(box).join('')}</ul>` : '';
    const text = !all.length ? NONE_MATCHES
      : all.length>PICK_SHOWN ? PICK_SHOWN+' shown - type more of the name to see the others.'
      : all.length===1 ? '1 country matches.' : all.length+' countries match.';
    if(said) foundLater=setTimeout(()=>{ line.textContent=text; },100);
  }
  function closeAllow(){
    if(allowBusy){ App.say(ALLOW_WAIT); return; }
    const d=$id('allow-dlg');
    if(d && d.open) d.close();
    allowing=null;
    if(allowFrom && allowFrom.isConnected) allowFrom.focus();
  }
  async function doAllow(){
    const e=allowing;
    if(!e || allowBusy) return;
    const chosen=$id('allow-dlg').querySelector('input[name="allow-scope"]:checked');
    const scope=chosen ? chosen.value : 'these';
    if(scope==='chosen' && !picked.length){ sayIn('allow-err', CHOOSE_ONE); return; }
    const body={scope, until:$id('allow-date').value};
    if(scope==='chosen') body.countries=[...picked];
    const note=$id('allow-note').value.trim();
    if(note) body.note=note;
    if(scope==='any') body.code=$id('allow-code').value.trim();
    const from=document.activeElement, here=onPage();
    allowBusy=true;
    App.say('Allowing...');                // the dialog's own status line
    let gone=null, answer=null;
    // all countries: a step-up's code - never sent again after the code to go on (N125)
    try{ answer=await api('/api/portal/admin/activity/review/'+encodeURIComponent(e.id)+'/allow',
                          {method:'POST', body, oneTimeCode: scope==='any'}); }
    catch(x){
      allowBusy=false;
      if(allowing!==e || x.handled) return;   // signed out meanwhile: that screen
      if(x.status!==404){
        App.say('');
        const code=$id('allow-code');
        // each code works once: emptied after a wrong one - and after a 503, a full day of wider allowances
        // (`day_full` - RF2), PhishAwareness refusing to be told (`not_told` - FX97, N623) or no answer too:
        // they may come after PhishAwareness used it, and the same code again would be a replay, counted as a
        // wrong one on your account (the reset's S2 / FX4 rule; 7b review R2, N463) - the words ask for a new one
        const spent = x.code==='wrong_code' || x.code==='not_resent' || x.code==='day_full' || x.code==='not_told'
          || x.status===503 || !x.status;
        if(code && spent) code.value='';
        const said = code && !x.status ? RESET_NO_ANSWER : App.refusalText(x);
        // closed anyway meanwhile (FX20): said in the page, not in the closed dialog
        if(!$id('allow-dlg').open){ App.say(named(here, NOT_ALLOWED, said),'alert'); return; }
        // a refusal of your code is said at its field, as on the page's other code forms (6c's FX13,
        // refusedAt; 7b review A8, N460): a wrong one marks it, and the focus goes back into it for the
        // next code; the code to go on first, a lock, a spent one - in the alert, the field not marked
        if(code && (spent || x.code==='locked')){
          App.refusedAt(code, x, said, from);
          return;
        }
        sayIn('allow-err', said);
        return;
      }
      gone=goneWords(x, ALLOW_GONE);
    }
    allowBusy=false;
    if(allowing!==e) return;
    App.say('');
    const d=$id('allow-dlg');
    if(d && d.open) d.close();
    allowing=null;
    // a 2xx this page cannot read - no JSON (a proxy's own page), or not the answer's shape: the allowance
    // may have been given (FX98 / FX99, N624). As after a success the dialog goes - one more Allow could give
    // a second one - and the lists are read again; the page says, as an alert, that it cannot tell
    const unread = gone===null && !(answer && answer.status==='allowed');
    await listAgain(unread ? ALLOW_UNREAD : gone || ALLOWED_SAID, unread || gone!==null, here);
  }

  // --- Remove an active allowance, asked first (Phase 7b, N191, N214 - the console's N394; as Forget
  // asks, 7a's G2-C): whose, what it allows, what removing does - Cancel first. Done, or gone
  // meanwhile (404): the dialog goes, the list comes again and says so; any other refusal is said in
  // the dialog, the focus on it.
  const REMOVE_POINTS=['From the next sign-in or request it lets nothing through: from outside the trusted '
    +'countries, Block stops them again.', 'They are told by email.'];
  const REMOVED_SAID='Removed. From the next sign-in or request it lets nothing through; the person is told.';
  // a 404 with no words of its own: the page's (FX103 - never REMOVED_SAID, which did not happen)
  const REMOVE_GONE='This allowance is no longer active.';
  const REMOVE_WAIT='Wait a moment - it is being removed.';
  let removing=null, removeBusy=false, removeFrom=null;
  function removeDialog(){
    let d=$id('remove-dlg');
    if(d) return d;
    d=document.createElement('dialog');
    d.id='remove-dlg'; d.className='card';
    d.setAttribute('aria-labelledby','remove-h');
    d.setAttribute('aria-describedby','remove-p remove-points');
    d.addEventListener('cancel',(ev)=>{ ev.preventDefault(); closeRemove(); });
    d.addEventListener('keydown', App.escapeKey(closeRemove));
    document.body.appendChild(d);
    return d;
  }
  function askRemove(entryId, allowanceId){
    const e=rvEntries.find((x)=>x.id===entryId);
    const a=e && (e.allowances||[]).find((x)=>x.id===allowanceId);
    if(!a) return;
    removing=a; removeBusy=false;
    const d=removeDialog();
    d.innerHTML = `<h2 id="remove-h">Remove this allowance?</h2>
      <p id="remove-p"><b>${App.esc(e.account)}</b> <span class="muted">${App.esc(allowedOf(a))}</span></p>
      <ul id="remove-points">${REMOVE_POINTS.map((t)=>`<li>${t}</li>`).join('')}</ul>
      <p class="small muted" id="remove-status" role="status"></p>
      <p class="small" id="remove-err" role="alert" tabindex="-1"></p>
      <div class="row"><button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.closeRemove">Cancel</button>
      <button type="button" class="danger" data-n="${NONCE}" data-act="Adm.doRemove">Yes, remove it</button></div>`;
    removeFrom=document.activeElement;
    App.modal(d);
    d.querySelector('button').focus();      // Cancel first
  }
  function closeRemove(){
    if(removeBusy){ App.say(REMOVE_WAIT); return; }
    const d=$id('remove-dlg');
    if(d && d.open) d.close();
    removing=null;
    if(removeFrom && removeFrom.isConnected) removeFrom.focus();
  }
  async function doRemove(){
    const a=removing, here=onPage();
    if(!a || removeBusy) return;
    removeBusy=true;
    App.say('Removing...');
    let gone=null;
    try{ await api('/api/portal/admin/activity/review/allowances/'+encodeURIComponent(a.id)+'/remove', {method:'POST'}); }
    catch(x){
      removeBusy=false;
      if(removing!==a || x.handled) return;
      if(x.status!==404){
        App.say('');
        const said=x.status ? x.message : 'The portal did not answer - try again.';
        if(!$id('remove-dlg').open){ App.say(named(here, NOT_REMOVED, said),'alert'); return; }
        sayIn('remove-err', said);
        return;
      }
      gone=goneWords(x, REMOVE_GONE);
    }
    removeBusy=false;
    if(removing!==a) return;
    App.say('');
    const d=$id('remove-dlg');
    if(d && d.open) d.close();
    removing=null;
    await listAgain(gone || REMOVED_SAID, gone!==null, here);
  }

  // The page's two lists. Only the answer to the latest call is shown (FX17,
  // review R3): both review lists may be asked at once, and the one asked
  // for last is the one pressed. true: shown.
  let actAsked=0;
  // `lead`: what a change that went through said, for the failure card (listAgain - FX48)
  async function activity(lead=''){
    const asked=++actAsked, here=onPage();
    let rows, review;
    try{ [rows, review]=await Promise.all([api('/api/portal/admin/activity'),
                                          api('/api/portal/admin/activity/review?state='+rvState)]); }
    catch(e){
      if(e.handled || asked!==actAsked) return false;   // signed out (or another account): that screen says so
      if(!here()) return false;                         // another page is shown now (FX132): nothing of this one
      // no answer: the page's own words, not the browser's ("Failed to fetch" - FX86)
      return activityFailed(e.status ? e.message : 'The portal did not answer.', lead);
    }
    if(asked!==actAsked || !here()) return false;
    // both lists lists, every row drawn - or "could not be loaded" (FX29): an
    // answer of the wrong shape never reads as "nothing to review"
    let html;
    try{
      if(!Array.isArray(rows) || !App.allLists(review, ['entries'])) throw new Error(App.UNREADABLE);
      rvZone=zoneOf(review.time_zone);       // before an allowance's day is put in words (W4, N469)
      html=activityHtml(rows, review.entries);
    }catch(e){ return activityFailed(App.UNREADABLE, lead); }
    rvEntries=review.entries;
    $id('admbody').innerHTML=html;
    return true;
  }
  // `lead`: a change went through before this read (FX48): the card leads with it, and its one alert says
  // it first, then the failed read
  const ACTIVITY_FAILED='The activity could not be loaded';
  function activityFailed(text, lead=''){
    $id('admbody').innerHTML = `
      <div class="card">
        <h2>${ACTIVITY_FAILED}</h2>
        ${lead ? `<p>${App.esc(lead)}</p>` : ''}<p>${App.esc(text)}</p>
        <button class="primary" data-n="${NONCE}" data-act="Adm.retryActivity">Try again</button>
      </div>`;
    App.focusHeading(); App.say(lead ? lead+' '+ACTIVITY_FAILED+': '+text : text,'alert');
    return false;
  }
  function activityHtml(rows, entries){
    return `
      <div class="card">
        <h2>Activity</h2>
        ${reviewHtml(entries)}
        <h3 id="act-h">What happened</h3>
        <p class="muted small">What happened to employees' accounts - two-step sign-in set up, changed or reset, recovery codes used, codes not checked after too many wrong ones. The newest ${rows.length>=200?'200':'entries'} first.</p>
        ${rows.length ? `<div class="table-scroll" role="region" aria-labelledby="act-h" tabindex="0"><table><thead><tr><th>When</th><th>Account</th><th>What happened</th><th>By</th></tr></thead><tbody>
          ${rows.map(r=>`<tr><td class="small muted">${App.esc(App.when(r.at))}</td><td class="addr">${App.esc(r.subject_email)}</td><td>${App.esc(happened(r))}</td><td class="addr">${App.esc(by(r))}</td></tr>`).join('')}
          </tbody></table></div>` : `<p class="muted">Nothing has happened to employees' accounts yet.</p>`}
      </div>`;
  }
  // "Try again": the button goes with the card - the focus to the new heading
  // false: its failure card took the focus to its own heading - or another page was chosen meanwhile (FX132)
  async function retryActivity(){ const still=mine(); if(await home('activity') && still()) App.focusHeading(); }

  // An action's page is read and drawn again only where it was pressed (FX132): its toast says what was done.
  async function assign(id){
    const key=$id('asgMod').value, here=onPage();
    try{ await api('/api/portal/admin/employees/'+id+'/assign',{method:'POST',body:{module_key:key,reason:'manual'}});
      App.toast('Module assigned.'); if(here()) employeeDetail(id, true);
    }catch(e){ App.failNamed(e, here, NOT_ASSIGNED); }
  }


  async function policies(){
    const here=onPage();
    let pols, mods; try{ [pols,mods]=await Promise.all([api('/api/portal/admin/policies'),api('/api/portal/admin/modules')]); }
    catch(e){ if(here()) App.fail(e); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    const modOpts=mods.filter(m=>m.active).map(m=>`<option value="${App.esc(m.key)}">${App.esc(m.title)}</option>`).join('');
    const body=$id('admbody');
    body.innerHTML = `
      <div class="card">
        <h2>Policies</h2>
        ${pols.length? `<table><thead><tr><th>Title</th><th>Ver</th><th>Ack'd</th><th>Remediation</th><th>Active</th><th></th></tr></thead><tbody>
          ${pols.map(p=>`<tr><td>${App.esc(p.title)}${p.file_name?` <span class="pill">file</span>`:''}</td><td>${App.esc(p.version)}</td>
            <td>${p.acks}/${p.of_users}</td><td>${p.triggers_remediation?'yes':'no'}</td>
            <td>${p.active?'yes':'<span class="muted">no</span>'}</td>
            <td>${p.active&&canConfigure()?`<button class="danger ghost" data-n="${NONCE}" data-act="Adm.deactivatePolicy" data-args='["${p.id}"]'>Retire</button>`:''}</td></tr>`).join('')}
          </tbody></table>` : `<p class="muted">No policies yet.</p>`}
      </div>
      ${canConfigure()?`<div class="row">
        <div class="card grow">
          <h3>Publish a policy (text)</h3>
          <label>Title</label><input id="pcTitle" placeholder="Acceptable Use Policy">
          <div class="formgrid"><div><label>Version</label><input id="pcVer" value="1.0"></div>
          <div><label>Remediation module</label><select id="pcMod"><option value="">- none -</option>${modOpts}</select></div></div>
          <label>Body (HTML allowed)</label><textarea id="pcBody" placeholder="<p>Policy text...</p>"></textarea>
          <label class="row" style="align-items:center;gap:8px"><input type="checkbox" id="pcRem" checked style="width:auto"> Assign remediation to everyone on publish</label>
          <div class="spacer"></div>
          <button class="primary" data-n="${NONCE}" data-act="Adm.createPolicy">Publish policy</button>
        </div>
        <div class="card grow">
          <h3>Upload a policy document</h3>
          <label>Title</label><input id="puTitle" placeholder="Data Handling Standard">
          <div class="formgrid"><div><label>Version</label><input id="puVer" value="1.0"></div>
          <div><label>Remediation module</label><select id="puMod"><option value="">- none -</option>${modOpts}</select></div></div>
          <label>File (PDF/DOCX/...) </label><input type="file" id="puFile">
          <label class="row" style="align-items:center;gap:8px"><input type="checkbox" id="puRem" checked style="width:auto"> Assign remediation on upload</label>
          <div class="spacer"></div>
          <button class="primary" data-n="${NONCE}" data-act="Adm.uploadPolicy">Upload &amp; publish</button>
        </div>
      </div>`:''}`;
  }

  async function createPolicy(){
    const body={ title:$id('pcTitle').value.trim(), version:$id('pcVer').value.trim()||'1.0',
      body_html:$id('pcBody').value, triggers_remediation:$id('pcRem').checked,
      remediation_module_key:$id('pcMod').value||null };
    if(!body.title){ App.toast('Title required.'); return; }
    const here=onPage();
    try{ const r=await api('/api/portal/admin/policies',{method:'POST',body});
      App.toast(`Published. Remediation assigned to ${r.assigned_remediation_to||0}.`); if(here()) policies();
    }catch(e){ App.failNamed(e, here, NOT_PUBLISHED); }
  }

  async function uploadPolicy(){
    const f=$id('puFile').files[0];
    if(!$id('puTitle').value.trim()||!f){ App.toast('Title and file required.'); return; }
    const fd=new FormData();
    fd.append('file',f); fd.append('title',$id('puTitle').value.trim());
    fd.append('version',$id('puVer').value.trim()||'1.0');
    fd.append('triggers_remediation',$id('puRem').checked?'true':'false');
    if($id('puMod').value) fd.append('remediation_module_key',$id('puMod').value);
    const here=onPage();
    try{ const r=await api('/api/portal/admin/policies/upload',{method:'POST',form:fd});
      App.toast(`Uploaded. Remediation assigned to ${r.assigned_remediation_to||0}.`); if(here()) policies();
    }catch(e){ App.failNamed(e, here, NOT_PUBLISHED); }
  }

  async function deactivatePolicy(id){
    const here=onPage();
    try{ await api('/api/portal/admin/policies/'+id,{method:'DELETE'}); App.toast('Policy retired.'); if(here()) policies(); }
    catch(e){ App.failNamed(e, here, NOT_RETIRED); }
  }


  async function modules(){
    const here=onPage();
    let mods; try{ mods=await api('/api/portal/admin/modules'); }catch(e){ if(here()) App.fail(e); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    const body=$id('admbody');
    const qExample='[{"text":"Question?","choices":["A","B","C"],"correct_index":1,"explanation":"why"}]';
    body.innerHTML = `
      <div class="card">
        <h2>Training modules</h2>
        <table><thead><tr><th>Title</th><th>Kind</th><th>Level</th><th>Q's</th><th>Min&nbsp;s</th><th>Active</th><th></th></tr></thead><tbody>
          ${mods.map(m=>`<tr><td><b>${App.esc(m.title)}</b><div class="small muted">${App.esc(m.key)}</div></td>
            <td>${App.esc(m.kind)}</td><td>${m.level}</td><td>${m.questions}</td><td>${m.min_seconds}</td>
            <td>${m.active?'yes':'<span class="muted">no</span>'}</td>
            <td>${m.active&&canConfigure()?`<button class="danger ghost" data-n="${NONCE}" data-act="Adm.deactivateModule" data-args='["${m.id}"]'>Retire</button>`:''}</td></tr>`).join('')}
        </tbody></table>
      </div>
      ${canConfigure()?`<div class="card">
        <h3>Create a module</h3>
        <div class="formgrid">
          <div><label>Key (unique)</label><input id="mKey" placeholder="remediation-usb-safety"></div>
          <div><label>Title</label><input id="mTitle" placeholder="USB &amp; Removable Media"></div>
          <div><label>Kind</label><select id="mKind"><option value="remediation">remediation</option><option value="onboarding">onboarding</option><option value="policy">policy</option></select></div>
          <div><label>Level (remediation ladder)</label><input id="mLevel" type="number" value="1"></div>
          <div><label>Min seconds (dwell)</label><input id="mMin" type="number" value="60"></div>
          <div><label>Pass threshold (0-1)</label><input id="mPass" type="number" step="0.05" value="0.7"></div>
        </div>
        <label>Resource URL (optional)</label><input id="mRes" placeholder="https://www.cisa.gov/...">
        <label>Video embed URL (optional, e.g. YouTube /embed/...)</label><input id="mVid" placeholder="">
        <label>Description</label><input id="mDesc">
        <label>Lesson (HTML allowed)</label><textarea id="mLesson"></textarea>
        <label>Questions (JSON array)</label><textarea id="mQ" placeholder='${qExample}'></textarea>
        <div class="spacer"></div>
        <button class="primary" data-n="${NONCE}" data-act="Adm.createModule">Create module</button>
      </div>`:''}`;
  }

  async function createModule(){
    let questions=[];
    const raw=$id('mQ').value.trim();
    if(raw){ try{ questions=JSON.parse(raw); if(!Array.isArray(questions)) throw 0; }
      catch(e){ App.toast('Questions must be a valid JSON array.'); return; } }
    const body={ key:$id('mKey').value.trim(), title:$id('mTitle').value.trim(),
      kind:$id('mKind').value, level:parseInt($id('mLevel').value)||1,
      min_seconds:parseInt($id('mMin').value)||60, pass_threshold:parseFloat($id('mPass').value)||0.7,
      resource_url:$id('mRes').value.trim()||null, video_embed_url:$id('mVid').value.trim()||null,
      description:$id('mDesc').value.trim(), lesson_html:$id('mLesson').value, questions };
    if(!body.key||!body.title){ App.toast('Key and title required.'); return; }
    const here=onPage();
    try{ await api('/api/portal/admin/modules',{method:'POST',body}); App.toast('Module created.'); if(here()) modules(); }
    catch(e){ App.failNamed(e, here, NOT_CREATED); }
  }

  async function deactivateModule(id){
    const here=onPage();
    try{ await api('/api/portal/admin/modules/'+id,{method:'DELETE'}); App.toast('Module retired.'); if(here()) modules(); }
    catch(e){ App.failNamed(e, here, NOT_RETIRED); }
  }


  async function ticketing(){
    const here=onPage();
    let cfg, logs; try{ [cfg,logs]=await Promise.all([api('/api/portal/admin/ticket-config'),api('/api/portal/admin/tickets')]); }
    catch(e){ if(here()) App.fail(e); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    const body=$id('admbody');
    body.innerHTML = `
      <div class="card">
        <h2>Ticketing integration</h2>
        <p class="muted small">When someone is stuck High/Critical too long, the portal sends a JSON envelope to this webhook (e.g. a Jira automation inbound webhook). The portal only sends the information - your team decides what the ticket does.</p>
        <label class="row" style="align-items:center;gap:8px"><input type="checkbox" id="tEnabled" ${cfg.enabled?'checked':''} style="width:auto"> Enabled</label>
        <label>Webhook URL</label><input id="tUrl" value="${App.esc(cfg.webhook_url||'')}" placeholder="https://your-org.atlassian.net/.../hooks/...">
        <div class="formgrid">
          <div><label>Auth header name (optional)</label><input id="tHName" value="${App.esc(cfg.auth_header_name||'')}" placeholder="Authorization"></div>
          <div><label>Auth header value ${cfg.auth_header_set?'(set - leave blank to keep)':''}</label><input id="tHVal" type="password" placeholder="${cfg.auth_header_set?'------':'Bearer ...'}"></div>
        </div>
        <label>System label</label><input id="tLabel" value="${App.esc(cfg.system_label||'Jira')}">
        <div class="spacer"></div>
        <div class="row"><button class="primary" data-n="${NONCE}" data-act="Adm.saveTicketConfig">Save</button>
        <button data-n="${NONCE}" data-act="Adm.testTicket">Send test ticket</button></div>
      </div>
      <div class="card">
        <h3>Ticket log</h3>
        ${logs.length? `<table><thead><tr><th>Event</th><th>Employee</th><th>Result</th><th>Response</th><th>When</th></tr></thead><tbody>
          ${logs.map(t=>`<tr><td>${App.esc(t.event)}</td><td>${App.esc(t.user_email||'-')}</td>
            <td>${t.ok?'<span class="badge Low">sent</span>':'<span class="badge Critical">failed</span>'}${t.status_code?` <span class="small muted">${t.status_code}</span>`:''}</td>
            <td class="small muted">${App.esc((t.response_snippet||'').slice(0,60))}</td>
            <td class="small muted">${t.created_at?App.when(t.created_at):''}</td></tr>`).join('')}
          </tbody></table>` : `<p class="muted">No tickets sent yet.</p>`}
      </div>`;
  }

  async function saveTicketConfig(){
    const body={ enabled:$id('tEnabled').checked, webhook_url:$id('tUrl').value.trim(),
      auth_header_name:$id('tHName').value.trim(), system_label:$id('tLabel').value.trim()||'Jira' };
    const v=$id('tHVal').value; if(v) body.auth_header_value=v;
    const here=onPage();
    try{ await api('/api/portal/admin/ticket-config',{method:'PUT',body}); App.toast('Ticketing saved.'); if(here()) ticketing(); }
    catch(e){ App.failNamed(e, here, NOT_SAVED); }
  }
  async function testTicket(){
    const here=onPage();
    try{ const r=await api('/api/portal/admin/ticket-config/test',{method:'POST'});
      App.toast(r.ok?'Test ticket sent ✓':('Test failed: '+(r.reason||r.response||r.status_code||'error')));
      if(here()) ticketing();
    }catch(e){ App.failNamed(e, here, TICKET_NOT_SENT); }
  }


  async function settings(){
    const here=onPage();
    let s; try{ s=await api('/api/portal/admin/settings'); }catch(e){ if(here()) App.fail(e); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    const body=$id('admbody');
    body.innerHTML = `
      <div class="card">
        <h2>PhishAwareness connection</h2>
        <p class="muted small">The portal URL/tenant were set from your admin sign-in. The service token below authenticates the portal's own background automation - generate it in PhishAwareness under Manage &rarr; Integration (rotate "Portal service token") and paste it here.</p>
        <div class="formgrid">
          <div><label>PhishAwareness URL</label><input id="sUrl" value="${App.esc(s.pa_base_url||'')}"></div>
          <div><label>Tenant ID</label><input id="sTid" value="${App.esc(s.pa_tenant_id||'')}"></div>
          <div><label>Service token ${s.pa_service_token_set?'(set - blank keeps it)':''}</label><input id="sToken" type="password" placeholder="${s.pa_service_token_set?'------':'paste the generated token'}"></div>
          <div><label for="sCode">Your code</label><input id="sCode" autocomplete="one-time-code" aria-describedby="sCode-hint sCode-error">
            <p class="small field-error" id="sCode-error"></p></div>
        </div>
        <p class="muted small" id="sCode-hint">Changing the URL, the tenant ID or the service token needs the code from your own authenticator app - PhishAwareness checks it. Each code works once.</p>
        <div class="spacer"></div>
        <div class="row"><button class="primary" data-n="${NONCE}" data-act="Adm.saveSettings">Save connection</button>
        <button data-n="${NONCE}" data-act="Adm.testSettings">Test connection</button></div>
      </div>
      <div class="card">
        <h2>Escalation policy</h2>
        <div class="formgrid">
          <div><label>Onboarding baseline HRS (Moderate ~ 25-49)</label><input id="sFloor" type="number" value="${s.onboarding_floor}"></div>
          <div><label>Days elevated before in-person + ticket</label><input id="sDays" type="number" value="${s.inperson_after_days}"></div>
        </div>
        <div class="spacer"></div>
        <button class="primary" data-n="${NONCE}" data-act="Adm.saveSettings">Save policy</button>
      </div>
      <div class="card" id="sic">
        <h2 id="sic-h" tabindex="-1">Sign-in countries</h2>
        <div id="sic-body"><p class="muted">Loading...</p></div>
      </div>`;
    return signInCountries();
  }
  // --- the organisation's trusted countries as this portal holds them (Phase 7b, N411) - read-only:
  // the setting is PhishAwareness's (Manage, then Settings); the upkeep job reads it every 5 minutes.
  // It loads on its own: a failure is said in its card, the rest of Settings stays.
  const SIC_MODES={
    off:'Off - no sign-in to the portal is checked by country.',
    alert:'Alert - a sign-in from outside the trusted countries goes on; the employee and the administrators are told.',
    // who is told, as under Alert: the employee too (sign_in_watch.outside_country - review FX135); and a session
    // used from outside is stopped too - its requests are refused (N192), as the console's card says (F1 point 4, N647)
    block:'Block - a sign-in from outside the trusted countries is stopped until an administrator allows it, and so '
      +'is a session used from outside them; the employee and the administrators are told.',
  };
  const SIC_WHERE='Set in PhishAwareness under Manage, then Settings - the portal follows a change within 5 minutes.';
  const SIC_NEVER='Not read from PhishAwareness yet - until it is, the portal checks no sign-in by country.';
  const SIC_INSTALL_OFF="This portal's own switch (PORTAL_SIGN_IN_COUNTRIES) is off: it checks no sign-in by "
    +'country, whatever the setting says.';
  const SIC_INSTALL_UNKNOWN="This portal's own switch (PORTAL_SIGN_IN_COUNTRIES) has a value it does not know, so "
    +'it is taken as on: the portal checks sign-ins as the setting says. Its operator sets it to on or off.';
  // the viewer's address as THIS portal sees it (S4, N425 - the console's "Your address now", N187)
  const SIC_PRIVATE="If you are not on the portal's own network, this portal may not see real addresses - its "
    +'operator checks FORWARDED_ALLOW_IPS.';
  function sicAddress(d, second){
    const a=d.your_address || {};
    return ['Your address now, as this portal sees it: '+(a.name || 'not known')+'.',
      !second ? '' : sicSecond(d, a),
      a.country==='private' ? SIC_PRIVATE : ''];
  }
  // after PhishAwareness's own 404: until when the portal goes on with its copy, and that its check turns Off then
  // (FX77, Q2) - while the copy still checks something, and only before that time (the next upkeep run drops it)
  function sicGoneUntil(d){
    if(!d.gone_since || !d.gone_until || d.mode==='off' || !(Date.parse(d.gone_until)>Date.now())) return '';
    return 'The portal goes on with the copy it read last until '+App.when(d.gone_until)+' - then its check turns Off.';
  }
  // the lookup's line for that address (FX74, RF3 - the console's N588): a remembered answer as it is; with none,
  // "yet" only where the service will be asked (an address with a country, inside the trusted countries or under
  // Block - standing.stand's ask); a private network is never asked - said so; any other never asked: no line
  function sicSecond(d, a){
    if(a.second==='none') return 'The lookup service names no country for it.';
    if(a.second!==null && a.second!==undefined) return 'The lookup service places it in '+(a.second_name || a.second)+'.';
    if(a.country==='private') return 'The lookup service is never asked about a private network.';
    const inside=(d.countries || []).some((c)=>c && c.code===a.country);
    return a.country && (inside || d.mode==='block') ? 'The lookup service has no answer for it yet.' : '';
  }
  // whether this portal can ask the lookup service itself (N209, N351) - and, the setting on, whether it does
  function sicLookup(d, on){
    const lk=d.lookup || {}, second=on && d.second_source===true;
    if(lk.service) return 'This portal has its own lookup service ('+(lk.provider || 'a lookup service')+')'
      +(!on ? '.' : second ? ": a sign-in's network is checked with the registry files and the lookup service."
        : ', but the setting does not use it: the registry files only.');
    return 'This portal has no lookup service of its own'
      +(second ? ": the setting's second check is not made here - the registry files only." : '.');
  }
  function sicLines(d){
    const on=d.mode==='alert' || d.mode==='block';
    const names=(d.countries || []).map((c)=>c.name || c.code);
    return [SIC_MODES[d.mode] || SIC_MODES.off,
      on && names.length ? 'Trusted countries: '+countryNames(names)+'.' : '',
      on && d.time_zone ? 'Time zone: '+d.time_zone+'.' : '',
      d.read_at ? 'Read from PhishAwareness '+App.when(d.read_at)+'.' : SIC_NEVER,
      d.gone_since ? 'PhishAwareness has no such setting (HTTP 404) since '+App.when(d.gone_since)+'.' : '',
      sicGoneUntil(d),
      SIC_WHERE,
      // its lookup line by sicLookup's own rule: on, this install's switch on, ticked, a service (FX75, RF4)
      ...sicAddress(d, on && !d.install_off && d.second_source===true && !!(d.lookup || {}).service),
      d.install_off ? SIC_INSTALL_OFF : '',
      d.install_switch_unknown ? SIC_INSTALL_UNKNOWN : '',
      sicLookup(d, on && !d.install_off)].filter(Boolean);
  }
  async function signInCountries(){
    const still=mine(), here=onPage();
    let d;
    try{ d=await api('/api/portal/admin/sign-in-countries'); }
    catch(e){
      const box=$id('sic-body');
      // signed out, or another page now - also Settings chosen again: its own card reads it (FX132)
      if(e.handled || !still() || !here() || !box) return;
      sicFailed(e.status ? e.message : 'The portal did not answer.');
      return;
    }
    const box=$id('sic-body');
    if(!still() || !here() || !box) return;
    // an answer of the wrong shape is no setting (FX29's rule; 7b review R3, N464) - nor one that cannot be
    // drawn: said as a failed read, never as Off
    let html, missing='';
    try{
      if(!sicShaped(d)) throw new Error(App.UNREADABLE);
      missing=sicNoData(d);
      // IPinfo's credit line goes with the lookup service's state (N210 - the console's settings section)
      html=(missing ? `<p class="banner bad">${App.esc(missing)}</p>` : '')
        +sicLines(d).map((l)=>`<p>${App.esc(l)}</p>`).join('')+((d.lookup || {}).service ? CREDIT_HTML : '');
    }catch(e){ sicFailed(App.UNREADABLE); return; }
    box.innerHTML=html;
    if(missing) App.say(missing,'alert');
  }
  // No country data on this portal while Alert or Block is saved and its switch is on (FX64, the manager's N506 -
  // N184): the check is skipped, so the saved setting checks nothing here until data arrives - first in the card, in
  // the alert style, said as an alert (the console's twin says it of its own server's data)
  function sicNoData(d){
    const label={alert:'Alert', block:'Block'}[d.mode];
    if(!label || d.install_off || d.has_data!==false) return '';
    return 'This portal has no country data yet, so the saved '+label+' checks nothing on this portal until it has '
      +"some: sign-ins to the portal go on as with Off. Its operator checks the download of the registries' file.";
  }
  // the setting as this card reads it: an object with one of the three modes (its own key - not one every object
  // has) and a list of countries
  const sicShaped=(d)=>!!d && typeof d==='object' && Object.prototype.hasOwnProperty.call(SIC_MODES, d.mode)
    && Array.isArray(d.countries);
  // A failed read is said as the page's other failed reads (7b review A6, N458): in the alert line - the card
  // loads after the page has taken the focus -, in the card not muted (it is no fact of the setting), with Try again.
  function sicFailed(why){
    const text='Could not load the sign-in countries: '+why;
    $id('sic-body').innerHTML=`<p>${App.esc(text)}</p>
      <button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.sicReload">Try again</button>`;
    App.say(text,'alert');
  }
  // "Try again" goes when pressed: the focus to the card's heading first, and what was said of the failure goes
  function sicReload(){ const h=$id('sic-h'); if(h) h.focus(); App.say(''); return signInCountries(); }

  async function saveSettings(){
    const body={ pa_base_url:$id('sUrl').value.trim(), pa_tenant_id:$id('sTid').value.trim(),
      onboarding_floor:parseFloat($id('sFloor').value), inperson_after_days:parseInt($id('sDays').value) };
    const t=$id('sToken').value; if(t) body.pa_service_token=t;
    // the admin's own code, for a change of the connection (P10): sent once -
    // typed again after any answer it would be a replay, counted as wrong
    const field=$id('sCode'), code=field.value.trim(), from=document.activeElement; if(code) body.code=code;
    field.value=''; $id('sCode-error').textContent=''; field.removeAttribute('aria-invalid');
    const here=onPage();
    try{ await api('/api/portal/admin/settings',{method:'PUT', body, oneTimeCode:!!code}); App.toast('Settings saved.');
      if(here()) settings(); }
    catch(e){
      if(e.handled) return;
      // a refused code is said as on every code form (re-review RR2, FX13): a
      // missing or wrong one at the field, a lock or no answer in the alert
      // line; anything else is not about the code - a notice, as before
      const aboutCode = code && (e.code==='wrong_code' || e.code==='locked' || e.code==='not_resent'
                                 || e.status===503 || !e.status);
      // its page left meanwhile: named, in the channel it has - the alert line for the code, a notice for the
      // rest - nothing marked or focused there (F1 point 10b, N648)
      if(!here()){
        if(e.code==='code_needed') App.say(NOT_SAVED+e.message,'alert');
        else if(aboutCode) App.say(NOT_SAVED+(e.status ? App.refusalText(e) : RESET_NO_ANSWER),'alert');
        else App.failNamed(e, here, NOT_SAVED);
        return;
      }
      if(e.code==='code_needed'){ App.fieldProblem(field, e.message, from); return; }
      if(!aboutCode){ App.fail(e); return; }
      App.refusedAt(field, e, e.status ? App.refusalText(e) : RESET_NO_ANSWER, from);
    }
  }
  async function testSettings(){
    const here=onPage();
    try{ const r=await api('/api/portal/admin/settings/test',{method:'POST'});
      App.toast(r.ok?`Connected ✓ (${r.employees} employees)`:('Failed: '+(r.error||'error')));
    }catch(e){ App.failNamed(e, here, NOT_TESTED); }
  }

  return { authScreen, doLogin, home, tab, overview, retry, sync, employees, employeeDetail,
           askReset, closeReset, doReset, activity, retryActivity, forget, mine,
           showReview, askReview, closeReview, doReview,
           askAllow, closeAllow, doAllow, askRemove, closeRemove, doRemove,
           assign, policies, createPolicy, uploadPolicy, deactivatePolicy,
           modules, createModule, deactivateModule, ticketing, saveTicketConfig,
           testTicket, settings, sicReload, saveSettings, testSettings };
})();

document.addEventListener('DOMContentLoaded', App.boot);


// One delegated listener instead of inline onclick handlers, so the
// Content-Security-Policy can forbid inline script (audit M15). Only the
// portal's own App / Emp / Adm functions can be called this way.
const ACTIONS = { App, Emp, Adm };
document.getElementById('logoutBtn').addEventListener('click', () => App.logout());
document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-act]');
  // only elements this page built carry this load's random token, so
  // injected markup cannot trigger an action (Phase 3b security review)
  if (!el || el.dataset.n !== NONCE) return;
  const [obj, fn] = el.dataset.act.split('.');
  const target = ACTIONS[obj];
  if (!target || typeof target[fn] !== 'function') return;
  if (el.getAttribute('aria-disabled') === 'true') return;       // busy (Phase 5c)
  const out = target[fn](...(el.dataset.args ? JSON.parse(el.dataset.args) : []));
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
  const [obj, fn] = form.dataset.submit.split('.');
  const target = ACTIONS[obj];
  if (!target || typeof target[fn] !== 'function') return;
  const btn = form.querySelector('button[type="submit"]');
  if (btn && btn.getAttribute('aria-disabled') === 'true') return;      // busy
  if (!App.checkFields(form)) return;
  const out = target[fn]();
  if (out && typeof out.then === 'function' && btn) {
    btn.setAttribute('aria-disabled', 'true');
    out.finally(() => btn.removeAttribute('aria-disabled'));
  }
});
// a link pasted into a tab that is already open changes only the fragment
window.addEventListener('hashchange', () => { if (Emp.takeLink()) Emp.linkPage(); });
