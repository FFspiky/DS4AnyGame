# Third-party components

DS4AnyGame's DualSense trigger encoding, DSX Legacy UDP mappings and Bluetooth
report implementation adapt MIT-licensed DualPulse protocol code and documented
wire formats. Copyright (c) 2026 elvisgraho. Full license: `licenses/DualPulse.txt`.
Upstream: https://github.com/elvisgraho/DualPulse
Bluetooth audio format documentation also credits SAxense (Egor Vorontsov),
dualsense-bridge and AnyPS5. No SAxense source files are distributed here.

Native mode communicates with the separately installed, unmodified vDS 0.4.0-rc1:
https://github.com/hurryman2212/vds (MIT, Copyright (c) 2026 Jihong Min).
Full license: `licenses/vDS.txt`. Its official installer handles USB/IP and
HidHide dependencies. These drivers retain their upstream licenses. The public
archive does not bundle the vDS installer, its daemon or the third-party drivers.

Cyberpunk telemetry uses an independently authored CET Lua adapter. Obtain the official,
unmodified Cyber Engine Tweaks 1.39.2 archive separately from
https://github.com/maximegmd/CyberEngineTweaks/releases/tag/v1.39.2
CET is GPLv3 with its Cyberpunk 2077 exception; upstream provides corresponding
source and bundled license files. The archive retains all upstream notices.
DS4AnyGame does not bundle CET into its own executable.

[ForzaDualSense](https://github.com/HamzaYslmn/Forza-Horizon-DualSense-Python)
was reviewed as a reference for behavior and packet fields, including the
version 1.4.2 Default shift pulses and pedal thresholds. Its
application source is not included or copied. The Forza adapter is independently
implemented. No local copies of the reference application are included.

The interactive 3D model is [PS5 Controller](https://sketchfab.com/3d-models/ps5-controller-b7bb9c5102a04cb0b1966c6d02bad7d6)
by Taohid Animation, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The version prepared by [SafaElmali](https://github.com/SafaElmali/dualsense-studio/blob/77ad9437c85b0c8990b6a66b167a5f56332757a2/controller/ATTRIBUTION.md)
separates the controls. Our renderer adds button markings, material adjustments,
lighting, input bindings and feedback visualization. See
`licenses/DualSense-model.md` for attribution and changes. The alternate
procedural geometry was authored for this project.

The UI uses Three.js, Lucide icons and the Inter font. Their license texts
are included in `licenses/Three.txt`, `licenses/Lucide.txt` and `licenses/Inter.txt`.
Steam artwork is read on demand from a local installation and is not bundled.

The RDR2 story plug-in was compiled against the ScriptHookRDR2 public SDK.
Acquire the runtime and loader directly from [AB Software Development](https://www.dev-c.com/rdr2/scripthookrdr2/).
The optional Hollow Knight plug-in uses the [Modding API v78](https://github.com/hk-modding/api/releases/tag/1.5.12620-78).
The Risk of Rain 2 single-player plug-in uses [BepInEx 5](https://github.com/BepInEx/BepInEx) as a separate prerequisite. The CS2 integration uses the game's native Game State Integration protocol.
The RE4 script uses the optional [REFramework Lua API](https://cursey.github.io/reframework-book/).
The Slay the Spire adapter uses [ModTheSpire](https://github.com/kiooeht/ModTheSpire)
and [BaseMod](https://github.com/daviscook477/BaseMod) as external dependencies.
The Slay the Spire 2 adapter targets the game's public mod API and built-in loader.
These projects and their game assets or API libraries are not bundled.
The DSX preset reader follows the public [UDP examples](https://github.com/Paliverse/DSX).
This distribution contains only our plug-ins, not game code, game data, SDK
headers, import libraries, third-party mod loaders, or trainers.

In the Windows portable package, the license directory is `_internal/licenses/`.
The executable bundles Python, FastAPI, Starlette, Uvicorn, hidapi, vgamepad,
NumPy, SoundCard, CFFI, Pydantic and their dependencies. License files collected
from installed package metadata are under `licenses/python-packages/`.
The bundled x64 [ViGEmClient](https://github.com/nefarius/ViGEmClient) DLL is
provided by vgamepad. See `licenses/ViGEmClient.txt` for the MIT license and
`licenses/Python.txt` for Python. [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0)
is a separate, archived driver dependency for virtual Xbox input.

The Python distribution includes the OpenSSL libraries and libffi. The upstream
[Python build](https://github.com/astral-sh/python-build-standalone/tree/20260510)
supplies their license texts, included in `licenses/OpenSSL.txt` and
`licenses/libffi.txt`. OpenSSL is copyright The OpenSSL Project Authors.
The Windows build uses Microsoft's Visual C++ 2015–2022 runtime, provided
with the [Windows Python distribution](https://github.com/astral-sh/python-build-standalone).
Microsoft Visual C++ runtime files are copyright Microsoft Corporation.

DualSense, PlayStation, Xbox, Forza and Cyberpunk 2077 are trademarks of their
respective owners. This application is an independent community project.

## Elden Ring offline observer

The portable package contains our observer source, build manifest and dependency lockfile. It does not contain a compiled observer, third-party host, game assets, extracted tables or the third-party feedback mod. Building the optional observer fetches [fromsoftware-rs at 8f76807](https://github.com/vswarte/fromsoftware-rs/tree/8f76807d4bb5df9e71cedf35592a12cb11c7888c), copyright 2025 Vincent Swarte. Review the upstream [MIT NON-AI](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/LICENSE-MIT-NON-AI) and [ASL2 NON-AI](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/LICENSE-ASL2-NON-AI) terms, including their restrictions on machine learning use. Each other dependency retains its own license.

The [integration notes](docs/eldenring.zh-CN.md) credit the public equipment and motion references and the recorders used to check field compatibility. The optional replay tool reads user-supplied records only. No EldenGym, Siphon, Webberkami, EldenRingWatcher or third-party mod loader code is bundled.
