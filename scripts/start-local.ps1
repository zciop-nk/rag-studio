# 설치 후 재실행. 현재 PowerShell의 클라우드 환경 변수/DB를 변경하지 않는다.
param([switch]$NoBrowser, [int]$Port = 8765)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path "frontend\dist\index.html")) {
    throw "먼저 scripts\setup.ps1을 실행해 화면을 빌드하세요."
}
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "먼저 scripts\setup.ps1을 실행하세요."
}
$argsLocal = @("-m", "rag_studio.cli", "--local", "--port", "$Port")
if ($NoBrowser) { $argsLocal += "--no-browser" }
& ".venv\Scripts\python.exe" @argsLocal
if ($LASTEXITCODE -ne 0) { throw "RAG Studio 실행 실패 ($LASTEXITCODE)" }
