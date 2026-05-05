# Один раз: вход в Telethon (потребуется ввести код из Telegram).
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
& ".\.python\python.exe" login.py
