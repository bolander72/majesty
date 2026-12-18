import {COMMUNITY_STORAGE_ID} from '../content/community-files.mjs';
import {launcherClient} from './launcher-client.mjs';
import {ensureAutomaticAssets} from './automatic-assets.mjs';

// Retired collections remain available for backups. A qualified catalog may
// mount community data while retaining Majesty's original profile identity.
export async function prepareRootPlayer({search = location.search,
  openClient = launcherClient, ensureAssets = ensureAutomaticAssets, signal} = {}) {
  const client = await openClient({signal});
  try {
    const game = client.games?.find(game => game.id === 'majesty');
    if (!game) throw Error('The original game configuration is unavailable.');
    const prepare = id => ensureAssets(id, {
      status: gameId => client.status(gameId),
      importZip: (gameId, file) => client.importZip(gameId, file),
      importFiles: (gameId, files) => client.importFiles(gameId, files),
      signal, download: client.download, derive: client.derive,
    });
    if ((await client.status('majesty'))?.status?.state !== 'ready') await prepare('majesty');
    signal?.throwIfAborted();
    const {contentStorageId, defaultContentStorageId, ...original} = game;
    const contentId = game.defaultContentStorageId;
    if (['majesty-alchemist-v1-campaign3', 'majesty-alchemist-demo-v1', COMMUNITY_STORAGE_ID].includes(contentId)) {
      if (!client.games.some(item => item.id === contentId))
        throw Error('The configured community collection is unavailable.');
      await prepare(contentId);
      signal?.throwIfAborted();
      return [{...original, contentStorageId: contentId}];
    }
    return [original];
  } finally { client.close(); }
}
