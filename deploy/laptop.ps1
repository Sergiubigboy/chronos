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
& .venv\Scripts\python.exe -m pip install -q -e .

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

if ((Get-Command npm -ErrorAction SilentlyContinue) -and -not (Test-Path "web\dist\index.html")) {
  Write-Host "-> construiesc site-ul"
  Push-Location web; npm ci --silent; npm run build --silent; Pop-Location
}

Write-Host ""
Write-Host "Kairo porneste. Pagina de voce se deschide singura: http://localhost:8420/voce" -ForegroundColor Green
Write-Host "Ca sa-l opresti: inchide fereastra asta (sau Ctrl+C)."
Start-Job { Start-Sleep 4; Start-Process "http://localhost:8420/voce" } | Out-Null
& .venv\Scripts\python.exe -m app.main
