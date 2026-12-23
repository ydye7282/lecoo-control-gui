from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

from PySide6.QtCore import Signal

from core.autostart import run_kernel_bat_script
from core.cli_runner import get_app_base_dir
from core.workers import DaemonWorkerBase

GITHUB_REPO = "LaVashikk/Lecoo-Control-Center"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"
USER_AGENT = "Lecoo-Control-Center-GUI/1.0"
DEFAULT_UPDATE_FREQ = "30d"

DEFAULT_MIRRORS: list[str] = [
    "https://ghfast.top/",
    "https://gh-proxy.com/",
]

# "startup" 键名保留以兼容旧配置，逻辑统一为每 1 个自然日
_FREQ_DAYS: dict[str, int] = {
    "startup": 1,
    "3d": 3,
    "7d": 7,
    "30d": 30,
}

_STALE_AUTO_BAT_RE = re.compile(r"^\.lcc_auto_.*_(\d+)\.bat$", re.IGNORECASE)


@dataclass(frozen=True)
class ReleaseInfo:
    tag_name: str
    version: str
    html_url: str
    published_at: str
    notes: str
    asset_name: str | None = None
    asset_url: str | None = None
    asset_size: int = 0


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _find_system_curl() -> str | None:
    """定位 Windows 10/11 原生 curl.exe（或类 Unix curl），作为 Python OpenSSL 握手受阻时的兜底通道。"""
    if sys.platform == "win32":
        sys_curl = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
        if sys_curl.is_file():
            return str(sys_curl)
        return shutil.which("curl.exe")
    return shutil.which("curl")


def _build_ssl_context() -> ssl.SSLContext:
    """构建兼容国内反代/CDN 的 TLS 上下文，解决 OpenSSL 3 对未发 close_notify 报 UNEXPECTED_EOF 的问题。"""
    ctx = ssl.create_default_context()
    op_ignore_eof = getattr(ssl, "OP_IGNORE_UNEXPECTED_EOF", 0)
    if op_ignore_eof:
        ctx.options |= op_ignore_eof
    return ctx


def _cleanup_file_quietly(file_path: Path) -> None:
    try:
        file_path.unlink(missing_ok=True)
    except OSError:
        pass


def normalize_mirror_prefix(prefix: str) -> str:
    raw = prefix.strip()
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    if not raw.endswith("/"):
        raw += "/"
    return raw


def _build_mirror_list(preferred_prefix: str) -> list[str]:
    """按「当前选中镜像 → 其余内置备用镜像」顺序去重生成镜像列表。"""
    mirrors: list[str] = []
    seen: set[str] = set()
    for raw in [preferred_prefix, *DEFAULT_MIRRORS]:
        norm = normalize_mirror_prefix(raw)
        if norm and norm.lower() not in seen:
            seen.add(norm.lower())
            mirrors.append(norm)
    return mirrors


def should_auto_check(
    enabled: bool,
    freq_key: str,
    last_checked_ts: float,
    is_startup: bool = True,
) -> bool:
    """按本地自然日判断是否达到自动检查更新周期（跨关机/重启生效）。"""
    _ = is_startup
    if not enabled:
        return False
    days = _FREQ_DAYS.get(freq_key, 30)
    if last_checked_ts <= 0:
        return True
    try:
        last_date = datetime.fromtimestamp(last_checked_ts).date()
    except (OSError, OverflowError, ValueError):
        return True
    today = date.today()
    delta_days = (today - last_date).days
    if delta_days < -1:
        # 系统时间曾被大幅超前设置后回调，允许立即补检并校正时间戳
        return True
    return delta_days >= days


def normalize_version(raw: str) -> str | None:
    m = re.search(r"\bv?(\d+(?:\.\d+)+)\b", raw)
    return m.group(1) if m else None


def extract_version_from_info(info_text: str) -> str | None:
    lines = info_text.splitlines()
    for line in lines:
        if re.search(r"(daemon|cli|守护进程|客户端)", line, re.IGNORECASE):
            ver = normalize_version(line)
            if ver:
                return ver
    for line in lines:
        if re.search(r"(version|ver\b|版本)", line, re.IGNORECASE):
            ver = normalize_version(line)
            if ver:
                return ver
    return normalize_version(info_text)


