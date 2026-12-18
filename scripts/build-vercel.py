#!/usr/bin/env python3
"""Materialize a qualified hosted engine for Git builds, then mount its player at /."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import tarfile
import urllib.request
install_single_player = runpy.run_path(str(Path(__file__).parent / 'lib/single_player_release.py'))['install']

ROOT = Path(__file__).resolve().parents[1]


def trusted_asset_url(value, legacy_prefix):
    return (value.startswith(legacy_prefix) or re.fullmatch(
        r'https://raw\.githubusercontent\.com/bolander72/majesty/[a-f0-9]{40}/assets/[A-Za-z0-9_./-]+', value)) and not any(
        c in value for c in ['?', '#', '@'])


def install_automatic_assets(static):
    descriptor = ROOT / 'deploy/automatic-assets.json'
    if not descriptor.exists():
        return
    assets = json.loads(descriptor.read_text())
    target = static / 'hosting/automatic-assets.json'
    existing = json.loads(target.read_text())
    if (assets.get('format') != existing.get('format') or
            set(assets.get('games', {})) != {'majesty', 'majesty-wayfinder'}):
        raise ValueError('Invalid automatic asset manifest')
    base = assets['games']['majesty']
    original = existing['games']['majesty']
    parts = base.get('parts', [])
    if (base.get('bytes') != original['bytes'] or base.get('sha256') != original['sha256']
            or 'url' in base or not isinstance(parts, list) or not 1 <= len(parts) <= 64):
        raise ValueError('Require the unchanged original game archive')
    seen, total = set(), 0
    for part in parts:
        if (type(part.get('bytes')) is not int or not 0 < part['bytes'] <= 50 * 1024 * 1024
                or not isinstance(part.get('sha256'), str) or not re.fullmatch('[a-f0-9]{64}', part['sha256'])
                or not trusted_asset_url(part.get('url', ''), 'https://unused.invalid/')
                or part['url'] in seen):
            raise ValueError('Invalid GitHub game archive part')
        seen.add(part['url']); total += part['bytes']
    if total != base['bytes']:
        raise ValueError('Incomplete GitHub game archive')
    wayfinder = assets['games']['majesty-wayfinder']
    expected = {p['path']: (p['sha256'], p['bytes']) for p in existing['games']['majesty-wayfinder']['patches']}
    patches = wayfinder.get('patches', [])
    if (wayfinder.get('baseId') != 'majesty' or len(patches) != len(expected)
            or len({p['path'] for p in patches}) != len(expected)):
        raise ValueError('Missing Wayfinder resources')
    for patch in patches:
        if (expected.get(patch['path']) != (patch.get('sha256'), patch.get('bytes'))
                or not trusted_asset_url(patch.get('url', ''), 'https://unused.invalid/')):
            raise ValueError('Changed Wayfinder resources')
    existing['games'].update(assets['games'])
    target.write_text(json.dumps(existing, indent=2) + '\n')


def install_content_release(static):
    descriptor = ROOT / 'deploy/content-release.json'
    if not descriptor.exists():
        return
    content = json.loads(descriptor.read_text())
    if content.get('retired') is True:
        return
    engine = json.loads((ROOT / 'deploy/hosted-release.json').read_text())['engineSha256']
    if (content.get('format') != 'majesty-lost-trail-content-release-v1'
            or content.get('engineSha256') != engine
            or content.get('storageId') != 'majesty-lost-trail'
            or content.get('baseId') != 'majesty'
            or content.get('canonicalGuid') != '{8BC7C549-E5A2-4D0F-A726-83B16BF19E42}'
            or content.get('requiredRuntimeEnvironment') != {'RECOMP_RULE_INVENTORY_COMPAT': '1'}
            or any(content.get(key) is not True for key in [
                'browserSelectionWorldSaveReloadQualified', 'rootDefaultIntegrationQualified',
                'nativeOrdinaryVictoryQualified'])):
        raise ValueError('Require the browser-qualified Lost Trail content release')
    if set(content.get('sourceSha256', {})) != {'TheLostTrail.gpl', 'TheLostTrail.gplproj'}:
        raise ValueError('Require the original compiler source bindings')
    for name, expected in content['sourceSha256'].items():
        if hashlib.sha256((ROOT / 'content/the-lost-trail' / name).read_bytes()).hexdigest() != expected:
            raise ValueError('Published content differs from the authored mission source')
    bindings = dict(re.findall(r"'([^']+)': '([a-f0-9]{64})'",
        (ROOT / 'web/content/lost-trail-files.mjs').read_text().split('export const LOST_TRAIL_REPLACEMENTS')[0]))
    patches = content.get('patches', [])
    if len(patches) != len(bindings) or len({p['path'] for p in patches}) != len(bindings):
        raise ValueError('Missing or duplicate published content resources')
    for patch in patches:
        if (patch['path'] not in bindings or patch.get('sha256') != bindings[patch['path']]
                or not isinstance(patch.get('bytes'), int) or not 0 < patch['bytes'] <= 1024 * 1024
                or not trusted_asset_url(patch.get('url', ''),
                    'https://gzyxvhfrxfzxgeae.public.blob.vercel-storage.com/majesty/content/lost-trail-v1/')):
            raise ValueError('Published resource differs from the qualified browser bindings')
    assets_file = static / 'hosting/automatic-assets.json'
    assets = json.loads(assets_file.read_text())
    assets['games']['majesty-lost-trail'] = {'baseId': 'majesty', 'patches': patches}
    assets_file.write_text(json.dumps(assets, indent=2) + '\n')
    games_file = static / 'games.json'
    games = json.loads(games_file.read_text())
    original = next(game for game in games if game['id'] == 'majesty')
    if any(game['id'] == 'majesty-lost-trail' for game in games):
        raise ValueError('Review the existing content collection before replacing it')
    games.append({**original, 'id': 'majesty-lost-trail', 'title': 'Majesty: The Lost Trail',
        'playURL': '?edition=lost-trail-v1&profile=lost-trail&RECOMP_RULE_INVENTORY_COMPAT=1'})
    original['defaultContentStorageId'] = 'majesty-lost-trail'
    games_file.write_text(json.dumps(games, indent=2) + '\n')


def install_content_v2_release(static):
    """Add qualified v2 data without replacing the original or v1 collections."""
    descriptor = ROOT / 'deploy/content-v2-release.json'
    if not descriptor.exists():
        return
    content = json.loads(descriptor.read_text())
    if content.get('retired') is True:
        return
    engine = json.loads((ROOT / 'deploy/hosted-release.json').read_text())['engineSha256']
    required = ['nativeAbilitiesQualified', 'browserSaveReloadQualified',
                'browserPaidRecruitmentQualified', 'rootDefaultIntegrationQualified']
    if (content.get('format') != 'majesty-lost-trail-content-release-v2'
            or content.get('engineSha256') != engine
            or content.get('storageId') != 'majesty-lost-trail-v2'
            or content.get('baseId') != 'majesty'
            or content.get('canonicalGuid') != '{8BC7C549-E5A2-4D0F-A726-83B16BF19E42}'
            or content.get('requiredRuntimeEnvironment') != {'RECOMP_RULE_INVENTORY_COMPAT': '1'}
            or any(content.get(key) is not True for key in required)):
        raise ValueError('Require the gameplay-qualified v2 release')
    source = ROOT / 'content/wayfinder-trail-lodge/v2'
    if set(content.get('sourceSha256', {})) != {'Wayfinder.gpl', 'Wayfinder_Support.dat', 'spec.json'}:
        raise ValueError('Require complete v2 compiler source bindings')
    for name, expected in content['sourceSha256'].items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != expected:
            raise ValueError('Published v2 source differs from qualified inputs')
    bindings = dict(re.findall(r'''["']([^"']+)["']\s*:\s*["']([a-f0-9]{64})["']''',
        (ROOT / 'web/content/lost-trail-v2-files.mjs').read_text()))
    patches = content.get('patches', [])
    if (len(bindings) != 13 or len(patches) != len(bindings)
            or {p.get('path') for p in patches} != set(bindings)):
        raise ValueError('Require the complete v2 resource set')
    for patch in patches:
        if (patch.get('sha256') != bindings[patch['path']]
                or type(patch.get('bytes')) is not int or not 0 < patch['bytes'] <= 1024 * 1024
                or not trusted_asset_url(patch.get('url', ''), 'https://unused.invalid/')):
            raise ValueError('Changed or unpinned v2 resource')
    assets_file = static / 'hosting/automatic-assets.json'
    assets = json.loads(assets_file.read_text())
    assets['games']['majesty-lost-trail-v2'] = {'baseId': 'majesty', 'patches': patches}
    assets_file.write_text(json.dumps(assets, indent=2) + '\n')
    games_file = static / 'games.json'
    games = json.loads(games_file.read_text())
    original = next(game for game in games if game['id'] == 'majesty')
    if any(game['id'] == 'majesty-lost-trail-v2' for game in games):
        raise ValueError('Review existing v2 collection before replacement')
    games.append({**original, 'id': 'majesty-lost-trail-v2', 'title': 'Majesty: The Lost Trail',
        'playURL': '?edition=lost-trail-v2&profile=lost-trail-v2&RECOMP_RULE_INVENTORY_COMPAT=1'})
    original['defaultContentStorageId'] = 'majesty-lost-trail-v2'
    games_file.write_text(json.dumps(games, indent=2) + '\n')


def retire_custom_content(static):
    """Remove retired content from live catalogs, preserving archived sources."""
    retired = {'majesty-wayfinder', 'majesty-lost-trail', 'majesty-lost-trail-v2'}
    games_file = static / 'games.json'
    games = json.loads(games_file.read_text())
    active = []
    for game in games:
        if game['id'] in retired: continue
        if game['id'] == 'majesty':
            game.pop('defaultContentStorageId', None)
            game.pop('contentStorageId', None)
        active.append(game)
    games_file.write_text(json.dumps(active, indent=2) + '\n')
    assets_file = static / 'hosting/automatic-assets.json'
    assets = json.loads(assets_file.read_text())
    for key in retired: assets['games'].pop(key, None)
    assets_file.write_text(json.dumps(assets, indent=2) + '\n')



def install_alchemist_release(static):
    """Mount only the engine-bound, qualified community content collection."""
    descriptor = ROOT / 'deploy/alchemist-release.json'
    if not descriptor.exists():
        return None
    content = json.loads(descriptor.read_text())
    release = json.loads((ROOT / 'deploy/hosted-release.json').read_text())
    required = ['nativeMechanicsQualified', 'browserWorldSaveReloadQualified',
                'browserSovereignActionsQualified', 'browserPhoenixSaveQualified',
                'originalCampaignEntryQualified', 'baseCampaignRecruitmentSaveReloadQualified', 'browserFogRevealQualified']
    if (content.get('format') != 'majesty-alchemist-content-release-v1'
            or content.get('engineSha256') != release['engineSha256']
            or content.get('storageId') != 'majesty-alchemist-v1-campaign3'
            or any(content.get(key) is not True for key in required)):
        raise ValueError('Require engine-bound Alchemist gameplay qualification')
    text = (ROOT / 'web/content/alchemist-files.mjs').read_text()
    start = text.split('export const ALCHEMIST_FILES = Object.freeze(', 1)[1]
    bindings = json.loads(start.split(');', 1)[0])
    start = text.split('export const ALCHEMIST_SIZES = Object.freeze(', 1)[1]
    sizes = json.loads(start.split(');', 1)[0])
    patches = content.get('patches', [])
    if len(patches) != len(bindings) or len({p['path'] for p in patches}) != len(bindings):
        raise ValueError('Missing Alchemist resources')
    for patch in patches:
        if (bindings.get(patch['path']) != patch.get('sha256')
                or sizes.get(patch['path']) != patch.get('bytes')
                or not trusted_asset_url(patch.get('url', ''), 'https://unused.invalid/')):
            raise ValueError('Alchemist resources differ from verified bindings')
    environment = {name: '1' for name in [
        'RECOMP_RULE_INVENTORY_COMPAT', 'RECOMP_ALCHEMIST_ATTRIBUTE_COMPAT',
        'RECOMP_ALCHEMIST_PANEL_BRIDGE', 'RECOMP_ALCHEMIST_RESEARCH_BRIDGE',
        'RECOMP_ALCHEMIST_ACTION_BRIDGE', 'RECOMP_ALCHEMIST_TARGET_BRIDGE',
        'RECOMP_ALCHEMIST_SHARED_FUNCTIONS']}
    if content.get('requiredRuntimeEnvironment') != environment:
        raise ValueError('Alchemist runtime environment differs')
    assets_file = static / 'hosting/automatic-assets.json'
    assets = json.loads(assets_file.read_text())
    assets['games']['majesty-alchemist-v1-campaign3'] = {'baseId': 'majesty', 'patches': patches}
    assets_file.write_text(json.dumps(assets, indent=2) + '\n')
    games_file = static / 'games.json'
    games = json.loads(games_file.read_text())
    original = next(game for game in games if game['id'] == 'majesty')
    games = [game for game in games if game['id'] != 'majesty-alchemist-v1-campaign3']
    games.append({**original, 'id': 'majesty-alchemist-v1-campaign3', 'title': 'Majesty: Alchemist Lab'})
    original['defaultContentStorageId'] = 'majesty-alchemist-v1-campaign3'
    games_file.write_text(json.dumps(games, indent=2) + '\n')
    player = static / 'majesty/index.html'
    html = player.read_text()
    anchor = '      m.ENV.RECOMP_GUEST_ARGS ='
    if html.count(anchor) != 1:
        raise ValueError('Review Alchemist runtime environment placement')
    html = html.replace(anchor, ''.join('      m.ENV.' + name + ' = "1";\n'
                                      for name in environment) + anchor, 1)
    player.write_text(html)
    return content


def install_vampiric_revenge_release(static):
    """Add the original demo in a new collection; retain all older game data."""
    descriptor = ROOT / 'deploy/vampiric-revenge-release.json'
    if not descriptor.exists():
        return
    content = json.loads(descriptor.read_text())
    proof = json.loads((ROOT / 'deploy/vampiric-revenge-verification.json').read_text())
    engine = json.loads((ROOT / 'deploy/hosted-release.json').read_text())['engineSha256']
    if (content.get('format') != 'majesty-vampiric-revenge-release-v1' or
            content.get('engineSha256') != engine or proof.get('engineSha256') != engine or
            content.get('storageId') != 'majesty-alchemist-demo-v1' or
            content.get('canonicalGuid') != '{504D4156-0000-0000-0000-000000000000}' or
            proof.get('canonicalGuid') != content.get('canonicalGuid') or
            content.get('nativeId') != 'XQD3' or any(proof.get(key) is not True for key in [
                'originalTemplateBodyPreserved', 'originalScriptsUnmodified',
                'browserNativeSelectionQualified', 'browserWorldSaveReloadQualified',
                'browserOriginalDemoRestrictionsQualified', 'browserProgressQualified',
                'browserRootAutomaticImportQualified', 'sameOriginalSaveProfileQualified'])):
        raise ValueError('Require the original browser-qualified demo mission')
    for name, expected in content.get('sourceSha256', {}).items():
        if name not in ('VampiricRevengeBridge.gpl', 'VampiricRevengeBridge.gplproj') or hashlib.sha256(
                (ROOT / 'content/vampiric-revenge' / name).read_bytes()).hexdigest() != expected:
            raise ValueError('Demo bridge source differs from original SDK compilation')
    if len(content.get('sourceSha256', {})) != 2:
        raise ValueError('Missing demo bridge source bindings')
    if proof.get('originalCompiler', {}).get('sourceSha256') != content['sourceSha256']:
        raise ValueError('Demo compiler proof does not match the released source')
    module = (ROOT / 'web/content/vampiric-revenge-files.mjs').read_text()
    def binding(name):
        return json.loads(module.split('export const ' + name + ' = Object.freeze(', 1)[1].split(');', 1)[0])
    files, sizes = binding('VAMPIRIC_FILES'), binding('VAMPIRIC_SIZES')
    patches = content.get('patches', [])
    if len(patches) != len(files) or len({p['path'] for p in patches}) != len(files):
        raise ValueError('Missing or duplicate original demo resources')
    for patch in patches:
        if (files.get(patch['path']) != patch.get('sha256') or
                sizes.get(patch['path']) != patch.get('bytes') or
                not trusted_asset_url(patch.get('url', ''), 'https://unused.invalid/')):
            raise ValueError('Demo resources differ from verified browser bindings')
    overlay = proof.get('overlay', {})
    if len(overlay) != 14 or any(
            files.get(name) != record.get('sha256') or sizes.get(name) != record.get('bytes')
            for name, record in overlay.items()):
        raise ValueError('Demo resources differ from the browser-qualified overlay')
    assets_file = static / 'hosting/automatic-assets.json'
    assets = json.loads(assets_file.read_text())
    assets['games']['majesty-alchemist-demo-v1'] = {'baseId': 'majesty', 'patches': patches}
    assets_file.write_text(json.dumps(assets, indent=2) + '\n')
    games_file = static / 'games.json'
    games = json.loads(games_file.read_text())
    original = next(game for game in games if game['id'] == 'majesty')
    games = [game for game in games if game['id'] != 'majesty-alchemist-demo-v1']
    original['defaultContentStorageId'] = 'majesty-alchemist-demo-v1'
    games.append({**original, 'id': 'majesty-alchemist-demo-v1',
                  'title': 'Majesty: Alchemist Lab and Vampiric Revenge'})
    games[-1].pop('defaultContentStorageId', None)
    games_file.write_text(json.dumps(games, indent=2) + '\n')


CAMPAIGN_RESOURCE_PATHS = frozenset([
    'Data/Community_Common.bcd', 'DataMX/Community_Common.bcd',
    'Data/Community_Base.bcd', 'DataMX/Community_Base.bcd',
    'Data/unittype.cam', 'Data/action.cam', 'Data/sounddesc.cam',
    'Data/Community-main.cam', 'Data/Community-audio.cam'])
CAMPAIGN_RESOURCE_POLICIES = frozenset([
    'native/community/gpl_attribute_bridge.h',
    'scripts/prepare-community-campaign-browser-engine.py',
    'scripts/prepare-community-campaign-resources.py',
    'scripts/lib/community_resource_closure.py',
    'scripts/lib/community_campaign_resources.py',
    'scripts/lib/community_campaign_media.py',
    'scripts/lib/community_fire_balm.py'])


def qualify_campaign_resource_release(content, engine):
    """Keep the string-capable engine and its nine resource updates together."""
    name = content.get('campaignResourceVerification')
    if name is None:
        return  # Historical releases do not use the new VM/string helpers.
    if name != 'deploy/community-campaign-resource-verification.json':
        raise ValueError('Unexpected campaign resource qualification')
    audit = json.loads((ROOT / name).read_text())
    checks = ['nativeStringAttributesQualified', 'sharedHelpersInCommonQualified',
              'nativeFireBalmLifecycleQualified', 'browserOriginalAndNorthernQualified',
              'browserFiveCommunityClassesSaveReloadQualified', 'originalSaveProfilePreserved']
    if (audit.get('format') != 'majesty-community-campaign-resource-qualification-v1'
            or audit.get('engineSha256') != engine
            or any(audit.get(key) is not True for key in checks)):
        raise ValueError('Require campaign resources qualified with the string-capable engine')
    policies = audit.get('sourcePolicies', {})
    if set(policies) != CAMPAIGN_RESOURCE_POLICIES or any(
            hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != value
            for path, value in policies.items()):
        raise ValueError('Campaign resource policy differs from its qualification')
    files = dict(audit.get('files', {}))
    resilience = content.get('phantomResilienceVerification')
    if resilience is not None:
        if resilience != 'deploy/phantom-resilience-verification.json':
            raise ValueError('Unexpected Phantom resilience qualification')
        proof = json.loads((ROOT / resilience).read_text())
        required = ['existingHeroMigrationQualified', 'freshReloadIdempotent',
                    'newRecruitQualified', 'otherHeroesUnchanged', 'ownedBrowsersClosed',
                    'nativeEternalSoulRoundTripQualified']
        policies = proof.get('sourcePolicies', {})
        if (proof.get('format') != 'majesty-phantom-resilience-qualification-v1'
                or proof.get('engineSha256') != engine
                or any(proof.get(key) is not True for key in required)
                or set(policies) != {'scripts/prepare-phantom-resilience.py',
                    'content/community-mods/phantoms-haunt/resilience.gpl'}
                or any(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != value
                       for path, value in policies.items())):
            raise ValueError('Require source-bound Phantom balance and save/reload checks')
        updates = proof.get('files', {})
        if (set(updates) != {'Data/Community_Common.bcd', 'DataMX/Community_Common.bcd'}
                or updates['Data/Community_Common.bcd'] != updates['DataMX/Community_Common.bcd']
                or proof.get('priorFiles') != {name: files[name] for name in updates}):
            raise ValueError('Phantom balance must extend the qualified shared bytecode')
        files.update(updates)
    patches = {p['path']: {k: p[k] for k in ('bytes', 'sha256')}
               for p in content['patches'] if p['path'] in CAMPAIGN_RESOURCE_PATHS}
    if set(files) != CAMPAIGN_RESOURCE_PATHS or patches != files:
        raise ValueError('Campaign resources differ from the qualified original SDK outputs')


def qualify_more_heroes_retirement(content, engine):
    """Keep the two authored guilds active and retain old actor definitions."""
    if (content.get('retiredCommunityExpansions') != ['more-heroes'] or
            content.get('communityExpansions') != ['adventurers-guild', 'royal-menagerie']):
        raise ValueError('Unexpected community retirement selection')
    proof = json.loads((ROOT / 'deploy/more-heroes-retirement-verification.json').read_text())
    checks = ['moreHeroesBuildAndRecruitmentDisabled', 'randomAdmissionPoolRestored',
              'saveDefinitionsRetained', 'existingWorldReloadQualified',
              'adventurersAndMenageriePreserved', 'playerSaveHashesPreserved']
    paths = {'DataMX/mx_Unittype.cam', 'Data/Community_Expansion.bcd',
             'DataMX/Community_Expansion.bcd'}
    actual = {p['path']: {k:p[k] for k in ('bytes','sha256')}
              for p in content['patches'] if p['path'] in paths}
    policies = ['scripts/lib/community_more_heroes_retirement.py',
                'scripts/prepare-more-heroes-retirement.py']
    if (proof.get('format') != 'majesty-more-heroes-retirement-qualification-v1' or
            proof.get('engineSha256') != engine or
            any(proof.get(k) is not True for k in checks) or
            proof.get('files') != actual or set(actual) != paths or
            proof.get('sourcePolicies') != {n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest()
                                          for n in policies}):
        raise ValueError('Require source-bound, save-compatible More Heroes retirement')


def qualify_capture_cursor_release(content, engine):
    """Bind the cursor-only update to its preserved art and browser comparison."""
    name = content.get('captureCursorVerification')
    if name is None:
        return
    if name != 'deploy/capture-cursor-verification.json':
        raise ValueError('Unexpected capture cursor qualification')
    proof = json.loads((ROOT / name).read_text())
    paths = {'Data/alchemist_interfacedata.cam', 'DataMX/alchemist_interfacedata.cam'}
    actual = {p['path']: {k: p[k] for k in ('bytes', 'sha256')}
              for p in content['patches'] if p['path'] in paths}
    policies = ['scripts/lib/community_expansion_media.py',
                'scripts/prepare-community-capture-cursor.py']
    checks = ['capturePreviewBeforePlacementQualified', 'captureCursorFollowsPointerQualified',
              'rewardAmountPreviewQualified', 'stockAttackExploreCursorsPreserved',
              'cancelRestoresNativeHandQualified', 'playerSaveHashesPreserved',
              'onlyCaptureCursorSetAdded', 'originalCursorSetsByteIdentical',
              'noEngineOrGameplayChanges']
    if (proof.get('format') != 'majesty-capture-cursor-qualification-v1' or
            proof.get('engineSha256') != engine or proof.get('cursorOrdinal') != 38 or
            any(proof.get(key) is not True for key in checks) or
            proof.get('files') != actual or set(actual) != paths or
            actual['Data/alchemist_interfacedata.cam'] != actual['DataMX/alchemist_interfacedata.cam'] or
            proof.get('sourcePolicies') != {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest()
                                          for n in policies}):
        raise ValueError('Require the cursor-only repair with native browser and preservation checks')


def qualify_community_expansions(content, engine):
    identities = content.get('communityExpansions')
    if identities is None:
        return False
    expected = ['adventurers-guild', 'more-heroes', 'royal-menagerie']
    retired = content.get('retiredCommunityExpansions', [])
    if retired:
        qualify_more_heroes_retirement(content, engine)
    if sorted(identities + retired) != expected or len(set(identities + retired)) != 3:
        raise ValueError('Require the exact reviewed community expansion selection')
    proof = json.loads((ROOT / 'deploy/community-expansions-verification.json').read_text())
    required = ['followerMarkerLifecycleQualified', 'adventurerQuestLifecycleQualified',
                'menagerieCaptureTameRentalQualified', 'moreHeroesGameplayQualified',
                'browserSavedWorldRegressionQualified', 'singlePlayerOnlyQualified',
                'originalProfileAndPhantomPreserved']
    contracts = {name: hashlib.sha256((ROOT / 'content/community-expansions' / name /
                                     'source-contract.json').read_bytes()).hexdigest()
                 for name in expected}
    if (proof.get('format') != 'majesty-community-expansions-release-qualification-v1'
            or proof.get('engineSha256') != engine or proof.get('sourceContracts') != contracts
            or any(proof.get(key) is not True for key in required)):
        raise ValueError('Require source-bound native, saved-world and single-player expansion qualification')
    return True


def install_community_guilds_release(static):
    """Mount only the composed, engine-qualified community resource set."""
    descriptor = ROOT / 'deploy/community-guilds-release.json'
    if not descriptor.exists():
        return
    content = json.loads(descriptor.read_text())
    proof = json.loads((ROOT / 'deploy/community-guilds-verification.json').read_text())
    engine = json.loads((ROOT / 'deploy/hosted-release.json').read_text())['engineSha256']
    required = ['nativePaidGuildsQualified', 'nativeAdvancedAbilitiesQualified',
                'browserNativeUiQualified', 'browserWorldSaveReloadQualified',
                'originalSaveProfilePreserved', 'rootDefaultIntegrationQualified']
    if (content.get('format') != 'majesty-community-guilds-release-v1'
            or content.get('storageId') != 'majesty-community-guilds-v1'
            or content.get('baseId') != 'majesty'
            or content.get('engineSha256') != engine or proof.get('engineSha256') != engine
            or any(proof.get(key) is not True for key in required)):
        raise ValueError('Require the qualified composed community engine and browser flow')
    module = (ROOT / 'web/content/community-files.mjs').read_text()
    def binding(name):
        return json.loads(module.split('export const COMMUNITY_' + name + ' = Object.freeze(', 1)[1].split(');', 1)[0])
    bindings, sizes = binding('FILES'), binding('SIZES')
    patches = content.get('patches', [])
    expansions = qualify_community_expansions(content, engine)
    qualify_capture_cursor_release(content, engine)
    if (len(bindings) != (56 if expansions else 54) or len(patches) != len(bindings)
            or {p.get('path') for p in patches} != set(bindings)):
        raise ValueError('Require every source-bound composed resource exactly once')
    if expansions and not {'Data/MMMIntentText.bin', 'DataMX/MMMIntentText.bin'} <= set(bindings):
        raise ValueError('Require both source-bound private activity registries')
    for patch in patches:
        if (bindings[patch['path']] != patch.get('sha256')
                or sizes[patch['path']] != patch.get('bytes')
                or not trusted_asset_url(patch.get('url', ''), 'https://unused.invalid/')):
            raise ValueError('Community resource differs from its qualified binding')
    qualify_campaign_resource_release(content, engine)
    environment = {name: '1' for name in [
        'RECOMP_COMMUNITY_INTEGER_HELPERS', 'RECOMP_COMMUNITY_BASE_TIMING_HELPERS',
        'RECOMP_COMMUNITY_PROCESS_GUILDS', 'RECOMP_COMMUNITY_MOVEMENT_SCALE',
        'RECOMP_COMMUNITY_SPELL_ORIGIN', 'RECOMP_COMMUNITY_RESEARCH_QUERY_HELPERS',
        'RECOMP_COMMUNITY_SPELL_TIMING_HELPERS', 'RECOMP_COMMUNITY_HERO_UI',
        'RECOMP_COMMUNITY_PHANTOM_UI']}
    if expansions:
        environment.update({name: '1' for name in ['RECOMP_COMMUNITY_PRIVATE_INTENTS',
            'RECOMP_COMMUNITY_WORLD_QUERY_HELPERS', 'RECOMP_COMMUNITY_EXPANSION_PANELS']})
    if content.get('additionalRuntimeEnvironment') != environment:
        raise ValueError('Community environment differs or enables fixture/diagnostic controls')
    # Validate the native startup anchor before writing any collection metadata.
    player = static / 'majesty/index.html'
    html = player.read_text()
    anchor = '      m.ENV.RECOMP_GUEST_ARGS ='
    if html.count(anchor) != 1 or any('m.ENV.' + name + ' =' in html for name in environment):
        raise ValueError('Review composed community runtime environment placement')
    assets_file = static / 'hosting/automatic-assets.json'
    assets = json.loads(assets_file.read_text())
    assets['games']['majesty-community-guilds-v1'] = {'baseId': 'majesty', 'patches': patches}
    games_file = static / 'games.json'
    games = json.loads(games_file.read_text())
    original = next(game for game in games if game['id'] == 'majesty')
    if any(game['id'] == 'majesty-community-guilds-v1' for game in games):
        raise ValueError('Preserve the existing community collection before replacement')
    derived = {**original, 'id': 'majesty-community-guilds-v1',
               'title': 'Majesty: Community Guilds'}
    derived.pop('defaultContentStorageId', None)
    derived.pop('contentStorageId', None)
    games.append(derived)
    original['defaultContentStorageId'] = 'majesty-community-guilds-v1'
    assets_file.write_text(json.dumps(assets, indent=2) + '\n')
    games_file.write_text(json.dumps(games, indent=2) + '\n')
    player.write_text(html.replace(anchor, ''.join('      m.ENV.' + name + ' = "1";\n'
                                      for name in environment) + anchor, 1))


def install_cpu_snapshot_release(static):
    """Enable the complete-image renderer only for its qualified engine."""
    descriptor = ROOT / 'deploy/cpu-snapshot-release.json'
    if not descriptor.exists():
        return
    release = json.loads(descriptor.read_text())
    engine = json.loads((ROOT / 'deploy/hosted-release.json').read_text())['engineSha256']
    proof = json.loads((ROOT / 'deploy/cpu-snapshot-verification.json').read_text())
    if (release.get('format') != 'majesty-cpu-snapshot-release-v1'
            or release.get('engineSha256') != engine
            or proof.get('engineSha256') != engine
            or release.get('requiredRuntimeEnvironment') != {'RECOMP_DDRAW_CPU_SNAPSHOT_ONLY': '1'}
            or any(proof.get(key) is not True for key in [
                'nativeControlsQualified', 'browserWorldSaveReloadQualified',
                'browserInteractionQualified'])):
        raise ValueError('Require the qualified CPU snapshot engine and browser checks')
    player = static / 'majesty/index.html'
    html = player.read_text()
    anchor = '      m.ENV.RECOMP_GUEST_ARGS ='
    if html.count(anchor) != 1 or 'm.ENV.RECOMP_DDRAW_CPU_SNAPSHOT_ONLY =' in html:
        raise ValueError('Review CPU snapshot runtime environment placement')
    player.write_text(html.replace(anchor,
        '      m.ENV.RECOMP_DDRAW_CPU_SNAPSHOT_ONLY = "1";\n' + anchor, 1))


def enable_native_cursor(static):
    """Use Majesty's own cursor renderer, including native context/animation."""
    games_file = static / 'games.json'
    games = json.loads(games_file.read_text())
    for game in games:
        args = game.get('guestArgs', '').split()
        for flag in ('-softwarecursor', '-nothreadedcursor'):
            if flag not in args:
                args.append(flag)
        game['guestArgs'] = ' '.join(args)
    games_file.write_text(json.dumps(games, indent=2) + '\n')
    player = static / 'majesty/index.html'
    html = player.read_text()
    # Keep the normal pointer during startup/recovery and outside the canvas.
    # The original game renders its cursor into presented frames after startup.
    # SDL writes an inline cursor style when focus/pointer state changes.
    # This game-specific rule must outrank it while the native cursor is drawn.
    rule = '  body[data-game-ready] #canvas { cursor: none !important; }\n'
    anchor = '  body[data-game-ready] #canvas { visibility: visible; }\n'
    if html.count(anchor) != 1:
        raise ValueError('Review native cursor readiness placement')
    if rule not in html:
        html = html.replace(anchor, anchor + rule, 1)
    player.write_text(html)


