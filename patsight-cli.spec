# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：把 patsight-cli 冻结成无需 Python 的单个可执行文件。

在仓库根目录执行（Windows 上产出 dist/patsight-cli.exe）：
    pip install -e .
    pyinstaller patsight-cli.spec --noconfirm

CI 用的是同一条命令，见 .github/workflows/release.yml。
"""

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

REPO_ROOT = Path(SPECPATH).resolve()
APP_NAME = "patsight-cli"

# 冻结时从这里读版本号；正式发布前还要保证 pyproject.toml 和 uv.lock 与它一致。
APP_VERSION = re.search(
    r'__version__\s*=\s*"([^"]+)"',
    (REPO_ROOT / "src" / "patsight_cli" / "__init__.py").read_text(encoding="utf-8"),
).group(1)
VERSION_PARTS = [int(part) for part in (APP_VERSION.split(".") + ["0", "0"])[:4]]
VERSION_TEXT = ".".join(str(part) for part in VERSION_PARTS)

# requests 靠 certifi 定位 CA 证书；冻结后 cacert.pem 不在磁盘上，必须显式打进去，
# 否则 HTTPS 请求会在用户机器上报 "Could not find a suitable TLS CA certificate bundle"。
# RDKit 的 SMILES 解析依赖 Chem 的扩展模块和 Data 资源，数据文件需显式收集。
datas = collect_data_files("certifi") + collect_data_files("rdkit", include_py_files=False)

a = Analysis(
    [str(REPO_ROOT / "src" / "patsight_cli" / "cli" / "main.py")],
    pathex=[str(REPO_ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=["patsight_cli.clients"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter", "unittest"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe_options = {}
if sys.platform == "win32":
    # 让 exe 的“属性 → 详细信息”显示产品名和版本，而不是一片空白。
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    exe_options["version"] = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=VERSION_PARTS,
            prodvers=VERSION_PARTS,
            mask=0x3F,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", "Xtalpi"),
                            StringStruct("FileDescription", "patsight-cli: PatSight command line tool"),
                            StringStruct("FileVersion", VERSION_TEXT),
                            StringStruct("InternalName", APP_NAME),
                            StringStruct("OriginalFilename", f"{APP_NAME}.exe"),
                            StringStruct("ProductName", APP_NAME),
                            StringStruct("ProductVersion", VERSION_TEXT),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX 压缩会让杀软更容易误报，这个体积不值得换
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    **exe_options,
)