def _parse_version_parts(raw: str | None) -> list[int] | None:
    if not raw:
        return None
    norm = normalize_version(raw)
    if not norm:
        return None
    try:
        return [int(x) for x in norm.split(".")]
    except ValueError:
        return None


def compare_versions(local_ver: str | None, remote_ver: str | None) -> int | None:
    lv = _parse_version_parts(local_ver)
    rv = _parse_version_parts(remote_ver)
    if lv is None or rv is None:
        return None
    max_len = max(len(lv), len(rv))
    lv.extend([0] * (max_len - len(lv)))
    rv.extend([0] * (max_len - len(rv)))
    if lv < rv:
        return -1
    if lv > rv:
        return 1
    return 0


def _candidate_kernel_repo_dirs() -> list[Path]:
    preferred = get_app_base_dir() / "lecoo-control"
    fallback = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "LecooControlCenter" / "lecoo-control"
    dirs: list[Path] = [preferred]
    if os.path.normcase(str(fallback)) != os.path.normcase(str(preferred)):
        dirs.append(fallback)
    return dirs


def resolve_local_install_dir() -> Path:
    """优先使用软件根目录内的 lecoo-control/；若无写权限（如位于 Program Files）则回退至 LocalAppData。"""
    preferred, *rest = _candidate_kernel_repo_dirs()
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return preferred
    except OSError:
        fallback = rest[0] if rest else preferred
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_existing_kernel_repo_dir() -> Path | None:
    """返回已存在且非空的本地 lecoo-control 安装源目录。"""
    for d in _candidate_kernel_repo_dirs():
        try:
            if d.is_dir() and any(d.iterdir()):
                return d
        except OSError:
            continue
    return None


def _find_script_in_dir(root: Path, script_name: str) -> Path | None:
    target_low = script_name.lower()
    try:
        if not root.is_dir():
            return None
        matches = [
            p
            for p in root.rglob("*")
            if p.is_file() and p.name.lower() == target_low
        ]
    except OSError:
        return None
    if not matches:
        return None
    matches.sort(key=lambda p: len(p.parts))
    return matches[0]


def find_local_kernel_script(
    script_name: str,
    extra_dirs: list[Path] | None = None,
) -> Path | None:
    """在本地 lecoo-control 仓库、回退目录及附加目录中查找 install.bat / uninstall.bat。"""
    search_dirs: list[Path] = list(_candidate_kernel_repo_dirs())
    if extra_dirs:
        seen = {os.path.normcase(str(d)) for d in search_dirs}
        for d in extra_dirs:
            norm = os.path.normcase(str(d))
            if norm not in seen:
                seen.add(norm)
                search_dirs.append(d)

    for root in search_dirs:
        found = _find_script_in_dir(root, script_name)
        if found is not None:
            return found
    return None


def cleanup_stale_temp_files() -> None:
    """启动时静默清理专属前缀的残留临时文件，并在上次原子替换中断时自动恢复备份目录。"""
    tmp_root = Path(tempfile.gettempdir())
    cache_dir = tmp_root / "LecooControlCenter_Cache"
    try:
        if cache_dir.is_dir():
            for p in cache_dir.glob("*.part"):
                _cleanup_file_quietly(p)
    except OSError:
        pass

    try:
        for item in tmp_root.iterdir():
            name = item.name
            if name.startswith("lcc_extract_") and item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            elif name.startswith("lcc_bat_") and name.endswith(".log") and item.is_file():
                _cleanup_file_quietly(item)
    except OSError:
        pass

    cur_pid = str(os.getpid())
    for repo_dir in _candidate_kernel_repo_dirs():
        try:
            staging = repo_dir.parent / f"{repo_dir.name}.staging"
            backup = repo_dir.parent / f"{repo_dir.name}.old"
            if staging.is_dir():
                shutil.rmtree(staging, ignore_errors=True)

            repo_ok = repo_dir.is_dir() and any(repo_dir.iterdir())
            if backup.is_dir():
                if not repo_ok:
                    if repo_dir.is_dir():
                        shutil.rmtree(repo_dir, ignore_errors=True)
                    backup.rename(repo_dir)
                else:
                    shutil.rmtree(backup, ignore_errors=True)

            if repo_dir.is_dir():
                for p in repo_dir.rglob(".lcc_auto_*.bat"):
                    m = _STALE_AUTO_BAT_RE.match(p.name)
                    if m and m.group(1) != cur_pid:
                        _cleanup_file_quietly(p)
        except OSError:
            continue


