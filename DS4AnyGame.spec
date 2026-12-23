# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import get_package_paths

vgclient = Path(get_package_paths("vgamepad")[1]) / "win/vigem/client/x64/ViGEmClient.dll"
wasapi = Path(get_package_paths("soundcard")[1]) / "mediafoundation.py.h"
datas = [
    ('ui', 'ui'),
    ('licenses', 'licenses'),
    ('THIRD-PARTY-NOTICES.md', '.'),
    ('dsany/capabilities.json','dsany'),
    (str(wasapi),'soundcard'),
    ('adapters/cyberpunk2077/*.lua','adapters/cyberpunk2077'),
    ('adapters/cyberpunk2077/revision.txt','adapters/cyberpunk2077'),
]
binaries = [(str(vgclient), 'vgamepad/win/vigem/client/x64')]
hiddenimports = ['hid','numpy','vgamepad.win.virtual_gamepad','soundcard.mediafoundation','_cffi_backend']

a = Analysis(
    ['launch.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest','httpx','httpx2','setuptools','tkinter','ziglang','PIL'],
    noarchive=False,
    optimize=0,
)
# These optional game plug-ins are never loaded into the controller app.
# Treat them as immutable documents to avoid collecting a user's installed
# mod loader and the game's own runtime libraries during DLL analysis.
for filename in (
    'adapters/wukong/Scripts/main.lua',
    'adapters/wukong/enabled.txt',
    'adapters/titanfall2/DS4AnyGame.Campaign/mod.json',
    'adapters/titanfall2/DS4AnyGame.Campaign/mod/scripts/vscripts/ds4ag_tf2_campaign.nut',
    'adapters/re4/DS4AnyGame_RE4.lua',
    'adapters/sts1/DS4AnyGame.StS1.jar',
    'adapters/sts2/DS4AnyGameSTS2.dll',
    'adapters/sts2/DS4AnyGameSTS2.json',
    'adapters/hollowknight/DS4AnyGame.HollowKnight.dll',
    'adapters/rdr2/DS4AnyGame.RDR2.asi',
    'adapters/ror2/DS4AnyGame.RoR2.dll',
):
    a.datas.append((filename, str(Path(SPECPATH) / filename), 'DATA'))
# The UAC installer is data. Never analyze or run the service in this process.
setup = Path(SPECPATH) / 'build/bridge/DS4AnyGame.BridgeSetup.exe'
a.datas.append(('bridge/' + setup.name, str(setup), 'DATA'))
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='DS4AnyGame',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon='build/DS4AnyGame.ico',
    version='scripts/version-info.txt',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='DS4AnyGame',
)
