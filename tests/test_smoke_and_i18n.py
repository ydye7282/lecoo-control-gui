from __future__ import annotations

import importlib
import string
import unittest

from core.cli_runner import parse_safe_cli_args
from core.i18n import COMMAND_CHEATSHEET, TRANSLATIONS, UPDATE_INTERVAL_OPTIONS


def _extract_placeholders(template: str) -> set[str]:
    fields: set[str] = set()
    for _literal, field_name, _fmt_spec, _conv in string.Formatter().parse(template):
        if field_name is not None:
            fields.add(field_name)
    return fields


class TestSmokeAndI18n(unittest.TestCase):
    def test_all_project_modules_import_cleanly(self) -> None:
        modules = [
            "core.autostart",
            "core.cli_runner",
            "core.i18n",
            "core.parsers",
            "core.updater",
            "core.workers",
            "ui.styles",
            "ui.widgets",
            "ui.icon_factory",
            "ui.pages.battery_page",
            "ui.pages.thermal_page",
            "ui.pages.lighting_page",
            "ui.pages.settings_page",
            "ui.pages.terminal_page",
            "ui.controllers.hardware_controller",
            "ui.controllers.privilege_controller",
            "ui.controllers.update_controller",
            "ui.main_window",
        ]
        for mod_name in modules:
            with self.subTest(module=mod_name):
                importlib.import_module(mod_name)

    def test_zh_and_en_keys_match_exactly(self) -> None:
        zh_keys = set(TRANSLATIONS["zh"].keys())
        en_keys = set(TRANSLATIONS["en"].keys())
        self.assertEqual(zh_keys - en_keys, set(), "存在仅在中文中定义的词条")
        self.assertEqual(en_keys - zh_keys, set(), "存在仅在英文中定义的词条")

    def test_i18n_values_non_empty_and_placeholders_aligned(self) -> None:
        for key, zh_val in TRANSLATIONS["zh"].items():
            en_val = TRANSLATIONS["en"][key]
            with self.subTest(key=key):
                self.assertTrue(zh_val.strip(), f"zh[{key}] 为空")
                self.assertTrue(en_val.strip(), f"en[{key}] 为空")
                self.assertEqual(
                    _extract_placeholders(zh_val),
                    _extract_placeholders(en_val),
                    f"词条 {key} 的中英文占位符不一致",
                )

    def test_cheatsheet_entries_valid_and_safe(self) -> None:
        for entry in COMMAND_CHEATSHEET:
            self.assertEqual(len(entry), 4)
            cat_key, cmd, zh_desc, en_desc = entry
            with self.subTest(cmd=cmd):
                self.assertIn(cat_key, TRANSLATIONS["zh"])
                self.assertIn(cat_key, TRANSLATIONS["en"])
                self.assertTrue(zh_desc.strip())
                self.assertTrue(en_desc.strip())
                args, err_code, _detail = parse_safe_cli_args(cmd)
                self.assertIsNone(err_code)
                self.assertTrue(len(args) >= 1)

    def test_update_interval_option_keys_exist(self) -> None:
        for fkey, days in UPDATE_INTERVAL_OPTIONS:
            self.assertGreaterEqual(days, 1)
            self.assertIn(f"freq_{fkey}", TRANSLATIONS["zh"])
            self.assertIn(f"freq_{fkey}", TRANSLATIONS["en"])


if __name__ == "__main__":
    unittest.main()