import {Sha256} from '../world/sha256.mjs';
import {derivedDescriptor, collectGameFiles, buildDerivedFiles} from './derived-assets.mjs';
import {assetUrl} from './asset-url.mjs';
import {refreshCommunityScripts} from './community-updates.mjs';

export function assetDescriptor(value, id) {
  const record = value?.games?.[id];
  if (value?.format !== 'majesty-automatic-assets-v1' || !record
      || !Number.isSafeInteger(record.bytes) || record.bytes <= 0 || record.bytes > 1024 ** 3
      || !/^[a-f0-9]{64}$/.test(record.sha256)) throw Error('Automatic game assets are unavailable.');
  if (record.parts !== undefined) {
    if (record.url !== undefined || !Array.isArray(record.parts) ||
        record.parts.length < 1 || record.parts.length > 64)
      throw Error('Invalid game asset parts.');
    const seen = new Set();
    let bytes = 0;
    const parts = record.parts.map(part => {
      const url = assetUrl(part.url);
      if (!Number.isSafeInteger(part.bytes) || part.bytes < 1 || part.bytes > 50 * 1024 * 1024 ||
          !/^[a-f0-9]{64}$/.test(part.sha256) || seen.has(url))
        throw Error('Invalid game asset part.');
      seen.add(url); bytes += part.bytes;
      return {...part, url};
    });
    if (bytes !== record.bytes) throw Error('Game asset parts size differs.');
    return {...record, parts};
  }
  return {...record, url: assetUrl(record.url)};
}

export async function downloadAssets(record, folder, {fetchFile = fetch, signal, progress = () => {}} = {}) {
  const filename = record.sha256 + '.zip';
  const handle = await folder.getFileHandle(filename, {create: true});
  const writer = await handle.createWritable();
  let reader;
  const controller = new AbortController();
  const cancel = () => controller.abort(signal.reason);
  signal?.addEventListener('abort', cancel, {once: true});
  try {
    signal?.throwIfAborted();
    let bytes = 0;
    const hash = new Sha256();
    // Overlap one request's connection and response headers with verification
    // of the previous part. Only the current body has a reader. Catch a fast
    // failure here so it cannot reject unobserved while the writer is busy.
    const parts = record.parts || [record];
    const request = async part => {
      try {
        return {response: await fetchFile(part.url, {signal: controller.signal, credentials: 'omit'})};
      } catch (error) { return {error}; }
    };
    let pending = request(parts[0]);
    for (let i = 0; i < parts.length; ++i) {
      const part = parts[i];
      const result = await pending;
      signal?.throwIfAborted();
      if ('error' in result) throw result.error;
      const {response} = result;
      if (!response.ok || !response.body) throw Error('Game assets could not be downloaded.');
      if (i + 1 < parts.length) pending = request(parts[i + 1]);
      reader = response.body.getReader();
      let partBytes = 0;
      const partHash = new Sha256();
      for (;;) {
        signal?.throwIfAborted();
        const {done, value} = await reader.read();
        if (done) break;
        bytes += value.length; partBytes += value.length;
        if (bytes > record.bytes || partBytes > part.bytes) throw Error('Game asset size differs.');
        hash.update(value); partHash.update(value);
        await writer.write(value);
        progress(bytes, record.bytes);
      }
      if (partBytes !== part.bytes || partHash.hex() !== part.sha256)
        throw Error('Game asset verification failed.');
    }
    if (bytes !== record.bytes || hash.hex() !== record.sha256)
      throw Error('Game asset verification failed.');
    signal?.throwIfAborted();
    await writer.close();
    return await handle.getFile();
  } catch (error) {
    controller.abort();
    await reader?.cancel().catch(() => {});
    await writer.abort().catch(() => {});
    await folder.removeEntry(filename).catch(() => {});
    throw error;
  } finally {
    signal?.removeEventListener('abort', cancel);
  }
}

export async function ensureAutomaticAssets(id, {
  status, importZip, importFiles, signal, progress, storage = navigator.storage, locks = navigator.locks,
  fetchFile = fetch, download = downloadAssets, derive,
}) {
  if ((await status(id))?.status?.state === 'ready') {
    if (id === 'majesty-community-guilds-v1')
      await refreshCommunityScripts({storage, locks, fetchFile, signal});
    return;
  }
  if (!locks?.request) throw Error('This browser cannot prepare the game files.');
  if (['majesty-wayfinder', 'majesty-lost-trail', 'majesty-lost-trail-v2', 'majesty-alchemist-v1-campaign3', 'majesty-alchemist-demo-v1', 'majesty-community-guilds-v1'].includes(id)) {
    const response = await fetchFile(new URL('./automatic-assets.json', import.meta.url), {signal});
    if (!response.ok) throw Error('Automatic content is unavailable.');
    const recipe = derivedDescriptor(await response.json(), id);
    if (!derive && typeof importFiles !== 'function') throw Error('Content preparation is unavailable.');
    await ensureAutomaticAssets(recipe.baseId, {status, importZip, importFiles, signal, progress, storage, locks, fetchFile, download});
    return locks.request('majesty-automatic-game-assets', {mode: 'exclusive', signal}, async () => {
      if ((await status(id))?.status?.state === 'ready') return;
      if (derive) {
        await derive(id, recipe);
      } else {
        let game = await storage.getDirectory();
        for (const name of [recipe.baseId, 'game']) game = await game.getDirectoryHandle(name);
        const files = await buildDerivedFiles(await collectGameFiles(game), recipe, {fetchFile, signal});
        await importFiles(id, files);
      }
      if ((await status(id))?.status?.state !== 'ready') throw Error('Content preparation did not finish.');
    });
  }
  return locks.request('majesty-automatic-game-assets', {mode: 'exclusive', signal}, async () => {
    if ((await status(id))?.status?.state === 'ready') return;
    const response = await fetchFile(new URL('./automatic-assets.json', import.meta.url), {signal});
    if (!response.ok) throw Error('Automatic game assets are not configured yet.');
    const record = assetDescriptor(await response.json(), id);
    const root = await storage.getDirectory();
    const folder = await root.getDirectoryHandle('majesty-asset-downloads', {create: true});
    try {
      const blob = await download(record, folder, {fetchFile, signal, progress});
      signal?.throwIfAborted();
      await importZip(id, new File([blob], 'Majesty.zip', {type: 'application/zip'}));
      if ((await status(id))?.status?.state !== 'ready') throw Error('Game preparation did not finish.');
    } finally { await folder.removeEntry(record.sha256 + '.zip').catch(() => {}); }
  });
}
