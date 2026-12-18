import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
policy = runpy.run_path(str(ROOT / 'scripts/lib/visible_names_release.py'))
digest = policy['digest']
install = policy['install']


class VisibleNamesReleaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / 'output'
        self.deploy = self.root / 'deploy'
        self.deploy.mkdir()
        self.bundle = self.out / 'static/majesty'
        self.bundle.mkdir(parents=True)
        self.old = digest(b'old wasm')['sha256']
        self.new = digest(b'new wasm')['sha256']
        self.files = {'MajestyRecomp.js': b'new glue', 'MajestyRecomp.wasm.br': b'compressed module'}
        prior = {}
        for name, raw in {**self.files, 'MajestyRecomp.data': b'resources'}.items():
            (self.bundle / name).write_bytes(b'original ' + raw)
            prior['static/majesty/' + name] = digest(b'original ' + raw)
        (self.deploy / 'guild-usability-release.json').write_text(json.dumps({'productionFiles': prior}))
        (self.deploy / 'guild-usability-verification.json').write_text(json.dumps(
            {'engine': {'MajestyRecomp.wasm': {'sha256': self.old}}}))
        self.release = dict(format='majesty-visible-names-v1', assetCommit='1' * 40,
                            engine={'sha256': self.new}, previousEngine=self.old, bindings={},
                            verification=dict(originalResourceBundle=prior['static/majesty/MajestyRecomp.data'],
                                              saveReload=True),
                            payloads={k: digest(v) for k, v in self.files.items()})
        for name in ('config.json', 'static/games.json', 'static/index.html'):
            before = self.old + prior['static/majesty/MajestyRecomp.js']['sha256']
            after = self.new + digest(self.files['MajestyRecomp.js'])['sha256']
            (self.out / name).write_text(before)
            self.release['bindings'][name] = digest(after.encode())

        (self.deploy / 'visible-names-release.json').write_text(json.dumps(self.release))
        previous = self.new
        self.new = digest(b'current wasm')['sha256']
        self.files = {name: b'current ' + value for name, value in self.files.items()}
        after = self.new + digest(self.files['MajestyRecomp.js'])['sha256']
        self.release = dict(format='majesty-loading-and-labels-v1', assetCommit='2' * 40,
                            previousEngine=previous, engine={'sha256': self.new},
                            bindings={k: digest(after.encode()) for k in self.release['bindings']},
                            verification=dict(originalResourceBundle=prior['static/majesty/MajestyRecomp.data'],
                                              loadExistingSave=True, names=True, healthBars=True,
                                              originalImportsAndExportsMatch=True),
                            payloads={k: digest(v) for k, v in self.files.items()})

        (self.deploy / 'loading-and-labels-release.json').write_text(json.dumps(self.release))
        previous = self.new
        self.new = digest(b'stream wasm')['sha256']
        self.files = {name: b'stream ' + value for name, value in self.files.items()}
        after = self.new + digest(self.files['MajestyRecomp.js'])['sha256']
        self.release = dict(format='majesty-script-stream-v1', assetCommit='3' * 40,
                            previousEngine=previous, engine={'sha256': self.new},
                            bindings={k: digest(after.encode()) for k in self.release['bindings']},
                            verification=dict(originalResourceBundle=prior['static/majesty/MajestyRecomp.data'],
                                              newMissionLaunch=True, originalImportsAndExportsMatch=True),
                            payloads={k: digest(v) for k, v in self.files.items()})

    def fetch(self, url, timeout):
        base = 'https://raw.githubusercontent.com/bolander72/majesty/' + '3' * 40
        self.assertEqual(url.rsplit('/', 1)[0], base + '/assets/releases/script-stream-v1/static/majesty')
        return io.BytesIO(self.files[url.rsplit('/', 1)[1]])

    def apply(self):
        (self.deploy / 'script-stream-release.json').write_text(json.dumps(self.release))
        with patch('urllib.request.urlopen', self.fetch):
            install(self.root, self.out)

    def inventory(self):
        return {p: p.read_bytes() for p in self.out.rglob('*') if p.is_file()}

    def test_updates_pair_and_all_bindings_preserving_data(self):
        self.apply()
        for name, data in self.files.items():
            self.assertEqual((self.bundle / name).read_bytes(), data)
        for name, expected in self.release['bindings'].items():
            self.assertEqual(digest((self.out / name).read_bytes()), expected)
        self.assertEqual((self.bundle / 'MajestyRecomp.data').read_bytes(), b'original resources')

    def test_rejects_changed_download_without_publishing_half_of_pair(self):
        before = self.inventory()
        self.files['MajestyRecomp.wasm.br'] += b'x'
        with self.assertRaisesRegex(ValueError, 'integrity'):
            self.apply()
        self.assertEqual(self.inventory(), before)

    def test_rejects_edited_inputs_and_stale_bindings(self):
        for path in (self.bundle / 'MajestyRecomp.data', self.out / 'static/index.html'):
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b' drift')
                before = self.inventory()
                with self.assertRaises(ValueError):
                    self.apply()
                self.assertEqual(self.inventory(), before)
                path.write_bytes(original)

    def test_refuses_unqualified_or_unpinned_engine(self):
        for key, value in [('assetCommit', 'main'), ('previousEngine', '0' * 64),
                           ('verification', dict(self.release['verification'], newMissionLaunch=False))]:
            with self.subTest(key=key), patch.dict(self.release, {key: value}):
                with self.assertRaises(ValueError):
                    self.apply()

    def test_rejects_unqualified_intermediate_release(self):
        for name, field in [('visible-names', 'saveReload'), ('loading-and-labels', 'loadExistingSave')]:
            with self.subTest(name=name):
                path = self.deploy / f'{name}-release.json'
                original = path.read_text()
                intermediate = json.loads(original)
                intermediate['verification'][field] = False
                path.write_text(json.dumps(intermediate))
                with self.assertRaisesRegex(ValueError, 'Invalid ' + name):
                    self.apply()
                path.write_text(original)
