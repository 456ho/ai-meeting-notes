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

src_files = [
    ('app.py', 'src'),
    ('core/__init__.py', 'src/core'), ('core/database.py', 'src/core'),
    ('core/resource_monitor.py', 'src/core'), ('core/state_machine.py', 'src/core'),
    ('core/updater.py', 'src/core'),
    ('stt/__init__.py', 'src/stt'), ('stt/audio_loader.py', 'src/stt'),
    ('stt/auto_learn.py', 'src/stt'), ('stt/batch_calibrate.py', 'src/stt'),
    ('stt/calibrate.py', 'src/stt'), ('stt/continuous_learn.py', 'src/stt'),
    ('stt/dictionary.py', 'src/stt'), ('stt/precision_stt.py', 'src/stt'),
    ('stt/realtime_stt.py', 'src/stt'), ('stt/speaker_id.py', 'src/stt'),
    ('stt/summarizer.py', 'src/stt'),
    ('ui/__init__.py', 'src/ui'), ('ui/export_panel.py', 'src/ui'),
    ('ui/meeting_panel.py', 'src/ui'), ('ui/sidebar.py', 'src/ui'),
    ('ui/theme.py', 'src/ui'),
    ('audio/__init__.py', 'src/audio'), ('audio/chunk_writer.py', 'src/audio'),
    ('audio/player.py', 'src/audio'), ('audio/recorder.py', 'src/audio'),
    ('create_icon.py', 'src'),
]

datas = (
    collect_data_files('faster_whisper') +
    collect_data_files('ctranslate2') +
    collect_data_files('kiwipiepy') +
    collect_data_files('sentencepiece') +
    src_files
)

a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'tkinter',
              'app', 'core', 'core.database', 'core.resource_monitor', 'core.state_machine', 'core.updater',
              'stt', 'stt.realtime_stt', 'stt.precision_stt', 'stt.summarizer', 'stt.dictionary',
              'stt.speaker_id', 'stt.audio_loader', 'stt.auto_learn', 'stt.batch_calibrate',
              'stt.calibrate', 'stt.continuous_learn',
              'ui', 'ui.meeting_panel', 'ui.sidebar', 'ui.export_panel', 'ui.theme',
              'audio', 'audio.recorder', 'audio.player', 'audio.chunk_writer',
              'create_icon'],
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
