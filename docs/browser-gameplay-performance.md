# Browser gameplay performance and stability

The October 15 investigation separates campaign simulation, presentation and
uncaught guest exits. The earlier Alchemist missing-campaign-functions fix and
fog fix remain enabled. A generic guest exit code does not identify the cause
of a later unrelated crash.

## Loading and visible names

### Installed game and mission startup

The [current player](../deploy/script-stream-release.json) reached the menu
**5.25 seconds sooner** than the earlier PR #8 build in a local comparison.
Each row is one returning visit to `/` with the collection already installed.
Both mission runs started Quest for the Holy Chalice in an 800 × 600 window.

| Player | Navigation to menu | Start Quest to world ready plus two browser frames |
| --- | ---: | ---: |
| [Earlier PR #8](../deploy/loading-and-labels-release.json) | 11.78 s | No comparable timing |
| Buffered script reads only | 9.15 s | 8.93 s |
| Current PR #8 | 6.53 s | 7.71 s |

The game entered the engine at 0.27 s on the last run. The day-zero palace
and quest controls were visible after loading. There were 926 browser
animation callbacks during the wait. The longest callback gap was 11.25 ms,
yet the game made only 11 WebGPU draws and went 2.99 s without one.
This reproduces a stale game image while the page continues to run. A
browser-wide hang remains unconfirmed. Neither fresh-install network time
nor a new save/reload cycle was measured on this engine.

A separate diagnostic build showed repeated 512-byte fills during script
parsing and heavy allocation during terrain generation. That build added
profiling overhead and is excluded from the timing comparison. Near the
menu, cumulative guest file reads fell from roughly 1.49 million (705 MB)
to 515 thousand (207 MB). These are sampled calls to the Windows file API.
Repeated reads count toward the total even when served from memory.

The [browser-specific adapters](../native/performance/script_stream.cpp)
apply to the pinned Gold HD executable. They keep the active binary input
buffer for short reads, position queries and rewinds on game `.bcd` files.
The original runtime handles refills, busy streams, errors and other files.
The ASCII shortcut applies to one uppercase byte after the runtime selects
its wide conversion path. Startup processes messages once when initialization
finishes early, retiring the remaining local three-second minimum. The game
clock and multiplayer waits keep their original behavior.

For each terrain tile the game constructs temporary strings and vectors
even when a lookup finds an existing entry. The adapter reads existing
entries and passes their weights directly to the original selector. Missing
keys and unsupported layouts follow the original path. No table pointer is
cached across tiles. With the owned executable in `MAJESTY_GAME_SOURCE`,
`pytest tests/test_terrain_loading.py` compares the original copies and
selection against direct selection over 30 seed and weight combinations.
It checks the selected ID, next RNG state and source memory. The kit's
`tools/test.py --native-test script_stream_tests --jobs 1` in a prepared
game tests guest memory, call boundaries and fallbacks with stubbed calls.
Set `RECOMP_LEGACY_SCRIPT_STREAM=1` in a local engine environment to compare
with the original routines.

### Earlier rendering comparison

One local run per build scrolled through the same Day 11 save at 1920 × 1080
with 185 heroes, 58 buildings, names and health bars visible. Each sample
lasted 9.76 seconds. Fresh frames count newly composed game frames only.

| Player | Fresh frames | Fresh frames/s | 95th percentile gap | Gaps over 50 ms | Installed game to menu |
| --- | ---: | ---: | ---: | ---: | ---: |
| [PR #7](../deploy/visible-names-release.json) | 377 | 38.62 | 41.72 ms | 6 | 11.88 s |
| [Loading and labels](../deploy/loading-and-labels-release.json) | 414 | 42.42 | 41.88 ms | 5 | 11.78 s |

Throughput rose about 10% in this sample. Long frame gaps remained similar.
There is no sustained rate estimate. The installed game entered the engine
at 234 ms, leaving 11.55 seconds inside the engine before the menu appeared.
The cold download changes below apply only to a fresh install.

### Download and file access

The existing import worker downloads and hashes the original archive, checks
stock files and constructs the community edition. One extra part request can
overlap the current stream. Verification, OPFS writes and import remain
ordered. The [offline audit](../scripts/audit-community-install.mjs) exercises
both built worker handlers against the local original ZIP and pinned Git
objects. With a simulated file system, it verified 569,806,043 bytes across
17 parts in 3.83 seconds, then checked 56 installed destinations and the
completion stamp. This excludes internet latency and browser storage costs.

The engine now keeps an offset alongside each 64 KiB read window for immutable
game files. Cached reads avoid two file system seeks. Sharing the descriptor
first synchronizes the offset and drops the window. Save and profile writes
use the existing path. Releasing an uncontended critical section no longer
wakes sleeping workers. Registration and the waiter check share the scheduler
mutex.

The existing save opened on the earlier rendering build. During that load, 1,984 browser
animation callbacks had a maximum gap of 9.34 ms. These callbacks measure
page responsiveness and can continue while the game itself is busy. The
original timer watched stderr alone and missed the world-ready message.
That sample cannot establish a time to playable gameplay.

For a future guarded run, evaluate `scripts/measure-mission-load.js` just
before the first mission or save click in a fresh test tab. Read
`window.majestyMissionSample` after it stops. The probe observes both output
streams in the bounded game log. It records the first world-ready message
and two further browser frames. It also counts fresh WebGPU draws when the
encoder is observable, including the gaps before the first draw and after
the last. Confirm the playable scene separately. A
missing marker, hidden tab or timeout invalidates the measurement. The probe
ships outside the player and never starts a browser.

### Rendering

The host clock can now report a read that ran no game callbacks. This and
fixed-handle lock calls preserve tracking of changed pixel rows. Actual
heartbeat callbacks and unknown clocks retain the full comparison. When the
last lock closes on a CPU snapshot surface, the renderer can update the
baseline from the changed band without computing per-pixel horizontal bounds.
Nested locks and texture paths keep their existing behavior.

For an offline comparison, apply
`patches/recomp-kit-snapshot-label-bench.patch` to a disposable prepared kit
on each revision. Run the kit's `tools/test.py` with the game directory,
`--native-test dx_tests --jobs 1` and the configured native preset. The
benchmark checks pixels after 185 synthetic labels with 12 glyphs apiece,
one warm-up and six measured runs. Median time for the isolated loop fell
from 22.24 ms to 0.80 ms. This omits simulation, real font layout and GPU
presentation. Use the browser figures above for gameplay comparisons.

## Visible unit names and DirectDraw row tracking

The rebuilt [browser engine](../deploy/visible-names-release.json) kept names
and health bars visible while scrolling through a Day 11 game with 185 heroes
and 58 buildings. At 1920 × 1080 the player produced 377 fresh frames in
9.76 seconds. The comparison uses completed game frames and excludes repeats.

| Engine | Samples | Fresh frames/s | 95th percentile frame gap | Gaps above 50 ms |
| --- | ---: | ---: | ---: | ---: |
| [Previous player](majesty-performance-audit.md#scrolling-with-185-heroes) | 3 | 37.87 | 42.72 ms | 18 |
| Rebuilt player | 1 | 38.62 | 41.72 ms | 6 |

One short sample cannot establish a sustained improvement. With names hidden
the previous player reached 66.42 frames/s. The gap remains substantial.
The new trial reached the menu from `/` in 11.88 seconds, loaded the saved
game, resized from 800 × 600 to 1080p and back, and successfully reloaded a
new save in the same session. It did not cover co-op or a long play session.

The earlier profile sampled the original offscreen unlock at `005181b0`.
The original image also calls `timeGetTime` at `00527d66` and conditionally
calls `GetCurrentThreadId` at `00537ba5`. Sampling cannot determine how often
these calls fall inside a name draw's surface lock.

DirectDraw tracks the span of translated stores between Lock and Unlock.
When an import might have written pixels outside that span, Unlock compares
the entire locked rectangle. A 1920 × 1080 16-bit surface occupies 4,147,200
bytes. A label confined to ten rows needs at most 38,400 bytes per image for
the initial row comparison. The original code can lose this advantage even
when the only intervening import is a clock or thread ID lookup.

`patches/recomp-kit-text-row-tracking.patch` uses the kit's existing
`imports_call_leaves_surfaces()` contract for thread ID and ordinary or pinned
millisecond reads. The clock, trace calls, return values and scheduler run as
before. The live host installs a custom clock. Its `timeGetTime` can run host
callbacks, so it still triggers a full comparison. A thread ID read can
preserve tracking in the game.
A regression test includes a clock callback that writes an untracked pixel.
The patch leaves names, health bars, fonts, simulation and saves unchanged.

### Reproduce without launching the game

Run `scripts/test-text-row-tracking.sh` from a checkout with the pinned
upstream repositories, kit build dependencies and a kit-ready Python.
Set `PYTHON` to its absolute path if using a different virtual environment.
The script creates a private directory under `output/` and uses the official
single-job test driver. CMake can fetch SDL and glslang on first use.
It disables FFmpeg, retains the original offline DirectX target and applies
the browser patch's runtime, COM registrations and test driver. Both runs
use the same offline baseline to isolate the effect of row tracking.

The optional `recomp-kit-text-row-bench.patch` lives only in the test copy.
The benchmark uses 185 separate full-surface locks, one clock and thread
query per lock, and sparse stores in 96 × 10 rectangles. Each update changes
the ink. The test checks all 22,200 recorded spans, their locations and the
payload bytes outside the timed region. Each test run warms once, then times
five iterations. There are two runs per build. These synthetic patterns are
a favorable case for tracking. They omit font layout, simulation, GPU work
and presentation. The hosted CPU snapshot path can also change this cost.

In a local macOS run, the median fell from **22.303 ms to 3.761 ms**
for 185 simulated label updates (83% less time in this workload). Each
candidate run passed 682,868 checks with the benchmark enabled. The
tracking patch alone passed 141,175 DirectX checks. With the verified game
executable, the runtime suite reported 2,274 checks, zero failures and three
skips for absent data imports, an auxiliary DLL and string resources.

### Rebuild the community player

Use the pinned upstream game and kit from [setup](../README.md#build), Python
3.12 with the kit development requirements, CMake, Ninja, Emscripten 6.0.10
and a local Ghidra analysis of the verified GOG executable. Keep the game
files and generated translations in ignored directories. Use a fresh output
path for each build. To get the shipped resources without touching a local
deployment, run the hosting builder in a separate output directory.

```sh
git fetch origin codex/community-expansions
git clone https://github.com/Phantomstar721/majesty-gold-hd-mod-manager.git output/manager
git -C output/manager checkout --detach b7b36f17cd897c5f95d9e84d6b99194ad6cae6bb
source upstream/majesty-recomp/.venv/bin/activate
source .tools/emsdk/emsdk_env.sh
python -c "import runpy, pathlib; runpy.run_path('scripts/build-vercel.py')['build'](pathlib.Path('output/player-base').resolve())"
nice -n 15 python scripts/build-player-engine.py \
  --exe "upstream/majesty-recomp/original/gog/MajestyHD - Old.exe" \
  --analysis upstream/majesty-recomp/analysis \
  --player output/player-base/static/majesty \
  --manager output/manager --out output/rebuild
```

The builder checks out isolated game and kit trees, restores the DirectPlay,
read window, checkpoint, input and pixel comparison sources, and verifies the
guild controls from commit `0cd1ee7`. It checks the resource bundle and JS
before extracting 13 community files. It regenerates six private modules with
the official translator. Add `--stage-only` to stop there. The full build runs
the official web driver with one job, checks the resulting data package and
prepares the matching JS in `output/rebuild/game/build/web/recomp`. Build paths
can change the WASM hash. The local command does not publish anything.

The tested engine retained all 26,237 symbol records, 345 imports, 138 exports
and the exact resource package. The full native DirectX and DirectPlay suites
passed 182,962 and 34,151 checks respectively. The Git deployment verifies
the pinned compressed WASM and JS together with the launch page, routes and
game manifest. Revert the release binding as a unit to roll back. Save paths
and formats are unchanged.

## Reuse completed GPU composites

The October 19 investigation traced recurring allocations to
`Service::composite()` in the native presenter. Every fresh image created a
full-screen texture. Native handle release kept the live handle count stable,
but the WebGPU backend released wrappers without immediately reclaiming all
browser/driver memory. The owned GPU process physical footprint grew at almost
the measured texture allocation rate. This is allocation churn with delayed
reclamation, rather than proof of a permanently unreachable-reference leak.

The [source-bound qualification](../deploy/composite-pool-verification.json)
compares the exact same original Day-14 save and content. A newly compiled,
unpooled control reproduces the prior production WASM byte for byte. Only the
presenter object changes in the pooled engine; data and all other objects are
retained, and JavaScript functional glue is identical after removing generated
build-path comments/strings.

| Matched 800×600 observation | Prior engine | Composite reuse |
| --- | ---: | ---: |
| Duration | 5.114 s | 5.106 s |
| New full-screen textures | 124 | 0 |
| New texture allocation | 227.1 MiB | 0 MiB |
| GPU physical footprint | 295.2 → 512.1 MiB | 272.2 → 272.6 MiB |

At 1920×1080 the original crossed the private test's 1 GiB GPU footprint limit
and was stopped before further interaction. The pooled trial stayed below 372 MiB during
52 seconds of alternating edge scrolling and peaked at 380.2 MiB across the
full trial, including cheats and saving. It created no further textures after
resizing settled during that scrolling interval. This is GPU process physical
footprint, measured with macOS `proc_pid_rusage`; RSS alone omitted much of this
charge. It is not total browser memory or a whole-game CPU/input-latency result.

`native/performance/composite_pool.h` keeps eight reusable shared leases.
Only a matching texture exclusively owned by the pool can be overwritten.
Outstanding GPU frames, captures and cached images keep independent leases;
a fully busy pool uses an uncached temporary allocation instead of blocking or
overwriting a frame. Free mismatched entries are replaced rather than keeping
an unbounded cache of resolutions. The official `composite_pool_tests` covers
10,000 allocation-free completed frames, busy/capture ownership, allocation
failure, size/format changes and final destruction.

Stage a new engine using `scripts/prepare-composite-pool-browser-engine.py`
with `--base-engine`, `--base-build`, `--out` and
`--expected-engine-sha256`. It requires the pinned presenter source and retains
the input link's object/archive hashes and original compile flags. Build only
through the kit's official `tools/build.py`; `--unpooled-control` prepares the
matched comparison. For the native test, include
`native/performance/composite_pool.cmake` from a game test configuration and run
the official `tools/test.py --native-test composite_pool_tests`. Generated
translations are never edited.

Both browser trials were muted and bounded. Ordinary saving after five cheats
produced the exact Day-16 save that a fresh logical profile reloaded; the world
continued normally. Detailed community ability and mission proofs remain
archived under their actual previous engine hashes. Friday's OS memory report
shows a very large Chrome helper but does not identify its tab/service. No
whole-Mac freeze was deliberately reproduced, and no universal huge-kingdom
lag or crash guarantee follows from this result. There is no save migration;
rollback restores the prior engine-bound deploy descriptors together.

## Faster changed-row bounds and guest copies

The `smooth-copy1799` release adds two incremental patches to the previously
qualified `cpu-snapshot1770` source. Apply both with `patch -p1`; they are not
bootstrap patches for a bare upstream checkout.

`patches/recomp-kit-exact-change-bounds.patch` searches from the two ends of a
changed row instead of visiting its unused interior. It preserves exact outer
pixel bounds, including unaligned 24-bit pixels and SIMD tails. Mask-producing
GPU/texture paths and overlapping-lock rebasing keep their contracts. It adds
no persistent allocation.

`patches/recomp-kit-bulk-string-copy.patch` batches generic REP MOVS copies.
Disjoint spans use memcpy; safe-direction overlaps use memmove. Overlaps whose
writes feed later reads retain x86 smear order. Armed watchpoints, small copies
and null/wrapping/out-of-arena spans retain the scalar path. Registers, flags,
per-element dirty boundaries and guest-baton ownership stay exact. There are
no Majesty source-address constants in the generic helper.

The same original 111-building saved kingdom, native viewport and camera
sequence give the following short 1920×1080 comparison:

| Displayed-image gap | Previous release | Combined candidate |
| --- | ---: | ---: |
| 95th percentile | 34.25 ms | 18.73 ms |
| Longest | 116.09 ms | 51.62 ms |
| Pauses over 50 ms | 10 | 2 |
| Pauses over 100 ms | 1 | 0 |

Each sample covers about 39 seconds. These are scrolling display intervals,
not exact click latency or a guarantee for every mission. Total browser CPU
was slightly higher, about 1.29 versus 1.23 cores; no overall CPU or RAM saving
is established. Resolution and the simulation cadence are unchanged.

Portable and actual WASM pixel-kernel targets pass; DirectDraw passes 182,934
checks. The independent REP MOVS oracle passes 84,539 checks on portable and
WASM builds, covering both directions, all three widths, overlap, dirty ranges
and watch values. Six translated cases also pass against Unicorn. The explicit
WASM copy benchmark passes 84,554 checks including its 15 cases; its helper
speedups are not whole-game estimates.

Native Guardhouse and Palace cards, live resizing, scrolling, Options and
resuming play were checked visually. Ordinary saving retained all 111 completed
buildings and 29 living heroes with AI; three buildings had ordinary combat
damage. A fresh logical profile restored that exact Day-2 save, displayed the
native cards and continued its mission. Qualified browser peaks stayed below
2088 MiB with the unchanged 2400-MiB guard. The
[bound qualification](../deploy/cpu-snapshot-verification.json) preserves the
prior renderer proof separately and records the incremental source hashes.

Use official `tools/test.py --native-test pixel_kernel_tests`,
`--native-test dx_tests`, `--native-test string_ops_tests`, and the configured
browser preset for the WASM variants. Use
`python -m pytest -q tools/recomp/tests/test_translate_insns.py -k 'REP and MOVS'`
for the original x86 instruction comparison. `string_ops_bench` is an explicit
benchmark target excluded from normal nogame checks. Build through
`tools/build.py`, which refreshes the generated runtime-header copy under its
build lock; never edit generated translations or their copied header manually.

## Reduce complete-image CPU bookkeeping

The current priority is responsiveness and visible stalls rather than a target
frame-rate number. `patches/recomp-kit-cpu-snapshot-present.patch` adds an
explicit complete-image CPU path. The browser's qualified DirectDraw engine
already publishes a full owned image; it no longer also builds exact masks,
row-map nodes and per-rectangle pixel/coverage copies for these CPU-only lock
writes. It computes the same exact changed bounds for overlapping-lock rebasing.
Retained-pointer detection, revisions, palette leases and frame ownership stay
in place. Unchanged locks still produce no new content.

The runtime option is off by default. The Git site builder enables
`RECOMP_DDRAW_CPU_SNAPSHOT_ONLY=1` only when the renderer descriptor, engine and
[native/browser proof](../deploy/cpu-snapshot-verification.json) agree.
A snapshot frame explicitly tells UI extraction to use its complete image,
including the native cursor, rather than incomplete replay records. Textures,
GPU-backed or dirty generations and mixed GPU frames keep exact recording.
Creating a GPU device closes a pending CPU image before recording GPU work.
Fallback recording reuses map nodes for continuing exact spans and skips GPU
coverage cleanup when no GPU copy or dirty pixels exist.

This is an incremental patch on the qualified `pixel-mask1744` kit, not a bare
upstream bootstrap. Apply with `patch -p1`; build and test only through official
`tools/build.py` and `tools/test.py`. Native DirectDraw, pixel kernels, UI layer,
presenter and host checks pass. Actual WASM SIMD kernel checks also pass.

In matched continuous scrolling through the same 111-building mission input at
1280×633, the 95th-percentile displayed-image gap decreased from 33.95 to
18.13 ms; the longest gap decreased from 66.92 to 36.06 ms. Six gaps over 50 ms
became zero in these short samples. This measures scrolling smoothness, not
exact click-to-visible latency. A fresh logical profile reloaded the exact
ordinary save with all 111 completed, full-health buildings and 32 surviving
heroes with saved AI. Native Guardhouse and Palace cards, a live resize to
1920×1080, extended scrolling, Options and resuming play were checked visually.
The larger-view trial had no gap over 100 ms during its 39-second sample; it
has no matched older-engine control.

Image resolution, simulation timing, saved profiles and content collections
are unchanged. No general freeze/crash fix or lag-free kingdom-size guarantee
is established. Reverting the release commit restores the prior renderer;
a manual manifest rollback must also remove the CPU renderer descriptor so its
flag cannot be enabled with an older engine. Player data needs no migration.

## Exact SIMD change masks

`patches/recomp-kit-exact-pixel-mask.patch` batches the 16-bit recorder's exact
per-pixel change-mask generation in eight-pixel WASM SIMD groups. It retains
whole-row equality filters, changed-row bounds, row maps and rectangle merging.
The mask remains one byte per pixel with exactly 0/1 coverage; the helper never
loads beyond a row or writes beyond the caller's mask. Portable formats and
tails keep exact scalar comparisons. No persistent buffer or kingdom-sized
cache is added. The patch also includes the CPU-only write fast path below.

Apply this incremental patch from the previously qualified baseline-reuse kit
root with `patch -p1 -i /absolute/path/to/recomp-kit-exact-pixel-mask.patch`.
It is not a bootstrap patch for an unmodified upstream kit. Use the official
`tools/test.py` targets `pixel_kernel_tests`, `dx_tests` and `host_tests`, and
`tools/build.py`; never edit generated translations.

The official pixel-kernel suite passes 4,957,386 checks on both portable native
and WASM SIMD builds. Tests compare every output mask and bounds against a
byte-wise oracle across four formats, unaligned inputs, row tails and all 256
eight-lane combinations. DirectDraw passes 182,820 checks, and host tests for
the included write fast path pass 4,175,535 checks. Scoped literal and repository
boundary checks pass, and the patch round-trips to the bound source exactly.

The isolated WASM mask benchmark alternates old/new order and mutates its input.
Across sparse, block and full-row changes at 640 and 1280 pixels with three
alignments, its geometric mean speedup is 2.32 times (range 1.28 to 3.70).
This is helper time, not whole-game FPS. Existing exact recording and native
simulation, actor updates, frame ownership, resolution and saves retain their
contracts.

[The source-bound qualification receipt](../deploy/exact-pixel-mask-verification.json)
records the ordinary save and fresh-profile reload, plus these short camera-pan
samples on the same 111-building input with normal optimizing V8:

| Viewport | Prior release | Exact mask candidate | Change |
| --- | ---: | ---: | ---: |
| 800 × 633 | 50.31 fresh FPS | 57.13 fresh FPS | +13.5% |
| 1280 × 633 | 35.00 fresh FPS | 43.33 fresh FPS | +23.8% |

The 800-pixel sample's 95th-percentile fresh-frame gap fell from 34.00 to
18.55 ms; at 1280 pixels it changed from 34.80 to 33.82 ms. Aggregate owned
browser CPU remained about 1.15–1.18 cores, slightly higher for the candidate;
no total CPU reduction is established. These are camera-motion measurements,
not comparisons against the stationary scene's roughly 20 changed frames/s.
Both use the same muted isolated launch configuration, one compilation task,
60-Hz frame setting and unchanged 2400 MiB resource ceiling.

The candidate's ordinary save retains all 111 completed, full-health buildings
and 35 surviving heroes with saved AI. A fresh logical profile restored that
exact hash-bound save, continued into Day 1 and showed a native Guardhouse at
200/200 HP. All qualification browsers closed normally. The synthetic input
is not the user's Siege save. These samples do not qualify sustained 60 FPS,
other resolutions, arbitrary kingdom sizes or a fix for recurring crashes.

## CPU-only write fast path

[The private candidate](../deploy/cpu-only-write-candidate.json) moves the existing
GPU surface-generation check ahead of the dynamic legacy-writeback setting
lookup. Recorded writes without a GPU copy need neither binding nor upload.
This avoids repeated environment lookups per pixel span without caching the
setting or changing write records, simulation or save behavior.
The standalone patch remains archived at
`patches/experimental/recomp-kit-cpu-only-write-fastpath.patch`.

The official `host_tests` suite passes 4,175,535 checks, including stale
surface generations, dynamic setting changes and partial-write pixel fidelity.
The official browser build, world, ordinary save and fresh-profile reload pass.
The generated save retains 111 completed buildings and 29 surviving heroes
with saved AI; the native Guardhouse card displays 200/200 HP after reload.

With normal optimizing V8, the matched stationary samples measured 20.22
versus 20.40 fresh frames/s and 1.096 versus 1.115 aggregate CPU cores. This
establishes no meaningful average performance gain. A separate moving-camera
sample reached 56.70 fresh frames/s: a stationary scene's changed-frame rate
is not a general rendering cap. Do not compare those different workloads as
a 20-to-57 FPS improvement.

Earlier trials hit the unchanged 2400 MiB owned-browser guard and remain failed
trials. The subsequent isolated launch configuration prevents Chrome's hidden
new-tab/address-popup preloads; it retains GPU rendering, normal optimizing
V8 and the same resource ceiling. It is a test-launch configuration, not a
change to visitors' browser settings. Browser storage was accessed only through
public OPFS APIs. The private catalog uses production's `campaign3` collection;
older `campaign3test3` measurements are not interchangeable.

## Reuse the synchronized primary baseline

`patches/recomp-kit-present-baseline-reuse.patch` removes a duplicate full-surface
comparison during recorded primary-surface writes. `surface_pixels_changed`
first resynchronizes the retained-pointer baseline, then synchronously presents
the same pixels under the guest baton. That internal present now reuses the
successful resynchronization. There is no intervening guest execution.

The shortcut is a call argument, never persistent surface state. Independent
presents still scan for unannounced writes through retained pointers, including
stores after Unlock. If no baseline exists, resynchronization reports failure
and the normal discovery path runs. Frame ownership, write records, readbacks,
texture uploads, simulation timing and save formats retain their contracts.
No frame buffers or kingdom-sized caches are added.

This is an incremental patch for the qualified runtime described below, not a
bootstrap patch for a bare upstream kit. Apply from that kit root with
`patch -p1 -i /absolute/path/to/recomp-kit-present-baseline-reuse.patch` and use
the official `tools/test.py --native-test dx_tests --jobs 1` and `tools/build.py`.
The added regression verifies exactly one present for a recorded primary
Unlock and exactly one later present containing a new retained-pointer write.

Qualification is bound by
[the baseline reuse receipt](../deploy/present-baseline-reuse-verification.json).
The official DirectDraw suite passes 182,820 checks. A muted, isolated browser
loaded the synthetic 111-building/41-hero/30-guard input, generated an ordinary
save, and a fresh owned profile restored that exact save with all 111 buildings
and 36 surviving heroes with saved AI. Both used `--liftoff-only` to keep browser
compilation memory bounded; this does not qualify normal optimizing-browser FPS.

The matched 20-second sample measured 21.22 versus 21.29 fresh frames/s, 1.159
versus 1.162 aggregate CPU cores, and 67.35 versus 67.40 ms 95th-percentile gaps.
These results do not establish a meaningful overall speedup. The candidate's
bounded CPU capture confirms the duplicate present-side scan is absent; the
necessary resynchronization scan remains. Earlier profile percentages include
the prior SIMD change and different world progress, so they cannot isolate this
patch's contribution. No general crash or lag-free large-kingdom claim is made.

## One upload per completed frame

`patches/recomp-kit-present-coalescing.patch` changes the host presentation
boundary. Previously each intermediate DirectDraw primary present expanded the
whole image to RGBA and uploaded it, even when later writes belonged to the
same unsealed frame. The presenter now copies the latest guest pixels and
palette immediately, then expands and uploads once when sealing that frame.

The owned copy is necessary: guest pixels, their format, dimensions and palette
can change before seal. Explicit RGBA and GPU presents supersede an older
pending CPU snapshot. Frame capture flushes pending pixels before consuming
the image. The renderer still publishes complete immutable frames and retains
the original frame order and simulation timing.

A single service conversion buffer serves real uploads; fake test targets keep
their pixels for assertions. This avoids retaining an RGBA conversion buffer
in every real frame-pool slot. The raw snapshot pool follows the existing
presenter target lifetime and does not grow with kingdom population.

Apply the patch from the existing patched recomp-kit source root using
`patch -p1 -i /absolute/path/to/recomp-kit-present-coalescing.patch`, then build
through the official `tools/build.py`. Do not edit generated translations.
Run `tools/test.py --native-test presenter_service_tests --jobs 1` through the
appropriate isolated native preset. The added cases exercise a burst of primary
presents, final-palette ownership, padded RGB565 input, format and size changes,
and superseding RGBA images.

## Held-out changed-pixel experiment

`patches/experimental/recomp-kit-pixel-diff.patch` is an inactive experiment.
It removes the lock-diff bitmap and row maps using exact SIMD changed runs and
two sorted span vectors. Native and WASM SIMD kernel checks (4,628,513 each),
the DirectDraw suite and the presentation suite pass. However its browser
sample delivered 14.54 fresh frames/s and 1.124 CPU cores, compared with 19.17
frames/s and 1.090 cores for the upload-only change. These short runs cannot
isolate every source of variation, but do not qualify a gameplay improvement.
The experiment is excluded from the release and the active runtime source was
restored. Do not apply it as a shipped performance fix.

## Qualification

The official native `presenter_service_tests` suite passes (1/1). Its burst case submits 102 primary presents and verifies one flush at seal, with the final palette and pixels preserved.

The upload-only build passed the browser comparison, ordinary native saving,
fresh-profile reload of that exact generated save, and the Alchemist Lab,
Members, character-card and Stats panel regression. The Alchemist world ran
from Day 12 into Day 14. All owned trials were muted and isolated.
`deploy/gameplay-performance-verification.json` binds the engine, source,
tests, samples and limitations.

At 1280 by 633, the same original mission input produced these 20-second
steady-world samples with light frame timing enabled and no CPU profiler:

| Measure | Prior production engine | Upload once per frame |
| --- | ---: | ---: |
| Fresh frames/s | 17.60 | 19.17 |
| Aggregate owned-browser CPU cores | 1.429 | 1.090 |
| Median fresh-frame interval | 50.16 ms | 50.03 ms |
| 95th-percentile interval | 100.68 ms | 73.94 ms |

This is about 24% less CPU, 9% more fresh frames and 27% lower 95th-percentile
frame gaps in this sample. Display refresh remained about 60 Hz; repeated
frames are excluded from the fresh-frame rate. These are short measurements
of this existing mission, not a 60-FPS guarantee or qualification of the
user's larger Siege kingdom. The initial short
Chrome CPU capture included mission loading; it is not a mature-kingdom FPS
benchmark. Its memory guard closed the owned test browser after profiling.
No general crash fix, memory-leak fix or large-kingdom speedup is claimed from
that capture.

The original-mission comparison fixture is the already-supplied October 9
Quest for the Holy Chalice Day 4 save. A stopped metadata read counted 2,355
world objects, ten player-owned buildings and six player-owned vehicle-family
actors. The original save and player profile are preserved; performance trials
use copies in separate owned profiles.

The renderer optimization does not establish a fix for recurring ordinary-play
crashes. Those exits were not reproduced in these bounded trials. An earlier
CPU-profiling trial hit its memory guard during loading; later non-profiling
comparisons and regression checks closed normally. The mature Siege kingdom
remains unqualified.

## Wide SIMD pixel comparisons

`patches/recomp-kit-wide-pixel-compare.patch` keeps the existing recorder and
frame buffers. Apply it with `patch -p1` to the existing qualified runtime
that already contains `dx/pixel_compare.h` and `pixel_kernel_tests`; it is an
incremental patch, not a replacement for the earlier runtime preparation.
It first checks 16 bytes, retaining a cheap early mismatch,
then compares four SIMD vectors per branch on longer equal stretches. Scalar
tails and the portable implementation retain their previous behavior. No read
crosses the requested span. No additional image allocation, resolution change,
simulation change or generated-translation edit is involved.

The official `pixel_kernel_tests` target passes 3,676,361 checks on both native
and actual WASM SIMD builds, including every mismatch position through 256
bytes and unaligned boundaries. The explicit `pixel_compare_bench` target is
excluded from normal test builds and test labels. Run it through official
`tools/test.py --native-test pixel_compare_bench --jobs 1` in the WASM preset.
Its 48 cases compare the prior loop and new loop at 256, 1280, 2560 and 7680
bytes, with three alignments and equal/first/middle/last mismatch patterns.
Inputs are mutated each iteration; matching checksums prevent dead-code timing.
The measured aggregate fell from 400.19 to 239.43 ms, about 40% less helper
time. Equal stretches were 1.70 times faster; first-byte mismatches were
essentially unchanged. This is a helper benchmark, not a whole-game FPS claim.

The separate private original-mission stress fixture contains 111 completed,
full-health buildings, 41 living level-1-to-6 heroes and 30 city guards. It adds
ten real Warriors' Guilds, forty guardhouses, thirty houses and forty Warriors
through original actor creation, original births and native home membership;
ordinary housing and guard spawning continue afterward. It is a synthetic
performance workload, not an authored campaign or ordinary paid construction
qualification. Its original native save is SHA256
`d271672fc9a813fbbd36fd3e226e908b2a5003013b1e577bd758bc06af0a9882`.
The source-only builder in `native/performance/private_kingdom_fixture.cpp`
is not linked into public engines. Use it only in an isolated copied profile
of the bound Holy Chalice input; keep the generated worlds private.
`scripts/inspect-performance-kingdom.mjs INPUT.GMP SHA256 OUTPUT.json` refuses
an unbound save and reports living actors, completion, health and saved AI.

Browser correctness checks use the exact engine actually requested from
`/majesty/MajestyRecomp.wasm`, with HTTP bytes verified against its SHA256.
Updating the root catalog or a second root-level engine copy alone is
insufficient. The new engine restored the large original world, displayed a
stock guardhouse at 200/200 HP, continued combat/tax collection, and exported
an ordinary generated GMP retaining all 111 completed/full-health buildings
and 38 surviving heroes. These correctness trials use V8's `--liftoff-only`
test flag to bound compilation memory; no normal optimizing-browser speedup
is inferred from them. The official Node WASM benchmark uses its normal
compiler. See `deploy/wide-pixel-compare-verification.json` for bound evidence.

## Rejected CPU-band recording experiment

`patches/experimental/recomp-kit-cpu-band-records.patch` is inactive. It records
whole changed row bands for opted-in CPU-only 16-bit surfaces, leaving textures
and Direct3D on exact spans. Correctness tests passed, but the correctly bound
large-kingdom sample gave 23.85 fresh frames/s versus 24.18 with it disabled,
with no meaningful CPU improvement. The guard stopped that trial at 2640 MiB
while opening its menu, before save qualification. A subsequent unchanged
production-engine startup also reached its guard at 2546 MiB. These stops do
not identify the exhausted host resource or prove which allocation caused it.
The experiment remains excluded and the original DirectDraw source is restored.
Earlier apparent comparisons used the old nested engine and were discarded.
No general crash fix or lag-free kingdom-size guarantee is claimed.


## Lessons from other browser ports

Research checked on October 15, 2026 informs these experiments; results from
another engine are not estimates for Majesty.

| Primary source | Relevant technique | Majesty application |
| --- | --- | --- |
| [Qwasm](https://github.com/GMH-Code/Qwasm#notes-on-x86-assembler) | Replace platform assembly with portable C operations and compare equivalent workloads. It also has separate software and WebGL renderers. | Our static translation already avoids general-purpose CPU emulation, but copying rows still executes translated element stores and dirty bookkeeping. A private REP MOVS candidate batches eligible copies while preserving overlap, registers and dirty boundaries. Its full engine passed browser scrolling, native selection and save/reload qualification. |
| [D3Wasm author's technical account](https://www.continuation-labs.com/projects/d3wasm/) | Progressively remove GL emulation layers and stream geometry through a direct browser renderer, keeping a working intermediate build. Long synchronous operations also caused stalls. | Continue removing measured compatibility overhead. Audit remaining pixel uploads and synchronization after the current CPU work. Its historical browser, threading and SIMD limitations are not current platform guidance. |
| [wipEout rewrite author](https://phoboslab.org/log/2023/08/rewriting-wipeout) | Use a small renderer interface, one texture atlas and shared shaders; replace blocking scene loops with browser-driven callbacks. The author identifies one-time static-geometry uploads as a further improvement. | Batch compatible graphics work and reuse resources rather than issuing many tiny operations. Majesty already separates the guest worker and browser loop. A future renderer change still must preserve original sprites, palettes, cursor and immutable frames; the other renderer is not a drop-in replacement. |
| [Emscripten threading guide](https://emscripten.org/docs/porting/pthreads.html) | Keep blocking game work off the browser UI thread and account for synchronous proxy calls. | The SDL host already runs `web_guest` in a worker and `web_frame` on the browser loop. Adding another main-thread proxy blindly is inappropriate; inspect the remaining cross-thread work. |
| [Emscripten graphics optimization guide](https://emscripten.org/docs/optimizing/Optimizing-WebGL.html) | Reduce API traffic, reuse resources, batch work and avoid GPU/CPU waits. | The active browser presenter uses WebGPU, so these are architectural leads, not drop-in GL flags. Preserve immutable frame ownership and native pixels while measuring equivalent upload and submission costs. |
| [Emscripten memory settings](https://emscripten.org/docs/tools_reference/settings_reference.html#growable-arraybuffers) | Threaded growable memory can pay for refreshing JavaScript views. `GROWABLE_ARRAYBUFFERS=1` detects support and retains a fallback; `2` requires the newer API. Heap-growth policies trade extra reserved memory against resize pauses. | The SDK 6.0.10 detection and string-decoding fixes were checked. A private value-`1` build loaded the original world with a growable shared buffer, but crossed the 2400-MiB guard during larger-view resize (2452 MiB observed). It was closed and excluded before a matched performance/save comparison. The qualified fixed-view source and engine were restored; the exact memory source remains unresolved. |
| [OpenTTD browser pacing report](https://github.com/OpenTTD/OpenTTD/issues/15151) | A reported fast-forward problem ties simulation progress to display refresh. | Keep simulation cadence separate from presentation. Judge Majesty changes by pauses, interaction and equivalent kingdom work. This issue supplies an example of the hazard, not a verified solution for our runtime. |

Only the exact-bounds and REP-copy changes qualified in this pass. The memory-view
experiment remains excluded. Neither an
HTTP success nor a fast isolated kernel proves that a large mission feels
responsive. Use matched original mission saves, native selection and menus,
normal save/reload, visible scrolling and bounded resource measurements before
publishing changes. Rewrites to HTML/DOM or a different source language do not
by themselves remove the measured work.
