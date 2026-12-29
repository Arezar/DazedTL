#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
for suite in test_scenario_txt test_mt_fixtures test_plamo; do
  .venv/bin/python -I -B -m unittest discover -s tests -t . -p "$suite.py" -v
done
