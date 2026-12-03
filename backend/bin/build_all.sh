#!/usr/bin/env sh
# Download every source (with manifests), harmonise, precompute claims/stories and validate.
# Idempotent: files already present with a matching SHA-256 are not fetched again.
# Needs network access; IMD 1901–2025 + CHIRPS v3 1981→ are several GB and take a while.
set -eu
PY=${PY:-python}
IMD_Y0=${IMD_Y0:-1901}
IMD_Y1=${IMD_Y1:-2025}
CH_M0=${CH_M0:-1981-01}
CH_M1=${CH_M1:-$(date +%Y-%m)}
DATA=${RAINFALL_DATA_DIR:-$(cd "$(dirname "$0")/../.." && pwd)/data}

$PY -m rainfall ingest imd --start "$IMD_Y0" --end "$IMD_Y1"
$PY -m rainfall ingest chirps --start "$CH_M0" --end "$CH_M1" || echo "some CHIRPS months failed; re-run to retry"
$PY -m rainfall ingest-extra
$PY -m rainfall harmonise imd --start "$IMD_Y0" --end "$IMD_Y1"
last=$(ls "$DATA/raw/chirps_v3/monthly/india" | sort | tail -1 | sed -E 's/chirps-v3\.0\.([0-9]{4})\.([0-9]{2}).*/\1-\2/')
$PY -m rainfall harmonise chirps --start "$CH_M0" --end "$last"
$PY -m rainfall precompute
$PY -m rainfall validate || echo "validation reported rows outside tolerance (see docs/VALIDATION.md)"
