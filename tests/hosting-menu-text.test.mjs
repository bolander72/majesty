import test from 'node:test';
import assert from 'node:assert/strict';
import {removeMenuTextShadows} from '../web/hosting/menu-text.mjs';

const missing = () => {throw new DOMException('Absent', 'NotFoundError');};
class Directory {
  constructor(entries = {}) {this.entries = entries;}
  async getDirectoryHandle(name) {return this.entries[name] || missing();}
  async getFileHandle(name) {return this.entries[name] ? {getFile: async () => this.entries[name]} : missing();}
  async removeEntry(name) {delete this.entries[name];}
}

test('cleanup removes only known generated resources and preserves custom text and layout', async () => {
  const data = new Directory({
    'textdata.cam': {size: 363864, hash: 'f5cbb50e01c78042366e287dac3db4af66db5bfcffe4a21935f91f6effda0898'},
    'mx_textdata.cam': {size: 139119, hash: 'customized'},
    'UIData_1280_633.dat': {size: 100, hash: 'layout'},
  });
  const root = new Directory({majesty: new Directory({profile: new Directory({Data: data})})});
  const removed = await removeMenuTextShadows({profilePath: 'majesty/profile',
    storage: {getDirectory: async () => root}, digest: async file => file.hash});
  assert.equal(removed, 1);
  assert.equal(data.entries['textdata.cam'], undefined);
  assert.equal(data.entries['mx_textdata.cam'].hash, 'customized');
  assert.equal(data.entries['UIData_1280_633.dat'].hash, 'layout');
});

test('fresh profiles need no cleanup or writes', async () => {
  assert.equal(await removeMenuTextShadows({profilePath: 'majesty/profile',
    storage: {getDirectory: async () => new Directory()}}), 0);
});

test('invalid profiles are refused before touching storage', async () => {
  await assert.rejects(removeMenuTextShadows({profilePath: 'majesty/profile/../game',
    storage: {getDirectory: () => assert.fail()}}), /Invalid menu/);
});

const layout = 'UIData_1920_1080.dat';
const original = {size: 44227, hash: '8f78769a4d4dfec01fd671dc308cd33b1ecacc3cc36c957f4f35743a40932c04'};
const generated = {size: 42687, hash: '1b3cc7452881501288dbcc63bd41804b6aa426de3929705f1402f2604bd1494c'};

function viewport(profileFile = generated, installedFile = original) {
  const data = new Directory({[layout]: profileFile, 'UIData_1280_800.dat': generated});
  const game = new Directory({Data: new Directory({[layout]: installedFile})});
  const save = new Directory();
  const active = new Directory({Data: data, Documents: save});
  const other = new Directory({[layout]: generated});
  const profile = new Directory({Data: other, active});
  const storage = {getDirectory: async () => new Directory({majesty: new Directory({profile})})};
  const options = {profilePath: 'majesty/profile/active', storage, game, digest: async file => file.hash};
  return {options, game, data, save, active, other};
}

test('a previous 1080p session cannot hide the source template on next launch', async () => {
  const {options, game, data, save, active, other} = viewport();
  assert.equal(await removeMenuTextShadows(options), 1);
  assert.equal(data.entries[layout], undefined);
  assert.equal(data.entries['UIData_1280_800.dat'], generated);
  assert.equal(game.entries.Data.entries[layout], original);
  assert.equal(active.entries.Documents, save);
  assert.equal(other.entries[layout], generated);
  assert.equal(await removeMenuTextShadows(options), 0);
});

test('customized, invalid, missing and unverified layouts are preserved', async () => {
  for (const [local, installed] of [
    [original, original], [{...generated, hash: 'custom'}, original],
    [{...generated, size: 1}, original], [generated, {...original, hash: 'custom'}],
    [generated, {...original, size: 1}], [generated, null],
  ]) {
    const {options, data} = viewport(local, installed);
    assert.equal(await removeMenuTextShadows(options), 0);
    assert.equal(data.entries[layout], local);
  }
  const {options, data} = viewport();
  assert.equal(await removeMenuTextShadows({...options, game: undefined}), 0);
  assert.equal(data.entries[layout], generated);
});

test('cancellation or an active layout stops removal', async () => {
  const {options, data} = viewport();
  const controller = new AbortController();
  await assert.rejects(removeMenuTextShadows({...options, signal: controller.signal,
    digest: async file => { if (file === generated) controller.abort(); return file.hash; }}),
    {name: 'AbortError'});
  data.removeEntry = () => {throw new DOMException('In use', 'NoModificationAllowedError');};
  assert.equal(await removeMenuTextShadows(options), 0);
  assert.equal(data.entries[layout], generated);
});
