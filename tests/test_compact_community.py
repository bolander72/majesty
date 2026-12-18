import hashlib
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lib import compact_community as policy


class CompactCommunityTests(unittest.TestCase):
    def test_health_hooks_are_limited_to_selected_trees_and_percentages(self):
        adapt = runpy.run_path(str(ROOT / 'scripts/prepare-compact-community.py'))['adapt']
        healing = '($GetAttribute(Hero, #ATTRIB_HP) * 100) / $GetAttribute(Hero, #ATTRIB_MaxHP)'
        trees = ['Bards_Troubadour_Tree', 'Bards_Spellsinger_Tree']
        source = ''.join(f'function {name}(agent ThisAgent) declare begin $Act(ThisAgent); end\n'
                         for name in trees + ['Bards_Blade_Dancer_Tree'])
        source += ''.join(f'function {name}(agent Hero) declare integer hp; begin hp = {healing}; end\n'
                          for name in ['Eval_For_Healing', 'MJC_Eval_For_Healing'])
        source += ('function Retreat(agent Hero) declare begin\n'
                   + 'if ($haslowHP(Hero)) return;\n' * 40 + 'end\n')
        changed = adapt(source)
        for name in trees:
            self.assertIn(f'{name}(agent ThisAgent) declare begin $MJP_Support_Health(ThisAgent); $Act', changed)
        self.assertIn('Bards_Blade_Dancer_Tree(agent ThisAgent) declare begin $Act', changed)
        self.assertEqual(changed.count('hp = $MJP_Health_Percent('), 2)
        self.assertEqual(changed.count('$MJP_Support_Low_HP(Hero)'), 40)
        with self.assertRaisesRegex(ValueError, 'retreat calls'):
            adapt(source.replace('$haslowHP', '$Other', 1))
        with self.assertRaisesRegex(ValueError, 'health adaptation'):
            adapt(source.replace('* 100', '* 101', 1))

    def test_layout_and_patch_are_bound_to_the_reviewed_sources(self):
        layout = json.loads((ROOT / 'deploy/community-sdk-layout.json').read_text())
        self.assertEqual(sorted(layout['sourceOrder']), list(range(1052)))
        self.assertEqual(len(layout['signatureLengths']), 1052)
        for a, b in layout['signatureLengths']:
            self.assertTrue(0 <= a <= 62 and 0 <= b <= 62)
        patch = (ROOT / 'patches/community-high-level-health.bsdiff').read_bytes()
        self.assertEqual(hashlib.sha256(patch).hexdigest(), policy.HEALTH_PATCH)
        self.assertIn(policy.HEALTH, (ROOT / 'web/hosting/asset-url.mjs').read_text())

    def test_unreviewed_source_rejected_before_decoding(self):
        with self.assertRaisesRegex(ValueError, 'Unexpected community'):
            policy.compact(b'other build', {})
        with self.assertRaisesRegex(ValueError, 'Unexpected community'):
            policy.apply_health_patch(b'other build', b'other patch')

    def test_types_and_zero_length_arrays_are_separate(self):
        u32 = policy.U32.pack
        a = policy.block(1, u32(5))
        b = policy.block(1, u32(2))
        header = u32(0) * 2
        for left, right in [(a, b), (a, b''), (b'', b), (b'', b'')]:
            record = header + u32(len(left)//20) + left + u32(len(right)//20) + right
            self.assertEqual(policy.signature(record), (header, left, right))
            table = u32(1) + b'foo\0' + policy.block(1, record) + u32(0) * 2
            self.assertEqual(list(policy.symbols(table))[1], (b'foo\0', (header, left, right)))

    def test_original_sdk_outputs_if_available(self):
        source = ROOT / 'output/pr-1-recovery/current-compiled-001/common.bcd'
        if not source.is_file():
            self.skipTest('Local original SDK output unavailable')
        layout = json.loads((ROOT / 'deploy/community-sdk-layout.json').read_text())
        compact = policy.compact(source.read_bytes(), layout)
        patch = (ROOT / 'patches/community-high-level-health.bsdiff').read_bytes()
        self.assertEqual(policy.sdk_layout(source.read_bytes(), compact), layout)
        final = policy.apply_health_patch(compact, patch)
        self.assertNotIn(b"AuditDamageBefore", final)
        self.assertNotIn(b"PerfAudit", final)
        self.assertEqual(hashlib.sha256(final).hexdigest(), policy.HEALTH)
        self.assertEqual(policy.sections(compact)[2], policy.sections(final)[2])
        with self.assertRaises(ValueError):
            policy.apply_health_patch(compact, patch[:-1] + bytes([patch[-1] ^ 1]))
        layout['signatureLengths'][0][0] -= 1
        with self.assertRaises(ValueError):
            policy.compact(source.read_bytes(), layout)

    def test_source_policies_are_current(self):
        policy.verify_sources(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in policy.SOURCE_FILES:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / name).read_bytes())
            target.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Rebuild the community library'):
                policy.install(root, root / 'missing-output')
