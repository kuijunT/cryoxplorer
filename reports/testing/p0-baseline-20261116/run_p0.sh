#!/usr/bin/env bash
# Safe fake/mock regression suite. Native integration opt-ins stay disabled.
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd -P)"
P0_PYTHON="${P0_PYTHON:-python}"
P0_RESULTS="$(mktemp -d /tmp/cryox-p0-repeat.XXXXXX)"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PROJECT_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
export CRYOX_RUN_AP_INTEGRATION=0 CRYOX_RUN_TCSP_EXPORT_INTEGRATION=0 CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=0
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
cd "$PROJECT_ROOT"
"$P0_PYTHON" -c 'import cryoxplorer; print("Testing checkout:", cryoxplorer.__file__)'
printf 'Temporary results: %s\n' "$P0_RESULTS"
"$P0_PYTHON" -m pytest tests --import-mode=importlib -q -ra \
  --junitxml="$P0_RESULTS/results.xml" -o "cache_dir=$P0_RESULTS/cache" \
  --basetemp="$P0_RESULTS/work" > "$P0_RESULTS/pytest.log" 2>&1 || {
    p0_status=$?
    cat "$P0_RESULTS/pytest.log"
    exit "$p0_status"
  }
cat "$P0_RESULTS/pytest.log"
