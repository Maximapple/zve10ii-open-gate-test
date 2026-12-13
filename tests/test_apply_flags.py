import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "windows/tools/camera_tests/CT6_memory_read_check"))
import zve10m2_apply  # noqa: E402


class Zve10m2ApplyFlagsTests(unittest.TestCase):
    def test_firmware_shown_flag_and_interactive(self):
        buf = io.StringIO()
        with mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), redirect_stdout(buf):
            self.assertEqual(zve10m2_apply.firmware_shown(zve10m2_apply.FIRMWARE), zve10m2_apply.FIRMWARE)
        self.assertIn("--firmware", buf.getvalue())

        with mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                zve10m2_apply.firmware_shown("9.99")
        self.assertIn("Nothing was sent", str(cm.exception))

        with mock.patch("builtins.input", return_value=f" {zve10m2_apply.FIRMWARE} "):
            self.assertEqual(zve10m2_apply.firmware_shown(None), zve10m2_apply.FIRMWARE)

    def test_confirmed_flag_and_interactive(self):
        with mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), redirect_stdout(io.StringIO()):
            self.assertTrue(zve10m2_apply.confirmed(True))

        with mock.patch("builtins.input", return_value="YES"):
            self.assertTrue(zve10m2_apply.confirmed(False))
        with mock.patch("builtins.input", return_value="no"):
            self.assertFalse(zve10m2_apply.confirmed(False))

    def test_main_accepts_firmware_and_yes_without_prompting(self):
        called = []
        with mock.patch.object(sys, "argv", ["zve10m2_apply.py", "apply", "--firmware", zve10m2_apply.FIRMWARE, "-y"]), \
                mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), \
                mock.patch.object(zve10m2_apply, "one_session_apply", side_effect=lambda *a: called.append(a)), \
                redirect_stdout(io.StringIO()):
            zve10m2_apply.main()
        self.assertEqual(len(called), 1)
        self.assertEqual(called[0][0], "apply")


if __name__ == "__main__":
    unittest.main()
