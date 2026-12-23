# The demo, step by step

This page is for the person who shows PhishAwareness to the supervisor and the
judges on Friday 1 January 2027, on their own Windows PC. Print it, or keep it
open beside you, and follow it from top to bottom. Every step says what to do
if you do not see what it promises.

The demo is a made-up company, Northwind Trading Co., with 60 made-up people.
You let Claude write a phishing email for one department, approve it and send
it to an inbox inside the program. Then you act as two of the people and show
how what they did becomes a score. No phishing email leaves the PC, and nobody
real is in it.

Words in bold type are on the screen exactly as written here.

The talk has a short sheet of its own, `DEMO_12_MINUTES.md`: the same steps
with the same numbers and times, and every word to say. It is not in this
folder: print it with this page and keep the two together. This page holds the
preparation, the reasons, and what to do when something goes wrong.

| Part | When |
|---|---|
| 1. Prepare the demo | once, some days before |
| 2. The evening before and the last half hour | 31 December, then 30 minutes before |
| 3. The session | 12 minutes, after slide 24 |
| 4. If Claude does not write the emails | only if needed |
| 5. If something else goes wrong | only if needed |
| 6. What never to do on the day | read it before |
| 7. Put the demo back as it was | after each rehearsal |
| 8. If they ask | read it before |
| 9. When it is all over | afterwards |

## 1. Prepare the demo (once, about 30 minutes)

Do this after the last change to the program. You need the internet and the
phone with your authenticator app.

1. Close PhishAwareness itself, if it runs: the windows that
   `Start-PhishAwareness.bat` opened. The demo needs the same two ports, 8000
   and 5173, and it does not start while something else answers there.
2. Start the demo and sign in, as part 2 says. The first start after a change
   also brings the demo's database up to date.
3. Check the settings. In the menu at the left, press **AI provider**. Then
   compare:

   | On the page | It should say |
   |---|---|
   | The key | set, with a date. The key saved in the demo works until 21 January 2027 |
   | **Model** | Claude Sonnet 5.5 |
   | **People in a run** | 10. With fewer than 9 the HR department cannot be chosen |
   | **Drafts a day** | 20 or more. Every test and every draft counts as one |
   | **Dollars a day** | 5.00 or more. About one dollar is set aside for each draft while Claude writes. A call that gets no answer keeps it until midnight UTC, so with 2.00 one such call would stop the next draft |
   | **The organisations allowed to draft with Claude** | Northwind Trading Co. is ticked, and nothing else |

   If you change something, press **Save**: the Enter key does not save here. A
   new key or another tick also needs the code from your authenticator app, in
   the field above the button. A key you type is shown as dots, and Brave and
   Edge do not offer to save it.
4. Press **Test**. In a few seconds a green line says "Claude answered in", the
   time and the model. A red line instead says what is wrong: the key, the
   credit or the internet, for example.
5. Prepare a run for a day on which Claude does not answer. Do steps 3 to 5 of
   part 3 with the name "Kept drafts", approve both emails, and stop there: do
   not send them. In step 4 take the tick off "Quarter-end close", because its
   date, 29 December, is past on 1 January. If Claude cannot be reached on the
   day, you send this run instead (part 4). A run that is not sent changes
   nobody's score.
6. Keep a copy of the demo. Close the demo's two windows, then double-click
   `Keep-Demo.bat`. It says "[OK] The kept copy was taken" and where.
7. Rehearse part 3 as often as you like, on this PC and from this folder; if
   you can, on the network of the room where you will show it. Every rehearsal
   leaves a run behind and changes scores, so do part 7 after each one.

If you change the key or a setting later, do number 6 again. Otherwise part 7
brings the old one back.

## 2. The evening before and the last half hour

### The evening before (31 December)

1. Rehearse once more. It shows that the key works and that the account still
   has credit; a test alone may not show the credit. Read the credit in the
   Claude Console as well.
