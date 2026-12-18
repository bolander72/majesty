# Majesty performance and hero durability audit

December 17, 2026 · Local single-player browser build · Baseline `0590f6e`

The largest measured delay was inside engine startup. The SDK produced a
37.4 MB community script library, mostly repeated type information. A rebuild
of the same scripts with one definition per file cut the library to 2.65 MB.
With the hero fixes included, the returning player reached the native menu
in **12.08 seconds**, down from **24.96 seconds**. A crowded mission ran at
about 29 uploads per second in both builds. In a separate 185-hero test,
scrolling averaged 37.9 fresh frames/s with names and 66.4 with names hidden.

## Startup

The trials used the actual player at `/` on localhost, a private preinstalled
collection in browser storage, muted Chrome, an 800 × 600 viewport, Brotli WASM
delivery and HTTP caching disabled. The player still shows the centered
loading screen and enters the game directly. Timing ends at
`majesty-menu-ready`, which follows the native menu signal and two animation
frames. The new `majesty-engine-start` mark runs just before `Module.callMain`.

| Launch | Engine entry | Native menu | Resource requests | World modules |
| --- | ---: | ---: | ---: | ---: |
| Original installed collection | — | 24.955 s | 99 | 67 |
| First launch upgrading that collection | 1.522 s | 13.239 s | 41 | 8 |
| Subsequent launch on the new build | 0.162 s | 12.082 s | 36 | 5 |

These are individual local runs. The 51.6% reduction is for the two installed
states. It excludes a first internet download. A separate instrumented baseline
entered the engine at 251 ms and reached the menu at 25.357 s. Identifying the
content took 25 ms. Disabling engine checksum work in an experiment gave no
material benefit, so all checks remain enabled. With just the script compaction
and lighter root page, a returning launch took 12.184 s.

The default route skips the unused Frontier imports. Query-based launches
retain Frontier route handling, and the memory panel loads on explicit request.
There is still about 12 s of engine startup to investigate. Keep measuring the
native menu signal to avoid counting a loading image as an interactive game.

## First install

| Work | Before | After |
| --- | ---: | ---: |
| Common script library per destination | 37,409,957 B | 2,661,494 B |
| Community patch downloads | 56 | 38 |
| Aggregate requested patch bodies | 234,103,407 B | 84,761,000 B |
| Original game ZIP | 569,806,043 B | 569,806,043 B |
| Local part and whole ZIP verification, two runs | 4.82 / 4.73 s | 3.67 / 3.67 s |

The 63.8% reduction applies only to community patch bodies. HTTP compression
and caching affect wire bytes. Most first-install bytes still come from the
original game. No live first-install speedup was measured.

The installer verifies the stock replacements before downloading, then reuses
immutable files with identical SHA-256 and length within one install. All 56
paths retain their expected names and bytes. The streaming hash reads full
blocks in place and buffers partial blocks. The ZIP measurements used the
same local file in Node with 64 KiB chunks, hashing each of 17 parts and the
complete archive in the same pass. Runs alternated old, new, new, old.

To repeat the offline check, supply a trusted built static directory, the
original ZIP, Node with global File support, unzip and the pinned asset Git
objects in the local repository. This reads 13 original replacements and the
executable, runs the built installer with a local fetch adapter and verifies
every output against the recipe with Node crypto. It writes no player data.

```sh
node scripts/audit-community-install.mjs .vercel/output/static /path/to/original.zip
```

## Crowded gameplay and reload

A private fixture added 20 each of Rangers, Warriors and Rogues through the
game's spawn function to an existing Day 10 Rat Scouts mission. The saved
Day 11 world had 65 living heroes, including five at level 1,000, and 24
completed buildings. The comparison starts from the same save and camera.
The old-script control uses the lighter root page. No fixture or damage
injection runs in the build.

