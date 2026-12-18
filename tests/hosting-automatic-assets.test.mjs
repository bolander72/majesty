import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {assetDescriptor, downloadAssets, ensureAutomaticAssets} from '../web/hosting/automatic-assets.mjs';

const raw = new TextEncoder().encode('test game data');
const record = {url: 'https://example.public.blob.vercel-storage.com/game.zip',
  bytes: raw.length, sha256: createHash('sha256').update(raw).digest('hex')};
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const github = 'https://raw.githubusercontent.com/bolander72/majesty/' + 'a'.repeat(40) + '/assets/';
const pieces = [raw.subarray(0, 5), raw.subarray(5)];
const split = {bytes: raw.length, sha256: record.sha256,
  parts: pieces.map((bytes, n) => ({url: github + `part-${n}.bin`, bytes: bytes.length, sha256: digest(bytes)}))};

function storage() {
  const state = {writes: [], closed: false, aborted: false, removed: false};
  const folder = {
    getFileHandle: async () => ({
      createWritable: async () => ({
        write: async b => state.writes.push(b), close: async () => { state.closed = true; },
        abort: async () => { state.aborted = true; },
      }),
      getFile: async () => new Blob(state.writes),
    }),
    removeEntry: async () => { state.removed = true; },
  };
  return {state, folder};
}

test('automatic loading accepts only pinned, bounded, public asset locations', () => {
  assert.equal(assetDescriptor({format: 'majesty-automatic-assets-v1', games: {majesty: record}}, 'majesty').url,
    record.url);
  for (const change of [{url: 'http://example.com/game.zip'}, {url: record.url + '?secret=token'},
    {bytes: 2 ** 31}, {sha256: 'invalid'}]) {
    assert.throws(() => assetDescriptor({format: 'majesty-automatic-assets-v1',
      games: {majesty: {...record, ...change}}}, 'majesty'));
  }
});

test('download is streamed to storage and verified before import', async () => {
  const {state, folder} = storage();
  const blob = await downloadAssets(record, folder, {fetchFile: async () => new Response(raw)});
  assert.equal(await blob.text(), 'test game data');
  assert.equal(state.closed, true);
  assert.equal(state.aborted, false);
});

test('corrupt or truncated assets are removed and never accepted', async () => {
  for (const bytes of [raw.subarray(0, 4), new Uint8Array(raw.length)]) {
    const {state, folder} = storage();
    await assert.rejects(downloadAssets(record, folder, {fetchFile: async () => new Response(bytes)}),
      /verification failed/);
    assert.equal(state.aborted, true);
    assert.equal(state.removed, true);
    assert.equal(state.closed, false);
  }
});

test('an oversized response is stopped before storing the unexpected bytes', async () => {
  const {state, folder} = storage();
  await assert.rejects(downloadAssets(record, folder, {
    fetchFile: async () => new Response(new Uint8Array(raw.length + 1)),
  }), /size differs/);
  assert.equal(state.writes.length, 0);
  assert.equal(state.removed, true);
});

test('returning players use their cached game without fetching assets again', async () => {
  await ensureAutomaticAssets('majesty', {status: async () => ({status: {state: 'ready'}}),
    importZip: () => assert.fail(), fetchFile: () => assert.fail(), storage: null, locks: null});
});

test('GitHub parts require immutable project URLs, unique parts and an exact total size', () => {
  const descriptor = value => assetDescriptor({format: 'majesty-automatic-assets-v1', games: {majesty: value}}, 'majesty');
  assert.equal(descriptor(split).parts.length, 2);
  for (const edit of [r => {r.parts[0].url = github.replace('a'.repeat(40), 'main') + 'file';},
    r => {r.parts[0].url = github.replace('bolander72', 'unrelated') + 'file';},
    r => {r.parts[0].url += '?token=secret';}, r => {r.parts[0].sha256 = 'invalid';},
    r => {r.parts[0].bytes++;}, r => {r.parts[0].bytes = 100 * 1024 * 1024;},
    r => {r.parts[1] = r.parts[0];}, r => {r.url = record.url;}, r => {r.parts = [];}]) {
    const bad = structuredClone(split); edit(bad); assert.throws(() => descriptor(bad));
  }
});

