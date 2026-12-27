#!/usr/bin/env bash
# Sentinel Setup Profiler data pipeline.
# Raw GRID data stays local under ../raw and ../grid-data (never committed).
# Parsing steps run sandboxed with only declared inputs; download is the
# only network step and does not parse data content.
set -euo pipefail
cd "$(dirname "$0")/.."
PIPELINE="$PWD/pipeline"

# 1. Select Haven/Lotus series from meta tables.
 /opt/hatch/bin/run-sandboxed \
  --input "$PWD/grid-data/meta" --input "$PIPELINE" --output "$PWD/work/" \
  -- python3 "$PIPELINE/select_series.py"

# 2. Download series files (resumable; skips existing).
python3 "$PIPELINE/download.py"

# 3. Aggregate casts into hotspot claims.
 /opt/hatch/bin/run-sandboxed \
  --input "$PWD/grid-data/meta" --input "$PWD/raw" --input "$PIPELINE" \
  --output "$PWD/work/" --output "$PWD/output/" \
  -- python3 "$PIPELINE/aggregate.py"

# 4. Independent spot-check recounts.
 /opt/hatch/bin/run-sandboxed \
  --input "$PWD/grid-data/meta" --input "$PWD/raw" --input "$PIPELINE" \
  --input "$PWD/work" --output "$PWD/output/" \
  -- python3 "$PIPELINE/validate.py"

# 5. Unit tests.
python3 -m unittest discover -s "$PIPELINE/tests" -v
