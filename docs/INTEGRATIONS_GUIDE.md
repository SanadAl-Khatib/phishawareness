# Connecting a directory and GoPhish

The console can fill the staff list (the roster) from the organisation's
directory and run campaigns in GoPhish. This guide shows how to connect both on
the page **Manage > Integration**, and what the platform does with them. A first
campaign from start to finish is in `docs/GoPhish_Runbook.md`.

## 1. Before you connect

### What the connections do, and where they stop

The directory connection reads people from Microsoft Entra ID (Azure AD), or
from an Active Directory in your own network over LDAP, into the staff list. It
reads details about people and never a password.

The GoPhish connection builds target groups from the staff list, launches
campaigns or schedules them, completes and deletes them, and brings GoPhish's
results in. The email templates and landing pages are written inside GoPhish,
and for a GoPhish campaign the console only selects and uses them. It writes no
template, copies no page, and never receives or stores what a person types.

The platform itself writes a phishing email in two places, each time by Claude
or by a labelled simulated writer. One is the draft of a local run: it goes to
made-up people in a demo inbox of the console, never to GoPhish and never to a
mailbox (`docs/Administration.md`, "Simulations: local runs"). The other is the
**Sample draft** that the super administrator can ask for on the AI provider
page: one email for a made-up organisation, shown once, never kept and never
sent to anybody.

### Name your servers first

The platform calls only servers that the operator of the installation allows,
because these addresses are typed into a web page. Two kinds need no setting:
this computer itself (`localhost`, `127.0.0.1`) while the installation has one
organisation, and the addresses in `GOPHISH_API_URL` and `LDAP_URI`. Any other
GoPhish server or domain controller has to be named in `backend/.env`, with a
restart of the backend after it:

```
INTEGRATION_HOST_ALLOWLIST=gophish.corp.example,dc1.corp.example
```

`.corp.example` stands for every host of that domain, and `*` for every public
host. A private address counts only when it is named itself or lies in a named
domain. Without the entry the save is refused, and the message names the
setting. A server that answers with a redirect is not followed.

Entra ID needs no entry: the platform asks `login.microsoftonline.com` and
`graph.microsoft.com`, and no other host.

### Who may do what

Each organisation has its own connections. Its administrators, and the super
administrator, save them and make new secrets. In the console they are also the
only ones who see the buttons to import people, to sync, and to complete or
delete a campaign. Operators see the state of each connection, preview the
directory, push a target group and launch a campaign. The API is wider: there an
operator may import, sync and complete too (section 5).

A new secret, and a service token for scripts, also need the code from the
administrator's own authenticator app; the console has a field for it.

## 2. Microsoft Entra ID (Azure AD)

### In the Azure portal, once

1. Open **Microsoft Entra ID**, **App registrations**, **New registration**, and
   give the app a name such as "PhishAwareness Directory Reader".
2. Under **API permissions** press **Add a permission**, then **Microsoft
   Graph** and **Application permissions**, and choose `User.Read.All` (or
   `Directory.Read.All`). Then press **Grant admin consent**.
3. Under **Certificates & secrets** press **New client secret** and copy the
   secret's value.
4. Copy the **Directory (tenant) ID** and the **Application (client) ID** from
   the app's overview.

### In the console

In **Manage > Integration**, on the panel **Directory sync**, choose **Azure AD
(Entra)**.

1. Fill in **Directory (tenant) ID or domain**, **Application (client) ID** and
   **Client secret**, and press **Save & test**. All three are needed.
   "connected - directory reachable" means that Microsoft Graph answered. The
   directory ID has the form `00000000-0000-0000-0000-000000000000`; one of the
   directory's domain names, such as `contoso.com`, does as well. A text with
   other characters than letters, digits, dots and hyphens is refused at once.
   The secret is not shown again.
2. **Preview** shows the first 15 people with the values the staff list would
   get. People whose account is disabled are shown too, but the import does not
   add them. Check departments and job titles.
3. **Import users** writes the directory into the staff list and says how many
   people were new, updated and skipped (a record with no address, or a new one
   whose account is disabled), of how many. A record with a text that holds a
   NUL character (0x00), which cannot be stored, is passed over and the rest is
   imported; the line then says how many, "Not synced: <n> user(s) - a text of
   theirs in the directory holds a NUL character (0x00) or is too long, so it
   cannot be stored. The server log says which." Then run a **Recompute** so
   that new people are scored.

### What an import changes

This holds for Entra ID and for Active Directory.

