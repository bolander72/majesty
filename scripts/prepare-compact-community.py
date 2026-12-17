#!/usr/bin/env python3
"""Prepare a private SDK rebuild from the verified guild-usability sources."""
import argparse
import json
from pathlib import Path
import re
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'third_party/majesty-mod-manager/src'))
from majesty_cam.gpl import parse_gpl, DefinitionKind
from lib.community_creator_baseline import verify_compiled_baseline, digest


def adapt(text):
    parsed = parse_gpl(text)
    changes = []
    for name in ['Bards_Troubadour_Tree', 'Bards_Spellsinger_Tree', 'Eval_For_Healing', 'MJC_Eval_For_Healing']:
        item = parsed.require(DefinitionKind.FUNCTION, name)
        if name.startswith('Bards_'):
            changed, n = re.subn(r'\bbegin\b', 'begin $MJP_Support_Health(ThisAgent);', item.text, count=1, flags=re.I)
        else:
            changed, n = re.subn(
                r'\(\$GetAttribute\(Hero, #ATTRIB_HP\) \* 100\) /(\s*)\$GetAttribute\(Hero, #ATTRIB_MaxHP\)',
                r'$MJP_Health_Percent($GetAttribute(Hero, #ATTRIB_HP),\1$GetAttribute(Hero, #ATTRIB_MaxHP))', item.text)
        if n != 1:
            raise ValueError('Review the health adaptation for ' + name)
        changes.append((item.span.start, item.span.end, changed))
    for start, end, change in sorted(changes, reverse=True):
        text = text[:start] + change + text[end:]
    text, n = re.subn(r'\$haslowhp\b(?=\s*\()', '$MJP_Support_Low_HP', text, flags=re.I)
    if n != 40:
        raise ValueError('Review community retreat calls')
    for name in ['bards-hall/high-level-health.gpl', 'high-level-health.gpl']:
        text += '\n\n' + (ROOT / 'content/community-mods' / name).read_text()
    return text


def prepare(source, compiled, out, health):
    outputs = runpy.run_path(str(ROOT / 'scripts/prepare-community-high-level-health.py'))['CURRENT_OUTPUTS']
    reference = dict(compilerSha256='8cfbf6fff1cf90d7aaf334392352515eb0f989a35a16bc99f225e52af38820c4',
                     outputs={k: dict(bytes=size, sha256=sha, sourceDefinitions=n, compiledDefinitions=n)
                              for k, (size, sha, n) in outputs.items()})
    verification = verify_compiled_baseline(source, reference, compiled)
    proof = json.loads((source / 'source-stage.json').read_bytes())
    out.mkdir(parents=True)
    merged = 'Any/Merged.gpl'
    for name in proof['files']:
        if name != merged:
            target = out / 'sources' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((source / 'sources' / name).read_bytes())
    text = (source / 'sources' / merged).read_bytes().decode('cp1252')
    if health:
        text = adapt(text)
    del proof['files'][merged]
    # Keep original source lines and equal-width file names so we can compare
    # the complete instruction section after normalizing just the debug names.
    items = parse_gpl(text).items
    boundaries = [0] + [item.span.start for item in items[1:]] + [len(text)]
    line = 0
    for index, (a, b) in enumerate(zip(boundaries, boundaries[1:])):
        name = f'Any/S{index:05d}.gpl'
        data = b'\n' * line + text[a:b].encode('cp1252')
        line += text[a:b].count('\n')
        (out / 'sources' / name).write_bytes(data)
        proof['files'][name] = digest(data)
    proof['compactSdk'] = dict(original=verification, health=health)
    (out / 'source-stage.json').write_text(json.dumps(proof, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['source', 'compiled', 'out']:
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--health', action='store_true')
    args = parser.parse_args()
    prepare(args.source, args.compiled, args.out, args.health)
