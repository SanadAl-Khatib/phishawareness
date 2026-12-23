/* ---------------- Employee ---------------- part 2 of 4: employee.js.
   `Emp`: the employee's pages - sign-in and sign-up, the link pages, the dashboard (My training, Policies, History,
   Two-step sign-in, Security), a lesson and its knowledge check. Uses `App` (core.js). */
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
  // Only inside one person's own steps (N1822, N1963): the card's own screens (Sign in, Create account, Forgot
  // password?, Back to sign in - RF24), a sign-in's code step, and a link page's "Save my password" with the sign-in
  // form it draws ("sign in with it"). The start page empties it (unfill - "Back to the start page", a Sign out's
  // start page, the page's first draw): the next person's "I'm an employee" never shows the last person's address;
  // a Sign out and an end screen empty it too (forget).
  let prefill='';
  function unfill(){ prefill=''; }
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
      <div class="card auth-card">
        ${App.authHead(TITLES[tab])}${tabs}
        ${tab==='login'?loginForm():tab==='register'?registerForm():forgotForm()}
        <p class="small center" style="margin-top:14px"><button type="button" class="linkish" data-n="${NONCE}" data-act="${tab==='forgot'?'Emp.authScreen':'App.landing'}">${tab==='forgot'?'Back to sign in':'Back to the start page'}</button></p>
      </div>`;
    App.uncover();                       // a page left for good (G1b): its cover goes once this is drawn in its place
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
    // a second password step of the sign-in on screen while its first is on its way - the "Sign in" tab draws the
    // form again with a fresh button (item 16 (c)): it waits for that answer, whose code step is this sign-in's (a
    // second step would make the server's unfinished sign-in another: the code refused, not_this_sign_in). A
    // sign-in the page left (Forgot password?, the start page) is another run: a new step goes (R2-F1).
    if(run.pass){ App.say(WAIT_ANSWER,'alert'); return; }
    prefill=$id('le').value.trim();
    App.say('Signing in...');            // announced while it runs (RF24)
    const r=run, n=++logins, body={email:prefill, password:$id('lp').value};
    r.pass=true;
    loginsOut.add(n);
    let d=null, e=null;
    if(cancelsOut) await cancelsHeard();  // this tab's give-up on its way: its answer first (R2-F1) - 5 s at most
    if(r===run){
      try{ d=await App.api('/api/portal/auth/login',{method:'POST', body}); }
      catch(x){ e=x; }
    }
    r.pass=false;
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
    keepLeft(proof, true);
    const out=App.api('/api/portal/auth/login/cancel',{method:'POST', quiet:true, asTab:false, csrf:proof})
      .then(()=>keepLeft(proof, false), ()=>{}).finally(()=>{ cancelsOut-=1; });
    cancels=Promise.all([cancels, out]);
  }
  // A give-up the server did not hear (no answer, a refusal - item 16 (e)): the sign-in stays in the browser (its
  // cookie pair) for its 5 minutes, and a reload of this tab took it up again at its code step, for whoever sat
  // there. Until a give-up is heard, the tab keeps the sign-in as left - in its sessionStorage, the SHA-256 of the
  // proof, never the proof (N654's way, App.sha256); at load (givenUpAtLoad) such a sign-in is not one to take up:
  // it is given up again, quietly. What still stands: another tab of the browser knows nothing of it (the storage is
  // the tab's), and storage blocked keeps nothing - the sign-in then ends by itself, as before.
  const LEFT_STEPS='portal_left_sign_ins', LEFT_TAG=/^[0-9a-f]{64}$/, LEFT_KEPT=5;
  function leftSteps(){
    let kept=null;
    try{ kept=JSON.parse(sessionStorage.getItem(LEFT_STEPS)||'null'); }catch(e){ kept=null; }
    // a value of another shape counts as none (and goes with the next write)
    return Array.isArray(kept) && kept.every((t)=>typeof t==='string' && LEFT_TAG.test(t)) ? kept : [];
  }
  function writeLeft(list){
    try{
      if(list.length) sessionStorage.setItem(LEFT_STEPS, JSON.stringify(list.slice(-LEFT_KEPT)));
      else sessionStorage.removeItem(LEFT_STEPS);
    }catch(e){ /* storage blocked: nothing kept - a reload may take it up; it ends by itself */ }
  }
  function keepLeft(proof, left){
    const tag=App.sha256(proof), list=leftSteps().filter((t)=>t!==tag);
    writeLeft(left ? [...list, tag] : list);
  }
  // At load (boot, before a sign-in is taken up): the sign-in in this browser is one this tab left - kept as left,
  // given up again; a record of any other (ended since, or another tab's newer sign-in) goes.
  function givenUpAtLoad(){
    const c=App.cookie(PENDING_CSRF), tag=c ? App.sha256(c) : null, left=!!tag && leftSteps().includes(tag);
    writeLeft(left ? [tag] : []);
    if(left){ leftProofs.add(c); giveUp(c); }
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
  // A page covered for good (App's cover, G1b): the sign-in on it and its link are LEFT for their answers too (the
  // security review's S58-2) - a late yes of its set-up is signed out at once, quietly, and never drawn (unwanted, FX131's
  // rule), a late refusal is not said, a link's answers draw nothing (pageRun). The sign-in in the middle stays at the
  // server, its proof here: "Start again" takes it up where it is (resume - the set-up with the key the server keeps),
  // a link pasted gives it up (linkPage)
  function leftAway(){ run.away=true; run={out:0}; pageRun+=1; }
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
  // link's "Save my password" signs out whoever is signed in here. One a page covered for good left (r.away - S58-2):
  // the same - never drawn, under that cover nor after it.
  // A set-up's yes (its recovery codes in the answer) for a page covered for good: the cover then says the codes were
  // never shown - when this browser is not signed in to it, signed out or taken over by a newer sign-in (N2412); while
  // its sign-out has not worked, also that this browser is still signed in to it - until a later try works (N2419)
  async function unwanted(d, r){
    const value=App.cookie('portal_csrf');                // its session's, as that answer set it (N654 - R2-F2)
    const setUp=r.away && Array.isArray(d.recovery_codes);
    const codes=()=>{ if(setUp) App.codesNeverShown(); };
    try{ await App.api('/api/portal/auth/logout',{method:'POST', quiet:true, as:d.user.id}); codes(); return; }
    catch(e){ if(e.status===409){ codes(); return; } }
    if(r.link || r.away){ App.leftSignedIn('employee', d.user.id, value, setUp); return; }  // never drawn - said, tried again (N654)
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
      <div class="card auth-card">
        <h1>Enter your code</h1>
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
    App.uncover();                       // a page left for good (G1b): its cover goes once this is drawn in its place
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
    if(r!==run){ if(d) await unwanted(d, r); else leftLate(r, e); return; }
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
  // A sign-in a link page left while its step was on its way (r.left: its proof): that step's late answer - no yes
  // (a yes is signed out: unwanted), and not one that says the sign-in is over - gives it up, quietly, kept as left
  // until heard (giveUp - 16 (e)): a reload then does not take it up again under whoever sits there (item 7)
  function leftLate(r, e){
    const p=r.left;
    if(!p || (e && signInOver(e)!==null)) return;
    leftProofs.add(p); giveUp(p);
  }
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
    const r=run, left=proof;
    r.out+=1;                             // this run is over either way: never counted down
    try{ await App.api('/api/portal/auth/login/cancel',{method:'POST', quiet:true, asTab:false, csrf:proof||''}); }
    // not heard: the sign-in ends by itself - kept as left meanwhile, so a reload does not take it up (16 (e))
    catch(e){ if(left){ leftProofs.add(left); keepLeft(left, true); } }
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
      <div class="card auth-card wide">
        <h1>Set up two-step sign-in</h1>
        <p class="addr">Signing in as ${App.esc(step.email)}. Every account signs in with its password and a code from an authenticator app - this account has none yet. ${App.esc(finishBy())}</p>
        <div id="su-body"><p class="muted">Loading...</p></div>
        <p class="small center step-links"><button type="button" class="linkish" data-n="${NONCE}" data-act="Emp.leave">Use another account</button></p>
      </div>`;
    App.uncover();                       // a page left for good (G1b): its cover goes once this is drawn in its place
    App.focusHeading();
    return loadKey();
  }
  async function loadKey(){
    const {r, d:k, e}=await ask('/api/portal/auth/totp/start');
    if(r!==run){ leftLate(r, e); return; }                   // a sign-in the page has left (C1)
    if(!$id('su-body')) return;          // its page left and dropped meanwhile (G1b - dropOnce): nothing drawn or kept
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
  function copyKey(){ if(key && key.secret) return App.copyKey(key.secret); }
  async function doSetUp(){
    if(busy()) return;
    const f=$id('su'), from=document.activeElement;
    App.say('Checking...');
    const {r, d, e}=await ask('/api/portal/auth/totp/confirm',{code:f.value});
    if(r!==run){ if(d) await unwanted(d, r); else leftLate(r, e); return; }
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
      <div class="card auth-card wide">
        <h1>Save your recovery codes</h1>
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
    r.asking=asked;                       // a link page meanwhile: given up when this answers (item 7)
    App.say('Checking your sign-in...');
    let d;
    try{ d=await App.api('/api/portal/auth/login/state',{quiet:true, asTab:false}); }
    catch(e){
      r.asking=null;
      if(r!==run){ leftLate(r, e); return; }
      const over=signInOver(e);
      if(over!==null){ startAgain(over); return; }
      const text=e.status ? e.message : 'The portal did not answer.';
      proof=asked;                       // the card's sign-in is the run's: "Sign in with your password" gives it up (C-3)
      App.title('Sign-in not checked');
      App.view().innerHTML = `
        <div class="card auth-card">
          <h1>Your sign-in could not be checked</h1>
          <p>${App.esc(text)}</p>
          <button type="button" class="primary" data-n="${NONCE}" data-act="Emp.resume">Try again</button>
          <button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.leave">Sign in with your password</button>
        </div>`;
      App.uncover();                     // a page left for good (G1b): its cover goes once this is drawn in its place
      App.focusHeading(); App.say(text,'alert');
      return;
    }
    r.asking=null;
    if(r!==run){ leftLate(r); return; }
    prefill=d.email||prefill;
    began(d, asked);
  }
  // "Email me a link" (Create account, Forgot password?): its answer is said on the screen that asked, as before. That
  // screen left before the answer came - its form is gone (another tab of the card, Back to sign in, the start page, a
  // link page) - the answer is not that screen's: a yes is said in the toast (the server's own sentence - it stays
  // until it is dismissed, N1512), a refusal in the alert line, named (item 16 (a); F1 point 10b's pattern,
  // N648). No answer at all: the page's own words, never the browser's (N1013's rule).
  const LINK_NOT_SENT='Link not sent: ';
  const linkSaid=(here, d)=>{ if(here()) App.say(d.message); else App.toast(d.message); };
  async function doRegister(){
    const form=$id('re').form, here=()=>form.isConnected;
    prefill=$id('re').value.trim();
    App.say('Sending...');
    let d;
    try{ d=await App.api('/api/portal/auth/register',{method:'POST',body:{email:prefill}}); }
    catch(e){ App.failNamed(e, here, LINK_NOT_SENT); return; }
    linkSaid(here, d);
  }
  async function doForgot(){
    const form=$id('fe').form, here=()=>form.isConnected;
    prefill=$id('fe').value.trim();
    App.say('Sending...');
    let d;
    try{ d=await App.api('/api/portal/auth/forgot',{method:'POST',body:{email:prefill}}); }
    catch(e){ App.failNamed(e, here, LINK_NOT_SENT); return; }
    linkSaid(here, d);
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
    // a code step on screen - or the card of a sign-in that could not be checked (C-3) -, nothing of it on its way:
    // given up, as "Use another account" does - quietly, kept as left until heard (item 16 (f), (e)): a reload does
    // not take it up under the link's page. A step whose request IS on its way (a code, the set-up's key, the read
    // of a reload's sign-in) is left to its answer (FX131: a yes signed out at once) - an answer that is no yes and
    // does not say the sign-in is over gives it up then (leftLate - item 7, N1607's rest)
    if(proof && !run.out){ leftProofs.add(proof); giveUp(proof); }
    else run.left=proof || run.asking || null;
    run.link=true; drop(); forgetPages();
    App.linkTakesOver();
    App.state.mode='employee'; App.setChrome();
    App.say('Checking your link...');    // "Try again" too (re-review A5)
    const page=pageRun;
    let info=null, failed=null;
    try{ info=await App.api('/api/portal/account/link/inspect',{method:'POST',body:{token:linkToken}}); }
    catch(e){ failed=e; }
    if(linkToken===null) return;         // the page left and its token dropped meanwhile (G1b - dropOnce): nothing drawn
    if(page!==pageRun) return;           // ... or covered for good meanwhile, also by a pagehide that led nowhere (S58-2)
    if(!info){
      // only a 400 means the link itself is no good; anything else (no
      // network, too many tries, a server error) may pass - the same link
      // can be tried again (review RF19)
      const dead=failed.status===400;
      App.title(dead?'Link cannot be used':'Link not checked');
      App.view().innerHTML = `
        <div class="card auth-card">
          <h1>${dead?'This link cannot be used':'The link could not be checked'}</h1>
          <p>${App.esc(failed.message)}</p>
          ${dead?'':`<button type="button" class="primary" data-n="${NONCE}" data-act="Emp.linkPage">Try again</button> `}
          <button type="button" class="${dead?'primary':'ghost'}" data-n="${NONCE}" data-act="App.signInAgain" data-args='["employee"]'>Go to sign in</button>
        </div>`;
      App.uncover();                     // pasted into a covered page (G1's R4): the cover goes once this is drawn
      App.focusHeading(); App.say(failed.message,'alert'); return;
    }
    App.view().innerHTML = `
      <div class="card auth-card">
        <h1>${App.esc(LINK_TITLES[info.purpose]||'Choose a password')}</h1>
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
    App.uncover();                       // pasted into a covered page (G1's R4): the cover goes once this is drawn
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
    // its page left meanwhile - covered for good (S58-2), another link, a sign-out: its answer draws, says and changes
    // nothing here (the server has set the password and ended that account's sessions; this browser's session stays
    // as it was, as when a link page is left unused)
    const page=pageRun, here=()=>page===pageRun;
    try{
      const d=await App.api('/api/portal/account/link/complete',{method:'POST',body:{token:linkToken,password:pw}});
      if(!here()) return;
      linkToken=null; prefill=d.email;
      // a link wins over an open session: whoever was signed in here is signed
      // out (the server already ended this account's sessions) - and when
      // that could not be done, the page says so (review CR-M1)
      let out=true;
      try{ await App.api('/api/portal/auth/logout',{method:'POST',quiet:true,asTab:false}); }catch(e){ out=false; }
      if(out) App.leftOver('employee');  // whoever was signed in here is out - a sign-in this tab left too (N654)
      if(!here()) return;
      App.stopWatch(); App.state.empUser=null;
      App.setChrome();                 // the header no longer names them (RF19)
      App.signInAgain('employee');     // a sign-in begun: what was said over the link page goes (N1805)
      if(out){ App.say('Your password is set - sign in with it.'); }
      else{ App.say('Your password is set. This browser may still be signed in to the account that was open here - sign in now, or close the browser before you leave.','alert'); }
    }catch(e){
      if(!here()) return;
      if(e.status===422 && e.detail && Array.isArray(e.detail.password)){
        for(const text of e.detail.password){ const li=document.createElement('li'); li.textContent=text; list.appendChild(li); }
        p1.setAttribute('aria-invalid','true');
        App.say('Choose another password: '+e.detail.password.join(' '),'alert');
        p1.focus();
      } else { App.say(e.message,'alert'); }
    }
  }
  const $id=(i)=>document.getElementById(i);
  // --- values shown once, and the back-forward cache (Phase 8, Gate 2's G1b - plan_p8_g1.md section 7; the security
  // review's changes 4 and 5, the manager's N2306 and N2310) -----------------------------------------------------
  // An authenticator's key and its QR code, recovery codes, a link's token and the passwords typed on its page are
  // never shown again after the page comes back from the browser's back-forward cache, whatever the server answers -
  // a session alone could not show them again. They go AT THE RETURN (App's pageshow), not at pagehide: one that led
  // nowhere must not take the key from a person who only went to their authenticator app (the cached page holds them
  // until it comes back - the cover hides, it does not erase). The set-up of a sign-in and a link's page: nothing can
  // confirm them - covered for good, the whole page goes (App: "This page was left", Start again). A signed-in page:
  // the value alone, one line in its place, how to get a new one; the page holds the dashboard no longer for it.
  const GONE='This was shown once and is not shown again after the page was left.';
  const GONE_CODES=GONE+' If you did not save them, make new recovery codes.';
  const GONE_KEY=GONE+' Change authenticator app again to get a new key.';
  // ... a line that can take the focus: at the server's yes it does, when the focus was lost or sat in what was dropped -
  // a screen reader then reads it (F58r-1)
  const goneHtml=(text)=>`<p tabindex="-1">${App.esc(text)}</p>`;
  // a screen no session can confirm, with such a value: a link's page (its token - also while it is checked), the
  // set-up of a sign-in (its key - also while it loads) - which one ('link', 'set-up'; '' none): App's cover says how
  // to go on by the kind (N2402)
  const onceUnfinished=()=>linkToken!==null ? 'link' : $id('su-body') ? 'set-up' : '';
  // Returns the first line put in a value's place, in the page's order (F58r-1 - App's cover gives it the focus), or null.
  // What points at a dropped value goes with it (`data-for-once` its kind - the look's B8-LA2-2: the new app's "scan this
  // QR code" with no QR code left)
  function dropOnce(){
    if(onceUnfinished()){ linkToken=null; key=null; App.view().innerHTML=''; return null; }
    let first=null;
    for(const box of App.view().querySelectorAll('.once')){
      box.insertAdjacentHTML('afterend', goneHtml(box.dataset.once==='key' ? GONE_KEY : GONE_CODES));
      if(!first) first=box.nextElementSibling;
      for(const at of App.view().querySelectorAll(`[data-for-once="${box.dataset.once}"]`)) at.remove();
      box.remove();
    }
    shown=null;
    if(key && key.secret) key={until:key.until};      // the deadline stays - it is no secret (the form's hint)
    return first;
  }
  // a sign-out leaves nothing typed here for the next person at this
  // computer: the address and any link not used yet (review RF19) - nor
  // anything shown (6c review C4): a sign-in in the middle, the recovery
  // codes shown once and the new app's key (Emp.downloadCodes() from the
  // console still saved them), and the two-step page's state - a count
  // still on its way is not taken; nor a Security page action on its way
  // (FX13): End and Forget work at once after the next sign-in, and the old
  // answer does nothing to its page
  function forget(){ prefill=''; linkToken=null; drop(); pageRun+=1; forgetPages(); }
  // ... and what its pages were drawn from: the person's training, risk and
  // policies (Emp.render('training') typed in the browser's developer tools
  // drew them after a sign-out, the server not asked: the final security
  // review, screens-4). A link's page forgets these too: it is not that
  // person's, and its "Save my password" signs them out
  function forgetPages(){ shown=null; ts=idleTs(); tsAsked+=1; sec=null; secAsked+=1; secBusy=false; secRun+=1;
                          forgetFrom=null; cache=nobodys(); readUnder=null; lessonTitle=''; }

  const nobodys=()=>({me:null,assignments:[],policies:[]});
  let cache=nobodys();
  // cacheOld(): a change answered once its page was left (a policy acknowledged, a lesson's answers - F1 point 2b)
  // made what the pages draw from out of date: the next page chosen reads the dashboard again before it is drawn.
  // Counted (R3-F1): a read that began before such an answer does not make the data current again.
  // And the data kept is current only for the browser's sign-in it was read under (item 3b, N1955): `readUnder` is
  // that sign-in's own value - its CSRF cookie, one per sign-in, set by the sign-in's answer and removed by the
  // sign-out's - noted when the read is SENT (an answer that comes after the sign-in changed was the one before's).
  // Another one now, or none - signed out in another tab, or another person signed in there (one sign-in of a kind
  // per browser) - and the page chosen reads again: the server's answer (401, 409) says the account has left. Drawn
  // from the data kept, nothing was asked: a tab left open showed that employee's pages to whoever sat there. (A
  // sign-out or a link page here empties the rail: nothing can be chosen until the next sign-in's own read is drawn.)
  let changedLeft=0, readAt=0, readUnder=null;
  const signInNow=()=>App.cookie('portal_csrf');
  const cacheOld=()=>readAt!==changedLeft || readUnder!==signInNow();
  // The reads of the dashboard, numbered as they are sent (item 16 (h)): `dashTaken` the newest that answered - its
  // answer taken, or refused (C56-2).
  // An older one that answers after it (the same page chosen again after another while its data was old; two policies
  // acknowledged one after the other) brings older data: neither kept nor drawn - nor, refused, said. Its caller hears
  // what its page shows (`older`): drawn there by the newer read (true); that read's card, the newer read refused
  // (null - C56b-2: nothing is drawn, focused or said over the card - History drawn from the data kept, older still,
  // was; a change whose read it was still says what it did); another page chosen meanwhile (false).
  let dashAsked=0, dashTaken=0;

  // `lead`: a change went through before this read ("I have read and agree") - its card leads with it (N1011)
  async function dashboard(tab='training', lead=''){
    const here=choose(tab), at=changedLeft, asked=++dashAsked;   // its page is chosen now (R2-F6)
    const under=signInNow();             // the browser's sign-in this read is sent under (N1955)
    // an older read's answer: what its page shows - `readAt` is -1 exactly while the newest read answered was refused
    const older=()=>!here() ? false : readAt===-1 ? null : true;
    try{
      const [me,assignments,policies]=await Promise.all([
        api('/api/portal/me'), api('/api/portal/assignments'), api('/api/portal/policies')]);
      if(asked<dashTaken) return older();
      dashTaken=asked;
      App.state.empUser=me; App.setChrome();
      cache={me,assignments,policies}; readAt=at; readUnder=under;
    }catch(e){
      if(e.handled) return false;      // signed out (or another account): that screen says so
      if(asked<dashTaken) return older();
      // the newest read so far, refused (the re-review's C56-2): an older one answering after it brings data older
      // than the server's then - neither kept nor drawn, nor (refused) said again; this read's card and its "Try
      // again" stay. And nothing kept passes as current (a change this read was to show - "I have read and agree" -
      // is not in it): the next page chosen reads again
      dashTaken=asked; readAt=-1;
      if(!here()) return false;        // another page chosen meanwhile: nothing drawn over it (R2-F6)
      // not a passing toast over the old screen: say it, and offer the way on
      // (re-review A3 - "Signed in." was announced over a failed load)
      return trainingFailed(tab, e.status ? e.message : 'The portal did not answer.', lead);   // (N1013)
    }
    if(!here()) return false;            // another page chosen meanwhile: the later choice wins (R2-F6)
    // drawn - or, an answer it cannot draw, the dashboard's own failure: never a change's (L1)
    try{ render(tab); }catch(e){ return trainingFailed(tab, App.UNREADABLE, lead); }
    return true;
  }
  const TRAINING_FAILED='Your training could not be loaded';
  function trainingFailed(tab, why, lead=''){
    App.title('Training not loaded');
    App.view().innerHTML = `
      <div class="card auth-card">
        <h1>${TRAINING_FAILED}</h1>
        ${lead ? `<p>${App.esc(lead)}</p>` : ''}<p>${App.esc(why)}</p>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Emp.retry" data-args='["${tab}"]'>Try again</button>
      </div>`;
    // the focus moves only when this card took it (it was in the page drawn over) - where the person can be, its
    // heading; never from where they have it: History read again on its own (historyAgain - nothing pressed) took it
    // from the rail (C-4). A page chosen in the rail puts it on the heading itself (tab's focusPage)
    if(App.focusLost()) App.regain();
    App.say(lead ? App.leading(lead, TRAINING_FAILED+': '+why) : why,'alert');
    return false;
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
  // a page's h1: its own name, the rail's (N716) - on the two pages that put the focus back on their
  // heading, with the id they find it by
  const ownName=(tab)=>(PAGES.find(([k])=>k===tab)||PAGES[0])[1];
  const PAGE_IDS={'two-step':' id="ts-title" tabindex="-1"', security:' id="sec-title" tabindex="-1"'};
  function render(tab){
    drawn(tab);                          // the page chosen is the page drawn (R3-F1)
    App.title(ownName(tab));             // each page its own title (N706)
    App.say('');   // old messages stay behind (re-review A7)
    stopTimer();   // leaving a lesson: its dwell timer must not keep beating
    ts=idleTs();
    const me=cache.me;
    App.view().innerHTML = `
      <h1${PAGE_IDS[tab]||''}>${App.esc(ownName(tab))}</h1>
      ${statusBanner(me)}
      <div class="row" style="gap:14px;margin-bottom:8px">
        <div class="stat grow"><div class="l">Status</div><div class="n" style="font-size:1.2rem"><span class="badge status ${App.statusClass(me.status)}">${App.esc(me.status)}</span></div></div>
        <div class="stat grow"><div class="l">Current risk (PhishAwareness)</div><div class="n" style="font-size:1.2rem"><span class="badge ${App.bandClass(me.risk.band)}">${App.esc(me.risk.band)}</span> <span class="muted small">HRS ${App.esc(me.risk.hrs)}</span></div></div>
        <div class="stat grow"><div class="l">Outstanding</div><div class="n">${me.outstanding_count}</div></div>
      </div>
      <div id="empbody"></div>`;
    // the dashboard's pages: in the rail (Phase 8, item 5b); the policies to acknowledge counted in the button's
    // name - "Policies, 2 to acknowledge" - and, folded, shown by a dot on its icon (RP9)
    const waiting=(k)=>k==='policies'&&me.unacked_policies;
    App.rail(PAGES.map(([k,l])=>`<button type="button" class="tab ${tab===k?'active':''}${waiting(k)?' counted':''}"${tab===k?' aria-current="page"':''} data-n="${NONCE}" data-act="Emp.tab" data-args='["${k}"]'>${App.icon(k)}<span class="label">${l}</span>${waiting(k)?`<span class="pill"><span class="sr-only">, </span>${App.esc(me.unacked_policies)}<span class="sr-only"> to acknowledge</span></span>`:''}</button>`).join(''));
    if(tab==='training') renderTraining();
    else if(tab==='policies') renderPolicies();
    else if(tab==='two-step') renderTwoStep();
    else if(tab==='security') renderSecurity();
  }
  // A page of the dashboard - unless the two-step page holds it: then it
  // says why and stays. The focus goes to the new page's h1 (N706) - unless the person moved it while the page was
  // read (N1014; History, a dashboard read again): it stays where they put it.
  async function tab(name){
    const why=held();
    if(why){ App.say(why,'alert'); if(App.focusLost()) App.focusHeading(); return; }    // a phone's drawer closed (RP3)
    const still=mine(), here=choose(name), mark=App.focusMark();
    // History reads its own list only - its header (the banner, the counts, the rail's Policies count) is the
    // dashboard's data: read again first when old, as for every other page (item 16 (h), N921's corner)
    if(name==='history'){ if(!cacheOld() || await dashboard(name)) await showHistory(); }
    else if(cacheOld()) await dashboard(name); else render(name);
    // signed out meanwhile: the focus is the next page's (RF3); another page chosen meanwhile: that one's (R2-F6)
    if(!still() || !here()) return;
    App.focusPage(mark);                 // the new page's h1 (N706)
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
  // (codes or a key dropped at a return from the back-forward cache hold nothing - G1b; leaving the page then gives
  // up its view, as any page change does - render)
  const held=()=>ts.working ? WAIT : ts.view==='codes' && shown ? SAVE_FIRST
    : ts.view==='new-app' && key && key.secret ? FINISH_NEW_APP : '';

  function renderTwoStep(){
    $id('empbody').innerHTML = `
      <div class="card">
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
      <h2 id="${o.id}-title" tabindex="-1">${o.title}</h2>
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
        // the sentence that points at the key goes with it when the key is dropped (dropOnce - the look's B8-LA2-2)
        intro:'<span data-for-once="key">In the new app, add an account and scan this QR code. </span>'
          +'Your current app keeps working until you finish.',
        keyArea:App.keyHtml(key,'ts-key','Emp.copyKey'),
        label:'Code the new app shows', missing:'Enter the code the new app shows.',
        hint:'Finish by '+App.clock(key.until)+' - after that, the key no longer works and you start again.',
        submit:'Use this app'});
    } else if(ts.view==='codes'){
      box.innerHTML = `<h2 id="ts-codes" tabindex="-1">Save your new recovery codes</h2>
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
      <h2 id="sec-h-${id}">${title}</h2>${hint ? `<p class="small muted">${hint}</p>` : ''}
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
        // signed out during the reload (RF3), or another account: a toast - the alert line is that
        // screen's (C-3) - never under the next account (N1805)
        if(run!==secRun){ App.toastLeft(said); return; }
        const t=$id('sec-title'); if(t) t.focus();
        if(!shown) return;
        App.say(said,'alert');           // the lists drawn again: the row and its button are gone
        return;
      }
      // refused: under the control too, in sight (A56-6) - End's, or, its dialog closed anyway (FX20), the button that
      // opened it (Forget's row - N1960)
      App.sayUnder(dlg ? dlg.from() : e.pressed, said);
      return;
    }
    if(run!==secRun) return;
    secBusy=false;
    if(dlg) dlg.close();
    // the Security page left meanwhile: what was done is said, as before - nothing is read or drawn for a page not
    // shown (F1 point 2b)
    if(!here()){ App.say(done); return; }
    const shown=await loadSecurity(done);
    // signed out during the reload (RF3), or another account: that screen says why in its own alert - what was
    // done comes as a toast, which leaves it in place (C-3) - never under the next account (N1805)
    if(run!==secRun){ App.toastLeft(done); return; }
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
    forgetFrom=App.opener();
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
    from(){ return forgetFrom; },        // the row's Forget that opened it: a refusal after it closed is said there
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
    wasntFrom=App.opener();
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
      // it would be neither shown nor heard; named when the page was left too (F1 point 10b). Under the button that
      // opened it too, while its page is the one chosen (A56-6, N1960) - a page being left can still be drawn while
      // the next one is read: nothing is put into it
      if(!p || !$id('wasnt-dlg').open){ App.sayUnder(here() && wasntFrom, here() ? said : NOT_REPORTED+said); return; }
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
          <div><b id="asg-${App.esc(a.id)}">${App.esc(m.title)}</b> <span class="pill">${App.esc(m.kind)}${m.level>1?' - L'+m.level:''}</span></div>
          <div class="small muted">${App.esc(m.description||'')}</div>
          <div class="small muted">Reason: ${reason} - ${done?('Completed - best '+Math.round(a.best_score*100)+'%'):(a.status==='in_progress'?'In progress':'Not started')}</div>
        </div>
        <div>${done?'<span class="badge Low">Done</span>':`<button type="button" class="primary" data-n="${NONCE}" data-act="Emp.openModule" data-args='["${a.id}"]' aria-describedby="asg-${App.esc(a.id)}">${a.status==='in_progress'?'Continue':'Start'}</button>`}</div>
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
    const embed = m.video_embed_url ? `<div class="videowrap"><iframe src="${App.esc(m.video_embed_url)}" title="Video: ${App.esc(m.title)}" allowfullscreen></iframe></div>` : '';
    const resource = m.resource_url ? `<p><a href="${App.esc(m.resource_url)}" target="_blank" rel="noopener"><span aria-hidden="true">↗</span> Open the official resource (opens in a new tab)</a></p>` : '';
    App.view().innerHTML = `
      <p><button type="button" class="linkish" data-n="${NONCE}" data-act="Emp.back"><span aria-hidden="true">&lt;-</span> Back to my training</button></p>
      <div class="card">
        <h1><span id="lesson-title">${App.esc(m.title)}</span> <span class="pill">${App.esc(m.kind)}${m.level>1?' - L'+m.level:''}</span></h1>
        ${embed}
        <div class="lesson" data-label="lesson-title">${m.lesson_html||''}</div>
        ${resource}
        <div class="row between">
          <div class="grow"><div class="progress"><i id="dwellbar"></i></div></div>
          <div class="small muted" id="dwelltxt"></div>
        </div>
        <p class="small muted">The exam unlocks after you've spent enough time on the lesson (this can't be skipped).</p>
      </div>
      <div id="examcard" class="card ${d.unlocked?'':'hidden'}"><h2>Knowledge check</h2>
        <div id="exam">${examHtml(d.questions)}</div>
        <div class="spacer"></div>
        <button type="button" class="primary" id="exam-submit" data-n="${NONCE}" data-act="Emp.submitExam" data-args='["${aid}",${d.questions.length}]'>Submit answers</button>
        <p class="small" id="exam-error" role="alert"></p>
        <div id="examresult"></div>
      </div>`;
    lessonTitle=m.title;
    App.shiftHeadings(App.view().querySelector('.lesson'), 2);      // under the lesson's h1, from h2 on
    App.wideStops(App.view());                 // its box a Tab stop while what it holds is wider (RP8b)
    App.title(m.title); App.focusHeading();     // a new view: its name, and the focus on its h1 (RP3)
    runDwell(aid, d.module.min_seconds, d.watched_seconds, here);
  }

  // each question a group named by its question (RP1): its legend, then its own answers - a radio is heard with it
  function examHtml(qs){
    return qs.map((q,i)=>`<fieldset class="card tight question" data-q="${i}">
      <legend><b>${i+1}.</b> ${App.esc(q.text)}</legend>
      ${q.choices.map((c,ci)=>`<label class="choice"><input type="radio" name="q${i}" value="${ci}"> <span>${App.esc(c)}</span></label>`).join('')}
    </fieldset>`).join('');
  }

  // `here`: the lesson's page - a heartbeat's answer that comes once it was left draws and counts nothing (2b)
  function runDwell(aid,min,watched,here){
    const bar=document.getElementById('dwellbar'), txt=document.getElementById('dwelltxt');
    const paint=(w)=>{ const pct=Math.min(100,Math.round(w/min*100)); bar.style.width=pct+'%';
      // the tick is for the eye: the words say it (RP11)
      if(w>=min) txt.innerHTML='Lesson complete <span aria-hidden="true">✓</span>'; else txt.textContent=`${w}/${min}s`;
      // the knowledge check opens: said, so it is heard as it appears (RP1)
      const card=document.getElementById('examcard');
      if(w>=min && card.classList.contains('hidden')){ card.classList.remove('hidden'); App.say(EXAM_OPEN); } };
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
        // it stays - not a passing toast (RP4): the lesson waits for the person
        if(++misses>=3){ stopTimer(); App.say('Lesson timer paused - connection lost. Reopen the lesson to continue.','alert'); }
      }
    };
    beat(0);
    _timer=setInterval(()=>{ if(!document.hidden) beat(3); },3000);
  }

  // a refusal that comes once the lesson was left names the change (F1 point 10b, N648); so does a result that did
  // not pass (2b)
  const NOT_SUBMITTED='Not submitted: ', NOT_PASSED='Not passed: ';
  const EXAM_OPEN='Lesson complete - the knowledge check is open below.';
  // a miss says why no answer is marked: the right answers and their explanations come with a pass only - the
  // answers' review is earned by passing (audit H4; the user's N1141). Said on the lesson, under its questions
  const ON_PASS='The right answers are shown once you pass.';
  // after a pass, right and wrong in words beside their colour - the sign unseen by a screen reader (RP1, 1.4.1)
  const RIGHT='<span class="verdict"><span aria-hidden="true">✓</span> Right answer</span>';
  const WRONG='<span class="verdict"><span aria-hidden="true">✗</span> Your answer - not right</span>';
  // the questions left unanswered, by their numbers (RP1): "Question 3 has ...", "Questions 1, 2 and 3 have ..."
  function unanswered(missing){
    const n=missing.map((i)=>String(i+1));
    return n.length===1 ? `Question ${n[0]} has no answer yet.`
      : `Questions ${n.slice(0,-1).join(', ')} and ${n[n.length-1]} have no answer yet.`;
  }
  // the form's own alert line, beside its button - emptied first, the words a moment later, so the same words are
  // said again (as App.say)
  let examLater=null;
  function examLine(text){
    const p=document.getElementById('exam-error');
    clearTimeout(examLater); p.textContent='';
    if(text) examLater=setTimeout(()=>{ p.textContent=text; },100);
  }
  async function submitExam(aid,n){
    const answers=[];
    for(let i=0;i<n;i++){ const sel=document.querySelector(`input[name="q${i}"]:checked`); answers.push(sel?parseInt(sel.value):-1); }
    // one left unanswered: named beside the form, the focus on its first answer - nothing is sent (RP1, 3.3.1)
    const missing=answers.flatMap((a,i)=>a<0 ? [i] : []);
    examLine(missing.length ? unanswered(missing) : '');
    if(missing.length){ document.querySelector(`input[name="q${missing[0]}"]`).focus(); return; }
    const here=onPage(), title=lessonTitle;
    let r; try{ r=await api('/api/portal/assignments/'+aid+'/exam',{method:'POST',body:{answers}}); }
    catch(e){ App.failNamed(e, here, NOT_SUBMITTED); return; }
    const next = r.passed ? 'Nice work - the right answers are marked above.'
      : r.restudy_required ? 'That was the last attempt for now - please study the lesson again before retrying.'
      : `${r.attempts_left} attempt${r.attempts_left===1?'':'s'} left before you'll need to study the lesson again.`;
    const score = `${r.correct}/${r.total} (${Math.round(r.score*100)}%, need ${Math.round(r.pass_threshold*100)}%).`;
    // the lesson left meanwhile (another page chosen): nothing is marked or drawn there and nothing comes later -
    // what the answers did is said, naming the lesson when they did not pass (F1 point 2b)
    if(!here()){
      changedLeft+=1;                    // a pass completes the module, a miss uses an attempt: the next page reads again
      if(r.passed) App.toast('Module completed!');
      else App.toast(NOT_PASSED+title+' - '+score+' '+next);
      historyAgain();
      return;
    }
    // The answer review only comes back once the module is passed; a failed
    // attempt reports the score and how many tries remain.
    (r.results||[]).forEach((res,i)=>{
      const block=document.querySelector(`[data-q="${i}"]`);
      block.querySelectorAll('.choice').forEach((ch,ci)=>{
        const right=ci===res.correct_index, wrong=!right && ch.querySelector('input').checked;
        if(right) ch.classList.add('correct');
        if(wrong) ch.classList.add('wrong');
        if(right || wrong) ch.insertAdjacentHTML('beforeend', right ? RIGHT : WRONG);
      });
      if(res.explanation){ const p=document.createElement('div'); p.className='small muted explain'; p.style.marginTop='6px'; p.textContent=res.explanation; block.appendChild(p); }
    });
    // The result is said - a miss as an alert - and stays until the person moves on (RP1, WCAG 2.2.1): a pass and the
    // last attempt by a button, never by a timer; the check is not sent again, so the focus goes to that button.
    const said=`${r.passed?'Passed':'Not passed'} - ${score} ${next}${r.passed?'':' '+ON_PASS}`;
    const move = r.passed ? ['Emp.back', '[]', 'Back to my training']
      : r.restudy_required ? ['Emp.openModule', `["${aid}"]`, 'Study the lesson again'] : null;
    const rd=document.getElementById('examresult');
    rd.innerHTML = `<div class="banner ${r.passed?'ok':'bad'}" style="margin-top:14px">
      <p><span aria-hidden="true">${r.passed?'✓':'✗'}</span> ${App.esc(said)}</p>
      ${move?`<button type="button" class="primary" id="exam-next" data-n="${NONCE}" data-act="${move[0]}" data-args='${move[1]}'>${move[2]}</button>`:''}</div>`;
    App.say(said, r.passed ? 'status' : 'alert');
    if(move){ document.getElementById('exam-submit').remove(); document.getElementById('exam-next').focus(); }
  }


  // An uploaded policy's document: its download - or, not on the server, that (the server refuses an agreement to it
  // then too: nobody agrees to what they cannot open - the final security review, po-app-7)
  function documentHtml(p){
    if(!p.file_name) return '';
    if(p.file_available===false) return `<p class="small">This document cannot be opened${p.acknowledged?'':', so it cannot be agreed to yet'} - tell your administrator.</p>`;
    return `<div style="margin-bottom:10px"><button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.downloadPolicy" data-args='["${p.id}"]' aria-describedby="epol-${App.esc(p.id)}">Download the document</button></div>`;
  }
  function agreeHtml(p){
    if(p.acknowledged) return `<div class="small muted">Acknowledged ${App.when(p.acknowledged_at)}</div>`;
    if(p.file_name && p.file_available===false) return '';
    return `<button type="button" class="primary" data-n="${NONCE}" data-act="Emp.ackPolicy" data-args='["${p.id}"]' aria-describedby="epol-${App.esc(p.id)}">I have read and agree</button>`;
  }
  function renderPolicies(){
    const body=document.getElementById('empbody');
    const pols=cache.policies;
    if(!pols.length){ body.innerHTML=`<div class="card muted">No policies published.</div>`; return; }
    body.innerHTML = pols.map(p=>`<div class="card">
      <div class="row between">
        <div><h2 class="policy-name" id="epol-${App.esc(p.id)}">${App.esc(p.title)}</h2> <span class="pill">v${App.esc(p.version)}</span></div>
        <div>${p.acknowledged?'<span class="badge Low">Acknowledged</span>':'<span class="badge High">Action needed</span>'}</div>
      </div>
      <div class="lesson" data-label="epol-${App.esc(p.id)}">${p.body_html||''}${p.file_name?`<p class="muted small">Document: ${App.esc(p.file_name)}</p>`:''}</div>
      ${documentHtml(p)}${agreeHtml(p)}
    </div>`).join('');
    // each policy's own content under its name's h2, from h3 on (Y1, N1010; RP8's note)
    for(const box of body.querySelectorAll('.lesson')) App.shiftHeadings(box, 3);
    App.wideStops(body);                       // each box a Tab stop while what it holds is wider (RP8b)
  }

  // Its answer comes through `api`, as every other: after a sign-out it lands nowhere - nothing is saved
  async function downloadPolicy(pid){
    const {file_name:name}=cache.policies.find((p)=>p.id===pid), here=onPage();
    let file; try{ file=await api('/api/portal/policies/'+pid+'/file',{file:true}); }
    catch(e){ App.failNamed(e, here, NOT_DOWNLOADED); return; }
    App.saveFile(name, file);
  }
  const NOT_DOWNLOADED='Not downloaded: ';

  // a refusal that comes once the Policies page was left names the change (F1 point 10b, N648)
  const NOT_ACKNOWLEDGED='Not acknowledged: ', ACKNOWLEDGED='Policy acknowledged.';
  async function ackPolicy(pid){
    const here=onPage(), still=mine();
    // its page left meanwhile: said (true wherever), nothing read or drawn there - the next page chosen reads the
    // dashboard again (F1 point 2b)
    try{ await api('/api/portal/policies/'+pid+'/ack',{method:'POST'}); }
    catch(e){ App.failNamed(e, here, NOT_ACKNOWLEDGED); return; }
    if(!here()){ App.toast(ACKNOWLEDGED); changedLeft+=1; historyAgain(); return; }
    // the Policies page read and drawn again outside the change's own try (L1): its failure leads with what was
    // done (N1011); drawn - or the page left meanwhile, or a newer read's card shown there (null, C56b-2) - the toast
    // says it
    const drawn=await dashboard('policies', ACKNOWLEDGED);
    // the sign-in ended, or another account signed in here, while the page was read again: that screen says why
    // in its own alert - the toast says what was done, and leaves it in place (C-3) - never under the next account
    // (N1805)
    if(!still()){ App.toastLeft(ACKNOWLEDGED); return; }
    if(drawn!==false || !here()) App.toast(ACKNOWLEDGED);
    if(drawn && here() && App.focusLost()) App.regain();      // the button went (RP3) - only where this read drew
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
      body.innerHTML = rows.length? `<div class="card">${App.scrollBox({label:'Training history'})}<table><thead><tr><th>Module</th><th>Score</th><th>Result</th><th>When</th></tr></thead><tbody>
        ${rows.map(h=>`<tr><td>${App.esc(h.module)}</td><td>${Math.round(h.score*100)}%</td>
        <td>${h.passed?'<span class="badge Low">Pass</span>':'<span class="badge High">Fail</span>'}</td>
        <td class="small muted">${App.when(h.attempted_at)}</td></tr>`).join('')}
        </tbody></table></div></div>` : `<div class="card muted">No attempts yet.</div>`;
    }catch(e){
      if(!here() || asked!==histAsked || e.handled) return;
      // said under the page's own h1 - the focus is there - as the Security page says a failed read (RP4)
      const text='Could not load your training history: '+(e.status ? e.message : 'The portal did not answer.');
      body.innerHTML=`<p class="muted">${App.esc(text)}</p>
        <button type="button" class="ghost" data-n="${NONCE}" data-act="Emp.tab" data-args='["history"]'>Try again</button>`;
      App.say(text,'alert');
    }
  }

  // "Try again" on the error card: the tab it was asked for, and the focus on
  // the dashboard's heading once it loads (final review #2)
  async function retry(tab='training'){
    // History: its list is its own read, after the dashboard's (16 (h))
    if(tab==='history'){ if(await dashboard(tab)){ await showHistory(); App.focusHeading(); } return; }
    if(await dashboard(tab)) App.focusHeading();
  }
  // A change answered once its page was left made the dashboard's data old (cacheOld): History SHOWN then kept the old
  // header until another page was chosen - it is read and drawn again; the focus stays where the person has it, and
  // when the drawing took it, it goes where they can be (regain) (item 16 (h))
  async function historyAgain(){
    if(pageName!=='history' || drawnName!=='history') return;
    const here=chosen();
    if(!await dashboard('history') || !here()) return;
    await showHistory();
    if(here() && App.focusLost()) App.regain();
  }
  // A lesson left ("Back to my training"): the dashboard read again - the lesson may have changed it - and the focus
  // on its h1, the link pressed gone with the lesson (RP3)
  const back=()=>retry('training');

  return { authScreen, doLogin, doRegister, doForgot, takeLink, linkPage, doLink, forget, drop, unfill,
           onceUnfinished, dropOnce, leftAway,
           signIn, unfinished, givenUpAtLoad, resume, doCode, otherKind, leave, retryKey, copyKey, doSetUp, copyCodes,
           downloadCodes, codesSaved, tab, tsReload, tsOpen, tsCancel, tsRenew, tsStart, tsConfirm, tsSaved,
           secReload, secEnd, secForget, askForget, closeForget, doForget, askWasntMe, closeWasntMe, doWasntMe,
           dashboard, retry, back, render, openModule, submitExam, downloadPolicy, ackPolicy, showHistory };
})();


