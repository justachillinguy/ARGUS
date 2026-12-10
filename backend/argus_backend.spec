# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hidden = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + collect_submodules("sqlalchemy")
    + collect_submodules("pydantic")
    + collect_submodules("pydantic_settings")
    + collect_submodules("cryptography")
    + collect_submodules("dns")
    + collect_submodules("phonenumbers")
    + ["multipart", "python_multipart", "PIL", "PIL.Image", "PIL.ExifTags"]
)

a = Analysis(
    ["desktop_entry.py"],
    pathex=["."],
    binaries=[],
    datas=[("data/play_packages_catalog.json.gz", "data")],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "scipy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="argus-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="argus-backend",
)
