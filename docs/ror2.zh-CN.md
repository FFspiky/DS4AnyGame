# 《雨中冒险 2》单人离线事件插件

**可选功能，默认不安装。** 版本 `1.0.0`，插件 ID 为 `ds4anygame.ror2.offline`。面向 Windows Steam 版 Risk of Rain 2（632360），本次只完成了真实程序集编译和离线回放。开发机没有安装 BepInEx，没有启动游戏或验证实际手感。

插件通过 BepInEx 5 的 `BaseUnityPlugin` 和游戏公开的 C# 成员观察本地角色。只发送回环 UDP，不发按键、不写入游戏对象、不读取进程内存、不打补丁、不操作手柄。加载器是用户单独管理的第三方依赖。本项目不提供加载器、游戏文件、SDK 或安装器。

## 安装和移除

1. 退出游戏。使用单独的离线模组配置，按 [RoR2 模组社区的 BepInExPack 说明](https://thunderstore.io/c/riskofrain2/p/bbepis/BepInExPack/) 自行准备匹配游戏版本的 BepInEx 5。该页面列出的包版本是 `5.4.2122`，本插件编译使用的是官方 API `5.4.21.0`，两者的版本号含义不同。该组合尚未实际加载验证。
2. 在游戏根目录或模组管理器当前配置中，确认已有 `BepInEx/core/BepInEx.dll`。仅把 `adapters/ror2/DS4AnyGame.RoR2.dll` 复制到 `BepInEx/plugins/DS4AnyGame.RoR2/DS4AnyGame.RoR2.dll`。同一个配置只保留一份。不要把编译引用放入游戏目录，也不要覆盖 `Managed` 下的文件。
3. 保持 Steam 离线，使用 Steam 后端和单人游戏入口。不要用于联机、跨平台、分屏、加入他人大厅或带有反作弊限制的环境。主程序应允许 `ror2` 的游戏事件并使用支持语义反馈的模式。可在连接诊断查看事件计数，空闲时没有心跳属于正常现象。
4. 卸载时退出游戏，删除本插件 DLL 即可。若还要停用模组加载环境，切回原版配置，按加载器自身说明处理。不要删除其他模组共用的文件。

## 何时会发送

- 要求 `Run.instance`、`Stage.instance`、可游玩场景、单人标志、本地服务器和本地客户端均有效。必须恰好有一个参与者、一个本地用户、一个网络用户，且当前身体、主控角色、用户归属和本地控制权相符。只观察该身体上的 `EntityStateMachine`，不会遍历怪物、炮台或其他玩家来推断动作。
- 要求 `Facepunch.Steamworks.Client.Instance` 有效且 `IsLoggedOn` 为假。观察到 Steam 在线、多人或分屏标志后，该局不再启用。Steam 连接标志无法区分主动离线和开始检测前已经断网，使用者仍需明确选择离线模式。缺少 Steam 客户端对象、使用 Epic 在线后端或无法确认条件时保持静默。
- 角色死亡、失去控制、界面取得焦点、暂停、加载、切场景、失焦、换身体、退出和停用都会清除观察记录。有过输出时发送一次 `reset`，解除本地动作订阅。重新取得控制时只记录已有状态，等下一次变化才发动作。遇到观察异常时停用本次观察，避免重复报错。

## 事件含义和精度

每个 UDP 包是一条 UTF-8 JSON，目的地固定为 `127.0.0.1:26761`，`game` 固定为 `ror2`。字段遵循[游戏事件协议](game-events.md)。不传用户名、存档、场景名、坐标或设备标识。

| 游戏依据 | 事件与边界 |
| --- | --- |
| 本体状态机对应的 `BaseFireSnipe.onFireSnipe` | 轨道枪狙击回调发 `fire`。只进入狙击状态不补发第二次。开镜 `BaseActive` 发送 `state`，`weapon=sniper`、`aim=1`。 |
| `FirePistol2`、`FireShotgunBlast`、`FireCaptainShotgun`、`FireRiotShotgunBase`、`FireNanoPistol`、`FireNailgun`、`FireBarrage` 等 | 识别到发射动作的入口发送 `fire`。持续扫射和齐射每个可见状态实例一次。没有通用逐弹计数，不合成射速，不承诺动作中的每颗子弹都已生成或命中。 |
| 女猎手 `ChargeArrow`、`AimArrowSnipe`、`FireSeekingArrow`（含 Flurry）、`FireArrow`、`FireArrowSnipe` | 明确蓄箭状态才发 `bow_draw`。弩炮瞄准只发 `state`，`weapon=bow`、`aim=1`、`draw=0`。进入射箭动作才有 `bow_release`，离开弓状态且没有观察到射箭时用 `bow_cancel`。普通自动追踪箭可能只有放箭事件。 |
| 船长霰弹枪、工程师手雷、装卸工拳击、法师炸弹、轨道枪及其他明确的蓄力状态 | 发 `charge`。进度按首次观察到该实例以来的游戏时间除以公开的基础时长，限制到 0～1，按 5% 分档。未补偿攻速、模组和技能变体，时长无效时只报告蓄力态，进度留零。 |
| `Bandit2.Weapon.Reload`、`Railgunner.Reload.Reloading`、明确的装填、挥击和举盾状态 | 分别发 `reload`、`melee`、`block`。不从冷却、库存变动、按键或准备动作猜测攻击。举盾表明姿态，不能证明成功格挡。 |
| `GlobalEventManager.onServerDamageDealt` | 只处理受害身体和生命组件均属于本地角色、未被拒绝且伤害为正的报告。`damage` 强度按实际伤害占满生命与护盾合计的比例开方，限制在 0.10～1。同一采样周期保留最强受击，可与攻击同时反馈。死亡后优先释放。 |

`FireArrowSnipe`、`FireSpear`、`FireNanoPistol`、`BaseSwingChargedFist`、`BaseThrowBombState` 等动作公开的 `charge` 若在 0～1 内，会按两位小数随动作包放入 `draw`。它是动作入口的读数，游戏没有保证所有技能都使用相同量纲。零也可能代表没有有效读数。除受击外，强度和持续时间是插件的反馈参数。

在 `FixedUpdate` 和 `LateUpdate` 观察状态实例。只有持续动作才续期，进度变化最快每 40 毫秒一次，保持时约每 100 毫秒一次。非弓持续态结束发空武器 `state` 清除阻力。UDP 丢包或异常退出时由接收端在 1.5 秒未续期后释放。相邻采样之间完整开始并结束的动作可能漏报，同一周期多个动作只保留一个动作脉冲。类型存在不代表当前角色装配或游戏版本一定会进入该状态。未匹配的动作保持静默。

## 构建和核验

本次编译目标为 Steam 构建 `27247517`、Unity `2021.3.45`、Windows x64 Mono。使用 Visual Studio Build Tools 的桌面 Roslyn `csc.exe`、项目 Python 环境和 `pefile`。脚本从 Steam 库查找 `Risk of Rain 2_Data/Managed`，只把本机游戏和 Unity 程序集作为编译引用。可用 `--managed` 和 `--compiler` 指定位置。版本不匹配时先核对新构建的公开签名和状态语义，再更新摘要。

从项目根目录执行。第一条会联网获取固定版本的官方编译引用，后两条离线执行。

```powershell
.\.venv\Scripts\python.exe -B scripts\build-ror2.py --fetch-api
.\.venv\Scripts\python.exe -B scripts\build-ror2.py --check
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --basetemp=build/ror2/pytest tests/test_ror2.py
```

已有引用时直接运行 `scripts/build-ror2.py` 即可。离线构建也可传 `--package` 指向 `BepInEx.BaseLib.5.4.21.nupkg`，或用 `--api` 指向已提取的对应 DLL。脚本仅提取 `lib/netstandard2.0/BepInEx.dll` 至 `.research/ror2/`。中间结果在 `build/ror2/`。正式 DLL 通过检查后才更新到 `adapters/ror2/`。

| 本次只读引用 | SHA-256 实测值 |
| --- | --- |
| [官方 NuGet 源的 BepInEx.BaseLib 5.4.21 包](https://nuget.bepinex.dev/v3/package/bepinex.baselib/5.4.21/bepinex.baselib.5.4.21.nupkg) | `5fc1e42e0273e0a74d3f99b81944b5bf1c887cbba70893bf8e90d5f1d8cd8dae` |
| 包内 `BepInEx.dll` | `475f794330ff7da4e70f892694498cf516d41eb9b064faa5797e09a1dd546b33` |
| 本机游戏 `RoR2.dll` | `f76c85160547bb488998a60da7a3e889ddf2a4e8885e2252c7e3403d30d20e4a` |

`--check` 静态检查正式 DLL 的托管 PE 和关键元数据，不会加载插件。pytest 用自写的合成对象驱动同一份插件入口和映射代码，测试构建只向临时回环端口发包，显式拒绝正式端口。测试将数据交给 `decode_event`、`Receivers.receive` 和 `SemanticEffects`，无需游戏、加载器、服务或手柄。Windows 缺桌面 Roslyn 时回放会跳过。

实际加载、各技能的具体时序、Steam 离线初始化和手柄触感仍待游戏内验证。建议先在单人离线配置核对突击队员单发与连发、女猎手瞄准取消与射箭、船长蓄力和受击叠加，再检查暂停、切场景和退出是否释放。

## 资料出处

- [BepInEx 5 插件入口和进程约束](https://docs.bepinex.dev/v5.4.21/articles/dev_guide/plugin_tutorial/2_plugin_start.html)及[官方开发环境和 NuGet 源](https://docs.bepinex.dev/v5.4.21/articles/dev_guide/plugin_tutorial/1_setup.html)。
- [RoR2 社区开发文档的技能与状态机](https://risk-of-thunder.github.io/R2Wiki/Mod-Creation/Assets/Skills/)及[程序集引用](https://risk-of-thunder.github.io/R2Wiki/Mod-Creation/C%23-Programming/Assembly-References/)。具体成员名和签名以本次本机程序集的公开元数据及编译结果为准。
- Unity 2021.3 的 [FixedUpdate](https://docs.unity3d.com/2021.3/Documentation/ScriptReference/MonoBehaviour.FixedUpdate.html) 和 [OnApplicationFocus](https://docs.unity3d.com/2021.3/Documentation/ScriptReference/MonoBehaviour.OnApplicationFocus.html)。
- Valve 的 [ISteamUser.BLoggedOn](https://partner.steamgames.com/doc/api/ISteamUser#BLoggedOn) 说明了 Steam 服务器连接标志的含义和局限。