test('parts concatenate in order with bounded writes and preserve the original ZIP digest', async () => {
  const {state, folder} = storage(); let at = 0;
  const blob = await downloadAssets(split, folder, {fetchFile: async url => {
    assert.equal(url, split.parts[at].url); return new Response(pieces[at++]);
  }});
  assert.equal(await blob.text(), 'test game data');
  assert.equal(at, 2); assert.equal(state.closed, true);
});

test('corruption, truncation, reordered parts and a wrong complete digest never finish the download', async () => {
  for (const problem of ['corrupt', 'truncated', 'reordered', 'complete']) {
    const {state, folder} = storage(); let at = 0; const plan = structuredClone(split);
    if (problem === 'reordered') plan.parts.reverse();
    if (problem === 'complete') plan.sha256 = '0'.repeat(64);
    await assert.rejects(downloadAssets(plan, folder, {fetchFile: async () => {
      const index = problem === 'reordered' ? 1 - at++ : at++;
      const bytes = index === 1 && problem === 'corrupt' ? new Uint8Array(pieces[1].length) :
        index === 1 && problem === 'truncated' ? pieces[1].subarray(1) : pieces[index];
      return new Response(bytes);
    }}), /verification failed/);
    assert.equal(state.closed, false); assert.equal(state.aborted, true); assert.equal(state.removed, true);
  }
});

const chunks = [raw.subarray(0, 4), raw.subarray(4, 9), raw.subarray(9)];
const three = {...split, parts: chunks.map((bytes, n) =>
  ({url: github + n, bytes: bytes.length, sha256: digest(bytes)}))};

test('only one part is requested ahead of ordered writes', async () => {
  const {folder} = storage();
  let at = 0;
  const reports = [];
  const file = await downloadAssets(three, folder, {
    fetchFile: async (url, {credentials}) => {
      assert.equal(credentials, 'omit');
      assert.equal(url, three.parts[at].url);
      return new Response(chunks[at++]);
    },
    progress: (done, total) => reports.push([at, done, total]),
  });
  assert.deepEqual(reports, [[2, 4, 14], [3, 9, 14], [3, 14, 14]]);
  assert.deepEqual(new Uint8Array(await file.arrayBuffer()), raw);
});

test('failed or cancelled downloads release the next request and the unfinished archive', async () => {
  for (const failure of ['corrupt', 'cancel', 'next request failed']) {
    const {state, folder} = storage();
    const abort = new AbortController();
    const signals = [];
    const download = downloadAssets(three, folder, {
      signal: abort.signal,
      fetchFile: async (_, {signal}) => {
        signals.push(signal);
        if (signals.length === 1)
          return new Response(failure === 'corrupt' ? new Uint8Array(4) : chunks[0]);
        if (failure === 'next request failed') throw Error(failure);
        return new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason)));
      },
      progress: () => { if (failure === 'cancel') abort.abort(); },
    });
    await assert.rejects(download, /verification failed|aborted|next request failed/i);
    assert.equal(signals.length, 2);
    assert.ok(signals[1].aborted);
    assert.ok(state.removed && state.aborted && !state.closed);
  }
});

test('a first install imports only a completed worker download and always cleans up', async () => {
  for (const fail of [false, true]) {
    const {state, folder} = storage();
    let ready = false;
    const install = ensureAutomaticAssets('majesty', {
      status: async () => ({status: {state: ready ? 'ready' : 'missing'}}),
      locks: {request: (_, options, run) => run()},
      storage: {getDirectory: async () => ({getDirectoryHandle: async () => folder})},
      fetchFile: async () => Response.json({format: 'majesty-automatic-assets-v1', games: {majesty: split}}),
      download: async (plan, target) => {
        assert.deepEqual(plan, split);
        assert.equal(target, folder);
        if (fail) throw Error('worker failed');
        return new Blob([raw]);
      },
      importZip: async (id, file) => {
        assert.equal(id, 'majesty');
        assert.equal(file.name, 'Majesty.zip');
        assert.equal(await file.text(), 'test game data');
        ready = true;
      },
    });
    if (fail) await assert.rejects(install, /worker failed/);
    else await install;
    assert.equal(ready, !fail);
    assert.ok(state.removed);
  }
});
