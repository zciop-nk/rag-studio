# RAG Studio 로컬 설치·실행 (Windows). 명령 1회: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# 필요: uv (https://docs.astral.sh/uv/), Node LTS. pnpm이 없으면 npm으로 설치한다.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Error "uv가 없어요. https://docs.astral.sh/uv/ 에서 설치한 뒤 다시 실행하세요."
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Error "Node.js가 없어요. https://nodejs.org 에서 LTS를 설치한 뒤 다시 실행하세요."
}
if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
    npm install -g pnpm@9
}

uv sync --locked
Push-Location frontend
pnpm install --frozen-lockfile
pnpm build
Pop-Location

uv run rag-studio