def _extract_zip_to_dir(zfile: Path, dest_dir: Path) -> Path:
    """安全解压 ZIP 至指定目录（防路径穿越），若顶层仅含单层文件夹则返回该子目录。"""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zfile, "r") as zf:
        for member in zf.infolist():
            member_path = (dest_resolved / member.filename).resolve()
            if not member_path.is_relative_to(dest_resolved):
                raise ValueError(f"Unsafe zip entry blocked: {member.filename}")
            if member.is_dir():
                member_path.mkdir(parents=True, exist_ok=True)
            else:
                member_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, member_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)

    entries = list(dest_resolved.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return dest_resolved


def extract_release_zip(
    zip_path: str | Path,
    remove_zip: bool = False,
) -> tuple[Path, Path | None, Path | None]:
    """
    安全解压官方压缩包（防路径穿越 Zip Slip），优先采用同级目录原子切换覆盖保存到本地 lecoo-control/ 目录：
    - 先解压至中转目录并展平单层根目录，再通过重命名切换（失败时自动恢复旧版目录）；
    - remove_zip=True 时在解压成功后自动清理临时 .zip 包。
    返回 (仓库目录, install.bat 路径, uninstall.bat 路径)。
    """
    zfile = Path(zip_path)
    target_dir = resolve_local_install_dir().resolve()
    stage_tmp = Path(tempfile.mkdtemp(prefix="lcc_extract_")).resolve()
    sibling_staging = target_dir.parent / f"{target_dir.name}.staging"
    sibling_backup = target_dir.parent / f"{target_dir.name}.old"

    try:
        src_root = _extract_zip_to_dir(zfile, stage_tmp)

        swapped = False
        try:
            if sibling_staging.exists():
                shutil.rmtree(sibling_staging, ignore_errors=True)
            if sibling_backup.exists():
                shutil.rmtree(sibling_backup, ignore_errors=True)

            shutil.copytree(src_root, sibling_staging)

            moved_old = False
            if target_dir.exists():
                target_dir.rename(sibling_backup)
                moved_old = True
            try:
                sibling_staging.rename(target_dir)
                swapped = True
            except OSError:
                if moved_old and sibling_backup.exists() and not target_dir.exists():
                    try:
                        sibling_backup.rename(target_dir)
                    except OSError:
                        pass
                raise
            finally:
                if swapped and sibling_backup.exists():
                    shutil.rmtree(sibling_backup, ignore_errors=True)
        except OSError:
            if sibling_staging.exists():
                shutil.rmtree(sibling_staging, ignore_errors=True)
            target_dir.mkdir(parents=True, exist_ok=True)
            for item in src_root.iterdir():
                dest = target_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)
    finally:
        shutil.rmtree(stage_tmp, ignore_errors=True)

    if remove_zip:
        _cleanup_file_quietly(zfile)

    install_bat = _find_script_in_dir(target_dir, "install.bat")
    uninstall_bat = _find_script_in_dir(target_dir, "uninstall.bat")
    return target_dir, install_bat, uninstall_bat


def _pick_platform_asset(assets: list[dict]) -> tuple[str | None, str | None, int]:
    is_win = sys.platform == "win32"
    for item in assets:
        name = str(item.get("name", ""))
        lower = name.lower()
        url = str(item.get("browser_download_url", ""))
        size = int(item.get("size", 0) or 0)
        if not url:
            continue
        if is_win and "windows" in lower and lower.endswith(".zip"):
            return name, url, size
        if not is_win and "linux" in lower and (lower.endswith(".tar.gz") or lower.endswith(".tgz")):
            return name, url, size
    return None, None, 0