2. Do part 7. At its end the demo runs on the kept copy.
3. In the row of "Kept drafts", press **Open** and read both emails. Neither
   may name a day before 1 January. If one does, take the tick off the event
   whose date is past, press **Write this one again with Claude** under that
   email, approve the new one, and do number 6 of part 1 again.
4. Compare the settings once more and press **Test** (part 1, numbers 3 and 4).
5. Close the demo's two windows for the night.

If you want less to do in front of the judges, do steps 3 to 5 of part 3 now.
In the session, press **Simulations**, then **Open** in the row of that run,
and go on with step 6. The scores are the same, because a run's age counts from
the moment it is sent. The judges then do not see Claude write, so the talk's
sheet does not do this.

### The last half hour

- The PC is on mains power, its lid stays open, and it does not go to sleep.
  The internet works. The phone with the authenticator app is charged and
  beside you.
- Only the slides, the browser and the demo's two black windows are open. Close
  every other program, above all anything that works in this folder: a code
  editor, a coding assistant, a scheduled job. Windows has no update waiting.
  Notifications are off.
- Start the demo and sign in now, as below, not in front of the judges.
- Press **AI provider**, then **Test**, once. If Claude does not answer, the
  session still works: read part 4 again.
- Use the browser you rehearsed with: Brave or Microsoft Edge. The sign-in page
  of step 7 was tried in both on 22 December 2026, in Brave with its strictest
  blocking of trackers too. An add-on that stops scripts can still keep the
  page from telling what Dana does: switch it off.
- Make the browser fill the screen (the F11 key). **Dark mode**, at the bottom
  of the menu, changes between dark and light: choose what reads better on the
  projector.
- Make the demo's two black windows small. Do not close them, and do not type
  or click in them.
- Open the slides, in PowerPoint or as the web page. They stay open behind the
  browser for the whole demo, and Alt + Tab changes between the two. If the
  slides are the web page, give them a browser window of their own, because
  Alt + Tab changes windows and not tabs. Try it with the projector on.

### Start the demo and sign in (about 3 minutes)

1. In the `phishawareness` folder, double-click `Start-Demo.bat`. A black
   window checks the PC and prepares the demo, and two more open:
   "PhishAwareness demo - API" and "PhishAwareness demo - console". It waits up
   to 90 seconds for them. On 22 December 2026 it took 16. If it says that the
   demo's API is still starting, the PC is busy. Leave the windows open: it waits
   up to 5 minutes in all.
2. The browser opens at `http://localhost:5173`. The address must say
   `localhost`. Never open the demo at 127.0.0.1.
3. Under **Sign in**, type your email and your password and press **Sign in**.
4. Under **Enter your code**, type the 6 digits your authenticator app shows
   and press **Sign in**.
5. At the top, **Organisation** must show Northwind Trading Co. If you see a
   list called **All organisations** instead, press **Open** in the row of
   Northwind Trading Co.

*If the first black window says* "The demo is running" *and no browser opens:*
type `http://localhost:5173` into it yourself.

*If that window shows* `[ERROR]`, read that line and the one above it. Find it
here:

- "the demo is starting or running already": the file was double-clicked twice.
  Close this window only, the other one starts the demo. If you closed the demo
  just before, wait ten seconds and start it again.
- "Something already answers on port": the same, if the demo's two windows are
  open. If they are not, another program is still running: close it and start
  again.
- "The demo did not start": one of the two other windows does not answer. Read
  its last lines, close both and start again.
- "The console's packages are missing or not complete": an install was stopped
  half-way. Run `setup.bat` once, with the internet on, and start again. Do
  that in the days before, never on the day itself.

### The last thing before you speak

Press **People**, then **Overview**.

A sign-in lasts at most 8 hours, and it ends after 30 minutes without use. The
question "Still there?" comes two minutes before that, and you do not see it
behind the slides. The two presses start the 30 minutes again and leave the
console on the page that step 1 needs. If you do see the question, press **Stay
signed in**. The time at the top right, "Signed in until", is the end of the 8
hours.

The slides before the demo take up to 24 of these 30 minutes when none is left out.
If you stop for questions on the way, the sign-in may be over when you come to the
demo. Sign in again then: it takes your password and a new code from your phone.

