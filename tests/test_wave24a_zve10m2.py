import hashlib, json, struct, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
import zve10m2_run as R
import zve10m2_apply as A


class Wave24AZve10m2Tests(unittest.TestCase):
    def test_libs_pinned_size_arch_dt_needed_and_clean(self):
        entries = [('HL16', 'libJit_zve10m2_histlvl_apply.so', '1513c638e0db99b8cf2ae57d3202f8ae46e1babca8ec30fb8ce5ce9e2bb41add', 'histlvl_zve10m2_v1', 0), ('HL17', 'libJit_zve10m2_histlvl_putback.so', 'efb93d91e7242f4025813ca8ad5c6a7e323e663c9234134b660dc6639747747a', 'histlvl_zve10m2_v1', 0), ('DC16', 'libJit_zve10m2_dcal_apply.so', '0656c39785e7a316c41b147d4393f02a6513322bde5352dcdd71e94ae92ea152', 'dcal_warm_zve10m2_v1', 1), ('DC17', 'libJit_zve10m2_dcal_putback.so', 'af9b121430ec582a5a2a78a8b14945f351109f7474cf7c7aededfced6c616226', 'dcal_warm_zve10m2_v1', 1), ('DP16', 'libJit_zve10m2_dsqpp_apply.so', 'c95d0e63d6d83cb94245c76a3078cfe9cc7e6011de6a63e6faafe3ac47f407a3', 'dsqpp_zve10m2_v1', 1), ('DP17', 'libJit_zve10m2_dsqpp_putback.so', '6b7a8250620afb3b4a3f97a67d2e6d6b25c88d73fdb75bfaca960b7c723be871', 'dsqpp_zve10m2_v1', 1), ('VN16', 'libJit_zve10m2_vnroff_apply.so', '99e38bfa184163a569ce33fe525480d42ff8bb73cf2a2150745d8170738a0f05', 'vnroff_zve10m2_v1', 1), ('VN17', 'libJit_zve10m2_vnroff_putback.so', '7552aa5a194f60cd083bb168747ec4e5a7b3913afc11006d73d161e4d77e0391', 'vnroff_zve10m2_v1', 1)]
        for step, fn, want_sha, design, want_needed in entries:
            b = (CT6 / "helper_zve10m2" / fn).read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            e_phoff = struct.unpack_from("<Q", b, 0x20)[0]
            e_phentsize, e_phnum = struct.unpack_from("<HH", b, 0x36)
            needed = 0
            for i in range(e_phnum):
                pt, _, po, _, _, fs, _, _ = struct.unpack_from("<IIQQQQQQ", b, e_phoff + i * e_phentsize)
                if pt == 2:
                    for off in range(po, po + fs, 16):
                        tag, _ = struct.unpack_from("<qQ", b, off)
                        if tag == 0:
                            break
                        if tag == 1:
                            needed += 1
            self.assertEqual(needed, want_needed, fn)
            for tok in (b"/Users/", b".paradev", b"D08D601F53D9"):
                self.assertNotIn(tok, b, fn)
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertIn(step, R.LEVELS)
            self.assertIn(step, R.WRITE_STEPS)
            d = json.loads((ROOT / "windows/tools/modding/designs" / f"{design}.json").read_text())
            self.assertTrue(d["ram_only"])
            self.assertIn("OFFLINE-EMULATED ONLY", d["status"])
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))
        keys = [k.lower() for k in R.WRITE_STEPS]
        self.assertEqual(len(keys), len(set(keys)))

    def test_cli_opt_in_dry_run(self):
        for cmd, step in (
            ("histogram-level-overlay", "HL16"),
            ("histogram-level-overlay-putback", "HL17"),
            ("lcd-display-cal", "DC16"),
            ("lcd-display-cal-putback", "DC17"),
            ("desqueeze-photo-protect", "DP16"),
            ("desqueeze-photo-protect-putback", "DP17"),
            ("video-nr-off", "VN16"),
            ("video-nr-off-putback", "VN17"),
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