def _fetch_text_via_curl(url: str, accept: str, timeout: int) -> str | None:
    curl_bin = _find_system_curl()
    if not curl_bin:
        return None
    try:
        res = subprocess.run(
            [
                curl_bin,
                "-fsSL",
                "--connect-timeout",
                str(max(4, min(timeout, 15))),
                "--max-time",
                str(max(timeout, 10)),
                "-H",
                f"Accept: {accept}",
                "-A",
                USER_AGENT,
                url,
            ],
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=max(timeout + 3, 12),
        )
        if res.returncode == 0 and res.stdout:
            return res.stdout.decode("utf-8", errors="replace")
    except Exception:
        return None
    return None


def _fetch_text(url: str, accept: str = "*/*", timeout: int = 8) -> str:
    ctx = _build_ssl_context()
    last_err: Exception | None = None
    req = urllib.request.Request(
        url,
        headers={
            "Accept": accept,
            "User-Agent": USER_AGENT,
            "Connection": "close",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError:
        raise
    except Exception as e:
        last_err = e

    curl_out = _fetch_text_via_curl(url, accept=accept, timeout=timeout)
    if curl_out is not None:
        return curl_out

    assert last_err is not None
    raise last_err


def _parse_api_release(raw_json: str) -> ReleaseInfo:
    data = json.loads(raw_json)
    tag = str(data.get("tag_name") or "").strip()
    version = normalize_version(tag) or tag.lstrip("vV") or "Unknown"
    html_url = str(data.get("html_url") or GITHUB_RELEASES_PAGE)
    published = str(data.get("published_at") or "")[:10]
    body = str(data.get("body") or "").strip()
    asset_name, asset_url, asset_size = _pick_platform_asset(data.get("assets") or [])
    return ReleaseInfo(
        tag_name=tag or f"v{version}",
        version=version,
        html_url=html_url,
        published_at=published,
        notes=body,
        asset_name=asset_name,
        asset_url=asset_url,
        asset_size=asset_size,
    )


def _fetch_via_mirror_html(mirror: str) -> ReleaseInfo:
    latest_html = _fetch_text(f"{mirror}{GITHUB_RELEASES_PAGE}", timeout=10)
    m_tag = re.search(rf"/{re.escape(GITHUB_REPO)}/releases/tag/([^\"'<>/?#\s]+)", latest_html)
    if not m_tag:
        raise RuntimeError("Mirror HTML missing release tag")

    tag = m_tag.group(1).strip()
    version = normalize_version(tag) or tag.lstrip("vV")
    expanded_url = f"{mirror}https://github.com/{GITHUB_REPO}/releases/expanded_assets/{tag}"

    asset_name: str | None = None
    asset_url: str | None = None
    try:
        assets_html = _fetch_text(expanded_url, timeout=10)
        hrefs = re.findall(
            rf'href="(/{re.escape(GITHUB_REPO)}/releases/download/[^"]+)"',
            assets_html,
        )
        is_win = sys.platform == "win32"
        for h in hrefs:
            fname = h.rsplit("/", 1)[-1]
            low = fname.lower()
            if (is_win and "windows" in low and low.endswith(".zip")) or (
                not is_win and "linux" in low and (lower.endswith(".tar.gz") or lower.endswith(".tgz"))
            ):
                asset_name = fname
                asset_url = f"https://github.com{h}"
                break
    except Exception:
        pass

    return ReleaseInfo(
        tag_name=tag,
        version=version,
        html_url=f"https://github.com/{GITHUB_REPO}/releases/tag/{tag}",
        published_at="",
        notes="",
        asset_name=asset_name,
        asset_url=asset_url,
        asset_size=0,
    )


class UpdateCheckWorker(DaemonWorkerBase):
    check_succeeded = Signal(object, bool)
    check_failed = Signal(str, bool)

    def __init__(
        self,
        silent: bool = False,
        use_mirror: bool = False,
        mirror_prefix: str = "",
        lang: str = "zh",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.silent = silent
        self.use_mirror = use_mirror
        self.mirror_prefix = normalize_mirror_prefix(mirror_prefix)
        self.lang = lang

    def promote_to_interactive(self) -> None:
        """当后台静默检查正在进行时用户手动触发检查或一键安装，将其升级为非静默请求。"""
        self.silent = False

    def _is_cancelled(self) -> bool:
        return self._cancel_event.is_set() or self._shutdown_event.is_set()

    def _run(self) -> None:
        if self._is_cancelled():
            return

        if self.use_mirror:
            for mirror in _build_mirror_list(self.mirror_prefix):
                if self._is_cancelled():
                    return
                try:
                    raw = _fetch_text(
                        f"{mirror}{GITHUB_RELEASES_API}",
                        accept="application/vnd.github+json",
                        timeout=8,
                    )
                    if not self._is_cancelled():
                        info = _parse_api_release(raw)
                        self._active = False
                        self._safe_emit(self.check_succeeded, info, self.silent)
                    return
                except Exception:
                    pass

                if self._is_cancelled():
                    return

                try:
                    info = _fetch_via_mirror_html(mirror)
                    if not self._is_cancelled():
                        self._active = False
                        self._safe_emit(self.check_succeeded, info, self.silent)
                    return
                except Exception:
                    pass

        if self._is_cancelled():
            return

        try:
            raw = _fetch_text(
                GITHUB_RELEASES_API,
                accept="application/vnd.github+json",
                timeout=8,
            )
            if not self._is_cancelled():
                info = _parse_api_release(raw)
                self._active = False
                self._safe_emit(self.check_succeeded, info, self.silent)
            return
        except urllib.error.HTTPError as e:
            if self._is_cancelled():
                return
            if e.code == 403:
                if self.lang == "zh":
                    msg = "GitHub API 访问频率受限，可稍后再试、开启镜像或直接打开下载页。"
                elif self.lang == "ru":
                    msg = "Превышен лимит запросов GitHub API. Попробуйте позже, включите зеркало или откройте страницу релизов."
                else:
                    msg = "GitHub API rate limit reached. Try again later, enable mirror, or open Releases page."
            else:
                if self.lang == "zh":
                    msg = f"检查更新失败（HTTP {e.code}），可尝试开启镜像加速或直接打开下载页。"
                elif self.lang == "ru":
                    msg = f"Ошибка проверки обновлений (HTTP {e.code}). Попробуйте включить зеркало или открыть страницу релизов."
                else:
                    msg = f"Update check failed (HTTP {e.code}). Try enabling mirror or open Releases."
            self._active = False
            self._safe_emit(self.check_failed, msg, self.silent)
        except Exception:
            if self._is_cancelled():
                return
            if self.lang == "zh":
                msg = (
                    "通过镜像与直连均无法连接 GitHub，请检查网络或更换镜像地址。"
                    if self.use_mirror
                    else "连接 GitHub 超时，建议勾选「开启 GitHub 镜像加速」后重试。"
                )
            elif self.lang == "ru":
                msg = (
                    "Не удалось подключиться к GitHub через зеркало и напрямую. Проверьте сеть или адрес зеркала."
                    if self.use_mirror
                    else "Превышено время ожидания GitHub. Попробуйте включить зеркало GitHub или открыть страницу релизов."
                )
            else:
                msg = (
                    "Failed to reach GitHub via mirror and direct connection. Check network or mirror URL."
                    if self.use_mirror
                    else "Connection to GitHub timed out. Try enabling GitHub Mirror or open Releases."
                )
            self._active = False
            self._safe_emit(self.check_failed, msg, self.silent)


class AssetDownloadWorker(DaemonWorkerBase):
    """下载官方压缩包：多镜像 + 直连自动接力，Python urllib 遇 TLS 异常自动回退 Windows 原生 curl.exe。"""

    progress_changed = Signal(int, int)
    download_finished = Signal(str)
    download_failed = Signal(str)

    def __init__(
        self,
        url: str,
        filename: str,
        use_mirror: bool = False,
        mirror_prefix: str = "",
        expected_size: int = 0,
        lang: str = "zh",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.raw_url = url
        self.filename = filename
        self.use_mirror = use_mirror
        self.mirror_prefix = normalize_mirror_prefix(mirror_prefix) if use_mirror else ""
        self.expected_size = max(0, int(expected_size or 0))
        self.lang = lang

    def _cancelled_msg(self) -> str:
        if self.lang == "zh":
            return "已取消下载并清理未完成的下载缓存（本地已有内核目录不受影响）。"
        if self.lang == "ru":
            return "Загрузка отменена, неполный кэш очищен (локальная папка ядра не затронута)."
        return "Download cancelled and incomplete cache cleaned (local core folder untouched)."

    def _build_candidate_urls(self) -> list[str]:
        urls: list[str] = []
        if self.use_mirror:
            for mirror in _build_mirror_list(self.mirror_prefix):
                urls.append(f"{mirror}{self.raw_url}")
        if self.raw_url not in urls:
            urls.append(self.raw_url)
        return urls

    def _validate_archive(self, part_path: Path, safe_name: str, expected_total: int = 0) -> None:
        if not part_path.is_file():
            raise OSError("Downloaded file missing")
        size = part_path.stat().st_size
        if size <= 0 or (expected_total > 0 and size < expected_total):
            raise OSError(f"Incomplete download ({size}/{expected_total} bytes)")
        if safe_name.lower().endswith(".zip") and not zipfile.is_zipfile(part_path):
            raise OSError("Downloaded file is not a valid ZIP archive")

    def _download_via_urllib(
        self,
        url: str,
        part_path: Path,
        safe_name: str,
        ssl_ctx: ssl.SSLContext,
    ) -> tuple[bool, int | None, Exception | None]:
        """返回 (是否成功, HTTP错误码或None, 异常对象或None)。"""
        _cleanup_file_quietly(part_path)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "*/*",
                "Connection": "close",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20, context=ssl_ctx) as resp:
                header_total = int(resp.headers.get("Content-Length") or 0)
                total = header_total or self.expected_size
                downloaded = 0
                last_emit_mono = 0.0
                last_pct = -1
                with part_path.open("wb") as f:
                    while True:
                        if self._cancel_event.is_set() or self._shutdown_event.is_set():
                            return False, None, None
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        now = time.monotonic()
                        pct = int(downloaded * 100 / total) if total > 0 else -1
                        if (now - last_emit_mono) >= 0.08 or (pct != last_pct and pct >= 0):
                            last_emit_mono = now
                            last_pct = pct
                            self._safe_emit(self.progress_changed, downloaded, total)

            self._validate_archive(part_path, safe_name, expected_total=header_total)
            self._safe_emit(self.progress_changed, downloaded, total or downloaded)
            return True, None, None
        except urllib.error.HTTPError as e:
            _cleanup_file_quietly(part_path)
            return False, e.code, e
        except Exception as e:
            _cleanup_file_quietly(part_path)
            return False, None, e

    def _download_via_curl(
        self,
        url: str,
        part_path: Path,
        safe_name: str,
    ) -> tuple[bool, Exception | None]:
        curl_bin = _find_system_curl()
        if not curl_bin:
            return False, None

        _cleanup_file_quietly(part_path)
        cmd = [
            curl_bin,
            "-fsSL",
            "--connect-timeout",
            "15",
            "--max-time",
            "90",
            "-A",
            USER_AGENT,
            "-o",
            str(part_path),
            url,
        ]
        proc: subprocess.Popen | None = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=_no_window_flags(),
            )
            last_emit_mono = 0.0
            last_size = -1
            while proc.poll() is None:
                if self._cancel_event.is_set() or self._shutdown_event.is_set():
                    try:
                        proc.terminate()
                        proc.wait(timeout=1.5)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    _cleanup_file_quietly(part_path)
                    return False, None

                now = time.monotonic()
                if (now - last_emit_mono) >= 0.12:
                    last_emit_mono = now
                    try:
                        cur_size = part_path.stat().st_size if part_path.is_file() else 0
                    except OSError:
                        cur_size = 0
                    if cur_size != last_size:
                        last_size = cur_size
                        self._safe_emit(self.progress_changed, cur_size, self.expected_size)
                time.sleep(0.08)

            stderr_raw = proc.stderr.read() if proc.stderr else b""
            if proc.returncode != 0:
                err_txt = stderr_raw.decode("utf-8", errors="replace").strip()
                raise OSError(err_txt or f"curl exit code {proc.returncode}")

            self._validate_archive(part_path, safe_name)
            final_size = part_path.stat().st_size
            self._safe_emit(self.progress_changed, final_size, self.expected_size or final_size)
            return True, None
        except Exception as e:
            _cleanup_file_quietly(part_path)
            return False, e
        finally:
            if proc is not None and proc.stderr:
                try:
                    proc.stderr.close()
                except Exception:
                    pass

    def _run(self) -> None:
        cache_dir = Path(tempfile.gettempdir()) / "LecooControlCenter_Cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(self.filename).name
        target_path = cache_dir / safe_name
        part_path = cache_dir / f"{safe_name}.part"

        ssl_ctx = _build_ssl_context()
        candidates = self._build_candidate_urls()
        last_err: Exception | None = None

        for url in candidates:
            if self._cancel_event.is_set() or self._shutdown_event.is_set():
                break

            ok, http_code, err = self._download_via_urllib(url, part_path, safe_name, ssl_ctx)
            if ok:
                part_path.replace(target_path)
                self._active = False
                self._safe_emit(self.download_finished, str(target_path))
                return
            if self._cancel_event.is_set() or self._shutdown_event.is_set():
                break
            if err is not None:
                last_err = err

            if http_code is not None and 400 <= http_code < 500:
                continue

            ok_curl, curl_err = self._download_via_curl(url, part_path, safe_name)
            if ok_curl:
                part_path.replace(target_path)
                self._active = False
                self._safe_emit(self.download_finished, str(target_path))
                return
            if self._cancel_event.is_set() or self._shutdown_event.is_set():
                break
            if curl_err is not None:
                last_err = curl_err

        _cleanup_file_quietly(part_path)
        if self._shutdown_event.is_set():
            return
        self._active = False
        if self._cancel_event.is_set():
            self._safe_emit(self.download_failed, self._cancelled_msg())
            return

        if self.lang == "zh":
            msg = (
                f"所有可用线路均下载失败（{last_err}）。已清理未完成的下载缓存，本地内核目录不受影响；"
                "可检查网络/代理后点击「重试下载」，或点击「打开 GitHub 下载页」手动下载。"
            )
        elif self.lang == "ru":
            msg = (
                f"Загрузка не удалась по всем маршрутам ({last_err}). Неполный кэш очищен, локальная папка ядра не затронута. "
                "Проверьте сеть/прокси и нажмите «Повторить» или откройте GitHub Releases."
            )
        else:
            msg = (
                f"Download failed on all routes ({last_err}). Incomplete cache cleaned; local core folder untouched. "
                "Check your network/proxy and click Retry, or open GitHub Releases."
            )
        self._safe_emit(self.download_failed, msg)


class ExtractZipWorker(DaemonWorkerBase):
    """后台解压并原子替换本地 lecoo-control 目录，避免 Defender 扫描阻塞主界面。"""

    extract_succeeded = Signal(str, str, str, str)
    extract_failed = Signal(str, str)

    def __init__(
        self,
        zip_path: str | Path,
        remove_zip: bool = False,
        action: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.zip_path = Path(zip_path)
        self.remove_zip = remove_zip
        self.action = action

    def _run(self) -> None:
        try:
            target_dir, install_bat, uninstall_bat = extract_release_zip(
                self.zip_path,
                remove_zip=self.remove_zip,
            )
            self._active = False
            self._safe_emit(
                self.extract_succeeded,
                self.action,
                str(target_dir),
                str(install_bat) if install_bat else "",
                str(uninstall_bat) if uninstall_bat else "",
            )
        except Exception as e:
            self._active = False
            self._safe_emit(self.extract_failed, self.action, str(e))


class KernelScriptWorker(DaemonWorkerBase):
    """后台静默（或按需可见）执行官方 install.bat / uninstall.bat 并回传完整日志。"""

    script_finished = Signal(str, bool, str, str)

    def __init__(self, bat_path: Path, action: str = "install", parent=None) -> None:
        super().__init__(parent)
        self.bat_path = bat_path
        self.action = action

    def _run(self) -> None:
        ok, detail, log_text = run_kernel_bat_script(self.bat_path)
        self._active = False
        self._safe_emit(self.script_finished, self.action, ok, detail, log_text)
