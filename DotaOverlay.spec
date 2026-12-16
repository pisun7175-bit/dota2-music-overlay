# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files

datas = [('fonts', 'fonts'), ('assets', 'assets')]
binaries = []
hiddenimports = ['pystray._win32', 'comtypes.stream', 'comtypes.client']
datas += collect_data_files('certifi')

tmp_ret = collect_all('winrt')
datas += tmp_ret[0]
binaries += tmp_ret[1]
hiddenimports += tmp_ret[2]

a = Analysis(
    ['overlay.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'unittest', 'pydoc', 'doctest', 'sqlite3', 'curses', 'tkinter.test',
        'xmlrpc', 'ftplib', 'imaplib', 'poplib', 'smtplib', 'telnetlib',
        'PIL.AvifImagePlugin', 'PIL.ImageCms',
    ],
    noarchive=False,
    optimize=1,
)

# Вырезаем тяжёлый неиспользуемый кодек AVIF (7.5 MB) и ~820 лишних файлов Tcl/Tk
# для кратного ускорения распаковки и старта одного портативного .exe
DROP_BIN_MARKERS = ('_avif', '_imagingcms')
a.binaries = [b for b in a.binaries if not any(m in b[0].lower() for m in DROP_BIN_MARKERS)]

KEEP_TCL_ENCODINGS = {'ascii.enc', 'cp1251.enc', 'iso8859-1.enc', 'utf-8.enc', 'symbol.enc'}
filtered_datas = []
for dest, src, kind in a.datas:
    dlow = dest.replace('\\', '/').lower()
    if '_tcl_data/tzdata/' in dlow or '_tcl_data/msgs/' in dlow:
        continue
    if '_tk_data/msgs/' in dlow or '_tk_data/demos/' in dlow or '_tk_data/images/' in dlow:
        continue
    if '_tcl_data/encoding/' in dlow and dlow.rsplit('/', 1)[-1] not in KEEP_TCL_ENCODINGS:
        continue
    filtered_datas.append((dest, src, kind))
a.datas = filtered_datas

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='DotaOverlay',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
