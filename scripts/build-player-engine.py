#!/usr/bin/env python3
"""Rebuild the community player from a pinned checkout, owned analysis and shipped resources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tomllib
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
GAME = '21186b12979414f6eb4a83db47a1283a8d8fbfea'
KIT = 'eb32cc42623e0e9e868b9d27423a57d5a5cba56b'
GUILD = '0cd1ee7c710c3c303acb38d0d0fd262bb8a91bcd'
LINK = ('-O1 -sASSERTIONS=1 -sBINARYEN_EXTRA_PASSES=--dce,--optimize-instructions,'
        '--simplify-locals,--merge-blocks,--reorder-locals,--vacuum --emit-symbol-map '
        '-sSUPPORT_LONGJMP=wasm -fwasm-exceptions')


def script(name):
    return runpy.run_path(str(SCRIPTS / (name + '.py')))


def checked(raw, expected, name):
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f'Unexpected {name} checksum')
    return raw


def checkout(src, dest, commit):
    subprocess.run(['git', 'clone', '-q', '--no-hardlinks', '--no-checkout', src, dest], check=True)
    subprocess.run(['git', '-C', dest, 'checkout', '-q', '--detach', commit], check=True)


def prepare_kit(game):
    """Replay the shipped web patches. Skip unrelated native test and documentation hunks."""
    kit = game / 'kit'
    subprocess.run(['bash', SCRIPTS / 'apply-browser-patches.sh', game], check=True)
    for patch in ('wasm-video', 'partial-module-failure-scope', 'cpp-builtin-mods',
                  'bulk-string-copy', 'present-baseline-reuse', 'present-coalescing',
                  'pixel-compare-base', 'wide-pixel-compare', 'exact-pixel-mask',
                  'cpu-snapshot-present', 'exact-change-bounds'):
        # The builtin mod fixtures are required at configure time even for web.
        excludes = ['docs/testing.md', 'dx/tests/*', 'host/tests/*', 'runtime/tests/*',
                    'tools/tests/*', 'tools/recomp/tests/*', 'runtime/CMakeLists.txt']
        if patch == 'wide-pixel-compare':
            excludes.append('host/CMakeLists.txt')
        subprocess.run(['git', '-C', kit, 'apply', '--unidiff-zero',
                        *('--exclude=' + name for name in excludes),
                        ROOT / 'patches' / f'recomp-kit-{patch}.patch'], check=True)

    snapshot = json.loads((ROOT / 'deploy/cpu-snapshot1770-verification.json').read_text())
    for name, record in snapshot['sourceBinding'].items():
        if '/tests/' not in name and name != 'dx/pixel_change_mask.h':
            checked((kit / name).read_bytes(), record['after'], name)
    smooth = json.loads((ROOT / 'deploy/cpu-snapshot1799-verification.json').read_text())
    for patch in smooth['incrementalPatches']:
        for name, record in patch['sources'].items():
            if name in ('dx/pixel_change_mask.h', 'runtime/x86.h'):
                checked((kit / name).read_bytes(), record['after'], name)

    # These hunks depend on the qualified CPU snapshot and clock patches.
    subprocess.run(['git', '-C', kit, 'apply',
                    ROOT / 'patches/recomp-kit-loading-and-labels.patch'], check=True)

    # The game owns the overrides. Keep its existing loading poll in the
    # call chain and leave the kit and generated translation untouched.
    for name in ('loading_overrides.h', 'script_stream.cpp', 'script_stream_tests.cpp',
                 'script_stream.cmake'):
        shutil.copyfile(ROOT / 'native/performance' / name, game / name)
    overrides = game / 'browser_overrides.h'
    source = overrides.read_text()
    if '#define FN_004f6080 majesty_browser_loading_poll' not in source:
        raise ValueError('Unexpected Gold HD loading poll')
    overrides.write_text(source + '\n#ifdef MAJESTY_WEB_LOADING\n#include "loading_overrides.h"\n#endif\n')
    with (game / 'tests/CMakeLists.txt').open('a') as cmake:
        cmake.write('\ninclude("${RECOMP_GAME_DIR}/script_stream.cmake")\n')

    presenter = kit / 'host/present_thread.cpp'
    presenter.write_text(script('prepare-composite-pool-browser-engine')['pooled_presenter'](
        presenter.read_text()))
    shutil.copyfile(ROOT / 'native/performance/composite_pool.h', presenter.with_name('composite_pool.h'))
    presets = kit / 'CMakePresets.json'
    data = json.loads(presets.read_text())
    web = next(p for p in data['configurePresets'] if p['name'] == 'web')
    web['cacheVariables'].update(
        RECOMP_VIDEO='ON', RECOMP_FFMPEG_MAKE=str(SCRIPTS / 'make-native-video-one-job.py'),
        RECOMP_CACHE_CALL_RETURNS='ON', CMAKE_C_FLAGS='-pthread -sSUPPORT_LONGJMP=wasm -msimd128',
        CMAKE_CXX_FLAGS='-pthread -sSUPPORT_LONGJMP=wasm -fwasm-exceptions -msimd128',
        CMAKE_EXE_LINKER_FLAGS_RELEASE=LINK)
    presets.write_text(json.dumps(data, indent=2) + '\n')


def restore_core(game, player):
    # The original link workspace is disposable. Recover the exact resource slices
    # from the qualified .data package and verify both inputs before using offsets.
    proof = json.loads((ROOT / 'deploy/guild-usability-verification.json').read_text())
    release = json.loads((ROOT / 'deploy/visible-names-release.json').read_text())
    labels = json.loads((ROOT / 'deploy/loading-and-labels-release.json').read_text())
    current = json.loads((ROOT / 'deploy/script-stream-release.json').read_text())
    data = checked((player / 'MajestyRecomp.data').read_bytes(),
                   proof['engine']['MajestyRecomp.data']['sha256'], 'MajestyRecomp.data')
    raw = (player / 'MajestyRecomp.js').read_bytes()
    if hashlib.sha256(raw).hexdigest() not in (proof['engine']['MajestyRecomp.js']['sha256'],
                                              release['payloads']['MajestyRecomp.js']['sha256'],
                                              labels['payloads']['MajestyRecomp.js']['sha256'],
                                              current['payloads']['MajestyRecomp.js']['sha256']):
        raise ValueError('Unexpected MajestyRecomp.js checksum')
    glue = raw.decode()
    core = game / 'mods/core/community-guilds'
    support = core / 'support'
    support.mkdir(parents=True)
    files = re.findall(r'"filename": "/app/resources/mods/core/community-guilds/([\w.-]+)",'
                       r'\s+"start": (\d+),\s+"end": (\d+)', glue)
    if len(files) != 13:
        raise ValueError('Community resource list changed')
    for name, start, end in files:
        (core / name).write_bytes(data[int(start):int(end)])
    native = ROOT / 'native/community'
    vendor = ROOT / 'third_party/majesty-mod-manager/runtime'
    for src in (native, vendor):
        for header in src.glob('*.h'):
            shutil.copyfile(header, support / header.name)
    for name in ('private_template_bank', 'recruitment_panel_runtime', 'guild_gameplay_runtime',
                 'movement_runtime', 'hero_ui_runtime', 'hero_ui_presenter'):
        shutil.copyfile(native / (name + '.cpp'), support / (name + '.cpp'))
    for name in ('StockControllerRegistry', 'RuntimeFeatureRegistry', 'BoundedMapQuery', 'IntentTextRegistry'):
        shutil.copyfile(vendor / (name + '.cpp'), support / (name + '.cpp'))
    # In particular, the old native_probe_plugin.cpp lacks Palace capture and
    # retired construction checks. Refuse to silently substitute it.
    for name, dest in [('probe.cpp', core / 'alchemist_native_probe.cpp'),
                       ('panels.cpp', support / 'expansion_panel_runtime.cpp'),
                       ('policy.h', core / 'guild_usability_policy.h')]:
        path = 'native/community/guild_usability_' + name
        raw = subprocess.check_output(['git', '-C', ROOT, 'show', GUILD + ':' + path])
        dest.write_bytes(checked(raw, proof['sourcePolicies'][path], path))
    return core


def private_view(game, view, config):
    view.mkdir()
    (view / 'game.toml').write_text(config)
    for name in ('original', 'analysis', 'kit', 'globals.toml', *tomllib.loads(config)['translate']['native']['sources']):
        (view / name).symlink_to(game / name)
    for path in game.glob('*.h'):
        (view / path.name).symlink_to(path)


def prepare_modules(game, core, manager):
    import pefile

    out = game.parent
    path = game / 'game.toml'
    text = path.read_text()
    exe = (game / tomllib.loads(text)['game']['developer_exe']).read_bytes()
    for family in ('research', 'selection'):
        text = script('prepare-alchemist-' + family + '-engine')['curate'](text, exe)
    path.write_text(text)

    # A partial translation must carry only the patches for its own functions.
    isolated, count = re.subn(r'^instruction_patches\s*=\s*\[(?:[ \t]*\]|.*?^\])',
                              'instruction_patches = [\n]', text, flags=re.M | re.S)
    if count != 1:
        raise ValueError('Expected the original instruction patch table')
    private_view(game, out / 'private', isolated)
    recruitment = script('prepare-community-recruitment-templates')
    report = recruitment['prepare'](SimpleNamespace(game=out / 'private', manager=manager,
        controllers=core / 'community-controllers.bin', out=out / 'templates'))
    modules = report['modules']
    movement = script('prepare-community-movement-template')
    hero = script('prepare-community-hero-ui-template')
    pe = pefile.PE(data=exe)
    for name, (at, size, expected) in movement['RANGES'].items():
        checked(pe.get_data(at - 0x400000, size), expected, name)
    movement['audit_frame'](pe.get_data(0x1b7490, 848))
    for name, sites, entries in [('movement', {0x005b75a2: bytes.fromhex('8b0b')}, (0x005b7490,)),
                                 ('hero_ui', hero['PATCHES'], hero['ENTRIES'])]:
        if any(pe.get_data(at - 0x400000, len(raw)) != raw for at, raw in sites.items()):
            raise ValueError('Private module sites changed: ' + name)
        config = recruitment['append_patches'](isolated, [dict(at=at, text='CALL 0x005b7360') for at in sites])
        private_view(game, out / 'templates' / name, config)
        modules[name] = dict(moduleName='majesty_private_' + name,
                             entries=[f'{entry:08x}' for entry in entries])
    return modules


def translate_modules(game, modules):
    """Keep the private constructors out of global guest dispatch."""
    lines = ['if(EMSCRIPTEN)',
             'target_include_directories(recomp_app_mod_alchemist_native_probe PRIVATE ${POP_ROOT} ${POP_ROOT}/runtime)',
             'target_compile_definitions(recomp_app_mod_alchemist_native_probe PRIVATE RECOMP_PRIVATE_TEMPLATE_PROCESS_LIFETIME=1)']
    for name, entry in modules.items():
        folder = game.parent / 'mod-gen' / name
        folder.mkdir(parents=True)
        report = folder / 'translation.json'
        module = entry['moduleName']
        with (folder / 'translate.log').open('w') as log:
            subprocess.run([sys.executable, game / 'kit/tools/recomp/translate.py', '--out', folder,
                            '--game', game.parent / 'templates' / name, '--as-module', module,
                            '--only', *entry['entries'], '--report', report],
                           check=True, stdout=log, stderr=log)
        table = (folder / 'table.c').read_text()
        match = re.search(r'const uint32_t recomp_' + re.escape(module) + r'_func_addrs\[\] = \{([^}]+)\}', table)
        addresses = re.findall(r'0x([0-9a-f]{8})u', match[1]) if match else []
        if (not set(entry['entries']) <= set(addresses) or len(addresses) > 16
                or json.loads(report.read_text())['functions_ok'] != len(entry['entries'])
                or list(folder.glob('chunk_*.c')) != [folder / 'chunk_000.c']):
            raise ValueError('Unexpected private module exports: ' + name)
        collector = name if name in ('movement', 'hero_ui') else 'template'
        defs = ['recomp_module_register=majesty_collect_private_' + collector]
        defs.extend(f'fn_{a}=majesty_template_{name}_fn_{a}' for a in addresses)
        target = 'community_template_' + name
        lines.extend([
            f'add_library({target} OBJECT "{folder}/chunk_000.c" "{folder}/table.c")',
            f'target_include_directories({target} PRIVATE "{folder}" ${{POP_ROOT}}/runtime ${{CMAKE_BINARY_DIR}}/generated)',
            f'target_compile_definitions({target} PRIVATE ' + ' '.join(defs)
            + ' GUEST_IMAGE_BASE=${RECOMP_IMAGE_BASE} GUEST_HEAP_BASE=${RECOMP_HEAP_BASE} GUEST_SIZE=${RECOMP_GUEST_SIZE})',
            'target_sources(recomp_app PRIVATE $<TARGET_OBJECTS:' + target + '>)'])
    with (game / 'tests/CMakeLists.txt').open('a') as cmake:
        cmake.write('\n' + '\n'.join(lines) + '\nendif()\n')


def stage(args):
    game = args.out / 'game'
    args.out.mkdir(parents=True)
    checkout(args.upstream, game, GAME)
    checkout(args.upstream / 'kit', game / 'kit', KIT)
    prepare_kit(game)
    (game / 'analysis').symlink_to(args.analysis, target_is_directory=True)
    (game / 'original/gog').mkdir(parents=True)
    shutil.copyfile(args.exe, game / 'original/gog/MajestyHD - Old.exe')
    core = restore_core(game, args.player)
    translate_modules(game, prepare_modules(game, core, args.manager))
    return game


def build(game):
    subprocess.run([sys.executable, game / 'kit/tools/build.py', '--game-dir', game,
                    '--target', 'web', '--jobs', '1', '--web-worker-pool', 'lean',
                    '--web-memory-growth', 'conservative', '--no-web-stage', '--regenerate'],
                   check=True)
    bundle = game / 'build/web/recomp'
    proof = json.loads((ROOT / 'deploy/guild-usability-verification.json').read_text())
    checked((bundle / 'MajestyRecomp.data').read_bytes(), proof['engine']['MajestyRecomp.data']['sha256'],
            'browser resources and symbols')
    glue = bundle / 'MajestyRecomp.js'
    js = script('pin-browser-memory-views')['pin_views'](glue.read_text())
    js = js.replace(str(bundle / 'MajestyRecomp.data'), 'MajestyRecomp.data')
    glue.write_text(re.sub(r'^// (end )?include: /[^\n]*\n', '', js, flags=re.M))
    print('Local candidate built in', bundle)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exe', 'analysis', 'player', 'manager', 'out'):
        parser.add_argument('--' + name, type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument('--upstream', type=Path, default=ROOT / 'upstream/majesty-recomp')
    parser.add_argument('--stage-only', action='store_true', help='Stop after creating the private modules')
    args = parser.parse_args()
    os.environ.update(EMCC_CORES='1', BINARYEN_CORES='1', CMAKE_BUILD_PARALLEL_LEVEL='1')
    if not args.stage_only and not os.environ.get('EMSDK'):
        parser.error('Source the pinned emsdk_env.sh first')
    staged = stage(args)
    if not args.stage_only:
        build(staged)
