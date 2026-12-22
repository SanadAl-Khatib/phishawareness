# Build a clean submission archive from git.
#
# Zipping the project folder directly produces a ~111 MB archive: it sweeps up
# backend\.venv, frontend\node_modules, .git, frontend\dist, __pycache__ and
# the local SQLite databases. All of that is correctly gitignored, so the fix
# is to export what git actually tracks instead of what happens to be on disk.
#
#   .\make-submission.ps1              -> phishawareness-submission-<sha>.zip
#   .\make-submission.ps1 -Ref v1.0    -> export a tag/branch instead of HEAD
#
# One list, below, names the few tracked files that stay out of the archive.

param(
    [string]$Ref = 'HEAD',
    [string]$OutDir = '..'
)

# Left out of the archive, and kept in the project: the presenter's own page for the
# judges' day, which is nobody else's to follow, and the two tests that read it - they
# would fail without it. (The user's decision of 22 December 2026.) No other file may
# name one of these: frontend/src/SubmissionArchive.test.js reads this list and holds it.
$LeftOut = @(
    'docs/DEMO_RUN_GUIDE.md'
    'backend/app/tests/test_demo_run_guide.py'
    'frontend/src/DemoRunGuide.test.js'
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path '.git')) {
    Write-Host "Not a git repository - run this from the project root." -ForegroundColor Red
    exit 1
}

# Uncommitted work would silently be left OUT of the archive, since git archive
# exports the committed tree. Better to say so than to ship a stale zip.
$dirty = git status --porcelain
if ($dirty) {
    Write-Host "Working tree has uncommitted changes:" -ForegroundColor Yellow
    $dirty | ForEach-Object { Write-Host "   $_" -ForegroundColor DarkYellow }
    Write-Host "git archive exports the COMMITTED tree, so these will not be included." -ForegroundColor Yellow
    $answer = Read-Host "Continue anyway? (y/N)"
    if ($answer -notmatch '^[Yy]') { exit 1 }
}

$sha = (git rev-parse --short $Ref).Trim()
$out = Join-Path $OutDir "phishawareness-submission-$sha.zip"

$pathspecs = @('.') + @($LeftOut | ForEach-Object { ":(exclude)$_" })
git archive --format=zip --output=$out $Ref '--' $pathspecs
if ($LASTEXITCODE -ne 0) { Write-Host "git archive failed." -ForegroundColor Red; exit 1 }

$resolved = (Resolve-Path $out).Path
$sizeMb = [math]::Round((Get-Item $resolved).Length / 1MB, 2)
# what the archive itself holds, not what git tracks
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead($resolved)
try { $files = @($zip.Entries | Where-Object { -not $_.FullName.EndsWith('/') }).Count } finally { $zip.Dispose() }
$missing = @(git ls-tree -r --name-only $Ref $LeftOut)      # those of the list that $Ref has

Write-Host ""
Write-Host "Submission archive written." -ForegroundColor Green
Write-Host "   $resolved" -ForegroundColor White
Write-Host "   $files files in it, $sizeMb MB, from $Ref ($sha)" -ForegroundColor DarkGray
if ($missing) {
    Write-Host "   Left out, by this script's own list (they stay in the project):" -ForegroundColor DarkGray
    $missing | ForEach-Object { Write-Host "      $_" -ForegroundColor DarkGray }
}