## 3. The session (12 minutes)

The demo comes after slide 24, and slide 25 stays on behind the browser. Press
Alt + Tab and begin.

| Clock | Step | What | About |
|---|---|---|---|
| 0:00 | 1 | Show the company | 0:30 |
| 0:30 | 2 | Show where the key goes | 0:50 |
| 1:20 | 3 | Make the run | 0:50 |
| 2:10 | 4 | Claude writes the emails | 0:40 |
| 2:50 | 5 | Approve them | 2:00 |
| 4:50 | 6 | Send it | 0:25 |
| 5:15 | 7 | Dana falls for it | 2:15 |
| 7:30 | 8 | Farah reports it | 0:35 |
| 8:05 | 9 | Show the calculation | 1:40 |
| 9:45 | 10 | Show how a score is calculated | 1:00 |
| 10:45 | | Back to the slides | 0:15 |
| 11:00 | | Kept free | 1:00 |
| if there is time | 11 | End the run | 0:30 |
| if there is time | 12 | Dana's own record | 1:30 |

The times are estimates. Take them again with a watch at the dress rehearsal
and write your own beside them. If you are late, the talk's sheet says what to
leave out. Steps 2, 7 and 9 always stay, because the supervisor asked for them.

### Step 1. Show the company (0:30)

Press nothing. The **Overview** is open.

*You see* the company's scores, **Risk band distribution** with its four bands
(Low, Moderate, High and Critical), and **Department heatmap**. Further down,
**Campaigns** lists your kept drafts, where everything is still 0, and eight
past campaigns.

*You can say:* "This is a made-up company with 60 made-up people. Each of them
has a Human Risk Score from 0 to 100, and a high score means a high risk."

### Step 2. Show where the key goes (0:50)

1. In the menu at the left, press **AI provider** and scroll to **Settings**.
   Press nothing else on this page.

*You see* the field **Claude API key** with "(set - leave blank to keep)"
beside it. Under it stand **People in a run** with 10, **Dollars a day**, and
the one company that is ticked.

*You can say:* "Only the super administrator has this page. Here I put the API
key of Claude. It is stored encrypted, and once it is saved the page never
shows it again."

*If you typed something there by mistake,* go on with step 3. Without **Save**
nothing is kept.

### Step 3. Make the run (0:50)

1. In the menu, press **Simulations**, then **+ New run**.
2. In **Name**, type "Judges".
3. In **Tier**, choose **Tier 3 - manager impersonation**.
4. Leave **Attack vector** at **Credential harvest** and **Who gets it** at **A
   whole department**. The line "At most 10 people a run." stands under it.
5. In **Department**, choose "HR - 9 people".
6. Press **Make the run**.

*You see* the run's own page: five steps in a row, **Drafted**, **Approved**,
**Sent**, **Running** and **Completed**, and the line "Next: draft its email."

*You can say:* "I do not send this to the whole company. A run is for one
department or a few people, ten at most."

*If HR is grey* and says "too many for a run", the number of people in a run is
set too low: see part 5.

### Step 4. Claude writes the emails (0:40)

Claude writes two. Five people in HR have a manager on file and get an email in
that manager's name. The other four have none and get an ordinary one, a Tier 2
email.

1. Four events are ticked, each with its date: they are what Claude may write
   about. Take the tick off every event whose date is past, so that Claude
   writes about something still to come. On 1 January that is "Quarter-end
   close", 29 December. "Email system move" has the date of the day itself and
   can stay.
2. Press **Draft with Claude**, and wait.

*You see* the button change to **Drafting...**, and under it "Claude is writing
two emails - each can take up to about two minutes." Usually it is much
quicker: at the rehearsal on 22 December 2026 Claude Sonnet 5.5 took 5.5 and
4.2 seconds, and the two emails cost about one and a half US cents together.
Then two panels appear, **The draft from their manager** and **The Tier 2
draft**, both marked "waits for approval". Under each email you can read who
wrote it, how long it took, its estimated cost, and the warning signs it holds.

