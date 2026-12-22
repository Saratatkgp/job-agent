# Daily job-agent run. Usage: powershell -ExecutionPolicy Bypass -File scripts\daily.ps1 -Name <name>
# 1) Python pipeline: career-ops scan, Apify, posting text, Excel tracker, daily message (free, no AI).
# 2) Optional: AI helpers through your assistant, e.g. -Assistant 'claude -p "/job-agent run {0}"'.
#    Leave empty to run only the pipeline and let your assistant do the AI part later.
param(
    [Parameter(Mandatory = $true)][string]$Name,
    [string]$Assistant = ""
)
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$log = "reports\$Name\daily\run-$(Get-Date -Format yyyy-MM-dd).log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
"=== $(Get-Date -Format s) pipeline" | Out-File -Append -Encoding utf8 $log
python -m jobagent run $Name *>> $log
if ($Assistant) {
    "=== $(Get-Date -Format s) assistant" | Out-File -Append -Encoding utf8 $log
    Invoke-Expression ($Assistant -f $Name) *>> $log
    python -m jobagent run $Name --no-scan *>> $log
}
"=== $(Get-Date -Format s) done" | Out-File -Append -Encoding utf8 $log
