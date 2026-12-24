from __future__ import annotations

from pathlib import Path
import tempfile
import time
import unittest
import zipfile

from core.autostart import (
    _extract_bat_failure_reason,
    _prepare_silent_bat_copy,
)
from core.updater import (
    _extract_zip_to_dir,
    compare_versions,
    extract_version_from_info,
    normalize_mirror_prefix,
    normalize_version,
    should_auto_check,
)


class TestUpdaterLogic(unittest.TestCase):
    def test_version_parsing_and_comparison(self) -> None:
        self.assertEqual(normalize_version("v0.6.0"), "0.6.0")
        self.assertEqual(normalize_version("Release 1.2.3-beta"), "1.2.3")
        self.assertIsNone(normalize_version("unknown"))

        info_out = "Lecoo Control Center\nDaemon Version: v0.6.2\nEC Chip: IT5570\n"
        self.assertEqual(extract_version_from_info(info_out), "0.6.2")

        self.assertEqual(compare_versions("0.6.0", "0.6.1"), -1)
        self.assertEqual(compare_versions("0.6.0", "0.6"), 0)
        self.assertEqual(compare_versions("0.7.0", "0.6.9"), 1)
        self.assertIsNone(compare_versions(None, "0.6.0"))

    def test_normalize_mirror_prefix(self) -> None:
        self.assertEqual(normalize_mirror_prefix("ghfast.top"), "https://ghfast.top/")
        self.assertEqual(normalize_mirror_prefix("https://ghfast.top/"), "https://ghfast.top/")
        self.assertEqual(normalize_mirror_prefix("   "), "")

    def test_should_auto_check(self) -> None:
        now = time.time()
        self.assertFalse(should_auto_check(False, "30d", 0.0))
        self.assertTrue(should_auto_check(True, "30d", 0.0))
        self.assertFalse(should_auto_check(True, "30d", now))
        self.assertTrue(should_auto_check(True, "30d", now - 35 * 86400))
        # 系统时钟曾被回调时自动补检
        self.assertTrue(should_auto_check(True, "30d", now + 5 * 86400))

    def test_extract_zip_flattens_single_root_and_blocks_zip_slip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_zip = root / "release.zip"
            with zipfile.ZipFile(good_zip, "w") as zf:
                zf.writestr("lecoo-v0.6.0/install.bat", "@echo off\r\necho ok\r\n")
                zf.writestr("lecoo-v0.6.0/lecoo-ctrl.exe", b"MZ")

            dest = root / "out_good"
            dest.mkdir()
            unwrapped = _extract_zip_to_dir(good_zip, dest)
            self.assertTrue((unwrapped / "install.bat").is_file())

            evil_zip = root / "evil.zip"
            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../escape.txt", "pwned")

            dest_evil = root / "out_evil"
            dest_evil.mkdir()
            with self.assertRaises(ValueError):
                _extract_zip_to_dir(evil_zip, dest_evil)


class TestAutostartHelpers(unittest.TestCase):
    def test_prepare_silent_bat_copy_transforms_and_detects_interactive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            normal_bat = root / "install.bat"
            normal_bat.write_text(
                "@echo off\r\n"
                "setlocal\r\n"
                "timeout /t 2 /nobreak >nul\r\n"
                "pause\r\n"
                ":fail\r\n"
                "endlocal\r\n",
                encoding="utf-8",
            )
            temp_bat, is_interactive = _prepare_silent_bat_copy(normal_bat)
            self.assertFalse(is_interactive)
            self.assertIsNotNone(temp_bat)
            assert temp_bat is not None
            transformed = temp_bat.read_text(encoding="utf-8")
            self.assertIn("rem [LCC-GUI] pause skipped", transformed)
            self.assertIn("ping -n 3 127.0.0.1 >nul", transformed)
            self.assertIn('set "_LCC_FAILED=1"', transformed)
            self.assertIn("if defined _LCC_FAILED (endlocal & exit /b 1)", transformed)

            interactive_bat = root / "ask.bat"
            interactive_bat.write_text("@echo off\r\nset /p choice=Continue?\r\n", encoding="utf-8")
            temp2, is_interactive2 = _prepare_silent_bat_copy(interactive_bat)
            self.assertIsNone(temp2)
            self.assertTrue(is_interactive2)

    def test_extract_bat_failure_reason(self) -> None:
        self.assertEqual(
            _extract_bat_failure_reason("[OK] Copy files\n[FAIL] Service register error"),
            "[FAIL] Service register error",
        )
        self.assertIsNone(_extract_bat_failure_reason("[OK] Installed cleanly"))


class TestAutostartWinreg(unittest.TestCase):
    def test_set_autostart_enabled_writes_and_deletes_hkcu_run_without_admin(self) -> None:
        from unittest.mock import MagicMock, patch
        from core import autostart

        store: dict[str, str] = {}

        class _FakeKey:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        fake_winreg = MagicMock()
        fake_winreg.HKEY_CURRENT_USER = object()
        fake_winreg.KEY_SET_VALUE = 2
        fake_winreg.KEY_READ = 1
        fake_winreg.REG_SZ = 1
        fake_winreg.CreateKeyEx.return_value = _FakeKey()
        fake_winreg.OpenKey.return_value = _FakeKey()

        def _set_value_ex(_key, name, _reserved, _rtype, value):
            store[name] = value

        def _query_value_ex(_key, name):
            if name not in store:
                raise FileNotFoundError(name)
            return store[name], 1

        def _delete_value(_key, name):
            if name not in store:
                raise FileNotFoundError(name)
            del store[name]

        fake_winreg.SetValueEx.side_effect = _set_value_ex
        fake_winreg.QueryValueEx.side_effect = _query_value_ex
        fake_winreg.DeleteValue.side_effect = _delete_value

        with (
            patch.object(autostart.sys, "platform", "win32"),
            patch.object(autostart, "winreg", fake_winreg),
        ):
            ok_on, detail_on = autostart.set_autostart_enabled(True, start_minimized=True)
            self.assertTrue(ok_on)
            self.assertEqual(detail_on, "")
            self.assertIn(autostart.RUN_VALUE_NAME, store)
            self.assertIn("--minimized", store[autostart.RUN_VALUE_NAME])
            self.assertTrue(autostart.is_autostart_enabled())

            ok_off, detail_off = autostart.set_autostart_enabled(False)
            self.assertTrue(ok_off)
            self.assertEqual(detail_off, "")
            self.assertNotIn(autostart.RUN_VALUE_NAME, store)
            self.assertFalse(autostart.is_autostart_enabled())

            # 值不存在时关闭也应视为成功
            ok_off2, detail_off2 = autostart.set_autostart_enabled(False)
            self.assertTrue(ok_off2)
            self.assertEqual(detail_off2, "")


if __name__ == "__main__":
    unittest.main()