def unpack_release(data, release, destination):
    if len(data) != release['bytes'] or hashlib.sha256(data).hexdigest() != release['sha256']:
        raise ValueError('Hosted release download failed integrity verification')
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        members = archive.getmembers()
        if len(members) != len(release['files']):
            raise ValueError('Unexpected release file count')
        seen = set()
        for member in members:
            path = PurePosixPath(member.name)
            record = release['files'].get(member.name)
            if (not member.isfile() or path.is_absolute() or '..' in path.parts or
                    member.name in seen or record is None or member.size != record['bytes'] or
                    member.size > 24 * 1024 * 1024):
                raise ValueError('Unsafe or unexpected release entry')
            seen.add(member.name)
            content = archive.extractfile(member).read()
            if hashlib.sha256(content).hexdigest() != record['sha256']:
                raise ValueError('Release file failed integrity verification')
            target = destination / member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)


def install_runtime_safety(static):
    """Contain a failed guest and bound its own unretired graphics work."""
    page = static / 'majesty/index.html'
    html = page.read_text()
    changes = {
        'function showFailure(what) {':
            'let stopGameRuntime = () => {};\nfunction showFailure(what) {\n  stopGameRuntime();',
        '    preinitializedWebGPUDevice: device,':
            '    preinitializedWebGPUDevice: graphicsGuard.device,',
        '  device.lost.then((info) => showFailure(`The graphics device was lost: ${info.message}`));':
            '''  const {guardGraphicsDevice, createRuntimeStop} = await import("../hosting/runtime-safety.mjs");
  const graphicsGuard = guardGraphicsDevice(device, {fail: showFailure});
  device.lost.then((info) => {
    if (info.reason !== "destroyed") showFailure(`The graphics device was lost: ${info.message}`);
  });''',
        '  window.Module = Module;':
            '''  const {installGameAudio} = await import("../hosting/audio-start.mjs");
  const stopAudio = installGameAudio(Module);
  const stopRuntime = createRuntimeStop({module: Module, device, stopAudio,
    stopThreads: () => { if (typeof PThread !== "undefined") PThread.terminateAllThreads(); }});
  const onRuntimeError = event => {
    const source = String(event.filename || event.reason?.stack || "");
    if (source.includes("/majesty/MajestyRecomp.") || source.includes("/hosting/runtime-safety.mjs"))
      showFailure(event.message || event.reason?.message || "Game runtime error");
  };
  addEventListener("error", onRuntimeError);
  addEventListener("unhandledrejection", onRuntimeError);
  stopGameRuntime = () => {
    removeEventListener("error", onRuntimeError);
    removeEventListener("unhandledrejection", onRuntimeError);
    graphicsGuard.stop(); stopRuntime();
  };
  addEventListener("pagehide", stopGameRuntime, {once: true});
  window.recompRuntimeSafety = {snapshot: graphicsGuard.snapshot};
  window.Module = Module;''',
    }
    for old, new in changes.items():
        if html.count(old) != 1:
            raise ValueError('Review the runtime safety integration template')
        html = html.replace(old, new, 1)
    page.write_text(html)


