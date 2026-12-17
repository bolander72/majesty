"""Reproduce the pinned per-definition SDK compilation from the public merged BCD.

The SDK carries argument and local type lists forward between definitions
in the same input file. A fresh file per definition resets both. Only the
lengths and source ordinals from that independent compile live in Git.
"""
import bz2
import hashlib
import json
from pathlib import Path
import re
import runpy
import struct
import urllib.request

ORIGINAL = 'd0902fa5653d87cd6c5e0d57eb02941ffa3c5c9c3a166d5aca74be8d04b5c741'
COMPACT = 'df103c7a18dcf631056a34b8e062f9d3197f33d8285fc769332826e7bf260d34'
HEALTH = '26fe198c8b3baa52f7a18596dcc47d0cdf7aef25de7cc6a8f29f22526337c45e'
OLD_SIZE, NEW_SIZE, HEALTH_SIZE = 37409957, 2652417, 2661494
HEALTH_PATCH = 'd73cac2333f999bbf1be3ba865542728bacf2bf54ea1aa5e2be91b35ee461246'
LIBRARY = 'Community_Common.bcd'
PATHS = ('Data/' + LIBRARY, 'DataMX/' + LIBRARY)
URL = ('https://raw.githubusercontent.com/bolander72/majesty/'
       'ce4a48ba3cc7388420b1c2cd5e7a4f22769d9e90/assets/content/guild-usability-v1/')
BARDS_POLICY = runpy.run_path(str(Path(__file__).with_name('bards_world_scale_release.py')))
U32 = struct.Struct('<I')


# Update these together with an independent SDK compilation and patch.
SOURCE_FILES = {
    'content/community-mods/bards-hall/high-level-health.gpl':
        'ef24a869660442e2a33bcb8d1ac67e4aec7c0c4dae6c9bdb271232839df39971',
    'content/community-mods/high-level-health.gpl':
        '1e8f39a923d0dae3e893fa000167dff7505eea307e67b8b8a1e4b918c343ccff',
    'scripts/prepare-compact-community.py':
        'a01740fa0c9b5ab5c0f2c01801b6c8d6b3037be46ad29ba795db2e9c6cf402c7',
    'deploy/community-sdk-layout.json':
        '532c571c6be11104a571300317290a4bc089dd9ec988630bef131ddf702f8e34',
}


def verify_sources(root):
    for name, expected in SOURCE_FILES.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Rebuild the community library after changing {name}')


def word(data, at):
    return U32.unpack_from(data, at)[0]


def checked(data, size, sha):
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
        raise ValueError('Unexpected community script library')
    return data


def block(version, body):
    return struct.pack('<II', len(body) + 16, version) + body + struct.pack('<II', 0, 0xffffffff)


def signature(data):
    # The SDK writes two counted arrays of 20-byte type records.
    mid = 12 + word(data, 8) * 20
    if mid + 4 + word(data, mid) * 20 != len(data):
        raise ValueError('Unknown SDK type records')
    return data[:8], data[12:mid], data[mid+4:]


def symbols(data):
    pos = 0
    for _ in range(3):  # prototypes, functions, expressions
        count = word(data, pos)
        yield U32.pack(count), None
        pos += 4
        for _ in range(count):
            end = data.index(b'\0', pos) + 1
            size = word(data, end)
            yield data[pos:end], signature(data[end+8:end+size-8])
            pos = end + size
    if pos != len(data):
        raise ValueError('Unknown SDK symbol layout')


def sections(data):
    start = 16
    end = start + word(data, start)
    tail = end + word(data, end)
    return data[start+8:end-8], data[end+8:tail-8], data[tail:-8]


def compact(original, layout):
    checked(original, OLD_SIZE, ORIGINAL)
    code, table, dat = sections(original)
    order, lengths = layout['sourceOrder'], layout['signatureLengths']
    if sorted(order) != list(range(1052)) or len(lengths) != len(order):
        raise ValueError('Incomplete SDK layout')
    # Only the fixed-width source names differ in the instruction section.
    # Source line numbers, all executable instructions and DAT remain exact.
    filenames = iter(order)
    code = re.sub(rb'common-Merged\.gpl\x00',
                  lambda _: f'common-S{next(filenames):05d}.gpl\0'.encode('ascii'), code)
    result = bytearray()
    index = 0
    for name, record in symbols(table):
        result.extend(name)
        if record is None:
            continue
        header, *lists = record
        body = bytearray(header)
        if len(lengths[index]) != len(lists):
            raise ValueError('Incomplete SDK signature')
        for types, keep in zip(lists, lengths[index]):
            if type(keep) is not int or not 0 <= keep <= len(types) // 20:
                raise ValueError('Invalid SDK signature length')
            body.extend(U32.pack(keep))
            body.extend(types[len(types) - keep * 20:])
        result.extend(block(1, body))
        index += 1
    root = block(0xffffffff, U32.pack(0) + block(0, code) + block(1, result) + dat)
    return checked(U32.pack(len(root)) + root, NEW_SIZE, COMPACT)


