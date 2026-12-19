# -*- mode: python ; coding: utf-8 -*-
# Meeting Recorder PyInstaller spec

import sys
from pathlib import Path

block_cipher = None

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[
        'PyQt6',
        'PyQt6.QtCore',
        'PyQt6.QtGui',
        'PyQt6.QtWidgets',
        'numpy',
        'scipy',
        'scipy.io',
        'scipy.io.wavfile',
        'scipy.signal',
        'sounddevice',
        'pyaudiowpatch',
        'faster_whisper',
        'ctranslate2',
        'tokenizers',
        'transformers',
        'huggingface_hub',
        'speechbrain',
        'sklearn',
        'sklearn.cluster',
        'torchaudio',
        'docx',
        'cryptography',
        'cryptography.hazmat.primitives.ciphers.aead',
        'psutil',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib',
        'tkinter',
        'IPython',
        'notebook',
        'pytest',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MeetingRecorder',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MeetingRecorder',
)