The import takes full name, address, department, job title and office. It
guesses the seniority from the job title (Exec, Director, Manager or Staff), and
the organisation risk uses that. Without a department a person gets
"Unassigned", without a job title "Employee".

A person already on the list is found by the directory's own id, and after that
by address. So somebody whose address changed stays the same person, with their
history. Every import writes the directory's values again, over anything changed
by hand in the staff list, the seniority included. Somebody you marked as
departed is active again after it if their directory account is still enabled,
so disable the account first.

Somebody whom the directory listed before and lists no longer, or whose account
is disabled, is marked as inactive, and as active again when they come back.
People added by CSV, by hand or from GoPhish are left alone as long as the
directory has never listed their address. Once an import has found them there,
they are marked like everybody else. If the directory answers with nobody at
all, nobody is marked, because that is more likely a wrong filter than an empty
company. While both directories are connected, each marks only the people it
brought or was the first to find.

A name, department, job title or office that is longer than the staff list holds
(200, 120, 160 and 160 characters) is cut to that length. An address above 200
characters or a directory id above 94 is never cut, because it would name
somebody else. That record is passed over and counted under "Not synced" too,
and the server log gives the reason.

### One connection for the whole server

An installation with a single organisation can have the connection in
`backend/.env` instead: `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID` and
`ENTRA_CLIENT_SECRET`. It is used while the organisation has saved none of its
own. With several organisations it is switched off, so that none of them reads
another's directory.

## 3. Active Directory in your own network (LDAP)

For an organisation that runs Active Directory itself, the same panel has
**On-prem AD (LDAP)**. The platform signs in to a domain controller with a
service account and searches for users:

| AD attribute | In the staff list |
|---|---|
| `displayName` | full name |
| `mail` (or `userPrincipalName`) | address |
| `department` | department |
| `title` | job title, and the guess of the seniority |
| `physicalDeliveryOfficeName` | office |
| `objectGUID`, `userAccountControl` | the directory's own id; whether the account is disabled |

1. **LDAP server URI**: `ldap://dc.corp.local:389`, or better `ldaps://...:636`,
   which production should use. The host has to be allowed first (section 1).
2. **Bind DN**: a service account that can only read (`svc-directory@corp.local`
   or its full DN).
3. **Bind password**: it is not shown again. Enter it again whenever you change
   the server URI, because the saved one is dropped with the old address.
4. **Search base DN**: for example `DC=corp,DC=local`.
5. **User filter**, which may stay empty: the default is
   `(&(objectClass=user)(objectCategory=person))`.

Press **Save & test**. "bound - directory reachable" means that the sign-in and
a search worked. Then **Preview** and **Import users** work as for Entra ID.

With `ldaps://` the server's certificate is checked. A domain controller often
has one from the company's own authority: put that authority's PEM file into
`LDAP_CA_FILE` in `backend/.env`. `LDAP_VERIFY_TLS` can switch the check on or
off for every server.

The connection for the whole server is `LDAP_URI`, `LDAP_BIND_DN`,
`LDAP_BIND_PASSWORD`, `LDAP_BASE_DN` and `LDAP_USER_FILTER`, under the same rule
as Entra's. The platform uses the Python library `ldap3`, so nothing has to be
installed for it.

## 4. GoPhish

### Connect it

In **Manage > Integration**, on the panel **GoPhish sync**:

1. **GoPhish admin URL**: `https://127.0.0.1:3333` for a GoPhish on this
   computer. Another server has to be allowed first (section 1).
2. **API key**: in GoPhish it stands on **Account Settings**. It is not shown
   again here. When you change the URL to another server, enter the API key
   again: the saved one is dropped, so that it never goes to an address it was
   not saved for.
3. **TLS certificate verification**: the server's default checks the certificate
   of every GoPhish but one on this computer, where GoPhish's own self-signed
   certificate is normal. Choose **Skip verification (self-signed cert)** only
   for a server you know has such a certificate.
4. Press **Save & connect**. The line above the form then says "connected to",
   the address and the number of campaigns.

The same connection serves the sync and the campaign control. An installation
with a single organisation can have it in `backend/.env` instead, as
`GOPHISH_API_URL` and `GOPHISH_API_KEY`. With more than one organisation this
connection is switched off, so that none of them works in another's GoPhish. The
organisation that **Load sample data** makes counts too. Each then saves an API key
of its own on this page.

