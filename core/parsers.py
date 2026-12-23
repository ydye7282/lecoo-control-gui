from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import re
import sys

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_WH_UNIT_RE = re.compile(r"\bwh\b", re.IGNORECASE)
_CAP_EXCLUDE_KEYS = ("rate", "design", "power", "current", "设计", "速率", "功率", "电流")


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def _extract_primary_value(text: str) -> str:
    """优先提取首行（或含冒号状态行）冒号后的值部分，减少提示语造成的误匹配。"""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = re.split(r"[:：]", line, maxsplit=1)
        if len(parts) == 2 and parts[1].strip():
            return parts[1].strip()
    return text.strip()


def get_windows_power_status() -> tuple[int | None, int | None]:
    """读取 Windows 系统级供电状态，返回 (ACLineStatus, BatteryFlag)。
    ACLineStatus: 0=电池供电（已拔电）, 1=交流电源（已插电）, 255/None=未知。
    """
    if sys.platform != "win32":
        return None, None
    try:
        status = _SYSTEM_POWER_STATUS()
        ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
        if not ok:
            return None, None
        ac = None if status.ACLineStatus == 255 else int(status.ACLineStatus)
        flag = None if status.BatteryFlag == 255 else int(status.BatteryFlag)
        return ac, flag
    except Exception:
        return None, None


def resolve_battery_state_key(
    raw_state: str | None,
    percent: int | None = None,
) -> str | None:
    """结合 Windows 真实供电状态与 EC 文本，返回稳定的 i18n 状态键，消除拔电抖动与英文未翻译问题。"""
    text = _strip_ansi(raw_state or "").strip()
    low = text.lower()
    ac_status, battery_flag = get_windows_power_status()

    if ac_status == 0:
        return "bat_state_discharging"

    if ac_status == 1:
        is_not_charging = (
            "未充电" in text
            or "not charg" in low
            or "idle" in low
            or "paused" in low
        )
        is_full = (
            "充满" in text
            or "已满" in text
            or "full" in low
        )
        is_charging = (
            not is_not_charging
            and "放电" not in text
            and "discharg" not in low
            and (
                "充电" in text
                or "charg" in low
                or (battery_flag is not None and bool(battery_flag & 8))
            )
        )
        if is_charging:
            return "bat_state_charging"
        if is_full or (percent is not None and percent >= 100 and not is_not_charging):
            return "bat_state_full"
        return "bat_state_not_charging"

    if not text:
        return None
    if "放电" in text or "discharg" in low:
        return "bat_state_discharging"
    if "未充电" in text or "not charg" in low or "已接通" in text or "plugged" in low or "idle" in low:
        return "bat_state_not_charging"
    if "充满" in text or "已满" in text or "full" in low:
        return "bat_state_full"
    if "充电" in text or "charg" in low:
        return "bat_state_charging"
    return None


@dataclass
class BatterySnapshot:
    state: str | None = None
    state_key: str | None = None
    voltage_main: str | None = None
    voltage_sub: str = ""
    capacity_main: str | None = None
    percent: int | None = None
    energy: str | None = None
    health: str | None = None
    cycles: str | None = None
    limit_raw: str | None = None


