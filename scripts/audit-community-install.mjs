#!/usr/bin/env node
// Exercise a built site's installer offline against an original ZIP and local
// Git objects. No browser, installation, player profile or save is modified.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {createReadStream} from 'node:fs';
import {readFile, stat} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const [site, zip] = process.argv.slice(2);
assert.ok(site && zip, 'Usage: audit-community-install.mjs BUILT_STATIC_DIR ORIGINAL_ZIP');
const local = path => pathToFileURL(resolve(site, path));
const {derivedDescriptor} = await import(local('hosting/derived-assets.mjs'));
const {COMMUNITY_STORAGE_ID, COMMUNITY_REPLACEMENTS} = await import(local('content/community-files.mjs'));
const {assetDescriptor} = await import(local('hosting/automatic-assets.mjs'));
const assets = JSON.parse(await readFile(local('hosting/automatic-assets.json'), 'utf8'));
const recipe = derivedDescriptor(assets, COMMUNITY_STORAGE_ID);
const original = assetDescriptor(assets, 'majesty');

// Stream the original ZIP through the same bounded downloader as the import
// worker. Validate order and total length without writing a second local copy.
assert.equal((await stat(zip)).size, original.bytes);
const start = performance.now();
let index = 0, total = 0, position = 0, committed = false;
const folder = {
  getFileHandle: async () => ({
    createWritable: async () => ({
      write: async chunk => { total += chunk.length; },
      close: async () => { committed = true; },
      abort: async () => {},
    }),
    getFile: async () => ({size: total}),
  }),
  removeEntry: async () => {},
};
// Run the generated worker handler in this isolated Node process. Only the
// local range source and the OPFS sink are substituted.
globalThis.onmessage = null;
let reply;
globalThis.postMessage = message => { if (message.id) reply = message; };
await import(local('worker.js'));
const network = globalThis.fetch;
try {
  globalThis.fetch = async (url, {signal}) => {
    const expected = original.parts[index++];
    assert.equal(url, expected.url);
    const start = position;
    position += expected.bytes;
    return new Response(createReadStream(zip, {start, end: position - 1, signal, highWaterMark: 65536}));
  };
  await globalThis.onmessage({data: {id: 1, cmd: 'download', record: original, folder}});
} finally {
  globalThis.fetch = network;
}
assert.equal(reply.id, 1);
assert.ifError(reply.error);
assert.ok(committed);
assert.equal(reply.result.size, original.bytes);
assert.equal(index, original.parts.length);
const archiveMs = Math.round(performance.now() - start);

const options = {maxBuffer: 70 * 1024 * 1024};
// Include a real entry from each other required directory for import planning.
const base = ['MajestyHD - Old.exe', ...Object.keys(COMMUNITY_REPLACEMENTS),
  'Quests/VampiricRevenge_Text.xml', 'QuestsMX/mx_Freestyle.mqxml', 'Music/EpicQuest.mp3'].map(path => ({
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
// Run the worker's actual import with a read-only source and a write-only
// destination that checks each output without retaining a second collection.
const game = JSON.parse(await readFile(local('games.json'), 'utf8')).find(g => g.id === COMMUNITY_STORAGE_ID);
const written = new Map();
function directory(path = '') {
  return {
    getDirectoryHandle: async name => directory(path + name + '/'),
    async *entries() {
      assert.equal(path, 'majesty/game/');
      for (const entry of base)
        yield [entry.path, {kind: 'file', getFile: async () => entry.file}];
    },
    removeEntry: async name => { assert.equal(path + name, game.id + '/game/.stamp'); },
    getFileHandle: async (name, {create}) => {
      assert.ok(path.startsWith(game.id + '/game/'));
      if (!create) throw new DOMException('Empty destination', 'NotFoundError');
      const hash = createHash('sha256');
      let size = 0;
      return {createSyncAccessHandle: async () => ({
        truncate: n => assert.equal(n, 0), flush() {},
        write(chunk, {at}) {
          assert.equal(at, size);
          size += chunk.length;
          hash.update(chunk);
          return chunk.length;
        },
        close: () => written.set((path + name).slice((game.id + '/game/').length),
          {bytes: size, sha256: hash.digest('hex')}),
      })};
    },
  };
}
Object.defineProperty(navigator, 'storage', {configurable: true, value: {getDirectory: async () => directory()}});
try {
  globalThis.fetch = fetchFile;
  await globalThis.onmessage({data: {id: 2, cmd: 'derive', game, recipe}});
} finally {
  globalThis.fetch = network;
  delete navigator.storage;
}
assert.equal(reply.id, 2);
assert.ifError(reply.error);
assert.equal(reply.result.result, 'done', JSON.stringify(reply.result));
for (const {path, bytes, sha256} of recipe.patches)
  assert.deepEqual(written.get(path), {bytes, sha256}, path);
assert.equal(written.get('.stamp').sha256, sha256(game.sha256 + '\n'));
console.log(JSON.stringify({archiveMs, archiveBytes: total, parts: index, replacements: Object.keys(COMMUNITY_REPLACEMENTS).length,
  destinations: recipe.patches.length, downloads: hashes.size, patchBytes: bytes}));
