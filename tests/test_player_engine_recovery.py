import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / 'upstream/majesty-recomp'


@unittest.skipUnless((UPSTREAM / 'kit/.git').exists(), 'Requires pinned upstream checkouts')
class BrowserPatchTests(unittest.TestCase):
    def test_web_patches_include_required_cmake_fixtures(self):
        builder = runpy.run_path(str(ROOT / 'scripts/build-player-engine.py'))
        with tempfile.TemporaryDirectory() as folder:
            game = Path(folder) / 'game'
            kit = game / 'kit'
            builder['checkout'](UPSTREAM, game, builder['GAME'])
            builder['checkout'](UPSTREAM / 'kit', kit, builder['KIT'])
            builder['prepare_kit'](game)
            for name in ('loading_overrides.h', 'script_stream.cpp', 'script_stream_tests.cpp',
                         'script_stream.cmake'):
                self.assertEqual((game / name).read_bytes(), (ROOT / 'native/performance' / name).read_bytes())
            self.assertIn('#include "loading_overrides.h"', (game / 'browser_overrides.h').read_text())
            self.assertIn('include("${RECOMP_GAME_DIR}/script_stream.cmake")',
                          (game / 'tests/CMakeLists.txt').read_text())
            subprocess.run(['git', '-C', kit, 'apply', '--check',
                            ROOT / 'patches/recomp-kit-snapshot-label-bench.patch'], check=True)
            for name in ('builtin_mods_test.c', 'fixtures/builtin/mods/core/cpp/cpp_entry.cpp',
                         'fixtures/builtin/mods/core/c/c_entry.c'):
                self.assertTrue((kit / 'mods/tests' / name).is_file(), name)

    def test_upgrade_repeat_and_conflict_preserve_local_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            game = Path(folder) / 'game'
            kit = game / 'kit'
            for dest, commit in [(game, '21186b12979414f6eb4a83db47a1283a8d8fbfea'),
                                 (kit, 'eb32cc42623e0e9e868b9d27423a57d5a5cba56b')]:
                src = UPSTREAM / dest.relative_to(game)
                subprocess.run(['git', 'clone', '-q', '--no-hardlinks', '--no-checkout', src, dest], check=True)
                subprocess.run(['git', '-C', dest, 'checkout', '-q', '--detach', commit], check=True)
            apply = ['bash', ROOT / 'scripts/apply-browser-patches.sh', game]
            subprocess.run(apply, check=True)
            restored = {
                'dx/directplay.cpp': '157f4f05d5864e7aa80e13c5db1341659aa9bde28a67a71e8584a7c6deaba52e',
                'dx/directplay_transport.h': 'b4b6b1f845f4d71b8f457c3e32e01235de6aeabaf3fba5d4e09a26de0f98bcc3',
                'platform/read_window.h': 'aaff7be92feb6b283d0476257b90fa00895f6c13473f753cdbb6920b109084be',
                'runtime/checkpoint_store.h': '8a199f6a6c6313f6bcf2a951181ca7ffc88ef0ef1a5dd522596810f9fb3ee9b6',
            }
            for name in restored:
                (kit / name).unlink()
            subprocess.run(apply, check=True)
            subprocess.run(apply, check=True)
            for name, expected in restored.items():
                self.assertEqual(hashlib.sha256((kit / name).read_bytes()).hexdigest(), expected)
            self.assertEqual((kit / 'host/button_latch.h').read_bytes(),
                             (ROOT / 'patches/browser-button-latch.h').read_bytes())
            local = kit / 'dx/directplay.cpp'
            local.write_text('// local change\n')
            self.assertNotEqual(subprocess.run(apply, capture_output=True).returncode, 0)
            self.assertEqual(local.read_text(), '// local change\n')
