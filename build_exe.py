from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from PySide6.QtGui import QGuiApplication

from main import select_essential_font_files
from ui.icon_factory import export_ico

from core.version import (
    APP_AUTHOR,
    APP_DESC,
    APP_NAME,
    APP_VERSION,
    RELEASE_BASENAME,
)

ROOT_DIR = Path(__file__).resolve().parent
DIST_DIR = ROOT_DIR / "dist"
BUILD_DIR = ROOT_DIR / "build"
RELEASE_DIR = ROOT_DIR / "release"
OUTPUT_APP_DIR = DIST_DIR / APP_NAME

EXCLUDED_MODULES = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtSql",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.Qt3DCore",
    "PySide6.QtCharts",
    "PySide6.QtPdf",
    "PySide6.QtSvg",
    "PySide6.QtBluetooth",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtWebSockets",
    "tkinter",
    "unittest",
    "pydoc",
]

DOCS_TO_BUNDLE = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "README.md",
    "README_EN.md",
    "README_RU.md",
)


def _version_tuple(ver: str) -> tuple[int, int, int, int]:
    parts = [int(p) for p in ver.split(".") if p.isdigit()]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])  # type: ignore[return-value]


def write_windows_version_file(target_path: Path) -> Path:
    """生成 PyInstaller 专用的 Windows EXE 版本元数据文件（右键属性可见版本号与版权）。"""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    v_tuple = _version_tuple(APP_VERSION)
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={v_tuple},
    prodvers={v_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [
            StringStruct('CompanyName', '{APP_AUTHOR}'),
            StringStruct('FileDescription', '{APP_DESC}'),
            StringStruct('FileVersion', '{APP_VERSION}'),
            StringStruct('InternalName', '{APP_NAME}'),
            StringStruct('LegalCopyright', 'Copyright (c) 2026 {APP_AUTHOR} (MIT License)'),
            StringStruct('OriginalFilename', '{APP_NAME}.exe'),
            StringStruct('ProductName', 'Lecoo Control Center GUI'),
            StringStruct('ProductVersion', '{APP_VERSION}')
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    target_path.write_text(content, encoding="utf-8")
    return target_path


def copy_compliance_docs(dest_dir: Path) -> list[str]:
    copied: list[str] = []
    for name in DOCS_TO_BUNDLE:
        src = ROOT_DIR / name
        if src.is_file():
            shutil.copy2(src, dest_dir / name)
            copied.append(name)
    return copied


def create_portable_zip(src_dir: Path, zip_path: Path) -> Path:
    """将文件夹版打包为便携版（绿色免安装）ZIP，解压后自带根目录文件夹。"""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in sorted(src_dir.rglob("*")):
            if item.is_file():
                arcname = Path(APP_NAME) / item.relative_to(src_dir)
                zf.write(item, arcname.as_posix())
    return zip_path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def generate_sha256sums(release_dir: Path) -> Path:
    """为 release 目录下所有 .zip / .exe 发行包生成标准 SHA256SUMS.txt 校验文件。"""
    release_dir.mkdir(parents=True, exist_ok=True)
    artifacts = sorted(
        p
        for p in release_dir.iterdir()
        if p.is_file() and p.suffix.lower() in (".zip", ".exe")
    )
    lines = [f"{sha256_file(p)}  {p.name}" for p in artifacts]
    sums_path = release_dir / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return sums_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build LCC-GUI Portable package & SHA256 checksums")
    parser.add_argument(
        "--checksums",
        action="store_true",
        help="仅重新计算 release/ 目录下所有 .zip 与 .exe 的 SHA256SUMS.txt（编译完安装版后使用）",
    )
    args = parser.parse_args()

    if args.checksums:
        sums_path = generate_sha256sums(RELEASE_DIR)
        print(f"已更新校验文件: {sums_path}")
        print(sums_path.read_text(encoding="utf-8").strip())
        return

    _app = QGuiApplication(sys.argv)
    ico_path = export_ico(ROOT_DIR / "assets" / "icons" / "app.ico")
    version_file = write_windows_version_file(BUILD_DIR / "version_info.txt")
    print(f"[1/4] 已生成应用图标: {ico_path}")
    print(f"      已生成版本信息: {version_file} (v{APP_VERSION})")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        f"--icon={ico_path}",
        f"--version-file={version_file}",
        f"--name={APP_NAME}",
        f"--distpath={DIST_DIR}",
        f"--workpath={BUILD_DIR}",
        f"--specpath={BUILD_DIR}",
    ]

    for mod in EXCLUDED_MODULES:
        cmd.append(f"--exclude-module={mod}")

    font_dir = ROOT_DIR / "assets" / "fonts"
    if font_dir.is_dir():
        font_files = select_essential_font_files(font_dir)
        for f in font_files:
            cmd.append(f"--add-data={f}{os.pathsep}assets/fonts")
        license_files = [
            p
            for p in font_dir.rglob("*")
            if p.is_file()
            and any(k in p.name.lower() for k in ("license", "notice", "readme", "许可", "协议"))
        ]
        for lf in license_files:
            cmd.append(f"--add-data={lf}{os.pathsep}assets/fonts")
        print(f"      已精简打包字体 ({len(font_files)} 个) + 协议文件 ({len(license_files)} 个)")

    cmd.append(str(ROOT_DIR / "main.py"))

    print("[2/4] 开始使用 PyInstaller 打包轻量化文件夹版 ...")
    subprocess.run(cmd, cwd=ROOT_DIR, check=True)

    copied = copy_compliance_docs(OUTPUT_APP_DIR)
    if copied:
        print(f"      已随包附带文档/协议: {', '.join(copied)}")

    zip_name = f"{RELEASE_BASENAME}-v{APP_VERSION}-Windows-Portable.zip"
    zip_path = RELEASE_DIR / zip_name
    print(f"[3/4] 正在压缩便携版压缩包: {zip_path.name} ...")
    create_portable_zip(OUTPUT_APP_DIR, zip_path)

    print("[4/4] 正在生成 SHA-256 校验文件 ...")
    sums_path = generate_sha256sums(RELEASE_DIR)

    zip_mb = zip_path.stat().st_size / (1024 * 1024)
    print("\n打包完成！")
    print(f"  本地测试目录: {OUTPUT_APP_DIR}")
    print(f"  便携版发行包: {zip_path} ({zip_mb:.1f} MB)")
    print(f"  SHA-256 校验: {sums_path}")
    print(sums_path.read_text(encoding="utf-8").strip())


if __name__ == "__main__":
    main()