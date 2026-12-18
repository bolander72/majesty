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
    release = json.loads((root / 'deploy/visible-names-release.json').read_text())
    prior = json.loads((root / 'deploy/guild-usability-release.json').read_text())['productionFiles']
    original = json.loads((root / 'deploy/guild-usability-verification.json').read_text())['engine']
    commit = release['assetCommit']
    engine = release['engine']['sha256']
    if (release['format'] != 'majesty-visible-names-v1'
            or not re.fullmatch('[a-f0-9]{40}', commit)
            or not re.fullmatch('[a-f0-9]{64}', engine)
            or release['previousEngine'] != original['MajestyRecomp.wasm']['sha256']
            or release['verification']['originalResourceBundle'] != prior[BUNDLE + 'MajestyRecomp.data']
            or release['verification']['saveReload'] is not True
            or set(release['payloads']) != set(PAYLOADS)
            or set(release['bindings']) != set(BINDINGS)):
        raise ValueError('Invalid visible-name release')
    for name in (*PAYLOADS, 'MajestyRecomp.data'):
        if digest((output / BUNDLE / name).read_bytes()) != prior[BUNDLE + name]:
            raise ValueError('Unexpected incoming engine file: ' + name)

    # The immutable query URLs, preloads and game identities must all agree.
    # Keep the previously qualified data, content, saves and launch flow intact.
    staged = {}
    glue = 'MajestyRecomp.js'
    versions = ((release['previousEngine'], engine),
                (prior[BUNDLE + glue]['sha256'], release['payloads'][glue]['sha256']))
    for name in BINDINGS:
        raw = (output / name).read_bytes()
        for old, new in versions:
            raw = raw.replace(old.encode(), new.encode())
        if digest(raw) != release['bindings'][name]:
            raise ValueError('Unexpected visible-name player binding: ' + name)
        staged[name] = raw

    base = f'https://raw.githubusercontent.com/bolander72/majesty/{commit}/assets/releases/visible-names-v1/'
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
