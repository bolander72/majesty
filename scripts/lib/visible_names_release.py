"""Install the tested engine and its Emscripten glue as a pair after content staging."""
import hashlib
import json
import re
import urllib.request


BUNDLE = 'static/majesty/'
PAYLOADS = ('MajestyRecomp.js', 'MajestyRecomp.wasm.br')
BINDINGS = ('config.json', 'static/games.json', 'static/index.html')


def digest(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def install(root, output):
    prior = json.loads((root / 'deploy/guild-usability-release.json').read_text())['productionFiles']
    original = json.loads((root / 'deploy/guild-usability-verification.json').read_text())['engine']
    for name in (*PAYLOADS, 'MajestyRecomp.data'):
        if digest((output / BUNDLE / name).read_bytes()) != prior[BUNDLE + name]:
            raise ValueError('Unexpected incoming engine file: ' + name)

    # Check each transition in memory. Only the last pair is downloaded.
    staged = {name: (output / name).read_bytes() for name in BINDINGS}
    engine = original['MajestyRecomp.wasm']['sha256']
    glue = prior[BUNDLE + 'MajestyRecomp.js']['sha256']
    for version, checks in (('visible-names', ('saveReload',)),
                            ('loading-and-labels', ('loadExistingSave', 'names', 'healthBars',
                                                    'originalImportsAndExportsMatch')),
                            ('script-stream', ('newMissionLaunch', 'originalImportsAndExportsMatch'))):
        release = json.loads((root / f'deploy/{version}-release.json').read_text())
        proof = release['verification']
        commit = release['assetCommit']
        next_engine = release['engine']['sha256']
        next_glue = release['payloads']['MajestyRecomp.js']['sha256']
        if (release['format'] != f'majesty-{version}-v1'
                or not re.fullmatch('[a-f0-9]{40}', commit)
                or not re.fullmatch('[a-f0-9]{64}', next_engine)
                or not re.fullmatch('[a-f0-9]{64}', next_glue)
                or release['previousEngine'] != engine
                or proof['originalResourceBundle'] != prior[BUNDLE + 'MajestyRecomp.data']
                or any(proof.get(key) is not True for key in checks)
                or set(release['payloads']) != set(PAYLOADS)
                or set(release['bindings']) != set(BINDINGS)):
            raise ValueError(f'Invalid {version} release')
        for name, raw in staged.items():
            raw = raw.replace(engine.encode(), next_engine.encode()).replace(glue.encode(), next_glue.encode())
            if digest(raw) != release['bindings'][name]:
                raise ValueError(f'Unexpected {version} player binding: {name}')
            staged[name] = raw
        engine, glue = next_engine, next_glue

    base = f'https://raw.githubusercontent.com/bolander72/majesty/{commit}/assets/releases/{version}-v1/'
    for name in PAYLOADS:
        expected = release['payloads'][name]
        if type(expected['bytes']) is not int or not 0 < expected['bytes'] <= 16 * 1024 * 1024:
            raise ValueError('Invalid engine payload size')
        with urllib.request.urlopen(base + BUNDLE + name, timeout=90) as response:
            raw = response.read(expected['bytes'] + 1)
        if digest(raw) != expected:
            raise ValueError('Engine payload failed integrity verification: ' + name)
        staged[BUNDLE + name] = raw

    for name, raw in staged.items():
        (output / name).write_bytes(raw)
