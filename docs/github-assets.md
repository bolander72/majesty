# GitHub asset distribution

The Majesty repository is public at Mike's request. Runtime, artwork, original
game data and the qualified Wayfinder/Lost Trail resources are stored on its
`codex/assets` branch. The source and Vercel deployment stay on `main`.
The asset branch disables automatic Vercel deployments, keeping the large
payload out of source builds and preview jobs. No Git LFS is used.

The original 569806043-byte ZIP is split into seventeen files of at most 32 MiB.
`deploy/automatic-assets.json` pins their Git commit, sizes and SHA256 digests.
The import worker starts at most one request ahead and streams the responses
in order into one OPFS ZIP. It checks each part and the complete archive
before import. The same worker prepares and verifies the community files.
Failed, reordered or truncated downloads abort without importing game data.
No part or whole archive is buffered in JavaScript memory.

`deploy/hosted-release.json`, `deploy/loading-art.json` and
`deploy/content-release.json` pin the other resources. Their bytes and engine
hashes are unchanged. The build validates the engine history against
`deploy/visible-names-release.json` and `deploy/loading-and-labels-release.json`,
then downloads only the JavaScript and Brotli WASM pair pinned in
`deploy/script-stream-release.json`. The original
resource bundle stays in place. Fresh browsers download the large archive
and patches directly from GitHub. Vercel serves the built player.
Returning players reuse their installed collections and existing save paths.

When updating assets, create an immutable commit on `codex/assets`, verify the
public raw file responses, and update source manifests to that commit. Never
put player saves, credentials or test browser profiles on the public branch.
Keep hashes and original SDK/compiler qualification bindings intact.

Five earlier engine releases are preserved in `assets/historical/`, indexed
by `historical-assets.json` on the asset branch. All migrated Blob objects are
retired after replacement hash checks and a fresh complete browser import.
Older fixed deployment snapshots can contain retired Blob URLs; rebuild them
with the current distribution manifests when using an archived engine.

Legacy Blob URL validation remains for older edition manifests, but active
deployment manifests use GitHub. Moving files does not erase bandwidth usage
already recorded for the current billing period. Vercel still serves the small
built player/frontend; large game downloads bypass Vercel Blob.
