# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

hidden_imports = (
    collect_submodules('faster_whisper') +
    collect_submodules('ctranslate2') +
    collect_submodules('kiwipiepy') +
    collect_submodules('PyQt6') +
    ['PyQt6.sip'] +
    collect_submodules('numpy') +
    collect_submodules('scipy') +
    collect_submodules('sentencepiece') +
    ['pyaudio', 'pyaudiowpatch', 'wave', 'json', 'sqlite3', 'threading',
     'queue', 'pathlib', 'datetime', 'hashlib', 'base64', 'struct',
     'cryptography', 'cryptography.fernet']
)

datas = (
    collect_data_files('faster_whisper') +
    collect_data_files('ctranslate2') +
    collect_data_files('kiwipiepy') +
    collect_data_files('sentencepiece')
)

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'tkinter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AI Meeting Notes',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='app_icon.ico',
    version='version_info.txt',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='AI Meeting Notes',
)
