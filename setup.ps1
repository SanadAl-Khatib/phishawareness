<#
  PhishAwareness - one-click environment setup (Windows)

  Run it by double-clicking setup.bat (which requests admin and calls this).
  It will:
    1. Install Python 3.12 and Node.js LTS if missing (via winget)
    2. Download GoPhish (optional delivery tool) next to the project
    3. Create the Python virtualenv and install backend + portal dependencies
    4. Install the frontend (npm) dependencies

  The app runs on SQLite by default, so NO database install is required.
  Docker / PostgreSQL are optional and intentionally NOT auto-installed
  (Docker Desktop needs WSL2 + a reboot). See the note at the end.
#>
$ErrorActionPreference = 'Stop'
$Root   = $PSScriptRoot                 # ...\phishawareness
$Parent = Split-Path -Parent $Root      # ...\Capstone code and apps
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Test-Cmd($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }
function Update-Path {
    $m = [Environment]::GetEnvironmentVariable('Path','Machine')
    $u = [Environment]::GetEnvironmentVariable('Path','User')
    $env:Path = "$m;$u"
}
function Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
# PowerShell goes on after a program that failed: its exit code is asked after each install.
# Enter is waited for, because the window closes with this script.
function Stop-Setup($msg) { Write-Host "[ERROR] $msg" -ForegroundColor Red; Read-Host "Press Enter to exit"; exit 1 }
function Has-Py312 {
    try { & py -3.12 --version 1>$null 2>$null; return ($LASTEXITCODE -eq 0) } catch { return $false }
}

Write-Host "PhishAwareness setup" -ForegroundColor White
Write-Host "Project: $Root" -ForegroundColor DarkGray

# ---------------------------------------------------------- Python 3.12
Step "Python 3.12"
if (Has-Py312) {
    Write-Host "Already installed." -ForegroundColor Green
} else {
    Write-Host "Installing Python 3.12 via winget..." -ForegroundColor Yellow
    winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
    Update-Path
}
if (-not (Has-Py312)) {
    Write-Host "Python 3.12 is still not available. Install it from https://www.python.org/downloads/ and re-run." -ForegroundColor Red
    Read-Host "Press Enter to exit"; exit 1
}

# ---------------------------------------------------------- Node.js
Step "Node.js (LTS)"
if (Test-Cmd node) {
    Write-Host "Already installed ($(node --version))." -ForegroundColor Green
} else {
    Write-Host "Installing Node.js LTS via winget..." -ForegroundColor Yellow
    winget install --id OpenJS.NodeJS.LTS -e --source winget --accept-package-agreements --accept-source-agreements
    Update-Path
}

# ---------------------------------------------------------- GoPhish (optional)
Step "GoPhish (optional delivery tool)"
$existing = Get-ChildItem -LiteralPath $Parent -Directory -Filter 'gophish*' -ErrorAction SilentlyContinue |
    Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'gophish.exe') } | Select-Object -First 1