The display ran at 120 Hz. Count fresh 1,920,000-byte texture uploads from the
800 × 600 game, excluding repeated presentations. Take two 15-second samples
per build and compute upload gaps within each sample. Percentiles use the
nearest rank. The reload sample covers another five 15-second windows.

| Sample | Uploads/s | Median gap | 95th percentile | 99th percentile | Worst gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Old scripts and original queue | 28.73 | 38.75 ms | 53.96 ms | 57.35 ms | 60.06 ms |
| Final build | 28.80 | 43.64 ms | 53.74 ms | 55.81 ms | 58.10 ms |
| Final build after save and reload | 28.87 | 38.74 ms | 53.93 ms | 57.57 ms | 70.72 ms |

There was **no meaningful frame-rate gain**. The median gap even increased
in the short head-to-head run. The guard observed peak aggregate browser RSS
of 1,912 and 1,960 MiB in the last two trials. Both ended by operator cleanup.
These short runs cannot establish memory stability over hours or resolve the
earlier host-app crashes.

A separate 30-second comparison isolated WebGPU completion handling. For
3,601 submissions in each run, calls to the underlying queue's
`onSubmittedWorkDone` fell from 11,649 to 4,694. Callers in the same turn can
share a pending completion when no new work intervenes. A submission, write,
external copy or microtask boundary ends reuse. Callbacks, queue limits,
device-loss handling and the game's timing are retained. Fresh frame rates
were 28.80 and 28.70 in that pair.

The native mission advanced through Day 13. A save, browser restart, load,
continued play and second save retained 65 living heroes with AI and 24
completed buildings. To inspect an exported copy, use a fresh JSON path.

```sh
node scripts/inspect-performance-kingdom.mjs INPUT.GMP EXPECTED_SHA256 REPORT.json
```

| Private checkpoint | SHA-256 |
| --- | --- |
| Original Day 10 | `aa09e0d80e89ef521633da0f85ac24a524b8aff11d9223dee72387ee4d98df62` |
| Crowded input | `1e24d7dd2d5ba1c2919e3a7b803e5601713bee142e097f585b249149c44b0160` |
| First save | `cebdbc9d4be9f7baf07cc0ffda2932be641fa81dea6b7c23fe17862004de40fe` |
| Save after reload | `a110446ee0a2a78f1c6bd6fd3c31d1a141209d9a95f2bbdfb06573290bb7228c` |

## Scrolling with 185 heroes

For faster scrolling in a crowd, click the **lower of the two person icons
beside the minimap**. This native button toggles unit names. Health bars
have their own button immediately above it. Both settings retain the player's
choice. The release leaves names enabled for players who use them.

The same private Day 11 save with 185 living heroes with AI and 58 completed
buildings started each test. The original 65-hero fixture gained 40 each of
Rangers, Warriors and Rogues. Spawn scripts were removed before testing.
Each run used a visible 1920 × 1080 game at 120 Hz, five seconds stationary
and three 9.76-second scrolling samples. Move the pointer to the left, right,
bottom and top edge midpoints in order, twice per sample, holding about
1.18 seconds per edge. Pool only gaps within samples.

| Display | Stationary fresh frames/s | Scrolling fresh frames/s | Scrolling p95 gap | Gaps over 50 ms |
| --- | ---: | ---: | ---: | ---: |
| Names and health bars | 26.8 | 37.87 | 42.72 ms | 18 |
| Health bars only | 28.0 | 66.42 | 33.64 ms | 7 |
| Names only | 25.2 | 38.32 | 43.29 ms | 37 |

A separate profiled session measured 29–34, 55 and 34–36 fresh frames/s
as names went on, off and on. Profiling adds overhead. The original
`-useddblit` and `-compatibleblit` options gave 37.94 and 38.62 with names
visible. Neither is enabled. The biggest measured cost here is displaying
unit names. Speeding up that path while retaining the text remains open.

For a settled mission in an owned, guarded test tab, run the probe through
the existing driver, scroll as above, then read the result after 9.76 seconds.

