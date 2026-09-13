============================================================
 PhishAwareness - How to Run  (Quick Start)
============================================================

WHAT THIS IS
  The measurement layer of a phishing-awareness programme. It scores the
  results of simulated ("practice") phishing tests into per-employee Human
  Risk Scores and dashboards. GoPhish - in the folder next to this one -
  is the separate tool that actually sends the practice emails.

------------------------------------------------------------
ONE-TIME SETUP  (install these once, then never again)
------------------------------------------------------------
  1) Python 3.12
     https://www.python.org/downloads/release/python-31210/
     IMPORTANT: during install, TICK "Add python.exe to PATH".

  2) Node.js (LTS version)
     https://nodejs.org
     (needed to build the web interface)

------------------------------------------------------------
TO RUN THE APP  (the easy way - one double-click)
------------------------------------------------------------
  1) Double-click:   Start-PhishAwareness.bat   (in THIS folder)

  2) The FIRST run takes ~1-2 minutes while it sets itself up.
     Later runs start in a few seconds.

  3) Your browser opens automatically to:   http://localhost:5173

  4) On the login page, click "Create demo organization".
     It creates sample data and shows you a one-click admin login.
     Sign in as the admin to see everything.

  Three small windows will open (API, Web, GoPhish). Leave them open
  while you use the app.

------------------------------------------------------------
TO STOP
------------------------------------------------------------
  Close the three windows that opened
  (PhishAwareness API, PhishAwareness Web, GoPhish).

------------------------------------------------------------
WHERE ALL THE DOCUMENTS ARE
------------------------------------------------------------
  Open this one file and click through everything:

     docs\00_START_HERE.html

  It links to: the Executive Summary, the technical Report, the Slide
  Deck, the A-Z visual Walkthrough, the lure-tier reference, and the
  diagrams.

------------------------------------------------------------
IF SOMETHING GOES WRONG
------------------------------------------------------------
  * "Python 3.12 not found"
        -> Install Python 3.12 (see setup above) and run the .bat again.

  * Browser can't connect / blank page
        -> Wait a few more seconds for the "PhishAwareness Web" window to
           say it is ready, then refresh  http://localhost:5173

  * "This site can't be reached" on port 8000
        -> Port 8000 is the API (it returns raw data), not the app.
           Use  http://localhost:5173  for the app.

  * The GoPhish window shows an error
        -> That is OK. The app still works. GoPhish is only needed when
           you run a real practice campaign.

------------------------------------------------------------
BACKUP
------------------------------------------------------------
  A full zipped backup of the whole project is one folder up:
     ..\phishawareness_full.zip
============================================================
