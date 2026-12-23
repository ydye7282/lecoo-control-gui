from __future__ import annotations

import unittest
from unittest.mock import patch

from core.cli_runner import (
    clean_executable_input,
    detect_dangerous_fan_pwm,
    is_permission_error,
    parse_safe_cli_args,
)
from core.parsers import (
    extract_charge_percent,
    infer_charge_mode,
    infer_kbd_state,
    infer_power_mode,
    parse_battery_info,
    parse_fans_pairs,
    parse_temps_pairs,
    resolve_battery_state_key,
)
from ui.controllers.hardware_controller import HardwareController


class TestParsers(unittest.TestCase):
    def test_infer_charge_mode_and_range(self) -> None:
        self.assertEqual(infer_charge_mode("\x1b[32mActive: 55%..60%\x1b[0m"), ("lifespan", "55% – 60%"))
        self.assertEqual(infer_charge_mode("桌面模式 (40% - 50%)"), ("desk", "40% – 50%"))
        self.assertEqual(infer_charge_mode("Balanced: 75% ~ 80%"), ("balanced", "75% – 80%"))
        self.assertEqual(infer_charge_mode("High: 90% to 95%"), ("high", "90% – 95%"))
        self.assertEqual(
            infer_charge_mode("Charge limit: Full\nNote: power off > 5 min resets EC"),
            ("full", None),
        )

    def test_extract_charge_percent_ignores_limit_range(self) -> None:
        self.assertEqual(extract_charge_percent("Current: 68.4% (Limit: 55%..60%)"), 68)
        self.assertIsNone(extract_charge_percent("Active limit: 55%..60%"))

    def test_infer_power_mode(self) -> None:
        self.assertEqual(infer_power_mode("Power profile: Silent"), "silent")
        self.assertEqual(infer_power_mode("当前档位：性能释放"), "perf")
        self.assertEqual(infer_power_mode("Profile: default"), "default")
        self.assertIsNone(infer_power_mode("Unknown mode"))

    def test_infer_kbd_state(self) -> None:
        self.assertEqual(infer_kbd_state("Keyboard backlight: off"), ("off", 0))
        self.assertEqual(infer_kbd_state("Keyboard backlight: medium"), ("medium", None))
        self.assertEqual(infer_kbd_state("Keyboard backlight: custom (PWM: 128)"), ("custom", 128))
        self.assertEqual(infer_kbd_state("背光：高亮度"), ("high", None))

    def test_parse_battery_info_and_state_resolution(self) -> None:
        sample = "\n".join(
            [
                "Status: Not Charging",
                "Voltage: 15.62 V (15620 mV)",
                "Capacity: 3800 mAh (62.4%)",
                "Energy: 58.4 Wh",
                "Health: 96.5%",
                "Cycle Count: 42",
                "Charge Limit: 55%..60%",
            ]
        )
        with patch("core.parsers.get_windows_power_status", return_value=(1, 0)):
            snap = parse_battery_info(sample)
        self.assertEqual(snap.state_key, "bat_state_not_charging")
        self.assertEqual(snap.voltage_main, "15.62 V")
        self.assertEqual(snap.voltage_sub, "15620 mV")
        self.assertEqual(snap.percent, 62)
        self.assertEqual(snap.capacity_main, "3800 mAh")
        self.assertEqual(snap.energy, "58.4 Wh")
        self.assertEqual(snap.health, "96.5%")
        self.assertEqual(snap.cycles, "42")
        self.assertEqual(snap.limit_raw, "55%..60%")

        with patch("core.parsers.get_windows_power_status", return_value=(0, 0)):
            self.assertEqual(resolve_battery_state_key("Charging", 80), "bat_state_discharging")

    def test_parse_temps_and_fans_pairs(self) -> None:
        self.assertEqual(
            parse_temps_pairs("CPU: 56.5 °C\nSystem: 41 C\n"),
            [("CPU", "56.5 °C"), ("System", "41 °C")],
        )
        self.assertEqual(
            parse_fans_pairs("CPU Fan: 2400 RPM\nGPU Fan: 0 rpm\n"),
            [("CPU Fan", "2400 RPM"), ("GPU Fan", "0 RPM")],
        )


