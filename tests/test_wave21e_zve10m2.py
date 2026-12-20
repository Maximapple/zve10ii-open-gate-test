import hashlib
import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
import zve10m2_apply as A
import zve10m2_run as R


class Wave21EZVE10M2Tests(unittest.TestCase):
    def test_libs_pinned_clean_and_unique_levels(self):
        entries = [
            ("HD16", "libJit_zve10m2_hd1080_apply.so", "99a8538ea21bf8b01ff40c64242c49f8a241338b017958f8f9a286dbde528204"),
            ("HD17", "libJit_zve10m2_hd1080_putback.so", "a1c491750b174eeb9379ac4bc20f829374c54c0774e79f8fbf497ed4b17b8a1e"),
        ]
        for step, fn, want_sha in entries:
            b = (CT6 / "helper_zve10m2" / fn).read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            for tok in (b"/Users/", b".paradev", b"D08D601F53D9"):
                self.assertNotIn(tok, b)
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertIn(step, R.LEVELS)
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))

        hd = json.loads((ROOT / "windows/tools/modding/designs/oversampled_1080p60_zve10m2_v1.json").read_text())
        self.assertTrue(hd["ram_only"])
        self.assertEqual(len(hd["guards"]), 13)
        self.assertEqual(len(hd["writes"]), 13)
        self.assertIn("OFFLINE-EMULATED ONLY", hd["status"])

    def test_cli_opt_in_dry_run(self):
        for cmd, step in (
            ("oversampled-1080p60", "HD16"),
            ("oversampled-1080p60-putback", "HD17"),
        ):
            self.assertEqual(A.STEPS[cmd], (step,))
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py"), cmd, "--dry-run"],
                capture_output=True, text=True, check=True,
            )
            self.assertIn(step, r.stdout)
            self.assertIn("OFFLINE-EMULATED ONLY", r.stdout)


if __name__ == "__main__":
    unittest.main()
