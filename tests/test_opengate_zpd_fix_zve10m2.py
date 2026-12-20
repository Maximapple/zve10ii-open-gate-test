import hashlib
import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
import zve10m2_apply as A
import zve10m2_run as R


class OpenGateZpdFixZVE10M2Tests(unittest.TestCase):
    def test_zpd_libs_pinned_clean_and_unique_levels(self):
        entries = [
            ("ZP16", "libJit_zve10m2_zpd_apply.so", "a3bb1939906109dfcb296fc8d7130adcbcac5af88111a1f90a2559f9e591e405"),
            ("ZP17", "libJit_zve10m2_zpd_putback.so", "6b384a54ca7099a98b9dbee382f192fb1590fa9f196f43b7dda4ab5000399622"),
        ]
        for step, fn, want_sha in entries:
            p = CT6 / "helper_zve10m2" / fn
            b = p.read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            for tok in (b"/Users/", b".paradev", b"D08D601F53D9"):
                self.assertNotIn(tok, b)
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertIn(step, R.LEVELS)
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))
        d = json.loads((ROOT / "windows/tools/modding/designs/opengate_zpd_fix_zve10m2_v1.json").read_text())
        self.assertTrue(d["ram_only"])
        self.assertEqual(len(d["sites"]), 7)
        self.assertIn("OFFLINE-EMULATED ONLY", d["status"])

    def test_4k_apply_includes_vh41_and_zpd_fix(self):
        args_a = SimpleNamespace(what="apply", no_screen=False, no_meta=False, a6700_window=False, keep_records=False, no_vdseq_panic=False, dsq_menu=False)
        self.assertEqual(A.plan(args_a), ("L13", "L5", "VH41", "ZP16", "L16", "L19", "S16"))
        args_p = SimpleNamespace(what="putback", no_screen=False, no_meta=False, a6700_window=False, keep_records=False, no_vdseq_panic=False, dsq_menu=False)
        self.assertEqual(A.plan(args_p), ("S17", "L20", "L17", "ZP17", "VH42", "L6", "L14"))
        self.assertEqual(A.STEPS["opengate-zpd-fix"], ("ZP16",))
        self.assertEqual(A.STEPS["opengate-zpd-fix-putback"], ("ZP17",))
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py"), "apply", "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("VH41", r.stdout)
        self.assertIn("ZP16", r.stdout)


if __name__ == "__main__":
    unittest.main()
