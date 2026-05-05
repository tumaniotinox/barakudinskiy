# Запуск бота на Windows.
# Использует локально установленный portable Python из .python\

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$pythonExe = Join-Path $PSScriptRoot ".python\python.exe"
if (-not (Test-Path $pythonExe)) {
    Write-Host "Python не найден в .python\. Установи Python 3.11+ или используй setup.ps1." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path ".env")) {
    Write-Host "Файл .env отсутствует. Скопируй .env.example в .env и заполни." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path "sessions\user.session")) {
    Write-Host "Сначала выполни вход в Telethon (один раз):" -ForegroundColor Yellow
    Write-Host "    .\.python\python.exe login.py" -ForegroundColor Yellow
    exit 1
}

& $pythonExe main.py
