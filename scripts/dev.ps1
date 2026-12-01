# 개발 모드: 백엔드(8765) + Vite(5173) 동시 실행. 데이터는 ./runtime.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:RAG_STUDIO_DEV = "1"

uv sync
Push-Location frontend; pnpm install; Pop-Location

$backend = Start-Process -PassThru -NoNewWindow uv -ArgumentList "run", "rag-studio", "--no-browser"
try {
    Push-Location frontend
    pnpm dev
} finally {
    Pop-Location
    if ($backend -and -not $backend.HasExited) { Stop-Process -Id $backend.Id }
}
