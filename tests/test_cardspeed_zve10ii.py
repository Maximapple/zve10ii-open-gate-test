"""Offline Unicorn and lifecycle tests for cardspeed_off_zve10m2_v1 (F36/F37/F38, ZV-E10 II 1.02).

OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (ZV-E10 II, 1.02); volatile RAM only.
"""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
CS_DIR = ROOT / "contrib/zve10ii/cardspeed"
sys.path.insert(0, str(CT6))
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
sys.path.insert(0, str(CS_DIR))
import zve10m2_apply  # noqa: E402
import ct1_common as c  # noqa: E402
import zve10m2_run  # noqa: E402
import emu_cardspeed_zve10ii as emu_cs  # noqa: E402

DESIGN = ROOT / "windows/tools/modding/designs/cardspeed_off_zve10m2_v1.json"


def _find_libmpr():
    for var in ("ZVE10II_LIBMPR", "ZVE10M2_LIBMPR"):
        p = os.environ.get(var)
        if p and Path(p).is_file():
            return Path(p)
    for var in ("ZVE10II_FW_DIR", "ZVE10M2_FW_DIR", "ZVE10M2_FW_DEV"):
        fw_dir = os.environ.get(var)
        if fw_dir:
            for rel in ("nflasha15_unpacked/lib/libmpr.so", "nflasha15/lib/libmpr.so", "libmpr.so"):
                cand = Path(fw_dir) / rel
                if cand.is_file():
                    return cand
    return None


class CardSpeedOffZve10iiTests(unittest.TestCase):
    def test_pins_design_and_disjoint_from_cardspeed400(self):
        d = json.loads(DESIGN.read_text(encoding="utf8"))
        self.assertEqual(d["design"], "cardspeed_off_zve10m2_v1")
        self.assertEqual(len(d["sites"]), 2)
        vas = [int(s["va"], 16) for s in d["sites"]]
        self.assertEqual(vas, [0xEE114, 0xEE1B4])
        # Strictly disjoint from Wave 1 cardspeed400 code sites (0xee194, 0xee1a4)
        self.assertTrue(set(vas).isdisjoint({0xEE194, 0xEE1A4}))

        for step in ("F36", "F37", "F38"):
            name, sha = zve10m2_run.PINS[step]
            raw = (zve10m2_run.S3 / name).read_bytes()
            self.assertEqual(c.sha256(raw), sha)
            self.assertLessEqual(len(raw), 65520)
        self.assertEqual(zve10m2_run.LEVELS["F36"], 4636)
        self.assertEqual(zve10m2_run.LEVELS["F37"], 4637)
        self.assertEqual(zve10m2_run.LEVELS["F38"], 4638)

    def test_elf_suite_sparse(self):
        log = emu_cs.run_all(mpr_path=None, write_log=False)
        self.assertEqual(log[-1], "ALL PASS")

    def test_semantic_emulation_with_firmware(self):
        mpr = _find_libmpr()
        if mpr is None:
            self.skipTest("Set ZVE10II_LIBMPR (or ZVE10II_FW_DIR) for RateCheck semantic emulation")
        spec = importlib.util.spec_from_file_location("build_cardspeed_zve10ii", CS_DIR / "build_cardspeed_zve10ii.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.build_design(mpr)
        log = emu_cs.run_all(mpr_path=mpr, write_log=False)
        self.assertIn("PASS C8:", "\n".join(log))
        self.assertEqual(log[-1], "ALL PASS")

    def test_launchers_and_cli_selftest(self):
        for sh in (
            ROOT / "macos/cardspeed_check.command",
            ROOT / "macos/cardspeed_apply.command",
            ROOT / "macos/cardspeed_putback.command",
            ROOT / "linux/cardspeed_check.sh",
            ROOT / "linux/cardspeed_apply.sh",
            ROOT / "linux/cardspeed_putback.sh",
            CS_DIR / "build.sh",
        ):
            self.assertTrue(sh.is_file(), sh)
            self.assertTrue(sh.stat().st_mode & stat.S_IXUSR, f"{sh.name} not executable")
        for cmdf in (
            ROOT / "windows/cardspeed_check.cmd",
            ROOT / "windows/cardspeed_apply.cmd",
            ROOT / "windows/cardspeed_putback.cmd",
        ):
            raw = cmdf.read_bytes()
            self.assertIn(b"\r\n", raw, f"{cmdf.name} missing CRLF")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"{cmdf.name} has bare LF")

        for args in (
            ["cardspeed-check", "--dry-run"],
            ["cardspeed", "--dry-run"],
            ["cardspeed-putback", "--dry-run"],
            ["cardspeed-check", "--selftest"],
            ["cardspeed", "--selftest"],
            ["cardspeed-putback", "--selftest"],
            ["apply", "--cardspeed", "--selftest"],
            ["putback", "--cardspeed", "--selftest"],
            ["apply57", "--cardspeed", "--selftest"],
            ["apply", "--a6700-window", "--hbr", "--cardspeed", "--dry-run"],
            ["apply", "--a6700-window", "--hbr", "--cardspeed", "--selftest"],
            ["putback", "--a6700-window", "--hbr", "--cardspeed", "--dry-run"],
            ["putback", "--a6700-window", "--hbr", "--cardspeed", "--selftest"],
        ):
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py"), *args],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r.returncode, 0, f"{args} failed:\n{r.stdout}\n{r.stderr}")

        import argparse
        mk = lambda what, **kw: argparse.Namespace(
            what=what, no_screen=False, no_meta=False, a6700_window=True, keep_records=False,
            no_vdseq_panic=False, dsq_menu=False, hbr=kw.get("hbr", False), cardspeed=kw.get("cardspeed", False),
            hdmi32=False, hdmi32_pro=False, desqueeze_af=False,
        )
        self.assertEqual(zve10m2_apply.plan(mk("apply", hbr=True, cardspeed=True)), ("L13", "W5", "L16", "L19", "S16", "B19", "F37"))
        self.assertEqual(zve10m2_apply.plan(mk("putback", hbr=True, cardspeed=True)), ("F38", "B20", "S17", "L20", "L17", "W6", "L14"))

        for bad in (
            ["apply57", "--hbr", "--cardspeed", "--dry-run"],
            ["screen", "--cardspeed", "--dry-run"],
        ):
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py"), *bad],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(r.returncode, 0, f"expected refusal for {bad}")


if __name__ == "__main__":
    unittest.main()
