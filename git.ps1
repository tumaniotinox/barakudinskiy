# Запуск git из portable-git в этом проекте (если в PATH нет git).
$ErrorActionPreference = "Stop"
$env:PATH = "$PSScriptRoot\.git-portable\bin;$PSScriptRoot\.git-portable\cmd;" + $env:PATH
Set-Location $PSScriptRoot
& git @args