*You can say,* while it writes: "Claude gets the company's name, the industry,
the language, the department, the level, the kind of attack and these events.
It gets nothing from a person's record."

*If nothing has come after 30 seconds, or a red line comes instead of the
emails,* stay calm and go to part 4. An email is ready there.

### Step 5. Approve them (2:00)

1. Scroll to **The draft from their manager**. Its words are new each time. It
   is shown as Dana Barakat will receive it, from her manager, Sami Khalil.
   Read the subject and the first paragraph aloud, and the rest silently.
2. Read one of its warning signs aloud: they are in the line that begins "Its
   red flags".
3. Press **Approve this draft** under it.
4. Scroll to **The Tier 2 draft**, read it silently, and press **Approve this
   draft** there too. Do read it: a judge sees it if you press without reading.

*You see* a green line, "Approved.", and the mark "approved" beside each title.

*You can say:* "A person must read and approve every text. Without that,
nothing can be sent."

*If you do not like one of them,* press **Write this one again with Claude**
under it, and approve the new one. Each new text needs a new approval.

### Step 6. Send it (0:25)

1. Scroll down to **Send it to the demo inbox**. It is there once both emails
   are approved.
2. Tick "I confirm this phishing simulation is authorised for these people."
3. Press **Send to 9 people**.

*You see* the page move by itself to two panels side by side: **Demo inbox** at
the left and **Live trace** at the right, with a green mark, "live".

*You can say:* "No real email leaves this PC. Each person has a copy in this
inbox, with their own link."

*If the button is grey,* the tick is missing.

### Step 7. Dana falls for it (2:15)

1. **Dana Barakat** is chosen already: the page says "You stand in for" and her
   name. Press **Open**. The email opens, and **Opened** lights up in the
   trace.
2. Press the button inside the email. Its words are Claude's. A new tab opens,
   with **Sign in to continue**.
3. Now count slowly to twelve, or say your sentences first. A stay on the page
   counts only when it is longer than 10 seconds.
4. In **Work email**, type a made-up address with an @ in it, such as
   dana@northwind.example. Without the @ the browser does not send the form. In
   **Password**, type any made-up word. Never type a real password.
5. Press **Sign in** on that page. It answers "This was a phishing simulation".
   If the browser offers to save the password, say no.
6. Close that tab: press Ctrl + W, once. You are back in the console.

*You see* in the trace, with their times: **Sent**, **Opened**, **Clicked the
link**, how long she looked, **Focused a field** and **Sent the form**. The
large number is 57, and under it stands "57 of at most 57 points". **Typed
without sending** stays grey, and that is right: it counts only when the form
is not sent. If you went to another window while you typed, it lights up with
the words "counted in the sent form", and the number is the same.

*You can say:* "This page is ours, and it runs only on this PC. What I type is
never sent. The form arrives empty."

*If the number is 52,* the page was left before 10 seconds were over. Nothing
is wrong. Say so and go on: 52 x 1.6 = 83.2, and her score in step 9 is about
55, still High.

*If the number is 47,* the browser stopped the page's script. Only the open,
the click and the sent form arrived. You can go on like this: 47 x 1.6 = 75.2,
and her score in step 9 stays just under 50, so she is Moderate and not High.
To put it right, let the browser run the page's script: in Brave, press the
lion beside the address and switch its protection off for this page. Then press
the button in Dana's email again, count to twelve, click once in **Work
email**, type nothing, and close the tab. The number goes up to 57.

*If "This was a phishing simulation" comes at once,* without the sign-in page:
see part 5.

### Step 8. Farah reports it (0:35)

1. At the top of the demo inbox, press **Farah Hamdan**, the second name. The
   third, Farah Nasser, is another person in HR.
2. Do not open her email. Press **Report phishing**.

*You see* "reported" and the time where the button was. In the trace,
**Reported** lights up with the words "without engaging - protective credit",
and her number stays 0.

*You can say:* "Farah does the right thing. She reports the email without
clicking, and that lowers her score."

