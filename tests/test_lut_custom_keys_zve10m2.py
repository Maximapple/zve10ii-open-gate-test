import hashlib, json, struct, unittest
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / 'windows/tools/camera_tests/CT6_memory_read_check'
sys.path.insert(0, str(CT6))
import zve10m2_run as R
import zve10m2_apply as A

class LutCustomKeysTests(unittest.TestCase):
    def test_libs_pinned_size_arch_dt_needed_and_clean(self):
        entries = [('LK16', 'libJit_zve10m2_lutck_apply.so', '73c8230e9cde53cb9f4d37128d460d533df5422ed4e91ed7fbbcd0c70c82203e', 'lutck_zve10m2_v1'), ('LK17', 'libJit_zve10m2_lutck_putback.so', '458371c1dc5d92e43605f32e9a0c3efa6483d49580ca6dbd24b98f655607d4d3', 'lutck_zve10m2_v1')]
        for step_key, fn, want_sha, design in entries:
            p = CT6 / 'helper_zve10m2' / fn
            self.assertTrue(p.is_file(), str(p))
            b = p.read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from('<H', b, 18)[0], 183)
            e_phoff = struct.unpack_from('<Q', b, 0x20)[0]
            e_phentsize, e_phnum = struct.unpack_from('<HH', b, 0x36)
            needed = 0
            for i in range(e_phnum):
                pt, _, po, _, _, fs, _, _ = struct.unpack_from('<IIQQQQQQ', b, e_phoff + i * e_phentsize)
                if pt == 2:
                    for off in range(po, po + fs, 16):
                        tag, _ = struct.unpack_from('<qQ', b, off)
                        if tag == 0: break
                        if tag == 1: needed += 1
            self.assertEqual(needed, 0)
            for tok in (b'/Users/', b'.paradev', b'D08D601F53D9'):
                self.assertNotIn(tok, b)
            self.assertIn(step_key, R.WRITE_STEPS)
            self.assertEqual(R.PINS[step_key], (fn, want_sha))
            self.assertIn(step_key, R.LEVELS)
            d = json.loads((ROOT / 'windows/tools/modding/designs' / f'{design}.json').read_text())
            self.assertTrue(d['ram_only'])
            self.assertTrue(d['still_flags_zero'])
            self.assertIn('OFFLINE-EMULATED ONLY', d['status'])

    def test_cli_steps_registered(self):
        for cli, want_steps in [('lut-custom-keys', ['LK16']), ('lut-custom-keys-putback', ['LK17'])]:
            self.assertIn(cli, A.STEPS)
            self.assertEqual(A.STEPS[cli], tuple(want_steps))

    def test_no_level_collisions(self):
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)), 'duplicate level number in LEVELS')

if __name__ == '__main__':
    unittest.main()