def root_player(html, versions=None, artwork=None):
    # Deep links also receive the favicon during packaging; emit it once at root.
    html = html.replace('<link rel="icon" href="/hosting/favicon.svg" type="image/svg+xml">', '')
    replacements = {
        '<head>': ('<head>\n<base href="/majesty/">\n'
                  '<link rel="icon" href="/hosting/favicon.svg" type="image/svg+xml">\n'
                  '<link rel="preload" href="/majesty/MajestyRecomp.wasm" as="fetch" crossorigin>\n'
                  '<link rel="preload" href="/majesty/MajestyRecomp.data" as="fetch" crossorigin>\n'
                  '<link rel="preload" href="/majesty/MajestyRecomp.js" as="script">\n'
                  + '\n'.join(f'<link rel="modulepreload" href="/{name}">' for name in [
                      'hosting/root-player.mjs', 'hosting/launcher-client.mjs',
                      'hosting/automatic-assets.mjs', 'hosting/derived-assets.mjs', 'hosting/asset-url.mjs',
                      'hosting/community-updates.mjs',
                      'hosting/content-cache.mjs', 'hosting/audio-start.mjs', 'hosting/runtime-safety.mjs',
                      'hosting/menu-text.mjs',
                      'world/sha256.mjs', 'world/content-hash.mjs',
                      'content/edition-session.mjs', 'content/lost-trail-files.mjs', 'backups/storage.mjs',
                  ]) + '\n<link rel="preload" href="/games.json" as="fetch" crossorigin>'),
        'parts[parts.length - 1] || ""': 'parts[parts.length - 1] || "majesty"',
        '([...new URLSearchParams(location.search)].some(([key]) =>':
            '''const rootController = new AbortController();
addEventListener("pagehide", () => rootController.abort(), {once: true});
const rootPreparation = location.pathname === "/"
  ? import("../hosting/root-player.mjs").then(({prepareRootPlayer}) =>
      prepareRootPlayer({signal: rootController.signal}))
  : Promise.resolve();
let preparedRootGames;
rootPreparation.then(games => { preparedRootGames = games; return ([...new URLSearchParams(location.search)].some(([key]) =>''',
        'startEditionPlayer(start))).catch((e)': 'startEditionPlayer(start))); }).catch((e)',
        'const games = await fetch("../games.json", {signal}).then((r) => r.json());':
            'const games = preparedRootGames || await fetch("../games.json", {signal}).then((r) => r.json());',
        'const dataId = edition ? edition.storageId : id;':
            'const dataId = edition ? edition.storageId : (preparedRootGames?.find(g => g.id === id)?.contentStorageId || id);',
        '  const heroRestoreReceipt = prepareHeroRestore ?':
            '''  const displayProfile = multiplayerProfile !== null ? multiplayerProfile :
    (new URLSearchParams(location.search).get("profile") || "");
  if (displayProfile && !/^[a-zA-Z0-9_-]{1,40}$/.test(displayProfile)) throw Error("Invalid player profile name");
  const displayProfilePath = `${id}/profile` + (frontierProfilePath ? `/${frontierProfilePath}` :
    (displayProfile ? `/${displayProfile}` : ""));
  const {removeMenuTextShadows} = await import("../hosting/menu-text.mjs");
  await removeMenuTextShadows({profilePath: displayProfilePath, signal});
  const heroRestoreReceipt = prepareHeroRestore ?''',
    }
    for old, new in replacements.items():
        if html.count(old) != 1:
            raise ValueError('Qualified player template changed; review the root mount')
        html = html.replace(old, new, 1)
    if versions:
        for filename, version in versions.items():
            html = html.replace(f'href="/majesty/{filename}"', f'href="/majesty/{filename}?v={version}"')
        html = html.replace('script.src = "MajestyRecomp.js";',
                            f'script.src = "MajestyRecomp.js?v={versions["MajestyRecomp.js"]}";')
        html = html.replace('    canvas,', '    canvas,\n    locateFile: filename => {\n'
            f'      const versions = {json.dumps(versions)};\n'
            '      return "/majesty/" + filename + (versions[filename] ? "?v=" + versions[filename] : "");\n'
            '    },', 1)
    if artwork:
        url = '/hosting/original-loading.jpg?v=' + artwork['sha256']
        html = html.replace('</head>',
            f'<link rel="preload" href="{url}" as="image" fetchpriority="high">\n</head>', 1)
        html = html.replace('<body>', '<body>\n'
            '<div id="startup-art" role="status" aria-label="Loading Majesty">'
            f'<img src="{url}" width="800" height="600" alt="Majesty original loading artwork" fetchpriority="high">'
            '</div>', 1)
        html = html.replace('</style>', '''  #startup-art { position: fixed; inset: 0; z-index: 1;
    display: grid; place-items: center; background: #000; pointer-events: none; }
  #startup-art img { display: block; width: min(800px, 100vw);
    height: min(600px, 100dvh); object-fit: contain; }
  body[data-game-ready] #startup-art,
  body:has(#status:not([hidden])) #startup-art { display: none; }
</style>''', 1)
        html = html.replace('document.body.dataset.gameReady = "true";',
            'document.body.dataset.gameReady = "true";\n'
            '      document.getElementById("startup-art")?.remove();\n'
            '      canvas.focus({preventScroll: true});\n'
            '      performance.mark("majesty-menu-ready");', 1)
    return html


