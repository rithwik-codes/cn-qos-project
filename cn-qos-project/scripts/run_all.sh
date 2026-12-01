#!/usr/bin/env bash
# Full pipeline: experiments -> graphs -> README.
# Terminal 1 must already run the controller:   source venv/bin/activate && osken-manager src/controller.py
# Usage:  ./scripts/run_all.sh            (full run, ~8 min)
#         ./scripts/run_all.sh --quick    (demo run, ~2.5 min)
set -e
cd "$(dirname "$0")/.."
sudo mn -c >/dev/null 2>&1 || true
sudo python3 scripts/run_experiments.py "$@"
sudo chown -R "$USER":"$USER" results
python3 scripts/make_graphs.py
python3 scripts/make_readme.py
echo
echo "All done. Results are in results/ and results/graphs/"
