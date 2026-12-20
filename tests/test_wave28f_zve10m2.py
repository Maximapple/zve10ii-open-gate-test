import hashlib
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
import zve10m2_run as R
import zve10m2_apply as A

LEAK_TOKS = (b"/Us" + b"ers/", b".par" + b"adev", b"D08D60" + b"1F53D9")


def _dt_needed(so_bytes: bytes) -> int:
    e_phoff = struct.unpack_from("<Q", so_bytes, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", so_bytes, 0x36)
    n = 0
    for i in range(e_phnum):
        pt, _, po, _, _, fs, _, _ = struct.unpack_from("<IIQQQQQQ", so_bytes, e_phoff + i * e_phentsize)
        if pt == 2:
            for off in range(po, po + fs, 16):
                tag, _ = struct.unpack_from("<qQ", so_bytes, off)
                if tag == 0:
                    break
                if tag == 1:
                    n += 1
    return n


class Wave28FZve10m2Tests(unittest.TestCase):
    def test_rt300_and_hfr_pinned_clean_and_wired(self):
        entries = [
            ("RT16", "libJit_zve10m2_rt300_apply.so", "705f17cd7bea31b05f5ddddf1ce55ffe9b3ae7091f49fce3a818cea542e40ecb", 8516, 0),
            ("RT17", "libJit_zve10m2_rt300_putback.so", "86fe1e3cbd1c20c8409fe224d0755175be787ce924779ab209382e15a35d98bd", 8517, 0),
            ("HF16", "libJit_zve10m2_hfr_cp_apply.so", "f4d2061ff86427ec1f87221443b1c95e569712b35d36319d1c8eb69e47df0518", 8716, 1),
            ("HF17", "libJit_zve10m2_hfr_cp_putback.so", "8abfb3a56cb24ce99768daf997ab693f62d643fab1199afe7929994c79807eca", 8717, 1),
            ("HM16", "libJit_zve10m2_hfr_mpr_apply.so", "a607bf59ed953f75cb35fee85e38f1a02531861196a454b9560560d04edcd80c", 8726, 0),
            ("HM17", "libJit_zve10m2_hfr_mpr_putback.so", "003892fdb61c5337d060b3aa825e0de031832e7d9ea1f80acb754921dcaa6b98", 8727, 0),
        ]
        for step, fn, want_sha, want_lvl, want_needed in entries:
            b = (CT6 / "helper_zve10m2" / fn).read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            self.assertEqual(_dt_needed(b), want_needed)
            for tok in LEAK_TOKS:
                self.assertNotIn(tok, b)
            self.assertEqual(R.WRITE_STEPS[step][:2], (fn, want_sha))
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertEqual(R.LEVELS[step], want_lvl)
        self.assertEqual(A.STEPS["og-remaintime-300m"], ("RT16",))
        self.assertEqual(A.STEPS["og-remaintime-300m-putback"], ("RT17",))
        self.assertEqual(A.STEPS["hfr-fallback"], ("HF16", "HM16"))
        self.assertEqual(A.STEPS["hfr-fallback-putback"], ("HM17", "HF17"))
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))
        keys = [k.lower() for k in R.WRITE_STEPS]
        self.assertEqual(len(keys), len(set(keys)))

    def test_cli_dry_run(self):
        for cmd, step in (
            ("og-remaintime-300m", "RT16"),
            ("og-remaintime-300m-putback", "RT17"),
            ("hfr-fallback", "HF16"),
            ("hfr-fallback-putback", "HM17"),
        ):
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py"), cmd, "--dry-run"],
                capture_output=True, text=True, check=True,
            )
            self.assertIn(step, r.stdout)
            self.assertIn("OFFLINE-EMULATED ONLY", r.stdout)


if __name__ == "__main__":
    unittest.main()