def _infer_charge_mode_single(text: str) -> tuple[str | None, str | None]:
    # 1. 优先以硬件返回的精确百分比区间为准，避免“保护模式 / Conservation”等通用标签误判
    range_match = re.search(r"(\d{1,3})\s*%?\s*(?:\.\.|-|~|–|—|to|至)\s*(\d{1,3})\s*%", text)
    if range_match:
        low, high = int(range_match.group(1)), int(range_match.group(2))
        range_text = f"{low}% – {high}%"
        if high <= 52:
            return "desk", range_text
        if high <= 65:
            return "lifespan", range_text
        if high <= 83:
            return "balanced", range_text
        if high <= 96:
            return "high", range_text
        return "full", range_text

    # 2. 无百分比区间时（例如满容量 / Full），优先匹配冒号后的值部分，避免提示语里的 "power off" 误判
    target = _extract_primary_value(text)
    lower = target.lower()

    keyword_map = [
        ("desk", (r"\bdesk\b", "桌面")),
        ("lifespan", (r"\blifespan\b", "寿命")),
        ("balanced", (r"\bbalanced\b", "平衡")),
        ("high", (r"\bhigh\b", "高电量", "高容量")),
        (
            "full",
            (
                r"\bfull\b",
                r"\bdisabled\b",
                r"(?<!power\s)\boff\b",
                r"\bunlimited\b",
                r"\bno\s+limit\b",
                "完全",
                "满容量",
                "全容量",
                "未限制",
                "无限制",
                "已禁用",
                "关闭",
            ),
        ),
    ]
    for mode, patterns in keyword_map:
        for pat in patterns:
            if pat.startswith((r"\b", "(?")):
                if re.search(pat, lower):
                    return mode, None
            elif pat in target:
                return mode, None

    return None, None


def infer_charge_mode(text: str) -> tuple[str | None, str | None]:
    """识别当前充电挡位及区间文本（优先解析生效行与精确百分比区间）。"""
    cleaned = _strip_ansi(text)
    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if any(k in line.lower() for k in ("生效", "active", "effective")):
            mode, rng = _infer_charge_mode_single(line)
            if mode or rng:
                return mode, rng
    return _infer_charge_mode_single(cleaned)


def extract_charge_percent(text: str) -> int | None:
    """提取当前电量百分比（自动剔除 55%..60% 限制区间以防误读）。"""
    text = _strip_ansi(text)
    cleaned = re.sub(r"\d{1,3}\s*%?\s*(?:\.\.|-|~|–|—|to|至)\s*\d{1,3}\s*%", "", text)
    pct_match = re.search(r"(\d{1,3}(?:\.\d+)?)\s*%", cleaned)
    return round(float(pct_match.group(1))) if pct_match else None


def infer_power_mode(text: str) -> str | None:
    text = _strip_ansi(text)
    target = _extract_primary_value(text)
    lower = target.lower()
    if re.search(r"\bsilent\b|\bquiet\b|\beco\b", lower) or any(k in target for k in ("安静", "静音", "节能")):
        return "silent"
    if re.search(r"\bperf(?:ormance)?\b|\bturbo\b", lower) or any(k in target for k in ("性能", "狂暴", "野兽")):
        return "perf"
    if re.search(r"\bdefault\b|\bbalanced\b|\bnormal\b", lower) or any(k in target for k in ("默认", "均衡", "平衡", "标准")):
        return "default"
    return None


def infer_kbd_state(text: str) -> tuple[str | None, int | None]:
    """适配 v0.6.0 键盘背光：off / low / medium / high / custom [0-255]。"""
    text = _strip_ansi(text)
    target = _extract_primary_value(text)
    lower = target.lower()

    pwm_val: int | None = None
    m_pwm = re.search(r"\bpwm\b\s*[:=]?\s*(\d{1,3})\b", text.lower())
    if not m_pwm:
        m_pwm = re.search(r"(?<![.\d])(\d{1,3})(?!\s*%|\.\d)\b", target)
    if m_pwm:
        num = int(m_pwm.group(1))
        if 0 <= num <= 255:
            pwm_val = num

    if re.search(r"\bcustom\b", lower) or "自定义" in target:
        return "custom", pwm_val
    if re.search(r"\boff\b", lower) or "关闭" in target:
        return "off", 0
    if re.search(r"\bhigh\b|\bmax\b", lower) or any(k in target for k in ("高亮度", "最高")) or target == "高":
        return "high", pwm_val
    if re.search(r"\bmedium\b|\bmid\b", lower) or any(k in target for k in ("中等", "中亮度")) or target == "中":
        return "medium", pwm_val
    if re.search(r"\blow\b", lower) or any(k in target for k in ("低亮度", "最低")) or target == "低":
        return "low", pwm_val

    if len(target) <= 12:
        if "高" in target:
            return "high", pwm_val
        if "中" in target:
            return "medium", pwm_val
        if "低" in target:
            return "low", pwm_val

    if pwm_val is not None:
        return {0: "off", 1: "low", 2: "medium", 3: "high"}.get(pwm_val, "custom"), pwm_val
    return None, None


