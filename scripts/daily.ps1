# Daily job-agent run. Usage: powershell -ExecutionPolicy Bypass -File scripts\daily.ps1 -Name <name>
# 1) Python pipeline: career-ops scan, Apify, posting text, Excel tracker, daily message (free, no AI).
# 2) Optional: AI helpers through your assistant, e.g. -Assistant 'claude -p "/job-agent run {0}"'.
#    Leave empty to run only the pipeline and let your assistant do the AI part later.
param(
    [Parameter(Mandatory = $true)][string]$Name,
    [string]$Assistant = "",
    [switch]$Force          # run again even if today's run already finished
)
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$log = "reports\$Name\daily\run-$(Get-Date -Format yyyy-MM-dd).log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
# Once a day: the task may start at 8:00 AND at log-in. Skip if today's run is done,
# or if one started less than an hour ago and is still going.
if ((Test-Path $log) -and -not $Force) {
    $text = (Get-Content $log -Raw) -replace "`0", ""
    if ($text -match "=== \S+ done") { exit 0 }
    if ((Get-Item $log).LastWriteTime -gt (Get-Date).AddHours(-1)) { exit 0 }
}
"=== $(Get-Date -Format s) pipeline" | Out-File -Append -Encoding utf8 $log
python -m jobagent run $Name *>> $log
if ($Assistant) {
    "=== $(Get-Date -Format s) assistant" | Out-File -Append -Encoding utf8 $log
    Invoke-Expression ($Assistant -f $Name) *>> $log
    python -m jobagent run $Name --no-scan *>> $log
}
"=== $(Get-Date -Format s) done" | Out-File -Append -Encoding utf8 $log
