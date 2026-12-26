#!/usr/bin/env bash
# Build LBS 20503: generate the .hsl with the Gira HSL3 generator, verify it,
# and package the importable .hslz archive.
#
# Requires uv (https://docs.astral.sh/uv/) to provision Python 3.9 —
# generator3.cpython-39.pyc is CPython 3.9 bytecode and runs on no other
# interpreter version.
set -euo pipefail
cd "$(dirname "$0")"

HSL=20503_cost_meter.hsl
GEN="${GIRA_HSL3_GEN:?set GIRA_HSL3_GEN to generator3.cpython-39.pyc from the Gira HSL3 SDK}"

command -v uv >/dev/null 2>&1 || { echo "error: uv is required" >&2; exit 1; }
uv python install 3.9

uv run --python 3.9 --no-project python "$GEN" -s config_20503.json -d

# Gate 1: field count of record 5000. The 19 content fields
# (4 header + 4 input labels + 1 output count + 9 output labels + version)
# plus 2 trailing flag fields appended by generator 0.1.251111 = 21.
# Any other count means a label contains | or " and Experte will reject the
# node with "Definition of record type 5000 is faulty".
NF=$(awk -F'|' '$1=="5000"{print NF; exit}' "$HSL")
if [ "$NF" -ne 21 ]; then
    echo "error: record 5000 has $NF fields, expected 21 - a label is corrupted by | or \"" >&2
    exit 1
fi

# Gate 2: all five stores and the tick timer must be wired in.
for needle in "set_store_name(5, 'Since')" "set_timer_name(1, 'Tick')"; do
    grep -qF "$needle" "$HSL" || { echo "error: $needle missing from $HSL" >&2; exit 1; }
done

# Package the flat .hslz (a renamed zip: .hsl + help + stylesheet at the root).
mkdir -p release
mv "$HSL" release/
python3 - <<'EOF'
import zipfile
with zipfile.ZipFile("release/20503_cost_meter.hslz", "w", zipfile.ZIP_DEFLATED) as z:
    z.write("release/20503_cost_meter.hsl", "20503_cost_meter.hsl")
    z.write("log20503.html", "log20503.html")
    z.write("style.css", "style.css")
EOF

echo "OK: release/$HSL and release/20503_cost_meter.hslz"
