#!/usr/bin/env bash
# One-time install on Mac / Linux. Run from the job-agent folder: bash scripts/setup.sh
# Needs: git, Python 3.10+, Node.js 22.19+
set -e
mkdir -p engine
[ -d engine/career-ops ] || git clone --depth 1 https://github.com/career-ops-hq/career-ops engine/career-ops
[ -d engine/ai-job-search ] || git clone --depth 1 https://github.com/ai-job-search-dev/ai-job-search engine/ai-job-search
python3 -m pip install -r requirements.txt
(cd engine/career-ops && npm install --no-fund --no-audit && npx playwright install chromium)
python3 -m pytest -q
echo "Done. Next: python3 -m jobagent new-profile <your-name>"
