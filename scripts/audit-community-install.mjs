#!/usr/bin/env node
// Exercise a built site's installer offline against an original ZIP and local
// Git objects. No browser, installation, player profile or save is modified.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {createReadStream} from 'node:fs';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const [site, zip] = process.argv.slice(2);
assert.ok(site && zip, 'Usage: audit-community-install.mjs BUILT_STATIC_DIR ORIGINAL_ZIP');
const local = path => pathToFileURL(resolve(site, path));
const {buildDerivedFiles, derivedDescriptor} = await import(local('hosting/derived-assets.mjs'));
const {COMMUNITY_STORAGE_ID, COMMUNITY_REPLACEMENTS} = await import(local('content/community-files.mjs'));
const {Sha256} = await import(local('world/sha256.mjs'));
const assets = JSON.parse(await readFile(local('hosting/automatic-assets.json'), 'utf8'));
const recipe = derivedDescriptor(assets, COMMUNITY_STORAGE_ID);
const original = assets.games.majesty;

// Run the streaming implementation on the same data twice, once for the
// individual parts and once for the entire archive, as the installer does.
const start = performance.now();
const whole = new Sha256();
let part = new Sha256(), position = 0, index = 0, total = 0;
for await (const data of createReadStream(zip, {highWaterMark: 65536})) {
  whole.update(data);
  total += data.length;
  for (let at = 0; at < data.length;) {
    const expected = original.parts[index];
    assert.ok(expected && expected.bytes > position, 'Unexpected ZIP length');
    const size = Math.min(data.length - at, expected.bytes - position);
    part.update(data.subarray(at, at + size));
    at += size;
    position += size;
    if (position === expected.bytes) {
      assert.equal(part.hex(), expected.sha256, 'ZIP part ' + index);
      part = new Sha256();
      index++;
      position = 0;
    }
  }
}
assert.equal(total, original.bytes);
assert.equal(index, original.parts.length);
assert.equal(whole.hex(), original.sha256);
const archiveMs = Math.round(performance.now() - start);

const options = {maxBuffer: 70 * 1024 * 1024};
const base = ['MajestyHD - Old.exe', ...Object.keys(COMMUNITY_REPLACEMENTS)].map(path => ({
  path, file: new File([execFileSync('unzip', ['-p', resolve(zip), path], options)], path.split('/').at(-1)),
}));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const hashes = new Set();
let bytes = 0;
async function fetchFile(url) {
  // Read only pinned paths. The installer still checks length and SHA-256.
  let raw;
  if (/^\/hosting\/[a-f0-9]{64}\.bcd$/.test(url)) {
    raw = await readFile(local(url.slice(1)));
  } else {
    const match = /^https:\/\/raw\.githubusercontent\.com\/bolander72\/majesty\/([a-f0-9]{40})\/(assets\/[A-Za-z0-9_./-]+)$/.exec(url);
    assert.ok(match, 'Expected an immutable Git asset');
    raw = execFileSync('git', ['show', match[1] + ':' + match[2]], options);
  }
  const hash = sha256(raw);
  assert.ok(!hashes.has(hash), 'Duplicate download ' + hash);
  hashes.add(hash);
  bytes += raw.length;
  return new Response(raw);
}
const files = await buildDerivedFiles(base, recipe, {fetchFile});
for (const patch of recipe.patches) {
  const {file} = files.find(entry => entry.path === patch.path);
  assert.equal(file.size, patch.bytes, patch.path);
  assert.equal(file.name, patch.path.split('/').at(-1), patch.path);
  assert.equal(sha256(Buffer.from(await file.arrayBuffer())), patch.sha256, patch.path);
}
console.log(JSON.stringify({archiveMs, archiveBytes: total, parts: index, replacements: base.length - 1,
  destinations: recipe.patches.length, downloads: hashes.size, patchBytes: bytes}));
