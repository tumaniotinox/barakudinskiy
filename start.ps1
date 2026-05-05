$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$pythonExe = Join-Path $PSScriptRoot ".python\python.exe"
if (-not (Test-Path $pythonExe)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $pythonExe = "py"
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $pythonExe = "python"
    } else {
        Write-Host "Python не найден. Поставь Python 3.11+ с https://python.org" -ForegroundColor Red
        exit 1
    }
}

if (-not (Test-Path ".env")) {
    Write-Host "Файл .env отсутствует. Скопируй .env.example в .env и заполни." -ForegroundColor Red
    exit 1
}

$sessionName = (Select-String -Path .env -Pattern '^SESSION_NAME=(.+)$' | ForEach-Object { $_.Matches[0].Groups[1].Value }) | Select-Object -First 1
if (-not $sessionName) { $sessionName = "user" }
$sessionFile = "sessions\$sessionName.session"

if (-not (Test-Path $sessionFile)) {
    Write-Host "Telethon ещё не авторизован. Выполни:" -ForegroundColor Yellow
    Write-Host "  $pythonExe authorize.py request" -ForegroundColor Yellow
    Write-Host "  $pythonExe authorize.py code <код-из-Telegram>" -ForegroundColor Yellow
    exit 1
}

& $pythonExe main.py
