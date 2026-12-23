# 《荒野大镖客 2》故事模式只读适配器

自有插件为 `adapters\rdr2\DS4AnyGame.RDR2.asi`，适用于 Windows x64。它由 ScriptHookRDR2 加载，通过 SDK 的脚本原生查询读取本地角色状态，只向本机 UDP 发送事件。它不打开手柄、不读取游戏进程内存、不写入游戏数值、存档或配置，也不自行注入、挂钩或绕过反作弊。

**只用于离线故事模式。** [ScriptHookRDR2 作者说明](https://www.dev-c.com/rdr2/scripthookrdr2/)指出，进入多人模式会导致游戏关闭。请勿带着 ASI、加载器或 ScriptHook 进入 Red Dead Online。插件的停采检查不能替代这一限制。

## 安装与卸载

1. 完全退出游戏。向 [ScriptHookRDR2 作者](https://www.dev-c.com/rdr2/scripthookrdr2/)单独取得与游戏版本匹配的运行时和 ASI 加载器。按作者说明将 `ScriptHookRDR2.dll` 和加载器（通常为 `dinput8.dll`）放到 `RDR2.exe` 同目录。已有加载器时先确认兼容性，保留原文件，避免覆盖其他模组的依赖。无需 Native Trainer。
2. 将本项目的 `DS4AnyGame.RDR2.asi` 复制到同一目录。使用预编译版无需 SDK、Python 或编译器。若缺少 `VCRUNTIME140.dll`，依赖信息见 [Microsoft Visual C++ v14 x64 运行库](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170)。
3. 在 DS4AnyGame 中启用输出，使用可接收插件事件的模式与 `auto` 或 `mods` 配置。进入离线故事模式并取得角色控制权后，检查 `events` 接收计数和 `game="rdr2"`。原生直通模式不会应用插件事件。
4. 卸载时先完全退出游戏，移走本插件的 `DS4AnyGame.RDR2.asi` 即可。若要恢复无模组环境，再按安装前的备份处理 ScriptHook、加载器和其他模组。请勿误删其他模组共用的文件。

SDK、导入库、ScriptHook 运行时和加载器均由使用者另行获取。发布本适配器时只需自有 ASI 和说明，不要打包 `.research`、SDK、第三方 DLL、加载器或训练器。

## 从源码构建

在项目根目录运行 PowerShell 命令。本次使用 Windows x64、Visual Studio 2022 C++ Build Tools 14.44、Windows SDK 10.0.26100.0、Python 3.13、`ziglang==0.17.1` 和 `pefile==2024.8.26`。Zig 按 MSVC C++ ABI 编译并链接。项目的 Python 环境还需 `pytest` 才能运行测试。

把自行取得的开发 SDK 解压至 `.research\rdr2-sdk`，应有 `inc\natives.h` 及 `lib\ScriptHookRDR2.lib`。可选的本地运行时校验文件为 `.research\rdr2-runtime\bin\ScriptHookRDR2.dll`。构建时可用 `--sdk` 指定 SDK 根目录，用 `--runtime` 指定 DLL 文件。

```powershell
.\.venv\Scripts\python.exe -B scripts\build-rdr2.py
.\.venv\Scripts\python.exe -B scripts\build-rdr2.py --check
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests\test_rdr2.py
```

构建脚本先在 `build\rdr2` 链接，再验证 x64 DLL 入口、Winsock 发送接口和六个 SDK 导入符号。有本地运行时文件时，还会静态核对导出表。验证成功后才替换 `adapters\rdr2\DS4AnyGame.RDR2.asi`。本地核对采用 SDK 1.0.1207.73 与运行时 1.0.1491.17。PE 校验没有加载运行时，也不能保证特定游戏补丁可用。

`--replay` 可单独编译 `build\rdr2\replay.exe`，不依赖游戏或 ScriptHook。测试会自动执行该步骤，向驱动输入合成的逐帧观察值，复用 ASI 的状态逻辑、JSON 编码和 UDP 发送代码。默认驱动只输出逐行报文。UDP 测试显式选择本机临时端口，使用真实的 `decode_event`、`Receivers.receive` 和 `SemanticEffects`，不会向主程序的 26761 端口发测试包。

## 主程序接口与停采

- 固定目的地址为 `127.0.0.1:26761`，每个 UDP 数据报含一个 UTF-8 JSON 对象，`game` 固定为 `rdr2`。沿用 `dsany/receivers.py` 的 `events` 通道和 `dsany/events.py` 的解码与渲染逻辑，无需新增监听器或回复包。
- 可控时逐帧采样。变化立即发出，持续拉弓约每 25 ms 刷新一次，其他稳定状态约每 250 ms 刷新一次。UDP 不重传。每次有事件的脚本帧在让出控制权前关闭套接字，`DllMain` 只做脚本注册和注销，遵循 [Winsock 初始化](https://learn.microsoft.com/en-us/windows/win32/api/winsock/nf-winsock-wsastartup)及[清理](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-wsacleanup)要求。
- 每次先检查四个网络会话标志，另要求玩家编号为 0、模型为 `player_zero` 或 `player_three`。网络会话、加载、暂停、黑屏、剧情镜头、角色不可控或死亡时，已有状态发一次 `reset` 后停采。角色变化、采样中断至少 500 ms 或游戏时钟大幅跳变时丢弃旧基线。直接退出、游戏挂起或丢包时不能保证送达最后一个包，接收端在最后一次有效状态后 1.5 秒失效。
- 构建脚本根据本地 `dsany.events.KINDS` 选择取消事件。支持 `bow_cancel` 时发该事件，旧版发 `reset`。两者都不产生放箭脉冲。协议升级后重新构建即可启用专用事件。

示例为半拉弓时的单个数据报。

```json
{"game":"rdr2","event":"bow_draw","weapon":"bow","aim":1,"draw":0.500,"intensity":0.000,"duration_ms":100,"firing":false}
```

## 原生读数与反馈估算

SDK 以哈希命名的接口已对照 [RDR3 NativeDB 原生签名与说明](https://raw.githubusercontent.com/alloc8or/rdr3-nativedb-data/master/natives.json)。控制动作参考 [RDR3 控制映射](https://github.com/femga/rdr3_discoveries/blob/master/Controls/README.md)。控制值只通过游戏 SDK 查询。

| 事件或字段 | 依据及边界 |
| --- | --- |
| `state`、`aim` | `GET_CURRENT_PED_WEAPON` 读取主手槽 0，用 `IS_WEAPON_BOW` 等原生分类。瞄准综合自由瞄准、锁定目标、掩体瞄准与第一人称瞄准镜头，取 0 或 1。枪械分类为 pistol、revolver、repeater、rifle、sniper、shotgun 或 gun。空手、收枪、未拉开的弓等发送空 `weapon`，避免接收端对闲置的弓持续施力。 |
| `bow_draw` | 装备弓、瞄准且按住 `INPUT_ATTACK` 时开始，已知无箭或处于取消状态时禁止。未找到精确弓弦张力查询，`draw` 按持续拉弓的 `GET_GAME_TIMER` 差值除以 850 ms 并限制到 0–1。850 ms 是可调整的反馈参数，未实测标定。 |
| `bow_release` | 仅在已观察到拉弓且武器与箭种连续时确认。依据 `IS_PED_SHOOTING` 或 `_HAS_PED_SHOT_RECENTLY`（100 ms）的上升沿。松开攻击、仍瞄准且未换弹时，也接受同种箭数量恰减一。松键无证据时先发中性状态，最多留 160 ms 等待迟到的证据。放箭强度为 0.3 加 0.7 倍张力估算值。 |
| `bow_cancel` 或 `reset` | 取消瞄准、按下 `INPUT_RELOAD`、切武器或箭种、无射击证据的换弹或确认超时均结束拉弓。取消后若攻击键仍按住，需松开再拉弓。松开攻击键本身不能触发放箭。 |
| `fire`、`firing`、`reload` | 同一枪械使用射击上升沿，或在有攻击或射击状态时由同弹种消耗一发补判。65 ms 内合并重复证据。`firing` 跟踪确认后的持续射击，`reload` 取 `IS_PED_RELOADING` 上升沿。强度按类别预设，不报告实测射速或后坐力。 |
| `damage` | 同一角色和最大生命值下，`GET_ENTITY_HEALTH` 下降视为失血。强度用下降占比乘 4，限制到 0.15–1。无法区分中弹、跌落等来源。 |

本版没有逐手双持反馈、近战、格挡或马步模型。极短的射击、特殊任务角色、死神之眼、换弹种与低帧率可能影响识别。实机验收宜覆盖最后一支箭、拉满后取消、换枪、立即搭箭、暂停与退出，确认取消没有放箭震动，真实射箭仅触发一次。