def parse_battery_info(text: str) -> BatterySnapshot:
    text = _strip_ansi(text)
    snap = BatterySnapshot()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or (":" not in line and "：" not in line):
            continue

        parts = re.split(r"[:：]", line, maxsplit=1)
        if len(parts) != 2:
            continue
        key, val = parts[0].strip(), parts[1].strip()
        if not val:
            continue
        key_l = key.lower()

        if "限制" in key or "limit" in key_l or "threshold" in key_l:
            snap.limit_raw = val

        elif "状态" in key or "status" in key_l or "state" in key_l:
            snap.state = val

        elif "电压" in key or "voltage" in key_l:
            m = re.match(r"^(.*?)\s*[（(]([^）)]+)[）)]$", val)
            if m:
                snap.voltage_main = m.group(1).strip()
                snap.voltage_sub = m.group(2).strip()
            else:
                snap.voltage_main = val

        elif (
            ("电量" in key or "charge" in key_l or "capacity" in key_l or "level" in key_l)
            and not any(ex in key_l or ex in key for ex in _CAP_EXCLUDE_KEYS)
        ):
            pct_m = re.search(r"[（(]\s*(\d{1,3}(?:\.\d+)?)\s*%\s*[）)]", val)
            if not pct_m:
                pct_m = re.search(r"(\d{1,3}(?:\.\d+)?)\s*%", val)
            if pct_m:
                snap.percent = round(float(pct_m.group(1)))
            cap_main = re.sub(r"\s*[（(]\s*\d{1,3}(?:\.\d+)?\s*%\s*[）)]", "", val).strip()
            if snap.capacity_main is None or "%" in val or "mah" in val.lower():
                snap.capacity_main = cap_main or val

        elif "能量" in key or "energy" in key_l or _WH_UNIT_RE.search(val):
            snap.energy = val

        elif "健康" in key or "health" in key_l:
            snap.health = val

        elif "循环" in key or "cycle" in key_l:
            snap.cycles = val

    snap.state_key = resolve_battery_state_key(snap.state, snap.percent)
    return snap


def parse_temps_pairs(text: str) -> list[tuple[str, str]]:
    text = _strip_ansi(text)
    pairs: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = re.split(r"[:：]", line, maxsplit=1)
        if len(parts) == 2:
            raw_label, search_target = parts[0], parts[1]
        else:
            raw_label, search_target = "", line

        m_val = re.search(r"(?<![.\d])(-?\d+(?:\.\d+)?)\s*°?\s*[cC](?![A-Za-z])", search_target)
        if m_val:
            if not raw_label:
                raw_label = line[: m_val.start()]
            label = re.sub(r"^[^\w\u4e00-\u9fff]+", "", raw_label.strip()) or "CPU"
            pairs.append((label, f"{m_val.group(1)} °C"))
    return pairs


def parse_fans_pairs(text: str) -> list[tuple[str, str]]:
    text = _strip_ansi(text)
    pairs: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = re.split(r"[:：]", line, maxsplit=1)
        if len(parts) == 2:
            raw_label, search_target = parts[0], parts[1]
        else:
            raw_label, search_target = "", line

        m_val = re.search(r"(?<![.\d])(\d+)\s*rpm(?![A-Za-z])", search_target, re.IGNORECASE)
        if m_val:
            if not raw_label:
                raw_label = line[: m_val.start()]
            label = re.sub(r"^[^\w\u4e00-\u9fff]+", "", raw_label.strip()) or "Fan"
            pairs.append((label, f"{m_val.group(1)} RPM"))
    return pairs