*If you opened her email by mistake,* report it all the same. Only a click or
more would take the credit away.

### Step 9. Show the calculation (1:40)

1. Scroll down to **The calculation**. It shows Farah, the person you chose
   last.
2. Under **Everyone in the run**, press **Dana Barakat**.

*You see* at the left what each thing Dana did added: 2 + 15 + 5 + 5 + 30 = 57.
At the right stands 57 x 1.6 = 91.2: her depth, the weight of a Tier 3 email,
and the risk of this campaign. Below it are her two scores. On 1 January the
page shows:

| Who | **HRS before the run** | **HRS now** |
|---|---|---|
| Dana Barakat | 16.5, Low | 59.9, High |
| Farah Hamdan | 24.9, Low | 19.9, Low |

The figures move a little with the day, because the made-up history grows
older. In a rehearsal up to 30 December Farah begins at 25 or a little more,
which is Moderate; from 31 December she is Low before and after. If a figure is
off by more than one point, somebody played the two people before and part 7
was not done.

*You can say:* "Her score is half her worst campaign and half the average of
all her campaigns. Claude does not decide this. It is arithmetic, and everyone
here can check it."

### Step 10. Show how a score is calculated (1:00)

1. In the menu, press **How this score is calculated**.
2. Show **The formula**. **The half-life**, **A worked example** and **The
   bands** follow it.
3. Scroll to **Today's weights beside the team's study**.

*You can say:* "This page has the whole formula, with the weights as the
program uses them now. An old mistake counts less, and after 180 days it weighs
half."

### Back to the slides (0:15)

Press Alt + Tab and go on with slide 26. Leave the demo open, because the
judges may want to see something again.

In the discussion, press another page in the menu now and then: 30 minutes
without use end the sign-in here too. If it has ended, press **Sign in again**,
then type your password and a new code. Nothing is lost: press **Simulations**,
then **Open** in the row of your run.

### Step 11. End the run (0:30, if there is time)

1. Press **Simulations**. In the row of your run, press **Open**.
2. The page opens at the inbox. Scroll up to the run's name and press
   **Complete**.
3. The browser asks "Complete this run?". Press OK.

*You see* "It is completed: its links record nothing any more."

*If they ask how to stop an exercise at once:* **Halt**, beside **Complete**,
does it at any moment. It asks first too, and the run is then marked "halted".
Neither can be undone.

### Step 12. Dana's own record (1:30, if there is time)

1. At the top, press **Recompute**. The button says **Recomputing...** for a
   moment.
2. In the menu, press **People**.
3. In the field "Search by name or job title", type "Dana Barakat". Two people
   in the company have this name: press the one whose department is HR. The
   other is a manager in Legal, and her score did not change.
4. Scroll to the end of her details and press **How this score is calculated**.

*You see,* before number 4, her details open at the right, with the new score.
Under **Compromise depth by campaign** your run comes first. Further down,
**How this score adds up** goes through all her campaigns, one by one, to the
same score. After number 4 comes "Dana Barakat's score if nothing more
happens": today, and in 30, 90, 180 and 365 days. It falls with time, to about
24, Low, after a year.

*If the score is still the old one,* close her details, press **Recompute**
again and open her once more.

### If they want to see more

- *Someone who changes their mind.* It needs a run that is still running. In
  the demo inbox choose Noor Younes, open her email, press its button, close
  the new tab and press **Report phishing**. Her points are multiplied by 0.4,
  and the trace calls it "partial credit". Her score goes from 7.2 to about 18
  with the click, and with the report down to about 9.
- *A small mistake.* Make another run with **Tier 1 - generic** and **Link
  only**. Its link has no form: it shows "This was a phishing simulation" at
  once, so nothing more than the open and the click is recorded. The score of
  the person who clicks may even go down. Part 8 says why.

## 4. If Claude does not write the emails

Everything but Claude works without the internet: the inbox, the landing page,
the trace, the calculation and the scores all run on this PC.

Give Claude 30 seconds, not more. The program itself gives up a call without an
answer only after two and a half minutes. The quickest way on is the run you
prepared in part 1, number 5:

