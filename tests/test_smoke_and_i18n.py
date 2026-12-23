from __future__ import annotations

import importlib
import string
import unittest

from core.cli_runner import parse_safe_cli_args
from core.i18n import COMMAND_CHEATSHEET, SUPPORTED_LANGUAGES, TRANSLATIONS, UPDATE_INTERVAL_OPTIONS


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

    def test_all_language_keys_match_exactly(self) -> None:
        self.assertEqual(set(TRANSLATIONS.keys()), set(SUPPORTED_LANGUAGES))
        zh_keys = set(TRANSLATIONS["zh"].keys())
        for lang in SUPPORTED_LANGUAGES:
            if lang == "zh":
                continue
            lang_keys = set(TRANSLATIONS[lang].keys())
            self.assertEqual(zh_keys - lang_keys, set(), f"存在在 {lang} 中缺失的词条")
            self.assertEqual(lang_keys - zh_keys, set(), f"存在仅在 {lang} 中多余的词条")

    def test_i18n_values_non_empty_and_placeholders_aligned(self) -> None:
        for key, zh_val in TRANSLATIONS["zh"].items():
            zh_ph = _extract_placeholders(zh_val)
            with self.subTest(key=key):
                self.assertTrue(zh_val.strip(), f"zh[{key}] 为空")
                for lang in SUPPORTED_LANGUAGES:
                    if lang == "zh":
                        continue
                    val = TRANSLATIONS[lang][key]
                    self.assertTrue(val.strip(), f"{lang}[{key}] 为空")
                    self.assertEqual(
                        zh_ph,
                        _extract_placeholders(val),
                        f"词条 {key} 的 zh 与 {lang} 占位符不一致",
                    )

    def test_cheatsheet_entries_valid_and_safe(self) -> None:
        for entry in COMMAND_CHEATSHEET:
            self.assertEqual(len(entry), 5)
            cat_key, cmd, zh_desc, en_desc, ru_desc = entry
            with self.subTest(cmd=cmd):
                for lang in SUPPORTED_LANGUAGES:
                    self.assertIn(cat_key, TRANSLATIONS[lang])
                self.assertTrue(zh_desc.strip())
                self.assertTrue(en_desc.strip())
                self.assertTrue(ru_desc.strip())
                args, err_code, _detail = parse_safe_cli_args(cmd)
                self.assertIsNone(err_code)
                self.assertTrue(len(args) >= 1)

    def test_update_interval_option_keys_exist(self) -> None:
        for fkey, days in UPDATE_INTERVAL_OPTIONS:
            self.assertGreaterEqual(days, 1)
            for lang in SUPPORTED_LANGUAGES:
                self.assertIn(f"freq_{fkey}", TRANSLATIONS[lang])


if __name__ == "__main__":
    unittest.main()