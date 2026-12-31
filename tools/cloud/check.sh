#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
for suite in test_scenario_txt test_scenario_commands test_mt_fixtures test_mt_series test_pipeline test_mt_context test_qwen_roles test_plamo test_mt_formats test_hy_mt3 test_mt_probe test_mt_recovery; do
  .venv/bin/python -I -B -m unittest discover -s tests -t . -p "$suite.py" -v
done
