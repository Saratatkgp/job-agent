# Daily job-agent run. Usage: powershell -ExecutionPolicy Bypass -File scripts\daily.ps1 -Name <name>
# 1) Python pipeline (career-ops scan, Apify, tracker, daily message)
# 2) AI helpers through your assistant (Claude Code by default). Change $Assistant for another tool.
param([Parameter(Mandatory=$true)][string]$Name,
      [string]$Assistant = 'claude -p "/job-agent run {0}" --permission-mode acceptEdits')
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$log = "reports\$Name\daily\run-$(Get-Date -Format yyyy-MM-dd).log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
python -m jobagent run $Name *>> $log
if ($Assistant) { Invoke-Expression ($Assistant -f $Name) *>> $log }
python -m jobagent run $Name --no-scan *>> $log
