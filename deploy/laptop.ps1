# Kairo pe laptop (Windows), ca sa-l incerci inainte de Pi.
# Pornire: dublu-click pe deploy\laptop.bat   (sau: powershell -ExecutionPolicy Bypass -File deploy\laptop.ps1)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Get-Command py -ErrorAction SilentlyContinue) -and -not (Get-Command python -ErrorAction SilentlyContinue)) {
  Write-Host "Instaleaza Python (3.10 sau mai nou) de pe python.org (bifeaza 'Add python.exe to PATH'), apoi porneste din nou." -ForegroundColor Yellow
  Read-Host "Enter ca sa inchizi"; exit 1
}
$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
$ver = & $py -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]"3.10") {
  Write-Host "Ai Python $ver; trebuie 3.10 sau mai nou (python.org)." -ForegroundColor Yellow
  Read-Host "Enter ca sa inchizi"; exit 1
}
Write-Host "-> folosesc Python $ver"

if (-not (Test-Path ".venv")) {
  Write-Host "-> pregatesc Python (prima data dureaza 1-2 minute)"
  & $py -m venv .venv
}
& .venv\Scripts\python.exe -m pip install -q --upgrade pip
& .venv\Scripts\python.exe -m pip install -q -e ".[dev]"

if (-not (Test-Path ".env")) {
  $key = Read-Host "Cheia GEMINI_API_KEY (din aistudio.google.com)"
  $token = Read-Host "Tokenul Claude (din 'claude setup-token'; Enter ca sa sari)"
$envText = @"
HOST=127.0.0.1
WEB_PIN=0000
JOURNAL_PIN=0000
DATA_DIR=./data
GEMINI_API_KEY=$key
CLAUDE_CODE_OAUTH_TOKEN=$token
"@
  [IO.File]::WriteAllText((Join-Path (Get-Location) ".env"), $envText, (New-Object Text.UTF8Encoding $false))
  Write-Host "-> am scris .env (PIN 0000; il schimbi in .env)"
}

# Fara tokenul Claude, Kairo are doar vocea Gemini: nu gandeste, nu organizeaza, nu-si poate schimba codul.
$envFile = Join-Path (Get-Location) ".env"
# (fara ancora ^: un BOM la inceputul fisierului nu trebuie sa ascunda un token care exista deja)
if (-not (Select-String -Path $envFile -Pattern '(CLAUDE_CODE_OAUTH_TOKEN|ANTHROPIC_API_KEY)\s*=\s*["'']?[A-Za-z0-9]' -Quiet)) {
  Write-Host ""
  Write-Host "Kairo nu are inca tokenul Claude (creierul). Fara el doar vocea raspunde, fara sa gandeasca." -ForegroundColor Yellow
  $ans = Read-Host "Il conectez acum? Se deschide browserul, te loghezi cu contul Claude, apoi lipesti tokenul aici (D/n)"
  if ($ans -ne "n") {
    $cli = & .venv\Scripts\python.exe -c "from app.modules.dev import claude_cli; print(claude_cli())"
    & $cli setup-token
    $tok = Read-Host "Lipeste tokenul afisat mai sus (incepe cu sk-ant-oat)"
    if ($tok.Trim()) {
      $lines = @(Get-Content $envFile | Where-Object { $_ -notmatch '^\s*CLAUDE_CODE_OAUTH_TOKEN\s*=' })
      $lines += "CLAUDE_CODE_OAUTH_TOKEN=$($tok.Trim())"
      [IO.File]::WriteAllLines($envFile, $lines, (New-Object Text.UTF8Encoding $false))
      Write-Host "-> am salvat tokenul in .env"
    }
  }
}

# Site-ul se reconstruieste cand lipseste sau cand sursele sunt mai noi decat ultimul build (dupa git pull).
if (Get-Command npm -ErrorAction SilentlyContinue) {
  $built = Get-Item "web\dist\index.html" -ErrorAction SilentlyContinue
  $stale = $true
  if ($built) {
    $src = @(Get-ChildItem "web\src", "web\public" -Recurse -File) + @(Get-Item "web\index.html", "web\package.json", "web\vite.config.*")
    $newest = ($src | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime
    $stale = $newest -gt $built.LastWriteTime
  }
  if ($stale) {
    Write-Host "-> construiesc site-ul (1-2 minute)"
    Push-Location web
    npm ci --silent
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm ci a esuat" }
    npm run build --silent
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "build-ul site-ului a esuat" }
    Pop-Location
  } else {
    Write-Host "-> site-ul e la zi"
  }
} else {
  Write-Host "Nu ai Node.js: merge doar pagina de voce. Instaleaza Node de pe nodejs.org pentru site-ul complet." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Kairo porneste. Se deschide singur: http://localhost:8420" -ForegroundColor Green
Write-Host "Ca sa-l opresti: inchide fereastra asta (sau Ctrl+C)."
Start-Job { Start-Sleep 4; Start-Process "http://localhost:8420/" } | Out-Null
& .venv\Scripts\python.exe -m app.diag
Write-Host ""
& .venv\Scripts\python.exe -m app.run
