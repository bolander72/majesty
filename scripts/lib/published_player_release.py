"""Keep Git deployments on the already published, qualified root-player release."""
import hashlib
import json
from pathlib import Path
import re
import urllib.request


# Reviewed changes to modules shared by both sides of the archived release.
# Bind both versions explicitly so drift in the source or archive still fails.
PLAYER_MODULES = {
    'static/hosting/root-player.mjs': (
        '16b1438b022731f835847f0946d4447a06f4e7f06af294255f2c5a89b021d053',
        '6abd653d25e3fe76249799737f0eabb6ac5c9b1a21ed67e42f54cb1317c8aa4f'),
    'static/hosting/automatic-assets.mjs': (
        '401ac46f5d068e33d1540ffe5d9520b84b7defb1304ce095b9022925439a2784',
        '5e24a13d8d21c4e93c904695cd40cd776bf0a7993c756df289345132c61c3464'),
    'static/hosting/launcher-client.mjs': (
        'acddbaed153152cec277168d263bff736f136b3ab1540c73a184d94e677d23bb',
        'f3311446230f1551e1497725f4a90791c432bdf84e5703faa99430c99ebe316c'),
    'static/hosting/menu-text.mjs': (
        '4df606b8e972562b44fd5fc4548002062c098d0b94e759b7a19c8a50c3c60147',
        'bf7a9e039311fe38c7e2f0b3cb21ffb56f4173775e0c95612366cb999c79077f'),
    'static/hosting/runtime-safety.mjs': (
        '8aeb894daa1efb53bb36a4938107710a97f9cc8a8e90ab0e41bee4ca8857dcbe',
        '9df9243554ceeeb12224c963e4c881d659ef678bff69bef0e2a1f0dda3fc9437'),
    'static/hosting/asset-url.mjs': (
        '31f8e1bbf844d58d2164cb8bbe9ef974d369a92e94c2a6a54ae8c40e7bb415a8',
        '4e7c9103ca9863d18501a84944586e67b526c7509d8447eb2cba54a7c5dcbc15'),
    'static/hosting/derived-assets.mjs': (
        '3a382e42e11895370c51301b5e2eb7dc646b637a98791494e25fb5c3c3e7839b',
        '789d579c150121ad6b3fbefbb0a5e3a2fe581adfe35969b307397d5db2b9c907'),
    'static/world/sha256.mjs': (
        '04e06aa9c5ce5f6c223879d12c33f9a2f098b9a931940010c9d1ebbc73e55649',
        '2f76810fbabda9345ff68a32b488a32095e7b68ef1704825cf3e901c69d72b5d'),
}


def digest(raw):
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def inventory(folder):
    return {p.relative_to(folder).as_posix(): digest(p.read_bytes())
            for p in folder.rglob('*') if p.is_file()}


def local_file(root, name):
    path = Path(name)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError('Invalid published release path')
    return root / path


def install(root, output):
    # Required: omitting a later release used to silently deploy the older
    # collection. Returning players then failed the custom-content safeguard.
    published = json.loads((root / 'deploy/published-player-release.json').read_text())
    if published.get('format') != 'majesty-published-player-release-v1':
        raise ValueError('Invalid published player release')
    bound = {}
    for key in ('sourceRelease', 'productionVerification'):
        record = published[key]
        raw = local_file(root, record['path']).read_bytes()
        if digest(raw) != {k: record[k] for k in ('bytes', 'sha256')}:
            raise ValueError('Published release provenance changed: ' + key)
        bound[key] = json.loads(raw)
    release, production = bound['sourceRelease'], bound['productionVerification']
    qualification_raw = (root / 'deploy/guild-usability-verification.json').read_bytes()
    qualification = json.loads(qualification_raw)
    if (release.get('format') != 'majesty-guild-usability-release-v1'
            or production.get('releaseDescriptor') != digest(local_file(root, published['sourceRelease']['path']).read_bytes())
            or production.get('sourceQualification') != digest(qualification_raw)
            or release.get('qualification') != digest(qualification_raw)
            or any(production.get(k) is not True for k in (
                'ready', 'mainDomainVerified', 'allFilesMatchStagedProduction',
                'otherMoreHeroesAdmissionsDisabled', 'sourceBuildAll149FilesExact'))
            or production.get('rollout', {}).get('playerSaveMigrationRequired') is not False
            or any(qualification.get(k) is not True for k in (
                'nativeCaptureQualified', 'palaceCaptureQualified', 'guildAlwaysOpenQualified',
                'retiredConstructionQualified', 'buildingScaleQualified', 'nativeHelpQualified',
                'playerSavesPreserved', 'officialSdkCompiled', 'officialEngineBuilt',
                'darkPaladinArtUnchanged', 'ownedBrowsersClosed'))):
        raise ValueError('Require the previously published, save-compatible player qualification')
    before, after = published['baselineFiles'], release['productionFiles']
    for name, (old, new) in PLAYER_MODULES.items():
        source = digest((root / 'web' / Path(name).relative_to('static')).read_bytes())
        if (name not in before or before[name] != after.get(name) or before[name]['sha256'] != old
                or source['sha256'] != new or name in release['payloads']):
            raise ValueError('Review player module bindings: ' + name)
        before[name] = after[name] = source
    if inventory(output) != before:
        raise ValueError('Review the baseline before advancing the published player')
    changed = {name for name in after if before.get(name) != after[name]}
    if set(before) != set(after) or set(release['payloads']) != changed:
        raise ValueError('Published player payloads do not match the qualified artifact delta')
    staged = {}
    for name, record in release['payloads'].items():
        local_file(output, name)
        if (not (name.startswith('static/') or name == 'config.json')
                or {k: record[k] for k in ('bytes', 'sha256')} != after[name]
                or type(record['bytes']) is not int or not 0 < record['bytes'] <= 64 * 1024 * 1024
                or not re.fullmatch(r'https://raw\.githubusercontent\.com/bolander72/majesty/[a-f0-9]{40}/assets/[A-Za-z0-9_./-]+', record['url'])):
            raise ValueError('Invalid immutable published player payload: ' + name)
        with urllib.request.urlopen(record['url'], timeout=90) as response:
            raw = response.read(record['bytes'] + 1)
        if digest(raw) != after[name]:
            raise ValueError('Published player payload failed integrity verification: ' + name)
        staged[name] = raw
    # Verify all downloads before replacing any build output. Player storage is
    # never accessed here; the published updater retains its known-hash checks.
    for name, raw in staged.items():
        local_file(output, name).write_bytes(raw)
    if inventory(output) != after:
        raise ValueError('Build differs from the qualified published player')
    print('Applied published guild-usability player with verified browser modules.')
