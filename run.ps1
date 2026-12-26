# Local development: starts the budget app on port 8080 and reloads when files change.
# Needs two settings for this session: BUDGET_PASSWORD (first login password) and BUDGET_SECRET (any long random text).
# Example:  $env:BUDGET_PASSWORD = "choose-a-password"; $env:BUDGET_SECRET = "a-long-random-string"; .\run.ps1
# Stop with Ctrl+C.
if (-not $env:BUDGET_PASSWORD -or -not $env:BUDGET_SECRET) {
    Write-Error 'Set $env:BUDGET_PASSWORD and $env:BUDGET_SECRET first (see the example in run.ps1).'
    exit 1
}
Set-Location $PSScriptRoot
python -m uvicorn main:app --host 127.0.0.1 --port 8080 --reload