1. At the top of the page, press **Back to the runs**. You can do that while
   Claude is still writing. In the row of "Kept drafts", press **Open**.
2. Both emails are there, written by Claude and approved. Read one aloud and go
   on with step 6. The scores will be those of step 9: a run's age counts from
   the moment it is sent.

*You can say:* "I have no new email from Claude right now, so I show one it
wrote earlier. Everything after this point is live."

This sentence is true whether Claude was slow, could not be reached or declined
to write. If they ask which, read them the red line: it says why.

If that run was sent already, take other emails into the new run:

1. Press **Draft with Claude** once, even if you know that there is no
   internet. Only after Claude has failed does the page offer other emails.
2. A red line says why, for example "Claude could not be reached - check this
   PC's internet connection."
3. Choose one of these:
   - Claude's earlier emails. Press **Use this kept draft**, beside "or one
     approved for an earlier run". That brings one of the two emails. Press it
     once more: that brings the other. Between the two presses the page also
     shows **Draft the missing email with Claude**. Leave it: it asks Claude
     again. If only one of the two emails is missing, one press brings it. They
     are offered only for a run with the same tier and the same attack vector:
     Tier 3, Credential harvest.
   - Two fixed texts. Press **Use the simulated draft** once. The page marks
     both "Simulated - not written by Claude". Say so to the judges.
4. Go on with step 5. These emails too need your approval.

After three failures in a row the program calls Claude no more for five
minutes. The other emails are still offered.

## 5. If something else goes wrong

| What you see | What to do |
|---|---|
| "The demo did not start", in the first black window | Read the last lines of the window it names. Close both windows and double-click `Start-Demo.bat` again |
| "Could not check the server" | The demo is still starting. Wait ten seconds and press **Try again** |
| The page does not load at all, or one of the two black windows is gone | Close the other one too. Double-click `Start-Demo.bat` again and go on with slide 26 while it starts. Nothing is lost: the run goes on where it was. You may have to sign in again |
| "Signed out after inactivity" | Press **Sign in again**: your password, then a new code |
| "Type your code to go on" | Type the code from your authenticator app and press **Go on** |
| You closed the console with the other tab | Open `http://localhost:5173` again: you are still signed in. Press **Simulations**, then **Open** in the row of your run |
| "No new run yet: the super administrator has not allowed this organisation" | Press **AI provider**, tick Northwind Trading Co., type your code and press **Save**. Go back to **Simulations** |
| HR is grey: "too many for a run" | Press **AI provider**, set **People in a run** to 10 and press **Save**. Go back to **Simulations** and press **+ New run** |
| "No Claude key is set" | Go on with part 4: it needs no key. Afterwards save a key on **AI provider** |
| "Today's drafts are used up", or the daily dollar cap | On **AI provider**, raise **Drafts a day** or **Dollars a day** and press **Save**. Or go on with part 4 |
| The trace says "not up to date" | Wait: while the run is running, it is asked again by itself. If there is a **Try again** beside it, press it. If it stays, look whether the two black windows are still open |
| Two companies called Northwind Trading Co., each with the day it was created | Somebody pressed **Load sample data**. The demo's is the older one: open that one, and tick only that one |
| "This was a phishing simulation" comes at once, without the sign-in page | Look at three things. The run must be marked "running". Its attack vector must be Credential harvest: a Link only run has no form. The console's address must begin with `http://localhost:5173` |
| You reloaded the page, or the run is gone from the screen | Nothing is lost. Press **Simulations**, then **Open** in the row of your run |
| The email's button is below the edge of the screen | Scroll down a little, or make the browser fill the screen (F11) |

## 6. What never to do on the day

- Do not start `Start-PhishAwareness.bat`: that is the real installation, with
  its own data. While the demo runs it finds the ports taken and starts
  nothing; started first, it keeps the demo from starting. Do not start
  anything else that uses ports 8000 and 5173 either.
- Do not install or update anything: no `setup.bat`, no `npm ci`, no `pip`, no
  `git` command, no Windows update. Do not change a file in the folder.