def apply_health_patch(original, patch):
    """Apply only the pinned BSDIFF40 delta between the two SDK compilations.

    The hosted Python build has no package install step. The reviewed patch
    uses in-bounds reads only and signed-magnitude seek offsets.
    """
    checked(original, NEW_SIZE, COMPACT)
    checked(patch, 3058, HEALTH_PATCH)
    control_size, diff_size, size = struct.unpack_from('<QQQ', patch, 8)
    if patch[:8] != b'BSDIFF40' or size != HEALTH_SIZE:
        raise ValueError('Unexpected SDK patch header')
    first, second = 32 + control_size, 32 + control_size + diff_size
    control = bz2.decompress(patch[32:first])
    diff, extra = bz2.decompress(patch[first:second]), bz2.decompress(patch[second:])
    out = bytearray()
    old = delta = literal = 0
    for count, insert, seek in struct.iter_unpack('<QQQ', control):
        if not 0 <= old <= len(original) - count:
            raise ValueError('Unexpected SDK patch range')
        src = original[old:old+count]
        changes = diff[delta:delta+count]
        if len(changes) != count or literal + insert > len(extra):
            raise ValueError('Unexpected SDK patch data')
        out.extend((a + b) & 255 for a, b in zip(src, changes))
        out.extend(extra[literal:literal+insert])
        old += count + (-(seek ^ (1 << 63)) if seek >> 63 else seek)
        delta += count
        literal += insert
    return checked(bytes(out), HEALTH_SIZE, HEALTH)


def install(root, output):
    verify_sources(root)
    static = output / 'static'
    files, recipe, updater = [static / n for n in BARDS_POLICY['BINDINGS']]
    replace = BARDS_POLICY['replace_object']
    catalog, assets = files.read_text(), json.loads(recipe.read_text())
    patches = assets['games']['majesty-community-guilds-v1']['patches']
    for key, old, new in [('COMMUNITY_FILES', ORIGINAL, HEALTH), ('COMMUNITY_SIZES', OLD_SIZE, HEALTH_SIZE)]:
        def update(values):
            for path in PATHS:
                if values[path] != old:
                    raise ValueError('Unexpected community catalog')
                values[path] = new
        catalog = replace(catalog, key, update)

    def accept_prior(values):
        for path in PATHS:
            if ORIGINAL not in values[path]:
                values[path].append(ORIGINAL)
    history = replace(updater.read_text(), 'PREVIOUS', accept_prior)
    target = f'/hosting/{HEALTH}.bcd'
    for path in PATHS:
        matches = [p for p in patches if p['path'] == path]
        if matches != [dict(path=path, sha256=ORIGINAL, bytes=OLD_SIZE, url=URL + path)]:
            raise ValueError('Unexpected community download')
        matches[0].update(sha256=HEALTH, bytes=HEALTH_SIZE, url=target)
    layout = json.loads((root / 'deploy/community-sdk-layout.json').read_text())
    with urllib.request.urlopen(URL + PATHS[0], timeout=90) as response:
        payload = compact(response.read(OLD_SIZE + 1), layout)
    patch = (root / 'patches/community-high-level-health.bsdiff').read_bytes()
    (static / target[1:]).write_bytes(apply_health_patch(payload, patch))
    files.write_text(catalog)
    recipe.write_text(json.dumps(assets, indent=2) + '\n')
    updater.write_text(history)


def sdk_layout(original, reference):
    """Recover the layout from the two official SDK outputs without GPL text."""
    checked(original, OLD_SIZE, ORIGINAL)
    checked(reference, NEW_SIZE, COMPACT)
    code, table, _ = sections(reference)
    order = [int(n) for n in re.findall(rb'common-S(\d{5})\.gpl\x00', code)]
    lengths = []
    for _, record in symbols(table):
        if record is not None:
            lengths.append([len(types) // 20 for types in record[1:]])
    layout = dict(sourceOrder=order, signatureLengths=lengths)
    if compact(original, layout) != reference:
        raise ValueError('Rebuilt library differs from SDK output')
    return layout
