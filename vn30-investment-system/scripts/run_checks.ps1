param([switch]$Online, [switch]$E2E)
# Offline gate for every stage: pytest, ruff, OpenAPI contract, dashboard build (API type
# drift, UI text rules, NOTICE, tsc, vite), mutation test of the point-in-time guards.
# -E2E adds Playwright (needs the research server on 127.0.0.1:8000: CHAY_UNG_DUNG.cmd).
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$sharedVenv = Join-Path $env:USERPROFILE '.venv'
$activation = Join-Path $sharedVenv 'Scripts\Activate.ps1'
if (-not (Test-Path -LiteralPath $activation)) {
    throw 'Khong tim thay moi truong dung chung. Chay scripts\setup.ps1 truoc.'
}
Set-Location -LiteralPath $projectRoot
& $activation
$env:PYTHONUTF8 = '1'
$env:VNSTOCK_DISABLE_AGENT_SETUP = '1'
$env:VNSTOCK_AGENT_TARGETS = 'none'
function Step($label, [scriptblock]$block) {
    Write-Host "== $label"
    & $block
    if ($LASTEXITCODE -ne 0) { Write-Host "THAT BAI: $label"; exit $LASTEXITCODE }
}
Step 'pytest' { python -m pytest -q }
Step 'ruff check' { python -m ruff check backend scripts }
Step 'ruff format' { python -m ruff format --check backend scripts }
Step 'OpenAPI contract' { python -m scripts.export_openapi }
Step 'init db' { python -m scripts.init_db }
Push-Location frontend
Step 'frontend build (check:api, check:text, notice, tsc, vite)' { npm run build }
if ($E2E) { Step 'Playwright E2E' { npx playwright test } }
Pop-Location
Step 'mutation test (point-in-time guards)' { python -m scripts.mutation_pit }
if ($Online) {
    python -m scripts.data_source_check
    exit $LASTEXITCODE
}
Write-Host 'Hoan tat kiem thu offline. -E2E: Playwright; -Online: kiem tra nguon truc tiep.'
