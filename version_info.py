"""Generate version_info.txt for PyInstaller."""

VERSION_INFO = """
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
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
          u'040904B0',
          [
            StringStruct(u'CompanyName', u'AI Meeting Notes'),
            StringStruct(u'FileDescription', u'AI Meeting Notes - 회의 녹음 및 요약'),
            StringStruct(u'FileVersion', u'1.0.0.0'),
            StringStruct(u'InternalName', u'AIMeetingNotes'),
            StringStruct(u'LegalCopyright', u'Copyright 2024 AI Meeting Notes'),
            StringStruct(u'OriginalFilename', u'AI Meeting Notes.exe'),
            StringStruct(u'ProductName', u'AI Meeting Notes'),
            StringStruct(u'ProductVersion', u'1.0.0.0'),
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])
  ]
)
"""

with open("version_info.txt", "w", encoding="utf-8") as f:
    f.write(VERSION_INFO.strip())
print("version_info.txt created")