if ($existing) {
    Write-Host "Already present: $($existing.Name)" -ForegroundColor Green
} else {
    $ver  = 'v0.12.1'
    # The SHA-256 GoPhish publishes for this version's file: the table at the foot of its release notes,
    # https://github.com/gophish/gophish/releases/tag/v0.12.1 (33,689,015 bytes; read on 22 Dec 2026).
    # Another version has another one: change both. '' = the file is not checked, and that is said.
    $sha256 = 'e6936b8a472c730dcb0da64024d82341806869af666fad10f8639e7f85b1b7e6'
    $name = "gophish-$ver-windows-64bit"
    $url  = "https://github.com/gophish/gophish/releases/download/$ver/$name.zip"
    $dest = Join-Path $Parent $name
    # Fetched and unpacked in a folder of its own, which goes in the end whatever happens. GoPhish's
    # name is given last: a setup that was stopped or failed leaves nothing that looks like it.
    $tmp  = Join-Path $Parent "setup-of-$name"
    $zip  = Join-Path $tmp "$name.zip"
    try {
        if (Test-Path -LiteralPath $dest) {
            if (Get-ChildItem -LiteralPath $dest -Force | Select-Object -First 1) {
                throw "the folder $dest has no gophish.exe in it - delete it, then run setup again"
            }
            Remove-Item -LiteralPath $dest -Force          # empty: an earlier setup stopped there
        }
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
        New-Item -ItemType Directory -Path $tmp | Out-Null
        Write-Host "Downloading $name ..." -ForegroundColor Yellow
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
        if ($sha256) {
            $came = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLower()
            if ($came -ne $sha256) {
                throw "what arrived is not the file GoPhish published: its SHA-256 is $came, not $sha256. " +
                      "It was removed and nothing was unpacked. (If you set another version in setup.ps1, " +
                      "set that version's SHA-256 beside it.)"
            }
        } else {
            Write-Host "The download was not checked: setup.ps1 has no SHA-256 for GoPhish $ver." -ForegroundColor Yellow
        }
        Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $tmp 'unpacked')
        for ($try = 1; ; $try++) {                         # a virus scanner may still have a new file open
            try { Move-Item -LiteralPath (Join-Path $tmp 'unpacked') -Destination $dest; break }
            catch { if ($try -ge 10) { throw }; Start-Sleep -Seconds 1 }
        }
        Write-Host "GoPhish ready: $dest" -ForegroundColor Green
    } catch {
        Write-Host "GoPhish download skipped (optional - the app runs without it): $($_.Exception.Message)" -ForegroundColor DarkYellow
    } finally {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------- Backend + portal deps
Step "Backend + portal Python dependencies"
Set-Location (Join-Path $Root 'backend')
$vpy = '.\.venv\Scripts\python.exe'
# Whole: on Python 3.12, and with pip's list of its own files (RECORD). That is written last, and
# python.exe first: a setup or a start that was stopped in between leaves the one without the other.
$Whole = $false
if (Test-Path $vpy) {
    try {
        & $vpy -c "import sys, importlib.metadata as m; sys.exit(sys.version_info[:2] != (3, 12) or not any(d.read_text('RECORD') for d in m.distributions(name='pip')))"
        $Whole = ($LASTEXITCODE -eq 0)
    } catch { }
}
if (-not $Whole) {
    Write-Host "Creating virtual environment (.venv)..." -ForegroundColor Yellow
    & py -3.12 -m venv --clear .venv
    if ($LASTEXITCODE -ne 0) { Stop-Setup "The virtual environment was not made - read the lines above, then run setup again." }
}
# hash-checked installs from the locks (audit M11); no unpinned pip upgrade
$PipFailed = "The Python packages were not all installed - read the lines above, then run setup again."
& $vpy -m pip install --require-hashes -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { Stop-Setup $PipFailed }
& $vpy -m pip install --require-hashes -r ..\portal\requirements.txt
if ($LASTEXITCODE -ne 0) { Stop-Setup $PipFailed }
Write-Host "Python dependencies installed." -ForegroundColor Green

# ---------------------------------------------------------- This install's own keys
# Both apps run in development mode here: without keys of their own they would
# use the ones published in the source code (audit N8). backend\.env and
# portal\.env are written once; running this again is safe and never prints a key.
Step "This install's own keys (backend\.env, portal\.env)"
# Elevated as ANOTHER account (a standard user typing an administrator's password at
# the UAC prompt)? Keys made now would be readable by that administrator only - the
# launcher makes them instead, as the signed-in user.
# Nobody at the console (a Remote Desktop session) or Windows cannot say who is: the
# launcher makes them too - an elevated run could limit an existing .env to the administrator.
$RunAs = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$SignedIn = $null
try { $SignedIn = (Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).UserName } catch { }
if (-not $SignedIn) {
    Write-Host "Windows did not say who is signed in - Start-PhishAwareness.bat makes the keys on its first run." -ForegroundColor Yellow
    $KeysOk = $true
} elseif ($SignedIn -ne $RunAs) {
    Write-Host "Running as $RunAs, not $SignedIn - Start-PhishAwareness.bat makes the keys on its first run." -ForegroundColor Yellow
    $KeysOk = $true
} else {
    & $vpy scripts\make_local_secrets.py
    $KeysOk = ($LASTEXITCODE -eq 0)
}
if ($KeysOk) {
    Write-Host "Back up backend\.env and portal\.env WITH the databases - without them the secrets stored there cannot be read." -ForegroundColor DarkGray
} else {
    Write-Host "The keys are not all in place - read the lines above, then run setup again." -ForegroundColor Red
}

# ---------------------------------------------------------- Frontend deps
Step "Frontend dependencies (npm)"
Set-Location (Join-Path $Root 'frontend')
if (Test-Cmd npm) {
    npm ci
    if ($LASTEXITCODE -ne 0) { Stop-Setup "The console's packages were not installed - read the lines above, then run setup again." }
    Write-Host "Frontend dependencies installed." -ForegroundColor Green
} else {
    Write-Host "npm not on PATH in this window. Open a NEW terminal and run 'npm ci' inside frontend\ ." -ForegroundColor DarkYellow
}

Set-Location $Root
Write-Host "`n=====================================================" -ForegroundColor Cyan
Write-Host " Setup complete." -ForegroundColor Green
if (-not $KeysOk) {
    Write-Host " BUT this install's own keys are not all in place (see above) - Start-PhishAwareness.bat will retry and stop until they are." -ForegroundColor Red
}
Write-Host " Launch everything: double-click  Start-PhishAwareness.bat" -ForegroundColor White
Write-Host "   API :8000   Console :5173   Portal :8100" -ForegroundColor DarkGray
Write-Host " Database: SQLite, created automatically - no DB install needed." -ForegroundColor DarkGray
Write-Host " (Optional) Postgres instead of SQLite: copy .env.example to .env, fill in its secrets, then: docker compose up --build" -ForegroundColor DarkGray
Write-Host "=====================================================" -ForegroundColor Cyan

# The portal's background automation authenticates with a scoped service
# token that an admin generates in the console - it is deliberately no longer
# wired by the portal admin login (that used to store an operator password).
# Setup cannot mint it here: it needs a running API and a tenant, and neither
# exists until the operator seeds or creates one. So flag the step instead.
Write-Host "`n One more step for the Awareness Portal's automation:" -ForegroundColor Yellow
Write-Host "   1. Console (:5173)  -> Manage -> Integration" -ForegroundColor White
Write-Host "   2. 'Awareness & Remediation Portal' -> Generate the service token (type your authenticator app's code)" -ForegroundColor White
Write-Host "   3. Portal (:8100)   -> Administrator -> Settings -> paste it in" -ForegroundColor White
Write-Host " Training and the console work without this; only the portal's" -ForegroundColor DarkGray
Write-Host " background sync (risk floors, in-person marks) needs it." -ForegroundColor DarkGray
Write-Host " Details: docs\PORTAL_GUIDE.md section 7." -ForegroundColor DarkGray
Read-Host "`nPress Enter to close"
