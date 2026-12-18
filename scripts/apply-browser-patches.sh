#!/bin/bash
# Prepare the pinned upstream checkout without installing tools or launching a build.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
project="${1:?Expected the Majesty Recomp checkout}"
kit="$project/kit"
patches="$root/patches"

apply_patch_file() {
  if git -C "$1" apply --check "$2" 2>/dev/null; then
    git -C "$1" apply "$2"
  elif ! git -C "$1" apply --reverse --check "$2" 2>/dev/null; then
    echo "Cannot apply $2 in $1. Local changes were preserved." >&2
    exit 1
  fi
}

# These patches overlap inside runtime_tests.cpp. Check the whole sequence
# together on a previously prepared checkout, including partial upgrades.
stack=("$patches/recomp-kit-browser.patch" "$patches/recomp-kit-startup-import-copy.patch"
       "$patches/recomp-kit-call-return-cache.patch")
if ! cat "${stack[@]}" | git -C "$kit" apply --reverse --check - 2>/dev/null; then
  if ! cat "${stack[@]:0:2}" | git -C "$kit" apply --reverse --check - 2>/dev/null; then
    apply_patch_file "$kit" "${stack[0]}"
    apply_patch_file "$kit" "${stack[1]}"
  fi
  apply_patch_file "$kit" "${stack[2]}"
fi

for name in browser-sources audio-channel-lifetime audio-channel-lifetime-tests text-row-tracking; do
  apply_patch_file "$kit" "$patches/recomp-kit-$name.patch"
done
if [ ! -e "$kit/host/button_latch.h" ]; then
  cp "$patches/browser-button-latch.h" "$kit/host/button_latch.h"
fi
apply_patch_file "$project" "$patches/majesty-browser-defaults.patch"
# Authored adapters are absent from the pinned upstream. Preserve existing edits.
for source in "$root/native/browser/"*; do
  target="$project/$(basename "$source")"
  if [ ! -e "$target" ]; then cp "$source" "$target"; fi
done
apply_patch_file "$project" "$patches/majesty-menu-version-label.patch"
cp "$root/native/cheats/instant_level.h" "$project/majesty-instant-level.h"
cp "$patches/majesty-cheats.h" "$project/majesty-cheats.h"
apply_patch_file "$project" "$patches/majesty-cheats.patch"
