/* ---------------- Admin ---------------- part 3 of 4: admin.js.
   `Adm`: the administrator's pages - sign-in, Overview, Employees and an employee's page, Policies, Modules,
   Ticketing, Settings, Activity and its review. Uses `App` (core.js). */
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
  // answer (its draw into #admbody, its failure card) is taken only while the page that asked is still the one
  // shown - onPage() taken where a page's read begins, and where an action is pressed (its page is read and drawn
  // again only there): an answer for a page left draws and focuses nothing - what a change did is still said, never
  // dropped (item 16 (g): a yes in the toast, a refusal named in the alert line). pageRun (a sign-out), actAsked
  // (another list) and App's epoch stay as they are.
  let shownPage=0;
  const onPage=()=>{ const page=shownPage; return ()=>page===shownPage; };

  // A real form (Enter submits, labels name their fields, the same checks as
  // the employee screens - found in chat 11).
  function authScreen(){
    App.say(''); App.title('Administrator sign in');
    App.view().innerHTML = `
      <div class="card auth-card wide">
        ${App.authHead('Administrator sign in')}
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
      <div id="admbody"><div class="card muted">Loading...</div></div>`;
    // the administrator's pages: in the rail (Phase 8, item 5b)
    App.rail(TABS.filter(([k])=>canConfigure()||!ORG_ADMIN_TABS.includes(k)).map(([k,l])=>`<button type="button" class="tab ${tab===k?'active':''}"${tab===k?' aria-current="page"':''} data-n="${NONCE}" data-act="Adm.tab" data-args='["${k}"]'>${App.icon(k)}<span class="label">${l}</span></button>`).join(''));
    App.title((TABS.find(([k])=>k===tab)||[tab,'Overview'])[1]);
    return ({overview,employees,policies,modules,ticketing,settings,activity}[tab])();
  }
  // A page chosen: the focus goes to the new page's h1 (N706) - unless the person moved it while the page was read,
  // or the page put it somewhere (a card that says it could not load focuses its heading) - the employee's rail
  // alike (N1014)
  async function tab(k){
    const still=mine(), mark=App.focusMark();
    await home(k);
    if(!still()) return;                 // signed out meanwhile: the focus is the next page's (RF3)
    App.focusPage(mark);                 // the new page's h1 (N706)
  }


  // false: not loaded - said in a card of its own with a heading (the
  // focus goes there, not to the page body; review C3). `lead`: what a change said that went through before this
  // read (Run sync) - its card leads with it (N1011)
  async function overview(lead=''){
    const here=onPage();
    let o; try{ o=await api('/api/portal/admin/overview'); }
    catch(e){
      if(e.handled) return false;        // signed out (or another account): that screen says so
      if(!here()) return false;          // another page is shown now (FX132): nothing of this one
      // no answer at all: the page's own words, never the browser's ("Failed to fetch" - Y4, N1013)
      return overviewFailed(e.status ? e.message : 'The portal did not answer.', lead);
    }
    if(!here()) return false;
    // drawn - or, an answer it cannot draw, the overview's own failure: never a change's (L1)
    try{
    const bs=o.by_status||{};
    const body=$id('admbody');
    body.innerHTML = `
      <div class="row between">
        <h1>Overview</h1>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.sync"><span aria-hidden="true">↻</span> Run sync &amp; escalation now</button>
      </div>
      <div class="grid">
        <div class="stat"><div class="l">Employees</div><div class="n">${o.employees}</div></div>
        <div class="stat"><div class="l">Onboarding</div><div class="n">${bs.onboarding||0}</div></div>
        <div class="stat"><div class="l">Active</div><div class="n">${bs.active||0}</div></div>
        <div class="stat"><div class="l">In remediation</div><div class="n">${bs.remediation||0}</div></div>
        <div class="stat"><div class="l">Flagged (in-person)</div><div class="n" style="color:var(--critical-text)">${bs.flagged||0}</div></div>
        <div class="stat"><div class="l">Active modules</div><div class="n">${o.modules}</div></div>
      </div>
      <div class="card">
        ${(o.pending_escalations||[]).length?`<p class="small"><b>Waiting to be retried</b> (PhishAwareness or the ticket failed - see Recent tickets):
          ${o.pending_escalations.map(p=>App.esc(p.email)).join(', ')}</p>`:''}
        <h2 id="flagged-h">Flagged for in-person awareness</h2>
        ${(o.flagged||[]).length? `${App.scrollBox({by:'flagged-h'})}<table><thead><tr><th>Name</th><th>Email</th><th>Band</th><th>Since</th></tr></thead><tbody>
          ${o.flagged.map(f=>`<tr><td>${App.esc(f.full_name)}</td><td>${App.esc(f.email)}</td><td><span class="badge ${App.bandClass(f.band)}">${App.esc(f.band)}</span></td><td class="small muted">${f.elevated_since?App.day(f.elevated_since):'-'}</td></tr>`).join('')}
          </tbody></table></div>` : `<p class="muted">None - no one is stuck elevated. </p>`}
      </div>
      <div class="card">
        <h2 id="tickets-h">Recent tickets raised</h2>
        ${(o.recent_tickets||[]).length? `${App.scrollBox({by:'tickets-h'})}<table><thead><tr><th>Event</th><th>Employee</th><th>Result</th><th>When</th></tr></thead><tbody>
          ${o.recent_tickets.map(t=>`<tr><td>${App.esc(t.event)}</td><td>${App.esc(t.user_email||'-')}</td><td>${t.ok?'<span class="badge Low">sent</span>':'<span class="badge Critical">failed</span>'}${t.status_code?` <span class="small muted">${t.status_code}</span>`:''}</td><td class="small muted">${t.created_at?App.when(t.created_at):''}</td></tr>`).join('')}
          </tbody></table></div>` : `<p class="muted">No tickets raised yet.</p>`}
        <p class="small muted">Last sync: ${o.last_sync_at?App.when(o.last_sync_at):'never'}</p>
      </div>
      <p class="small muted">${OWN_SIGN_INS}</p>`;
    }catch(e){ return overviewFailed(App.UNREADABLE, lead); }
  }
  const OVERVIEW_FAILED='The overview could not be loaded';
  function overviewFailed(why, lead=''){
    $id('admbody').innerHTML = `
      <div class="card">
        <h1>${OVERVIEW_FAILED}</h1>
        ${lead ? `<p>${App.esc(lead)}</p>` : ''}<p>${App.esc(why)}</p>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.retry">Try again</button>
      </div>`;
    App.focusHeading(); App.say(lead ? App.leading(lead, OVERVIEW_FAILED+': '+why) : why,'alert');
    return false;
  }
  // an administrator's own sign-ins are PhishAwareness's to list (Phase 7a, N5) - where
  // Security is there, in the backend's words (Gate 2, G2-F 1): the console's side menu since Phase 8 (item 11, N1507) -
  // its last sentence is both servers' and the console's own (WHERE_SECURITY), kept whole here
  const OWN_SIGN_INS='Your own sign-ins to these pages - the devices and networks your account used - are under '
    +'Security in the PhishAwareness console. '
    +'In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page.';

  // "Try again" on that card: the button goes with it - the focus to the
  // overview's heading once it is there (re-review RR-2)
  async function retry(){
    const still=mine();
    // false: its own card said why (and took the focus) - or another page was chosen meanwhile, whose own
    // choice puts the focus (FX132)
    const shown=await home('overview');
    if(still() && shown!==false) App.focusHeading();
  }
  // A page whose read failed (RP4): said in a card of its own, as the overview's - its h1 naming what could not be
  // loaded, the reason and "Try again" (that page read again); the focus on the h1, the reason said as an alert. It
  // was "Loading..." for ever, the focus on the page body, and a passing toast.
  // No answer at all - the network gone, the server down: the page's own words, never the browser's ("Failed to
  // fetch", "Load failed" - Y4, N1013), as everywhere else on the page.
  // `e`: the read's error - or the words for an answer the page cannot draw (L1). `lead`: a change went through
  // before this read: the card leads with what it did, and its one alert says that first, then the failed read -
  // what was done is never lost behind the failure (N1011; the Security page's rule, FX130)
  function unread(what, e, act, args, lead=''){
    const why=typeof e==='string' ? e : e.status ? e.message : 'The portal did not answer.';
    $id('admbody').innerHTML = `
      <div class="card">
        <h1>${what} could not be loaded</h1>
        ${lead ? `<p>${App.esc(lead)}</p>` : ''}<p>${App.esc(why)}</p>
        <button type="button" class="primary" data-n="${NONCE}" data-act="${act}" data-args='${args}'>Try again</button>
      </div>`;
    App.focusHeading(); App.say(lead ? App.leading(lead, `${what} could not be loaded: ${why}`) : why,'alert');
    return false;
  }
  // "View" and "Try again" open an employee's page: drawn, the focus on its h1 (RP3)
  async function openEmployee(id){ const still=mine(); if(await employeeDetail(id) && still()) App.focusHeading(); }

  // Why the sync passed people over (N1816 - the servers' N2015): the server's own sentence in each such person's
  // result, said as the server gives it - as a refusal's own words are - each once, in the order met, after the line's
  // counts; none the page can read: the count alone (N1964)
  function whyNotSynced(r){
    const whys=(Array.isArray(r.results) ? r.results : [])
      .filter(x=>x && Array.isArray(x.actions) && x.actions.includes('not_synced') && typeof x.why==='string' && x.why)
      .map(x=>x.why);
    return [...new Set(whys)].map(w=>' '+w).join('');
  }

  // What a sync did, in one line, and whether something is `left` to do (chat 75, N3835). First what it did to accounts:
  // closed (marked as departed, or off the staff list), a new password due (someone is back, or the address is a new
  // person's), linked to a new record. Then who needs somebody: not on the staff list, so "Synced 3" never hides a wrong
  // organisation - and still open, with the server's own reason at the end -, with another address, no onboarding to
  // give, PhishAwareness not to be asked, and last who the sync passed over, so that the why after it reads as its own
  // (N1816, N1965). A count is a whole number above 0, else none: an answer the page cannot read says nothing.
  function syncSaid(r){
    const count=(v)=>Number.isInteger(v) && v>0 ? v : 0;
    const say=(v, one, many=one)=>{ const n=count(v); return n ? n+' '+(n===1 ? one : many) : ''; };
    const closed=Array.isArray(r.results) ? r.results.filter((x)=>x && Array.isArray(x.actions) && x.actions.includes('departed')).length
      : r.closed;
    const did=[say(closed, 'account closed', 'accounts closed'),
      say(r.reset, 'account waits for a new password', 'accounts wait for a new password'),
      say(r.record_changed, 'account linked to a new staff record', 'accounts linked to a new staff record')];
    const left=[Number.isInteger(r.not_closed) ? say(r.not_closed, 'not on the staff list and still open')
        : say(r.not_on_roster, 'not on the staff list'),
      say(r.address_changed, 'with another address in PhishAwareness (see Activity)'),
      say(r.no_onboarding_module, 'waiting for an onboarding module (make one under Modules)'),
      count(r.unreachable) ? `PhishAwareness could not be asked about ${r.unreachable}` : '',
      say(r.not_synced, 'could not be synced')].filter(Boolean);
    const why=count(r.not_closed) && typeof r.not_closed_why==='string' && r.not_closed_why ? ' '+r.not_closed_why : '';
    const told=[...did.filter(Boolean), ...left].join('; ');
    return { left:left.length>0, words:`Synced ${r.synced} employees, ${r.changed} change(s)`+(told ? ` - ${told}.` : '.')
      +(count(r.not_synced) ? whyNotSynced(r) : '')+why };
  }

  // Busy while it runs by the click's own aria-disabled (start.js) - never `disabled`, which takes the focus from the
  // button pressed (RP3).
  async function sync(){
    const here=onPage(), still=mine();
    const syncing=App.toast('Syncing with PhishAwareness...');
    let r; try{ r=await api('/api/portal/admin/sync',{method:'POST'}); }
    // refused: said in the alert line (item 5); its page left: named (F1 point 10b)
    catch(e){ App.failNamed(e, here, NOT_SYNCED); return; }
    // answered or refused, the "Syncing..." toast goes - no toast goes by a clock (N1512); what the sync did is said
    // below: a toast, the status line, or the lead of the overview's failure card
    finally{ App.untoast(syncing); }
    const {words, left}=syncSaid(r);
    // the overview again - where it was pressed only (FX132) - outside the sync's own try (L1): a failure of that
    // read leads with what the sync did (N1011); the focus on its h1, the button gone (RP3)
    const drawn=here() ? await overview(words) : null;
    // the sign-in ended, or another account signed in here, while the overview was read again: that screen says
    // why in its own alert - what the sync did comes as a toast, which leaves it in place (C-3) and stays until it
    // is dismissed (N1512) - never under the next account (N1805)
    if(!still()){ App.toastLeft(words); return; }
    // something left to do (syncSaid): it stays in the status line - it was an 8 s toast (RP4's rule, item 5); all
    // done: a toast
    if(drawn!==false || !here()){ if(left) App.say(words); else App.toast(words); }
    if(here() && App.focusLost()) App.regain();
  }


  async function employees(){
    shownPage+=1;                        // a choice of view: the later one wins (F1 point 2, N651)
    const here=onPage();
    let rows; try{ rows=await api('/api/portal/admin/employees'); }
    catch(e){ if(here() && !e.handled) unread('The employees', e, 'Adm.tab', '["employees"]'); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    const body=$id('admbody');
    body.innerHTML = `<div class="card">
      <h1 id="employees-h">Employees</h1>
      ${rows.length? `${App.scrollBox({by:'employees-h'})}<table><thead><tr><th>Name</th><th>Status</th><th>Risk</th><th>Outstanding</th><th>In-person</th><th>Two-step sign-in</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>
        ${rows.map(u=>`<tr>
          <th scope="row"><b id="emp-${App.esc(u.id)}">${App.esc(u.full_name)}</b><div class="small muted">${App.esc(u.email)} - ${App.esc(u.department)}</div></th>
          <td><span class="badge status ${App.statusClass(u.status)}">${App.esc(u.status)}</span></td>
          <td><span class="badge ${App.bandClass(u.band)}">${App.esc(u.band)}</span> <span class="small muted">${App.esc(u.hrs)}</span></td>
          <td>${u.outstanding}</td>
          <td>${u.needs_inperson?'<span class="badge Critical">yes</span>':'<span class="muted">-</span>'}</td>
          <td>${u.two_step?'Set up':'Not set up'}</td>
          <td><button type="button" class="ghost" data-n="${NONCE}" data-act="Adm.openEmployee" data-args='["${u.id}"]' aria-describedby="emp-${App.esc(u.id)}">View</button></td>
        </tr>`).join('')}
        </tbody></table></div>` : `<p class="muted">No employees have signed up yet.</p>`}
    </div>`;
  }

  // true: shown; false: not loaded (said); null: signed out, or another
  // account - that screen is up (6c review C5: the reset needs to know) -
  // or another page is shown now (FX132): nothing of this one. `again`: read
  // again after a change pressed on it (Assign, a reset) - no choice of view:
  // it moves no counter, so the change's own answer still finds its page
  async function employeeDetail(id, again=false, lead=''){
    if(!again) shownPage+=1;             // a choice of view ("View"): the later one wins (F1 point 2, N651)
    const here=onPage();
    let u, mods; try{ [u,mods]=await Promise.all([api('/api/portal/admin/employees/'+id), api('/api/portal/admin/modules')]); }
    catch(e){
      if(!here() || e.handled) return null;
      // read again after a change on it (Assign, a reset): the page stays as it was drawn, and ONE alert says what
      // the change did, then the failed read (N1011) - only a page that never came is replaced by its failure (RP4)
      if(again) return againFailed(e.status ? e.message : 'The portal did not answer.', lead);
      return unread("The employee's page", e, 'Adm.openEmployee', `["${App.esc(id)}"]`);
    }
    if(!here()) return null;
    App.title('Employee');               // its own title - not the person's name, which the browser's history keeps
    const body=$id('admbody');
    // drawn - or, an answer it cannot draw, the page's own failure: never a change's (L1)
    try{
    body.innerHTML = `
      <p><button type="button" class="linkish" data-n="${NONCE}" data-act="Adm.tab" data-args='["employees"]'><span aria-hidden="true">&lt;-</span> All employees</button></p>
      <div class="card">
        <div class="row between"><h1>${App.esc(u.full_name)}</h1><span class="badge status ${App.statusClass(u.status)}">${App.esc(u.status)}</span></div>
        <p class="muted">${App.esc(u.email)} - ${App.esc(u.job_title)} - ${App.esc(u.department)}</p>
        <div class="row">
          <div class="stat grow"><div class="l">Risk</div><div class="n" style="font-size:1.1rem"><span class="badge ${App.bandClass(u.band)}">${App.esc(u.band)}</span> ${App.esc(u.hrs)}</div></div>
          <div class="stat grow"><div class="l">Campaigns scored</div><div class="n">${u.campaigns_scored}</div></div>
          <div class="stat grow"><div class="l">Onboarded</div><div class="n" style="font-size:1.1rem">${u.onboarded?'Yes':'No'}</div></div>
          <div class="stat grow"><div class="l">In-person flag</div><div class="n" style="font-size:1.1rem">${u.needs_inperson?'<span style="color:var(--critical-text)">Raised</span>':'-'}</div></div>
          <div class="stat grow"><div class="l">Two-step sign-in</div><div class="n" style="font-size:1.1rem" id="emp-two-step">${u.two_step?'Set up':'Not set up'}</div></div>
        </div>
        ${mayReset(u)?`<div class="spacer"></div><button type="button" class="danger ghost" id="emp-reset" data-n="${NONCE}" data-act="Adm.askReset" data-args='["${App.esc(u.id)}"]'>Reset two-step sign-in</button>`:''}
      </div>
      <div class="card">
        <h2>Assign a module</h2>
        <div class="row"><label for="asgMod" class="sr-only">Module to assign</label><select id="asgMod" class="grow">${mods.filter(m=>m.active).map(m=>`<option value="${App.esc(m.key)}">${App.esc(m.title)} (${App.esc(m.kind)}${m.level>1?' L'+m.level:''})</option>`).join('')}</select>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.assign" data-args='["${id}"]'>Assign</button></div>
      </div>
      <div class="card">
        <h2 id="record-h">Training record</h2>
        ${(u.assignments||[]).length? `${App.scrollBox({by:'record-h'})}<table><thead><tr><th>Module</th><th>Reason</th><th>Status</th><th>Best</th></tr></thead><tbody>
          ${u.assignments.map(a=>`<tr><td>${App.esc(a.module)}</td><td class="small muted">${App.esc(a.reason)}</td><td>${App.esc(a.status)}</td><td>${Math.round(a.best_score*100)}%</td></tr>`).join('')}
          </tbody></table></div>` : `<p class="muted">No assignments.</p>`}
      </div>`;
    }catch(e){
      return again ? againFailed(App.UNREADABLE, lead)
        : unread("The employee's page", App.UNREADABLE, 'Adm.openEmployee', `["${App.esc(id)}"]`);
    }
    shownEmp=u;                          // only a page drawn: a reset asked from the page kept stays its own
    return true;
  }
  const AGAIN_FAILED="The employee's page could not be loaded again: ";
  function againFailed(why, lead=''){ App.say(App.leading(lead, AGAIN_FAILED+why),'alert'); return false; }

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
    resetFrom=App.opener();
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
      // the dialog closed anyway (FX20): its field is not to be seen - said in the page, and under the button that
      // opened it, where the focus went back (A56-6, N1960)
      if(!$id('reset-dlg').open){ App.sayUnder(resetFrom, text); return; }
      App.refusedAt(f, e, text, from);
      return;
    }
    if(resetting!==who) return;          // signed out meanwhile (C3)
    resetBusy=false;
    const d=$id('reset-dlg');
    if(d && d.open) d.close();
    resetting=null;
    const words='Two-step sign-in was reset for '+who.email+' - their sign-ins have ended, and they set it up again at '
      +'their next sign-in.';
    // its page left meanwhile (the dialog closed anyway, another page chosen): nothing of it is read, drawn or
    // focused there (FX132) - what was done is said, in the toast (item 16 (g): never dropped)
    if(!here()){ App.toast(words); return; }
    // the page read again (6c review C5): signed out meanwhile, or another account - that screen says why in its
    // own alert, and the reset's words come as a toast, which leaves it in place (C-3); its page left while it was
    // read again (another page chosen, "All employees") - the same toast, as for a page left before (A-3, C-1: it
    // was said nowhere); not read - the page says what is now true itself, and the reset button goes (no second
    // reset of the same)
    const still=mine(), read=await employeeDetail(who.id, true, words);
    if(read===null){ if(!still()) App.toastLeft(words); else if(!here()) App.toast(words); return; }
    if(!read){
      who.two_step=false;
      const now=$id('emp-two-step'); if(now) now.textContent='Not set up';
      const again=$id('emp-reset'); if(again) again.remove();
    }
    App.focusHeading();
    if(read) App.say(words);             // not read again: its one alert led with them (N1011)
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
    // what the sync did to an account (leavers.py, remediation.py - chat 75, N3833): the rest in synced()
    account_closed_inactive:'Account closed: marked as departed in PhishAwareness',
    account_closed_removed:'Account closed: not on the staff list any more',
    roster_address_changed:'Has another address in PhishAwareness',
    account_reset_returned:'Closed account opened again: the old password and authenticator app no longer work',
    account_reset_new_record:'Account given to a new person',
    roster_record_changed:'Linked to a new staff record of the same name',
    // the portal's own settings, by an administrator (routes_admin.py _on_record): the rest in changedOf()
    ticketing_changed:'Ticketing changed',
    settings_changed:'Settings changed',
  };
  // The records of the sync, or of a link used meanwhile, with what helps in them (N3833): the address the person has
  // now, whose account it was, what a new person's account lost, how many sign-ins ended
  const some=(n, one)=>n+' '+one+(n===1 ? '' : 's');
  function synced(r, d, text){
    const said=(v)=>typeof v==='string' && v.trim() ? v : '';
    if(r.action==='roster_address_changed'){
      return text+(said(d.address) ? ', '+d.address : '')+': the account stays open under the old one';
    }
    if(r.action==='account_reset_new_record'){
      const gone=[[d.acknowledgements_withdrawn, 'policy acknowledgement'], [d.modules_withdrawn, 'open module']]
        .filter(([list])=>Array.isArray(list) && list.length).map(([list, one])=>some(list.length, one)).join(' and ');
      return text+(said(d.name_before) ? ', it was '+d.name_before+"'s" : '')
        +': the old password and authenticator app no longer work, and the onboarding starts again'
        +(gone ? ' - '+gone+' withdrawn' : '');
    }
    if(String(r.action).startsWith('account_closed_') && Number.isInteger(d.sessions_ended) && d.sessions_ended>0){
      return text+' - '+some(d.sessions_ended, 'sign-in')+' ended';
    }
    return text;
  }
  // The fields a change of Ticketing or Settings touched, in the page's words, each with what it was and is where the
  // record says so (N3833). A secret - the service token, the auth header's value - is in no record: its name alone
  const FIELDS={ enabled:'switched on or off', webhook_url:'the webhook address', auth_header_name:'the auth header name',
    system_label:'the system label', auth_header:'the auth header value', pa_base_url:'the PhishAwareness URL',
    pa_tenant_id:'the tenant ID', pa_service_token:'the service token', onboarding_floor:'the onboarding baseline',
    inperson_after_days:'the days before in-person awareness' };
  const HEADER_NOW={ set:'typed anew', removed:'removed', dropped:'deleted, as the address is another server' };
  function changedOf(d){
    const shown=(v)=>v===null || v===undefined || v==='' ? 'none' : String(v);
    const fields=(Array.isArray(d.changed) ? d.changed : []).map((field)=>{
      const key=field==='webhook_url' ? 'address' : field;        // of the webhook's address its server alone is kept
      const more=field==='auth_header' ? HEADER_NOW[d.auth_header]
        : key+'_before' in d ? 'from '+shown(d[key+'_before'])+' to '+shown(d[key]) : '';
      return (FIELDS[field] || String(field))+(more ? ' ('+more+')' : '');
    });
    return fields.length ? ': '+countryNames(fields) : '';
  }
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
    if(r.action==='ticketing_changed' || r.action==='settings_changed') return text+changedOf(d);
    return synced(r, d, text);
  }
  // who did it: the employee themself, the administrator (a reset, a change of the settings), or the portal's sync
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
        <h2 id="rv-h" tabindex="-1">To review</h2>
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
    markFrom=App.opener();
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
        // closed anyway meanwhile (FX20): said in the page, not in the closed dialog - and under the entry's button
        // that opened it, where the focus went back (A56-6, N1960); a page left has taken that button with it
        if(!$id('review-dlg').open){ App.sayUnder(markFrom, named(here, NOT_MARKED, said)); return; }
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
    await listAgain(gone || MARKED, gone!==null, here, gone!==null ? NOT_MARKED : '');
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
  // heading) and what happened said - not over the lists' failure card, which has said why (RF2) -
  // and leads with what happened: an allowance, or its removal, went through all the same (7b review
  // R4, N465); signed out meanwhile, or another account: said as a toast, which leaves that
  // screen's own alert in place (C-3 - it was not said at all). `here`: the page the change was pressed
  // on - left before the answer came (its dialog closed anyway - FX20 - and another page chosen) or while the
  // lists are read again: nothing is read, drawn or focused there (FX132 - activity() drops a read for a page
  // left), but what happened is said, never dropped (item 16 (g); it was not said at all): a yes in the toast (its
  // own words); what the person must act on - an answer this page cannot read (ALLOW_UNREAD: it may have
  // been given), a 404 - in the alert line, a 404 named (`named`: "Not allowed: "...).
  async function listAgain(said, alert, here, named=''){
    const elsewhere=()=>{ if(alert) App.say(named+said,'alert'); else App.toast(said); };
    if(!here()){ elsewhere(); return; }
    const was=pageRun;
    const shown=await activity(said);
    if(was!==pageRun){ App.toastLeft(said); return; }     // its sign-in left meanwhile (C-3; N1805)
    if(!shown){
      if(!here()) elsewhere();
      // another list asked for meanwhile ("Reviewed", "Allowed"): its read draws, and the focus stays on its button -
      // what this change did is said as on its page (C-1: it was dropped, ALLOW_UNREAD with it)
      else if(shown===null) App.say(said, alert ? 'alert' : 'status');
      return;                                       // its failure card, on its page: it says the words itself
    }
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
  // ... and the pages' other changes (F1 point 10b): said through App.failNamed - in the alert line (item 5) and, on
  // its own page, under the control pressed too (A-1); Settings' code refusals in the alert line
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
    allowFrom=App.opener();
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
        // closed anyway meanwhile (FX20): said in the page, not in the closed dialog - and under the button that
        // opened it (A56-6, N1960)
        if(!$id('allow-dlg').open){ App.sayUnder(allowFrom, named(here, NOT_ALLOWED, said)); return; }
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
    await listAgain(unread ? ALLOW_UNREAD : gone || ALLOWED_SAID, unread || gone!==null, here,
                    gone!==null ? NOT_ALLOWED : '');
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
    removeFrom=App.opener();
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
        // closed anyway meanwhile (FX20): under the button that opened it too (A56-6, N1960)
        if(!$id('remove-dlg').open){ App.sayUnder(removeFrom, named(here, NOT_REMOVED, said)); return; }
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
    await listAgain(gone || REMOVED_SAID, gone!==null, here, gone!==null ? NOT_REMOVED : '');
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
      if(e.handled) return false;                       // signed out (or another account): that screen says so
      if(asked!==actAsked) return null;                 // another list asked for meanwhile: its read draws (C-1)
      if(!here()) return false;                         // another page is shown now (FX132): nothing of this one
      // no answer: the page's own words, not the browser's ("Failed to fetch" - FX86)
      return activityFailed(e.status ? e.message : 'The portal did not answer.', lead);
    }
    // true: drawn; false: its failure card, or nothing of a page left; null: another list was asked for meanwhile
    if(asked!==actAsked) return null;
    if(!here()) return false;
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
        <h1>${ACTIVITY_FAILED}</h1>
        ${lead ? `<p>${App.esc(lead)}</p>` : ''}<p>${App.esc(text)}</p>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.retryActivity">Try again</button>
      </div>`;
    App.focusHeading(); App.say(lead ? lead+' '+ACTIVITY_FAILED+': '+text : text,'alert');
    return false;
  }
  function activityHtml(rows, entries){
    return `
      <div class="card">
        <h1>Activity</h1>
        ${reviewHtml(entries)}
        <h2 id="act-h">What happened</h2>
        <p class="muted small">What happened to employees' accounts - two-step sign-in set up, changed or reset, recovery codes used, codes not checked after too many wrong ones, accounts the sync closed, opened again or linked anew - and changes of Ticketing and Settings. The newest ${rows.length>=200?'200':'entries'} first.</p>
        ${rows.length ? `${App.scrollBox({by:'act-h'})}<table><thead><tr><th>When</th><th>Account</th><th>What happened</th><th>By</th></tr></thead><tbody>
          ${rows.map(r=>`<tr><td class="small muted">${App.esc(App.when(r.at))}</td><td class="addr">${App.esc(r.subject_email||'-')}</td><td>${App.esc(happened(r))}</td><td class="addr">${App.esc(by(r))}</td></tr>`).join('')}
          </tbody></table></div>` : `<p class="muted">Nothing has happened to employees' accounts yet.</p>`}
      </div>`;
  }
  // "Try again": the button goes with the card - the focus to the new heading
  // false: its failure card took the focus to its own heading - or another page was chosen meanwhile (FX132)
  async function retryActivity(){ const still=mine(); if(await home('activity') && still()) App.focusHeading(); }

  // An action's page is read and drawn again only where it was pressed (FX132), outside the action's own try (L1):
  // its toast says what was done - or, when that read fails or its answer cannot be drawn, the page's failure card
  // leads with it (N1011). The button pressed goes with the page drawn again - the focus goes to the page's h1
  // (RP3; a read that failed puts it on its own card).
  // Its sign-in left while the page was read again (C-3): said on the screen that follows, never under the next
  // account (N1805) - nothing of the page's own is done there.
  // `left`: something is left to do - the words stay in the status line, as the sync's do (RP4)
  async function done(here, words, draw, left=false){
    const still=mine(), drawn=here() ? await draw(words) : null;
    if(!still()){ App.toastLeft(words); return; }
    if(drawn!==false || !here()){ if(left) App.say(words); else App.toast(words); }
    if(!here()) return;
    if(here() && App.focusLost()) App.regain();         // with the phone's drawer open: into it (N1014)
  }
  async function assign(id){
    const key=$id('asgMod').value, here=onPage();
    try{ await api('/api/portal/admin/employees/'+id+'/assign',{method:'POST',body:{module_key:key,reason:'manual'}}); }
    catch(e){ App.failNamed(e, here, NOT_ASSIGNED); return; }
    await done(here, 'Module assigned.', (lead)=>employeeDetail(id, true, lead));
  }


  async function policies(lead=''){
    const here=onPage();
    let pols, mods; try{ [pols,mods]=await Promise.all([api('/api/portal/admin/policies'),api('/api/portal/admin/modules')]); }
    catch(e){ if(here() && !e.handled) return unread('The policies', e, 'Adm.tab', '["policies"]', lead); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    try{
    const modOpts=mods.filter(m=>m.active).map(m=>`<option value="${App.esc(m.key)}">${App.esc(m.title)}</option>`).join('');
    const body=$id('admbody');
    body.innerHTML = `
      <div class="card">
        <h1 id="policies-h">Policies</h1>
        ${pols.length? `${App.scrollBox({by:'policies-h'})}<table><thead><tr><th>Title</th><th>Ver</th><th>Ack'd</th><th>Remediation</th><th>Active</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>
          ${pols.map(p=>`<tr><th scope="row"><span id="apol-${App.esc(p.id)}">${App.esc(p.title)}</span>${p.file_name?` <span class="pill">${p.file_available===false?'file missing':'file'}</span>`:''}</th><td>${App.esc(p.version)}</td>
            <td>${p.acks}/${p.of_users}</td><td>${p.triggers_remediation?'yes':'no'}</td>
            <td>${p.active?'yes':'<span class="muted">no</span>'}</td>
            <td>${p.active&&canConfigure()?`<button type="button" class="danger ghost" data-n="${NONCE}" data-act="Adm.deactivatePolicy" data-args='["${p.id}"]' aria-describedby="apol-${App.esc(p.id)}">Retire</button>`:''}</td></tr>`).join('')}
          </tbody></table></div>` : `<p class="muted">No policies yet.</p>`}
      </div>
      ${canConfigure()?`<div class="row">
        <div class="card grow">
          <h2>Publish a policy (text)</h2>
          <label for="pcTitle">Title (required)</label><input id="pcTitle" required aria-describedby="pcTitle-error" placeholder="Acceptable Use Policy"><p class="small field-error" id="pcTitle-error"></p>
          <div class="formgrid"><div><label for="pcVer">Version</label><input id="pcVer" value="1.0"></div>
          <div><label for="pcMod">Remediation module</label><select id="pcMod"><option value="">- none -</option>${modOpts}</select></div></div>
          <label for="pcBody">Body (HTML allowed)</label><textarea id="pcBody" aria-describedby="pcBody-error" placeholder="<p>Policy text...</p>"></textarea><p class="small field-error" id="pcBody-error"></p>
          <label class="row" style="align-items:center;gap:8px"><input type="checkbox" id="pcRem" checked style="width:auto"> Assign remediation to everyone on publish</label>
          <div class="spacer"></div>
          <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.createPolicy">Publish policy</button>
        </div>
        <div class="card grow">
          <h2>Upload a policy document</h2>
          <label for="puTitle">Title (required)</label><input id="puTitle" required aria-describedby="puTitle-error" placeholder="Data Handling Standard"><p class="small field-error" id="puTitle-error"></p>
          <div class="formgrid"><div><label for="puVer">Version</label><input id="puVer" value="1.0"></div>
          <div><label for="puMod">Remediation module</label><select id="puMod"><option value="">- none -</option>${modOpts}</select></div></div>
          <label for="puFile">File (PDF/DOCX/...) (required)</label><input type="file" id="puFile" required aria-describedby="puFile-error"><p class="small field-error" id="puFile-error"></p>
          <label class="row" style="align-items:center;gap:8px"><input type="checkbox" id="puRem" checked style="width:auto"> Assign remediation on upload</label>
          <div class="spacer"></div>
          <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.uploadPolicy">Upload &amp; publish</button>
        </div>
      </div>`:''}`;
    }catch(e){ return unread('The policies', App.UNREADABLE, 'Adm.tab', '["policies"]', lead); }     // an answer it cannot draw (L1)
  }

  // A form's own checks (RP4): each problem said at its field - its error line, the field marked - the first one in
  // the form's order focused and heard; a field now right has its line emptied. `checks`: [[id, words or '']] in
  // the form's order. true: nothing is wrong. (It was a 2.6 s toast that named no field.)
  function fieldsRight(checks){
    let first=null;
    for(const [id, words] of checks){
      $id(id+'-error').textContent=words;
      if(words) $id(id).setAttribute('aria-invalid','true'); else $id(id).removeAttribute('aria-invalid');
      if(words && !first) first=[id, words];
    }
    if(first) App.fieldProblem($id(first[0]), first[1]);
    return !first;
  }

  // The longest text a policy or a lesson may have - the server's own (portal/app/sanitize.py MAX_HTML), counted as it
  // counts: a character outside the first 65,536 is one. A longer one was cut there while the page said "Published"
  // (the final security review, po-app-8); the server refuses it now, and it is said here before it is sent
  const MAX_HTML=100000;
  function tooLong(text, or=''){
    const n=[...text].length, said=(count)=>count.toLocaleString('en-US');
    return n<=MAX_HTML ? '' : `This text is ${said(n)} characters long and the most is ${said(MAX_HTML)} - shorten it${or}.`;
  }

  async function createPolicy(){
    const body={ title:$id('pcTitle').value.trim(), version:$id('pcVer').value.trim()||'1.0',
      body_html:$id('pcBody').value, triggers_remediation:$id('pcRem').checked,
      remediation_module_key:$id('pcMod').value||null };
    if(!fieldsRight([['pcTitle', body.title ? '' : 'Title required.'],
                     ['pcBody', tooLong(body.body_html, ' or upload it as a document')]])) return;
    const here=onPage();
    let r; try{ r=await api('/api/portal/admin/policies',{method:'POST',body}); }
    catch(e){ App.failNamed(e, here, NOT_PUBLISHED); return; }
    await done(here, `Published. Remediation assigned to ${r.assigned_remediation_to||0}.`, policies);
  }

  async function uploadPolicy(){
    const f=$id('puFile').files[0];
    if(!fieldsRight([['puTitle', $id('puTitle').value.trim() ? '' : 'Title required.'],
                     ['puFile', f ? '' : 'File required.']])) return;
    const fd=new FormData();
    fd.append('file',f); fd.append('title',$id('puTitle').value.trim());
    fd.append('version',$id('puVer').value.trim()||'1.0');
    fd.append('triggers_remediation',$id('puRem').checked?'true':'false');
    if($id('puMod').value) fd.append('remediation_module_key',$id('puMod').value);
    const here=onPage();
    let r; try{ r=await api('/api/portal/admin/policies/upload',{method:'POST',form:fd}); }
    catch(e){ App.failNamed(e, here, NOT_PUBLISHED); return; }
    await done(here, `Uploaded. Remediation assigned to ${r.assigned_remediation_to||0}.`, policies);
  }

  async function deactivatePolicy(id){
    const here=onPage();
    try{ await api('/api/portal/admin/policies/'+id,{method:'DELETE'}); }
    catch(e){ App.failNamed(e, here, NOT_RETIRED); return; }
    await done(here, 'Policy retired.', policies);
  }


  async function modules(lead=''){
    const here=onPage();
    let mods; try{ mods=await api('/api/portal/admin/modules'); }
    catch(e){ if(here() && !e.handled) return unread('The training modules', e, 'Adm.tab', '["modules"]', lead); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    try{
    const body=$id('admbody');
    const qExample='[{"text":"Question?","choices":["A","B","C"],"correct_index":1,"explanation":"why"}]';
    body.innerHTML = `
      <div class="card">
        <h1 id="modules-h">Modules</h1>
        ${App.scrollBox({by:'modules-h'})}<table><thead><tr><th>Title</th><th>Kind</th><th>Level</th><th>Q's</th><th>Min&nbsp;s</th><th>Active</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>
          ${mods.map(m=>`<tr><th scope="row"><b id="mod-${App.esc(m.id)}">${App.esc(m.title)}</b><div class="small muted">${App.esc(m.key)}</div></th>
            <td>${App.esc(m.kind)}</td><td>${m.level}</td><td>${m.questions}</td><td>${m.min_seconds}</td>
            <td>${m.active?'yes':'<span class="muted">no</span>'}</td>
            <td>${m.active&&canConfigure()?`<button type="button" class="danger ghost" data-n="${NONCE}" data-act="Adm.deactivateModule" data-args='["${m.id}"]' aria-describedby="mod-${App.esc(m.id)}">Retire</button>`:''}</td></tr>`).join('')}
        </tbody></table></div>
      </div>
      ${canConfigure()?`<div class="card">
        <h2>Create a module</h2>
        <div class="formgrid">
          <div><label for="mKey">Key (unique) (required)</label><input id="mKey" required aria-describedby="mKey-error" placeholder="remediation-usb-safety"><p class="small field-error" id="mKey-error"></p></div>
          <div><label for="mTitle">Title (required)</label><input id="mTitle" required aria-describedby="mTitle-error" placeholder="USB &amp; Removable Media"><p class="small field-error" id="mTitle-error"></p></div>
          <div><label for="mKind">Kind</label><select id="mKind"><option value="remediation">remediation</option><option value="onboarding">onboarding</option><option value="policy">policy</option></select></div>
          <div><label for="mLevel">Level (remediation ladder)</label><input id="mLevel" type="number" value="1"></div>
          <div><label for="mMin">Min seconds (dwell)</label><input id="mMin" type="number" value="60"></div>
          <div><label for="mPass">Pass threshold (0-1)</label><input id="mPass" type="number" step="0.05" value="0.7"></div>
        </div>
        <label for="mRes">Resource URL (optional)</label><input id="mRes" placeholder="https://www.cisa.gov/...">
        <label for="mVid">Video embed URL (optional, e.g. YouTube /embed/...)</label><input id="mVid" placeholder="">
        <label for="mDesc">Description</label><input id="mDesc">
        <label for="mLesson">Lesson (HTML allowed)</label><textarea id="mLesson" aria-describedby="mLesson-error"></textarea><p class="small field-error" id="mLesson-error"></p>
        <label for="mQ">Questions (JSON array)</label><textarea id="mQ" aria-describedby="mQ-error" placeholder='${qExample}'></textarea><p class="small field-error" id="mQ-error"></p>
        <div class="spacer"></div>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.createModule">Create module</button>
      </div>`:''}`;
    }catch(e){ return unread('The training modules', App.UNREADABLE, 'Adm.tab', '["modules"]', lead); }     // an answer it cannot draw (L1)
  }

  async function createModule(){
    let questions=[], listed=true;
    const raw=$id('mQ').value.trim();
    if(raw){ try{ questions=JSON.parse(raw); if(!Array.isArray(questions)) throw 0; }catch(e){ listed=false; } }
    const body={ key:$id('mKey').value.trim(), title:$id('mTitle').value.trim(),
      kind:$id('mKind').value, level:parseInt($id('mLevel').value)||1,
      min_seconds:parseInt($id('mMin').value)||60, pass_threshold:parseFloat($id('mPass').value)||0.7,
      resource_url:$id('mRes').value.trim()||null, video_embed_url:$id('mVid').value.trim()||null,
      description:$id('mDesc').value.trim(), lesson_html:$id('mLesson').value, questions };
    if(!fieldsRight([['mKey', body.key ? '' : 'Key required.'], ['mTitle', body.title ? '' : 'Title required.'],
                     ['mLesson', tooLong(body.lesson_html)],
                     ['mQ', listed ? '' : 'Questions must be a valid JSON array.']])) return;
    const here=onPage();
    try{ await api('/api/portal/admin/modules',{method:'POST',body}); }
    catch(e){ App.failNamed(e, here, NOT_CREATED); return; }
    await done(here, 'Module created.', modules);
  }

  async function deactivateModule(id){
    const here=onPage();
    try{ await api('/api/portal/admin/modules/'+id,{method:'DELETE'}); }
    catch(e){ App.failNamed(e, here, NOT_RETIRED); return; }
    await done(here, 'Module retired.', modules);
  }


  // A field that holds a stored secret, and the one right before it, are no sign-in's (F-c, TS-5): the administrator's
  // own sign-in is on this same address, and Chrome filled the password it keeps for it into the webhook's header value
  // and the e-mail address into the header's name - the service token and the tenant ID alike, with no tenant ID saved -,
  // and a Save stored both. These are for the password managers that read their own attribute alone, as on the console's
  // Claude key; what stops Chrome is that no password field stands there.
  const NO_SIGN_IN='spellcheck="false" autocapitalize="off" data-1p-ignore="" data-lpignore="true" data-bwignore=""';
  // The secret itself: a text field drawn as dots (portal.css, `data-secret`), as the console's (hooks.js STORED_SECRET).
  // As a password field it brought the browser's offer to keep it, in clear, in its password store (chat 75, N3836).
  // "off" keeps what is typed out of the browser's form history; no service is sent it to check or to go on with.
  const STORED_SECRET='type="text" autocomplete="off" writingsuggestions="false" data-secret="" '+NO_SIGN_IN;

  // A stored secret this server cannot read any more: said at its field, as the server's logs say it (chat 75, N3834)
  const KEY_CHANGED='cannot be read (PORTAL_ENCRYPTION_KEY may have changed since it was saved), so ';
  const HEADER_UNREADABLE='The stored value '+KEY_CHANGED+'no ticket can carry it - type it again and press Save, or have '
    +'the old key put back.';
  const TOKEN_UNREADABLE='The stored token '+KEY_CHANGED+'the sync can ask about nobody - paste it again with your code '
    +'and press Save connection, or have the old key put back.';

  async function ticketing(lead=''){
    const here=onPage();
    let cfg, logs; try{ [cfg,logs]=await Promise.all([api('/api/portal/admin/ticket-config'),api('/api/portal/admin/tickets')]); }
    catch(e){ if(here() && !e.handled) return unread('The ticketing settings', e, 'Adm.tab', '["ticketing"]', lead); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    try{
    const body=$id('admbody');
    body.innerHTML = `
      <div class="card">
        <h1>Ticketing</h1>
        <p class="muted small">When someone is stuck High/Critical too long, the portal sends a JSON envelope to this webhook (e.g. a Jira automation inbound webhook). The portal only sends the information - your team decides what the ticket does.</p>
        <label class="row" style="align-items:center;gap:8px"><input type="checkbox" id="tEnabled" ${cfg.enabled?'checked':''} style="width:auto"> Enabled</label>
        <label for="tUrl">Webhook URL</label><input id="tUrl" value="${App.esc(cfg.webhook_url||'')}" placeholder="https://your-org.atlassian.net/.../hooks/...">
        <div class="formgrid">
          <div><label for="tHName">Auth header name (optional)</label><input id="tHName" autocomplete="off" ${NO_SIGN_IN} value="${App.esc(cfg.auth_header_name||'')}" placeholder="Authorization"></div>
          <div><label for="tHVal">Auth header value ${cfg.auth_header_set?'(set - leave blank to keep)':''}</label><input id="tHVal" ${STORED_SECRET} aria-describedby="tHVal-error" placeholder="${cfg.auth_header_set?'------':'Bearer ...'}">
            <p class="small field-error" id="tHVal-error">${cfg.auth_header_unreadable===true?HEADER_UNREADABLE:''}</p></div>
        </div>
        <label for="tLabel">System label</label><input id="tLabel" value="${App.esc(cfg.system_label||'Jira')}">
        <div class="spacer"></div>
        <div class="row"><button type="button" class="primary" data-n="${NONCE}" data-act="Adm.saveTicketConfig">Save</button>
        <button type="button" data-n="${NONCE}" data-act="Adm.testTicket">Send test ticket</button></div>
      </div>
      <div class="card">
        <h2 id="ticketlog-h">Ticket log</h2>
        ${logs.length? `${App.scrollBox({by:'ticketlog-h'})}<table><thead><tr><th>Event</th><th>Employee</th><th>Result</th><th>Response</th><th>When</th></tr></thead><tbody>
          ${logs.map(t=>`<tr><td>${App.esc(t.event)}</td><td>${App.esc(t.user_email||'-')}</td>
            <td>${t.ok?'<span class="badge Low">sent</span>':'<span class="badge Critical">failed</span>'}${t.status_code?` <span class="small muted">${t.status_code}</span>`:''}</td>
            <td class="small muted">${App.esc((t.response_snippet||'').slice(0,60))}</td>
            <td class="small muted">${t.created_at?App.when(t.created_at):''}</td></tr>`).join('')}
          </tbody></table></div>` : `<p class="muted">No tickets sent yet.</p>`}
      </div>`;
    }catch(e){ return unread('The ticketing settings', App.UNREADABLE, 'Adm.tab', '["ticketing"]', lead); }     // an answer it cannot draw (L1)
  }

  const HEADER_DROPPED='Ticketing saved, but the auth header value was deleted, because the address is another server - '
    +'type the value again and press Save.';
  async function saveTicketConfig(){
    const body={ enabled:$id('tEnabled').checked, webhook_url:$id('tUrl').value.trim(),
      auth_header_name:$id('tHName').value.trim(), system_label:$id('tLabel').value.trim()||'Jira' };
    const v=$id('tHVal').value; if(v) body.auth_header_value=v;
    const here=onPage();
    let r; try{ r=await api('/api/portal/admin/ticket-config',{method:'PUT',body}); }
    catch(e){ App.failNamed(e, here, NOT_SAVED); return; }
    // the header's value is the server's it was saved for (po-app-5): gone with a change of server, and left to type
    const dropped=r.auth_header_dropped===true;
    await done(here, dropped ? HEADER_DROPPED : 'Ticketing saved.', ticketing, dropped);
  }
  async function testTicket(){
    const here=onPage(), still=mine();
    let r; try{ r=await api('/api/portal/admin/ticket-config/test',{method:'POST'}); }
    catch(e){ App.failNamed(e, here, TICKET_NOT_SENT); return; }
    const words=r.ok ? 'Test ticket sent.' : 'Test ticket failed: '+(r.reason||r.response||r.status_code||'error');
    // it stays - not a passing toast (RP4); said once its page is drawn again where it was pressed (FX132), outside
    // the test's own try (L1) - or as the lead of that read's failure (N1011)
    const drawn=here() ? await ticketing(words) : null;
    // the sign-in ended, or another account signed in here, while the settings were read again: a toast - never
    // the line, which would cancel that screen's own alert (C-3) - and never under the next account (N1805)
    if(!still()){ App.toastLeft(words); return; }
    if(drawn!==false || !here()) App.say(words, r.ok ? 'status' : 'alert');
    if(here() && App.focusLost()) App.regain();      // the button went (RP3)
  }


  async function settings(lead=''){
    const here=onPage();
    let s; try{ s=await api('/api/portal/admin/settings'); }
    catch(e){ if(here() && !e.handled) return unread('The settings', e, 'Adm.tab', '["settings"]', lead); return; }
    if(!here()) return;                  // another page is shown now (FX132)
    try{
    const body=$id('admbody');
    body.innerHTML = `
      <h1>Settings</h1>
      <div class="card">
        <h2>PhishAwareness connection</h2>
        <p class="muted small">The portal URL/tenant were set from your admin sign-in. The service token below authenticates the portal's own background automation - generate it in PhishAwareness under Manage &rarr; Integration (rotate "Portal service token") and paste it here.</p>
        <div class="formgrid">
          <div><label for="sUrl">PhishAwareness URL</label><input id="sUrl" value="${App.esc(s.pa_base_url||'')}"></div>
          <div><label for="sTid">Tenant ID</label><input id="sTid" autocomplete="off" ${NO_SIGN_IN} value="${App.esc(s.pa_tenant_id||'')}"></div>
          <div><label for="sToken">Service token ${s.pa_service_token_set?'(set - blank keeps it)':''}</label><input id="sToken" ${STORED_SECRET} aria-describedby="sToken-error" placeholder="${s.pa_service_token_set?'------':'paste the generated token'}">
            <p class="small field-error" id="sToken-error">${s.pa_service_token_unreadable===true?TOKEN_UNREADABLE:''}</p></div>
          <div><label for="sCode">Your code</label><input id="sCode" autocomplete="one-time-code" aria-describedby="sCode-hint sCode-error">
            <p class="small field-error" id="sCode-error"></p></div>
        </div>
        <p class="muted small" id="sCode-hint">Changing the URL, the tenant ID or the service token needs the code from your own authenticator app - PhishAwareness checks it. Each code works once.</p>
        <div class="spacer"></div>
        <div class="row"><button type="button" class="primary" data-n="${NONCE}" data-act="Adm.saveSettings">Save connection</button>
        <button type="button" data-n="${NONCE}" data-act="Adm.testSettings">Test connection</button></div>
      </div>
      <div class="card">
        <h2>Escalation policy</h2>
        <div class="formgrid">
          <div><label for="sFloor">Onboarding baseline HRS (Moderate ~ 25-49)</label><input id="sFloor" type="number" value="${s.onboarding_floor}"></div>
          <div><label for="sDays">Days elevated before in-person + ticket</label><input id="sDays" type="number" value="${s.inperson_after_days}"></div>
        </div>
        <div class="spacer"></div>
        <button type="button" class="primary" data-n="${NONCE}" data-act="Adm.saveSettings">Save policy</button>
      </div>
      <div class="card" id="sic">
        <h2 id="sic-h" tabindex="-1">Sign-in countries</h2>
        <div id="sic-body"><p class="muted">Loading...</p></div>
      </div>`;
    }catch(e){ return unread('The settings', App.UNREADABLE, 'Adm.tab', '["settings"]', lead); }     // an answer it cannot draw (L1)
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
    try{ await api('/api/portal/admin/settings',{method:'PUT', body, oneTimeCode:!!code}); }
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
      return;
    }
    await done(here, 'Settings saved.', settings);         // drawn again outside the change's own try (L1)
  }
  async function testSettings(){
    const here=onPage(), at=App.controlPressed();      // its button, taken in the click's own moment
    try{ const r=await api('/api/portal/admin/settings/test',{method:'POST'});
      // it stays - not a passing toast (RP4); the test failed - no refusal of the request: under its button too
      // (A56-6, N1960)
      if(r.ok) App.say(`Connected (${r.employees} employees).`);
      else App.sayUnder(at, 'Connection test failed: '+(r.error||'error'));
    }catch(e){ App.failNamed(e, here, NOT_TESTED); }
  }

  return { authScreen, doLogin, home, tab, overview, retry, sync, employees, employeeDetail, openEmployee,
           askReset, closeReset, doReset, activity, retryActivity, forget, mine,
           showReview, askReview, closeReview, doReview,
           askAllow, closeAllow, doAllow, askRemove, closeRemove, doRemove,
           assign, policies, createPolicy, uploadPolicy, deactivatePolicy,
           modules, createModule, deactivateModule, ticketing, saveTicketConfig,
           testTicket, settings, sicReload, saveSettings, testSettings };
})();

