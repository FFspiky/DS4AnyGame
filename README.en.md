<div align="center">

<img src="docs/images/cover.png" width="100%" alt="DS4AnyGame · DualSense feedback on Windows over Bluetooth">

**[Download for Windows x64](https://github.com/FFspiky/DS4AnyGame/releases/download/v0.8.0/DS4AnyGame-0.8.0-win64.zip)**　 · 　[Notes and SHA-256](https://github.com/FFspiky/DS4AnyGame/releases/tag/v0.8.0)　 · 　[Game list](docs/game-support.md)　 · 　[简体中文](README.md)

</div>

**DS4AnyGame** detects the game you launch and selects a feedback source for your DualSense. Feel a kerb under the left wheels, resistance at the firing point, or a bowstring tightening as you draw. When the game closes, DS4AnyGame restores your previous controller mode.

![The local dashboard with live trigger readings and grip levels](docs/images/console.png)

The current dashboard and detailed guides are in Simplified Chinese. This guide includes the names you will see on screen.

**Forza Horizon 6** · Open **游戏库 → 极限竞速：地平线 6 → 换挡扳机** and select **强力回顶**. A full-throttle upshift releases R2 for 20 ms and pushes back for 80 ms. Partial throttle keeps its short pulses. Hold R2 down and click **对比 R2** to compare 0.6.1 with the new effect, in that order, with both grips silent. Adjust the grip impact separately from the trigger force.

## Start here

1. Pair your DualSense over Bluetooth or attach a USB data cable.
2. Extract the entire archive and launch `DS4AnyGame.exe` as your regular Windows user. Open the [local dashboard](http://127.0.0.1:26760/). Try **手感测试** to check each trigger and grip without virtual gamepad drivers.
3. Open **游戏库** to check your game, leave **自动匹配游戏** enabled and start playing. You can add a local executable or override the feedback mode for a specific title.

## Feedback sources

| Source | What you feel | Setup |
| --- | --- | --- |
| Native DualSense reports | The game's own trigger and haptic effects | USB directly, or the optional vDS Bluetooth bridge |
| Racing telemetry | Shifts, brake slip, suspension and left/right kerbs | Forza Data Out on UDP `5301`, F1 23–25 on `20777`, Assetto Corsa and ACC via shared memory |
| Game events | State-dependent weapon, bow, impact and vehicle effects | [Counter-Strike 2 GSI](docs/cs2.zh-CN.md) and optional adapters for Cyberpunk 2077, Red Dead Redemption 2 **story mode only**, Hollow Knight and [Risk of Rain 2](docs/ror2.zh-CN.md) **solo offline only** |
| Single-player events | Parry and weapon state, card use, blocking and damage | [Resident Evil 4 remake](docs/re4.zh-CN.md), [Slay the Spire](docs/sts1.zh-CN.md) and [Slay the Spire 2](docs/sts2.zh-CN.md) |
| Generic controller input | [Rumble tuning for 16 games](docs/game-feel.zh-CN.md) and pressure-sensitive trigger presets | A virtual Xbox gamepad requires [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0) |

> [!NOTE]
> The offline catalogue includes 223 records. Sources indicate native triggers or haptics for 190 titles. See the [validation notes](docs/validation.zh-CN.md) for the subset tested on hardware. Generic effects approximate actions using available inputs. Rumble alone cannot identify a particular weapon.

<div align="center">
<a href="docs/images/library.png"><img width="49%" src="docs/images/library.png" alt="Example game library and telemetry setup"></a>
<a href="docs/images/lab.png"><img width="49%" src="docs/images/lab.png" alt="Test lab showing twelve effects and live inputs"></a>
</div>

## Experimental Steam integrations

Open **游戏库 → 游戏状态** to try eleven 1.5-second demos across these games. After playing, open **接收记录** to check the states and changes the app received during this run. Demos never increment those counters. Offline replay tests cover all four integrations. **In-game validation is pending.** Standard rumble remains available when a signal stops.

- [Black Myth: Wukong](docs/wukong.zh-CN.md) can report focus, selected charge and recovery states, precise dodge markers, spell starts and HP changes. It separates two counter types when the corresponding markers coincide. A locked target losing HP cannot identify the attacker.
- [Titanfall 2](docs/titanfall2.zh-CN.md) can report weapon class, shots backed by both shot count and ammo loss, reload and melee activity, wall running, cloaking and pilot or Titan control in the campaign. Shield loss, a depleted shield and entering the doomed state each feel different.
- [Sekiro](docs/sekiro.zh-CN.md) can read a live local `fights` CSV from a compatible offline exporter. Player animation starts distinguish deflects, guards, posture breaks, deathblows, Mikiri counters and lightning returns. The game does not write this file by itself. HUD measurements remain available independently. An animation cannot guarantee the combat verdict.
- [Elden Ring](docs/eldenring.zh-CN.md) now defaults to controller-side feedback on the standard Steam launch. Choose balanced, blade, heavy weapon, bow, crossbow or staff with three strength levels. It uses button pressure and available rumble without loading a game plugin. Grade B only. No co-op or PvP session has been verified. The separate [experimental offline observer](adapters/eldenring/README.md) for Steam 1245620 maps active weapons, heavy-attack phases, guard reactions and player-owned arrows. A drop in target health alone cannot establish who caused it. The portable release includes source only. It requires an existing permitted offline mod host and has yet to be verified in a save. Ordinary Steam play keeps the existing feedback, opt-in gauge readings, armament labels and precision-aim effects.

Use these options only in permitted offline single-player sessions. The first two need an existing compatible mod environment. The app never installs a loader or exporter. Local file access for Sekiro and HUD detection are separate opt-ins. Only small regions of the foreground game window are sampled. Frames are never saved or uploaded. Version 0.5.0 HUD permissions and saved equipment labels are retained. [Setup, privacy and limitations](docs/game-signals.zh-CN.md)

## Optional native Bluetooth bridge

Install the official [vDS 0.4.0-rc1 x64](https://github.com/hurryman2212/vds/releases/tag/0.4.0-rc1) package separately. Its driver installer may ask you to reboot. Connect the Bluetooth controller and close any games. Click **原生一次授权** followed by **安装并授权**. Windows asks for approval to install `DS4AnyGame.BridgeSetup.exe`.

The local service binds to the interactive Windows account and one Bluetooth controller. The ordinary app handles game detection and feedback. The optional login shortcut starts it without opening a browser. Normal game switching does not request elevation. Repair, re-binding and removal do. To remove it, use **诊断 → 输入与桥接 → 卸载授权服务**. Third-party drivers remain installed.

Disable Steam Input for native games that expect direct access. Some titles only enumerate devices at startup. Select **原生** before starting those games. Hardware, driver and game support can vary. The [validation notes](docs/validation.zh-CN.md) separate physical checks from simulated scenarios.

## Local operation

The app scans local Steam, Epic, GOG and Xbox manifests. It listens on loopback only. Optional playback analysis is disabled by default. Closing the browser leaves the application running. **暂停反馈** pauses feedback and **退出服务** exits the dashboard process.

[Build from source](docs/development.zh-CN.md) · [Connect game events](docs/game-events.md) · [Attribution and third-party licenses](THIRD-PARTY-NOTICES.md)

<sub>Independent community project. The cover and app render Taohid Animation's [PS5 Controller](https://sketchfab.com/3d-models/ps5-controller-b7bb9c5102a04cb0b1966c6d02bad7d6) using SafaElmali's articulated version, with adjusted materials, lighting and controls. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).</sub>
