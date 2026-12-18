#!/bin/bash
# Compare the two runtimes in an isolated kit. No game, browser or audio device.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
game="$root/upstream/majesty-recomp"
python="${PYTHON:-$game/.venv/bin/python}"
if [ ! -x "$python" ]; then
  echo 'Set PYTHON to the absolute path of a kit-ready Python interpreter.' >&2
  exit 1
fi
case "$(uname -s)" in
  Darwin) preset=macos ;;
  Linux) preset=linux ;;
  *) echo 'This headless test driver supports macOS and Linux.' >&2; exit 1 ;;
esac

mkdir -p "$root/output"
run=$(mktemp -d "$root/output/text-rows.XXXXXX")
kit="$run/kit"
echo "Test directory $run"
git clone --quiet --local --no-hardlinks --no-checkout "$game/kit" "$kit"
git -C "$kit" checkout --quiet --detach eb32cc42623e0e9e868b9d27423a57d5a5cba56b
for name in game.toml globals.toml; do
  git -C "$game" show "21186b12979414f6eb4a83db47a1283a8d8fbfea:$name" >"$run/$name"
done
# Only the runtime, import registrations and focused test driver are needed.
# Leave the original offline DirectX target independent of private DirectPlay.
git -C "$kit" apply --include='runtime/*' --include='dx/com.cpp' --include='dx/com.h' \
  --include='tools/test.py' "$root/patches/recomp-kit-browser.patch"
for patch in startup-import-copy call-return-cache; do
  git -C "$kit" apply --include='runtime/*' "$root/patches/recomp-kit-$patch.patch"
done
git -C "$kit" apply "$root/patches/recomp-kit-text-row-bench.patch"
cat >"$kit/CMakeUserPresets.json" <<JSON
{"version":5,"configurePresets":[{"name":"rows","inherits":"$preset","cacheVariables":{"RECOMP_VIDEO":"OFF"}}]}
JSON

# The kit sets the build lock. Use one low-priority job and no FFmpeg build.
sample() {
  local log="$run/$1.log" results="$run/build/cmake/rows/Testing/Temporary/LastTest.log"
  DX_TEXT_BENCH=1 nice -n 15 "$python" "$kit/tools/test.py" --game-dir "$run" \
    --native-test dx_tests --jobs 1 --preset rows >"$log" 2>&1 || {
      echo "DirectX test failed. See $log" >&2
      return 1
    }
  grep -E '185 sparse labels:|checks, 0 failures' "$results" >"$run/$1.txt"
}
sample baseline1
sample baseline2
git -C "$kit" apply "$root/patches/recomp-kit-text-row-tracking.patch"
sample candidate1
sample candidate2
"$python" - "$run" <<'PY'
from pathlib import Path
import re
from statistics import median
import sys

for build in ("baseline", "candidate"):
    samples = []
    for trial in (1, 2):
        report = (Path(sys.argv[1]) / f"{build}{trial}.txt").read_text()
        times = re.findall(r"185 sparse labels: (\d+) us", report)
        if len(times) != 5 or "checks, 0 failures" not in report:
            sys.exit(f"Incomplete {build} trial {trial}")
        samples.extend(map(int, times))
    print(f"{build} median for 185 simulated labels over 10 samples = {median(samples) / 1000:.3f} ms")
PY
