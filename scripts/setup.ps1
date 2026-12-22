# One-time install on Windows. Run from the job-agent folder:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# Needs: git, Python 3.10+, Node.js 22.19+ (winget install OpenJS.NodeJS.22)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force engine | Out-Null
if (-not (Test-Path engine\career-ops)) { git clone --depth 1 https://github.com/career-ops-hq/career-ops engine/career-ops }
if (-not (Test-Path engine\ai-job-search)) { git clone --depth 1 https://github.com/ai-job-search-dev/ai-job-search engine/ai-job-search }
python -m pip install -r requirements.txt
Push-Location engine\career-ops
npm install --no-fund --no-audit
npx playwright install chromium
Pop-Location
python -m pytest -q
Write-Host "Done. Next: python -m jobagent new-profile <your-name>"