class TestCliSecurityAndRouting(unittest.TestCase):
    def test_clean_executable_input(self) -> None:
        self.assertEqual(clean_executable_input('  "lecoo-ctrl.exe"  '), "lecoo-ctrl.exe")
        self.assertEqual(clean_executable_input("   "), "lecoo-ctrl")

    def test_parse_safe_cli_args(self) -> None:
        self.assertEqual(parse_safe_cli_args("   ")[1], "empty")
        self.assertEqual(parse_safe_cli_args("lecoo-ctrl fan cpu auto"), (["fan", "cpu", "auto"], None, ""))
        self.assertEqual(parse_safe_cli_args("lecoo-control.exe info"), (["info"], None, ""))

        for bad_cmd in ("info && whoami", "info | findstr x", "info; calc", "info > a.txt", "$(whoami)"):
            with self.subTest(bad_cmd=bad_cmd):
                self.assertEqual(parse_safe_cli_args(bad_cmd)[1], "shell_blocked")

        self.assertEqual(parse_safe_cli_args('led "unclosed')[1], "syntax_error")
        self.assertEqual(parse_safe_cli_args("monitoring"), ([], "interactive_blocked", "monitoring"))
        self.assertEqual(parse_safe_cli_args("hwtest --all"), ([], "interactive_blocked", "hwtest"))

    def test_detect_dangerous_fan_pwm(self) -> None:
        self.assertEqual(detect_dangerous_fan_pwm(["fan", "cpu", "custom", "0"]), ("CPU", 0))
        self.assertEqual(detect_dangerous_fan_pwm(["fan", "gpu", "custom", "75"]), ("GPU", 75))
        self.assertIsNone(detect_dangerous_fan_pwm(["fan", "cpu", "custom", "76"]))
        self.assertIsNone(detect_dangerous_fan_pwm(["fan", "cpu", "auto"]))

    def test_is_permission_error(self) -> None:
        self.assertTrue(is_permission_error("Access is denied (os error 5)"))
        self.assertTrue(is_permission_error("", "权限不足，请以管理员身份运行"))
        self.assertFalse(is_permission_error("Device not ready"))

    def test_classify_terminal_command_tag(self) -> None:
        classify = HardwareController.classify_terminal_command_tag
        self.assertEqual(classify(["fan", "cpu", "custom", "120"]), "terminal_fan:cpu:custom:120")
        self.assertEqual(classify(["fan", "all", "auto"]), "terminal_fan:all:auto:150")
        self.assertEqual(classify(["fan", "--help"]), "terminal_custom")
        self.assertEqual(classify(["charge", "balanced"]), "terminal_charge")
        self.assertEqual(classify(["charge"]), "terminal_custom")
        self.assertEqual(classify(["power", "perf"]), "terminal_power")
        self.assertEqual(classify(["kbd", "low"]), "terminal_kbd")
        self.assertEqual(classify(["led", "auto"]), "terminal_led:auto")
        self.assertEqual(classify(["led", "custom", "85"]), "terminal_led:soft")
        self.assertEqual(classify(["led", "custom", "123"]), "terminal_led:custom")
        self.assertEqual(classify(["led", "breath", "zen"]), "terminal_led:breath")
        self.assertEqual(classify(["daemon", "telemetry", "disable"]), "telemetry_disable")
        self.assertEqual(classify(["daemon", "telemetry", "enable"]), "telemetry_enable")
        self.assertEqual(classify(["daemon", "telemetry", "--help"]), "terminal_custom")
        self.assertEqual(classify(["info"]), "terminal_info")


if __name__ == "__main__":
    unittest.main()