```sh
python3 scripts/run-owned-browser-command.py "$TRIAL" eval "$(cat scripts/measure-gameplay-frames.js)"
python3 scripts/run-owned-browser-command.py "$TRIAL" eval 'window.majestyFrameSample'
```

The probe counts submissions drawing a new composite. Copy-only repeats
and extra uploads are separate. These are submission rates, not physical
display measurements. Hidden, resized and mismatched samples are invalid.
The probe is excluded from the player. The Day 13 save retained all 185
heroes with AI and 58 completed buildings. A fresh launch resumed it with
names visible and measured 364 fresh compositions, 807 repeats and 368
uploads in 9.76 seconds (37.3 fresh frames/s).

| Private checkpoint | SHA-256 |
| --- | --- |
| Day 11, 185 heroes | `020a272e8d0d988b9bb87feb721a303d360372710bffabfdabc075269704c99d` |
| Day 13, after profiling | `581d9a0f6b76a1ecccc6b4e639f94a06767cf12387d5ec6fd12ea616c81e684c` |

### Returning from 1080p

At 1920 × 1080 the generated HUD can shadow the installed source template.
On restart the game rejected that input and retried the layout rebuild
2,105 times over 20 seconds at 1280 × 800, stretching an 800 × 600 image.
The player now removes only the exact generated HUD in the active profile
after verifying the installed fallback. Customized layouts remain untouched.
At 1280 × 800, 1440 × 900 and 1920 × 1080 each resize rebuilt once, with
zero retries during play. A second launch after 1080p also passed. Changing
the internal resolution prevents a direct frame-rate comparison for this fix.

## Level 1,000 durability

The saved Spellsinger had 522 intelligence, 7 vitality and 98 melee, parry and
dodge. Its HP progression matched both the original roll and
`native/cheats/instant_level.h`. With a bonus of
`max(1, floor(vitality / 4))`, each level grants the bonus plus one plus a
random integer from zero to bonus minus one. At 7 vitality that is always
2 HP. Intelligence growth leaves vitality unchanged. The saved stats did
not show a lost level-up or an incorrect display value.

| Level 1,000 hero | Original maximum HP | Reloaded maximum HP |
| --- | ---: | ---: |
| Spellsinger | 2,009 | 4,000 |
| Alchemist | 4,997 | 4,997 |
| Warrior | 6,495 | 6,495 |
| Warrior | 8,017 | 8,017 |
| Dark Paladin | 8,020 | 8,020 |

**Balance choice.** At levels 100 through 1,000, Spellsingers and Troubadours
get a minimum maximum HP of four times their level. This keeps them below the
front-line heroes in the sample. An eligible hero below the minimum can see
a step up at level 100 or on the first AI update after loading an older game.
The script increases current and maximum HP by the same positive difference.
It skips dead heroes and records the last checked level as an ordinary agent
attribute, `MJPSupportHealthLevel`. The adjustment persists in subsequent saves.
There is no save conversion, offline save edit or change to the level-up rolls.

A separate in-engine test removed 250 HP before calling the adjustment twice.
Exactly 250 HP were still missing afterward. The Spellsinger kept its
intelligence, vitality and level marker after reloading. The Troubadour shares
the same rule but did not have a separate high-level combat trial.

**Arithmetic fix.** The script VM's signed fixed-point range makes
`HP * 100` unsafe above 20,971 HP. Forty community retreat calls and two
healing evaluations now use safe percentage arithmetic for large values.
The original retreat threshold includes equality. The engine returned 62
for 50,000 of 80,000 HP in the controlled test. The lower-HP Spellsinger
could not have triggered that overflow. The stock script lookup outside
these community calls still needs a separate engine-level change.

No reported death was directly reproduced. The original attack logic includes
critical hits based on the target's maximum HP, which can still be lethal.
Those rules, the existing Phantom resilience treatment and stock class
progression remain in place. Before extending class bonuses, record the
attacker, attack type, resistance, current HP and damage on an actual death.