- Do not let a coding assistant or a scheduled job run on this PC.
- Do not open the demo at 127.0.0.1. The landing page lives there. A browser
  that is signed in there gets the "This was a phishing simulation" page, and
  nothing is recorded.
- Do not run `Reset-Demo.bat` or `Keep-Demo.bat` in the middle. Both refuse
  while the demo runs, and a reset takes away what you did since the copy.
- Do not change the scoring model (**Manage**, **Settings**, **Scoring
  model**). It moves everybody's score at the next Recompute.
- Do not press **Remove the key** on the AI provider page.
- Do not press **Load sample data** on the Organisations page: it makes a
  second company with the same name.
- Do not open `http://localhost:8000/docs`: it loads a script from the internet
  beside your signed-in console.
- Do not open `http://localhost:8000/dev/outbox` in front of others: it holds
  links that give access to accounts.
- Do not type a real password into the landing page, or anything you would not
  show.

## 7. Put the demo back as it was (about 5 minutes)

Do this after each rehearsal, never during the session.

1. Close the demo's two windows.
2. Double-click `Reset-Demo.bat`. It says "[OK] The kept copy (taken", the
   date, and "was put back". The database it replaces is set aside, not
   deleted.
3. Start the demo and sign in again (part 2).
4. Press **Simulations**. Your rehearsals are gone from the list. "Kept drafts"
   is there, and its row says "not sent".

*If it says* "There is no kept copy to put back", part 1, number 6 was not
done.

*If it says* "Something answers on port", the demo is still running: close its
two windows first.

*If "Kept drafts" was sent already,* the copy was taken too late. Do numbers 5
and 6 of part 1 again.

## 8. If they ask

The talk's sheet has sixteen short answers with the file where each is written.
These say a little more.

- *Does Claude see the employees?* No. It gets no name, address, job title or
  score of anybody. `SECURITY.md`, section 5, lists what it gets.
- *Is a password stored?* No. The fields of the landing page have no name, so
  the form is sent empty. The program learns only that a field was chosen, that
  something was typed, that the form was sent, and how long the page was shown.
- *Can this reach a real person?* Not a run like this one. It takes at most 10
  people, all with addresses on domains that exist for examples only. No email
  is sent, and the link works on this PC only. The demo also leaves out the
  GoPhish and directory settings of the real installation, even when they are
  in its `backend\.env`.
- *Can we open it on our phone?* No, because the link works on this PC only.
- *What if Claude writes something harmful?* The program looks for web
  addresses, email addresses and phone numbers in every draft and takes them
  out. The one link is ours. And a person must read and approve the text before
  it can be sent.
- *What does it cost?* The estimate is under each draft. The program stops at a
  daily limit in dollars, set on the AI provider page.
- *Does the AI decide the score?* No. Claude writes the email and nothing else.
  The score is the formula on the page **How this score is calculated**.
- *Why did a click lower a score?* The score is made of two halves: the
  person's worst campaign, and the average of all their campaigns. One click on
  an easy email is a small mistake. When it is milder than what the person did
  before, it pulls the average down, and the worst campaign stays what it was.
  In our own run of 22 December 2026 a click took one person from 25.3 to 24.9.
  The page says it too, under the calculation: "a mild one can lower it". For
  the same reason Dana is at 59.9 and not at 91.2: that one email is her worst
  campaign, and the average of all five is about 29.
- *Who may do this in a company?* The super administrator, the organisation's
  administrator and its operators. Someone who may only see one department
  never sees a run's drafts or inbox.

## 9. When it is all over

1. Press **Sign out** and close the demo's two windows.
2. When you no longer need the demo, revoke its Claude key in the Claude
   Console. Only this makes the key useless in every copy.
3. Then delete the `demo` folder. It holds your password (as a hash), your
   two-step secret and the key (encrypted), and so does every copy in it. Never
   share it.

The administrators' guide says more about the two pages used here:
`docs/Administration.md`, "AI provider: Claude for the local runs" and
"Simulations: local runs".