def build(destination=None):
    release = json.loads((ROOT / 'deploy/hosted-release.json').read_text())
    url = release['url']
    if not trusted_asset_url(url, 'https://gzyxvhfrxfzxgeae.public.blob.vercel-storage.com/majesty/releases/'):
        raise ValueError('Unrecognized release origin')
    if not 0 < release['bytes'] <= 32 * 1024 * 1024:
        raise ValueError('Oversized hosted release')
    destination = destination or ROOT / '.vercel/output'
    if destination.exists():
        shutil.rmtree(destination)
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read(release['bytes'] + 1)
    unpack_release(data, release, destination)
    static = destination / 'static'
    # Authored frontend changes are built from Git. The qualified engine remains pinned.
    for source in (ROOT / 'web').rglob('*'):
        if source.is_file():
            target = static / source.relative_to(ROOT / 'web')
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    install_content_release(static)
    # Keep the engine archive unchanged; override its old download locations
    # with the authored, integrity-pinned GitHub distribution manifest.
    install_automatic_assets(static)
    install_content_v2_release(static)
    retire_custom_content(static)
    install_alchemist_release(static)
    install_vampiric_revenge_release(static)
    install_community_guilds_release(static)
    install_cpu_snapshot_release(static)
    install_runtime_safety(static)
    enable_native_cursor(static)
    for page in static.rglob('index.html'):
        text = page.read_text()
        if '<head>' in text and 'rel="icon"' not in text:
            page.write_text(text.replace('<head>', '<head>\n<link rel="icon" href="/hosting/favicon.svg" type="image/svg+xml">', 1))
    shutil.copyfile(static / 'index.html', static / 'setup.html')
    versions = {name: release['files']['static/majesty/' + name]['sha256']
                for name in ['MajestyRecomp.js', 'MajestyRecomp.data']}
    versions['MajestyRecomp.wasm'] = release['engineSha256']
    artwork = json.loads((ROOT / 'deploy/loading-art.json').read_text())
    if (not trusted_asset_url(artwork['url'], 'https://gzyxvhfrxfzxgeae.public.blob.vercel-storage.com/majesty/presentation/')
            or not 0 < artwork['bytes'] <= 1024 * 1024):
        raise ValueError('Invalid original loading artwork')
    with urllib.request.urlopen(artwork['url'], timeout=30) as response:
        data = response.read(artwork['bytes'] + 1)
    if len(data) != artwork['bytes'] or hashlib.sha256(data).hexdigest() != artwork['sha256']:
        raise ValueError('Original loading artwork failed integrity verification')
    (static / 'hosting/original-loading.jpg').write_bytes(data)
    (static / 'index.html').write_text(root_player((static / 'majesty/index.html').read_text(), versions, artwork))
    install_single_player(static)
    worker = static / 'worker.js'
    worker_html = worker.read_text()
    old = 'async status({ game }) {'
    if worker_html.count(old) != 1:
        raise ValueError('Review the launcher worker status template')
    worker_html = worker_html.replace(old, 'async status({ game, brief = false }) {', 1)
    old = 'const status = await gameStatus(game, opfsStore(root));'
    if worker_html.count(old) != 1:
        raise ValueError('Review the launcher worker status result')
    worker.write_text(worker_html.replace(old, old + '\n    if (brief) return { status };', 1))
    config_file = destination / 'config.json'
    config = json.loads(config_file.read_text())
    root_index = next(i for i, route in enumerate(config['routes']) if route.get('src') == '/')
    config['routes'].insert(root_index, {'src': '/',
        'has': [{'type': 'query', 'key': 'setup', 'value': '1'}], 'dest': '/setup.html'})
    config['routes'].insert(0, {'src': '/(?:multiplayer|campaign)(?:/.*)?',
        'status': 302, 'headers': {'Location': '/'}})
    for name, version in versions.items():
        route = {'src': '/majesty/' + name.replace('.', r'\.'),
            'has': [{'type': 'query', 'key': 'v', 'value': version}],
            'headers': {'Cache-Control': 'public, max-age=31536000, immutable'}}
        if name.endswith('.wasm'):
            route['dest'] = '/majesty/' + name + '.br'
            route['headers'].update({'Content-Type': 'application/wasm', 'Content-Encoding': 'br'})
        else:
            route['continue'] = True
        config['routes'].insert(1, route)
    config['routes'].insert(1, {'src': '/hosting/original-loading\\.jpg',
        'has': [{'type': 'query', 'key': 'v', 'value': artwork['sha256']}],
        'headers': {'Cache-Control': 'public, max-age=31536000, immutable'}, 'continue': True})
    config_file.write_text(json.dumps(config, indent=2) + '\n')
    runpy.run_path(str(ROOT / 'scripts/lib/published_player_release.py'))['install'](ROOT, destination)
    runpy.run_path(str(ROOT / 'scripts/lib/root_player_presentation.py'))['install'](ROOT, destination)
    runpy.run_path(str(ROOT / 'scripts/lib/bards_world_scale_release.py'))['install'](ROOT, destination)
    runpy.run_path(str(ROOT / 'scripts/lib/compact_community.py'))['install'](ROOT, destination)
    runpy.run_path(str(ROOT / 'scripts/lib/visible_names_release.py'))['install'](ROOT, destination)
    worker_html = worker.read_text()
    # Keep the archive and derived files on the import worker. The worker
    # only loads the installer modules for a new installation.
    handler = 'const handlers = {'
    if worker_html.count(handler) != 1:
        raise ValueError('Review the launcher worker handlers')
    worker_html = worker_html.replace(handler, handler + '''
  async download({ record, folder }) {
    const { downloadAssets } = await import("./hosting/automatic-assets.mjs");
    return downloadAssets(record, folder);
  },
  async derive({ game, recipe }) {
    const { collectGameFiles, buildDerivedFiles } = await import("./hosting/derived-assets.mjs");
    const base = await dirFor(recipe.baseId + "/game", false);
    const files = await buildDerivedFiles(await collectGameFiles(base), recipe);
    return handlers.import({ game, kind: "files", files });
  },''', 1)
    worker.write_text(worker_html)
    print(f"Built {release['release']} for / with the pinned native engine")


if __name__ == '__main__':
    build()