Each answer of GoPhish has to arrive
within 60 seconds and be no larger than 50 MB. The list of campaigns may take all
of that time to begin; a campaign's results have to begin within 20 seconds, and
the answers of the campaign control within 25. The sync asks for one campaign
after the other, so it takes a single campaign of about 70,000 recipients to
reach that size. A campaign whose answer is too large, or that GoPhish refuses
to give, is passed over and the rest is synced. If GoPhish is away or too slow
in the middle of a sync, the campaigns before that are synced and the page says
how many; press **Sync now** again for the rest.

### When GoPhish becomes slow

The connection test, the list and every sync begin with GoPhish's short list of
its campaigns. GoPhish 0.12.1 counts the results for each campaign on that list
by reading through those of all campaigns, several times, because its database
has no index for them. Measured on one busy computer on 23 December 2026, with
made-up people:

| Campaigns | People in each | GoPhish needed |
|---|---|---|
| 36 | 2,000 | 3.9 s |
| 80 | 2,000 | 13.8 s |
| 100 | 2,000 | 26.6 s |
| 300 | 180 | 18.6 s |
| 20 | 11,000 | 7.1 s |
| 40 | 11,000 | 27.5 s |

With twice as many campaigns it takes about four times as long. By that, the 60
seconds are used up at about 60 campaigns of 11,000 people or 150 of 2,000. The
line above the form then says "GoPhish did not answer in time", and nothing can
be synced.

An index makes the list quick: the 40 campaigns of 11,000 people then took 0.4
seconds. It goes into GoPhish's own database, not the platform's. Close GoPhish
and copy its file `gophish.db` to a safe place. Then run this in GoPhish's
folder, and start GoPhish again:

```bash
python -c "import sqlite3; sqlite3.connect('gophish.db').execute('CREATE INDEX IF NOT EXISTS results_by_campaign ON results (campaign_id)')"
```

The index changes none of GoPhish's data, and GoPhish keeps it up to date from
then on. A GoPhish on MySQL needs the same index there.

### Launch a campaign

On the panel **GoPhish campaign control**:

1. Press **Load content**. The lists fill with the templates, landing pages,
   sending profiles and groups of your GoPhish.
2. Build the target group: a **Group name**, and a **Department**, spelled as in
   the staff list, or nothing for everyone. **Push group** sends the active
   people of the staff list to GoPhish. Pushing the same name again replaces
   everybody in that group, also in a group you made in GoPhish by hand.
3. Fill in the campaign's name, **Email template**, **Landing page**, **Sending
   profile**, **Target group** and **Phishing URL**, the address where people
   reach GoPhish's landing page. **Difficulty tier (scoring)** and **Vector**
   are for our scores. **Launch date** may be in the future; empty means now.
4. Tick "I confirm this phishing simulation is authorized for these recipients."
   and press **Launch campaign**.
5. Press **Sync now** once after the launch.

To end a campaign, press **Campaigns** on the panel **GoPhish sync**.
**Complete** and **Delete** stand in the row of each campaign linked to this
organisation. **Delete** removes the campaign in GoPhish; the platform keeps its
own record and the events.

### What is refused, warned about and recorded

- The API refuses a launch without the tick (HTTP 422).
- A group that still holds somebody who has left is refused (HTTP 409). Push it
  again first. So is one with an address that was removed from the staff list:
  take the address out of the group in GoPhish, or add it to the staff list
  again. The check compares addresses, so push a group again as well when
  somebody's address has changed. If GoPhish does not give the group when it is
  asked, the launch goes ahead, and the line after it warns that the group could
  not be checked.
- While ten other requests of your organisation wait for GoPhish or the
  directory, a launch is refused (HTTP 502) and nothing is sent. Try again in a
  minute.
- A vector "mixed" is refused, because a GoPhish campaign has one template and
  one landing page.
- Landing pages are listed with GoPhish's own capture settings. The console
  warns when you choose one that captures passwords, and again after the launch.
  It does not refuse it. The platform never receives or stores those values, but
  GoPhish then does.
- Every group push, launch, complete and delete is in the audit log with who did
  it. A launch has the campaign's name, template, landing page and group there,
  and that it was confirmed as authorised.

### Scoring linkage

A launched campaign is linked to a campaign of the platform by GoPhish's number
(`external_ref`), with the tier and the vector of the form. What GoPhish records
arrives through its webhook (`docs/GoPhish_Integration.md`, section 3) or with
**Sync now**, and counts in the scores from the next **Recompute** or the
nightly one.