## How the build reproduces the SDK output

The original SDK accumulated argument and local type records across
definitions in the merged source. Splitting that file into 1,052 inputs
reduced the symbol table including its header and trailer from 34,887,372
to 129,832 bytes. Padding
preserved line numbers. The entire code section matched after normalizing
the fixed-width source names, and the DAT section was identical. Both
compilations had 1,108 definitions. With the three new health helpers the
SDK produced 1,111. Base and expansion outputs were byte-identical across
the three compilations.

The Git build reconstructs that first compact output from the pinned public
library using only the type-list lengths and file ordering in
`deploy/community-sdk-layout.json`. It applies the 3,058-byte BSDIFF40 delta
between the two independent compact SDK builds. The standard-library builder
checks exact lengths and hashes at each step, including the authored inputs,
and serves the result once at a same-origin URL containing its digest.
Both Data and DataMX point there. No Wine environment, private source, test
spawn hooks or personal saves are part of the site.

| Common library | SHA-256 |
| --- | --- |
| Pinned public input | `d0902fa5653d87cd6c5e0d57eb02941ffa3c5c9c3a166d5aca74be8d04b5c741` |
| Compact, unchanged rules | `df103c7a18dcf631056a34b8e062f9d3197f33d8285fc769332826e7bf260d34` |
| Compact with health changes | `26fe198c8b3baa52f7a18596dcc47d0cdf7aef25de7cc6a8f29f22526337c45e` |

For an independent rebuild, use the verified creator stage, its original
compiler proof and three matching SDK outputs. Run the following once for
each variant in fresh directories. Add `--health` to the preparation command
for the second variant. Run one compiler at a time.

```sh
python3 scripts/prepare-compact-community.py \
  --source "$CREATOR" --compiled "$ORIGINAL_OUTPUT" --out "$STAGE"

python3 scripts/compile-community-guild-gpl.py \
  --source "$STAGE" --out "$SDK_OUTPUT" --manager "$MANAGER" \
  --compiler "$SDK/Gplbcc.exe" --wine "$WINE" --wineserver "$WINESERVER" \
  --wine-arch win64
```

To check the layout, use `sdk_layout(original, compact)` from
`scripts/lib/compact_community.py` with the two common.bcd byte strings.
Serialize with Python's default `json.dumps` plus a newline. Regenerate the
delta with `bsdiff4.diff(compact, health)` from bsdiff4 1.4.4. Compare all
three SDK libraries, the layout and the patch before updating any pins.

## Validation and rollout

- A clean build using only Git-tracked files matched the browser-tested site
  byte for byte. The unmodified engine has decompressed SHA-256
  `e37eb16601316c3322018e54391414bee3c63bb92366921b3dabd6ba0bb1c1f8`.
- 180 focused Node tests passed, covering hosting, content, backups, memory,
  controls and launch routes. The backup suite expects a historical staged
  directory. An isolated test copy pointed that directory at the actual
  rebuilt static files and used the project-patched kit player.
- 121 focused Python tests and 48 subtests passed, including release checks,
  SDK reconstruction, helper arithmetic, class selection and source drift.
- The official one-job macOS `instant_hero_level_tests` target passed 43,208
  checks. The isolated test kit used the original DirectX CMake list because
  the browser patch referred to an unavailable DirectPlay source file. This
  standalone arithmetic test has no DirectPlay dependency. No native engine
  rebuild or generated translation edit was needed.
- The updater accepts the previous published common library and retains
  custom-file refusal. Going back to a build predating these hashes can
  trigger that refusal. For rollback, release a compatible updater that
  recognizes the new hashes. Preserve profiles and expect saved HP to persist.
- All browser measurements were local. Cold-network timing, a multi-hour
  soak and live gameplay on the hosted preview remain outstanding.