A campaign that was started in GoPhish comes in with **Sync now** too, as Tier 2
and `credential_harvest`. Recipients who are not on the staff list are added to
it, with the department "Imported". Somebody who was removed from the staff list
stays off it: the sync leaves them and their events out. If they were removed by
mistake, add them again and press **Sync now**: what GoPhish has of them comes
back. The signals of the landing page's script do not, nor events that a script
of yours sent. If the tier or the vector is wrong, correct it with **Edit** in the campaign's row in
**Manage > Campaigns**; the next sync keeps what you chose
(`docs/lure_tier_definitions.md`, section 5).

Add somebody who was removed by mistake with the address the campaigns were sent
to: what GoPhish sent to an address they had earlier does not come back. The
platform notes every change of an address, so a removed person stays off the list
under their earlier addresses too. Versions from before 23 December 2026 kept no
note of a removal or of a changed address. Somebody who was removed under one of
them can come back once with the next **Sync now**, and so can somebody whose
address changed under one, with a campaign to the old address. Nor is a launch
refused for a group that still holds them. Remove them again, and they stay off
the list.

If the connection breaks after GoPhish has the launch, the console says that the
campaign may have gone out. Do not launch it again: press **Sync now** first. A
campaign that did go out then appears in the list. The audit log keeps who
launched it, with its tier and vector (`gophish_launch_campaign`, `confirmed`:
false).

GoPhish starts sending as soon as it has the campaign, a moment before this
platform has saved the link to it. What its webhook tells while the launch is
still being saved finds no campaign here and is not stored ("unmapped" in the
server log). **Sync now** brings them: press it once after a launch.

A recipient or a campaign that GoPhish sends with a text holding a NUL character
(0x00), which cannot be stored, is passed over and named in the server log, and
the rest is synced. The line after **Sync now** says how many: "Not synced: <n>
recipient(s) and <m> campaign(s) - a text of theirs in GoPhish holds a NUL
character (0x00) or is too long, so it cannot be stored, or GoPhish could not
give the campaign. The server log says which." (one count alone when the other
is 0; without campaigns the words about them are left out). A recipient whose
address is longer than 200 characters is left out and counted in the same way,
and so is a campaign that GoPhish refused to give or whose answer was too large;
the server log gives the reason.

## 5. The API

All paths start with `/api/v1/tenants/{tenant_id}/manage`. "Operator" includes
the administrators.

| Method and path | Role | Purpose |
|---|---|---|
| `POST /integration/entra/config` | administrator | save the Entra connection |
| `GET /integration/entra/status` | operator | test it |
| `GET /integration/entra/preview` | operator | the first 15 people, nothing written |
| `POST /integration/entra/sync` | operator | import from Entra ID |
| `POST /integration/ldap/config` | administrator | save the LDAP connection |
| `GET /integration/ldap/status` | operator | test it |
| `GET /integration/ldap/preview` | operator | the first 15 people, nothing written |
| `POST /integration/ldap/sync` | operator | import from Active Directory |
| `POST /integration/gophish/config` | administrator | save the GoPhish connection |
| `GET /integration/gophish/status` | operator | test it |
| `GET /integration/gophish/campaigns` | operator | GoPhish's campaigns, and which are linked |
| `POST /integration/gophish/sync` | operator | bring the results in |
| `GET /integration/gophish/templates`, `/pages`, `/smtp`, `/groups` | operator | what can be chosen for a launch |
| `POST /integration/gophish/groups/from-roster` | operator | push a group: everyone, a `department`, or chosen people (`employee_ids`) |
| `POST /integration/gophish/campaigns/launch` | operator | launch or schedule, only with `authorized` |
| `POST /integration/gophish/campaigns/{id}/complete` | operator | complete it |
| `DELETE /integration/gophish/campaigns/{id}` | administrator | delete it in GoPhish |

## 6. What is tested, and what is not

`backend/app/tests/test_directory_gophish.py` puts stand-ins in the place of
Microsoft Graph, the LDAP directory and GoPhish's API, and tests everything on
our side of them: the mapping, the import, the groups, the link to a campaign,
the tick, the warning about passwords and the roles. `test_outbound.py` has the
rules of section 1. The last full run and its numbers are in
`docs/Evaluation.md`, section 5.

No live Entra ID and no live domain controller has been tried. GoPhish 0.12.1
itself was: on 22 December 2026 the platform launched campaigns to 20 and to 200
made-up people through it, on one computer with a mail server that delivers
nothing. Its webhook reported every send, and a sync after it found nothing
missing. Opens, clicks and sent forms of a real GoPhish campaign have not been
measured (`docs/Evaluation.md`, section 3).
