# 《空洞骑士》可选游戏状态插件

适用于 **Windows Steam 367520，游戏 1.5.12620，Hollow Knight Modding API v78**。本机 Steam 构建号为 22529139。[上游 v78 发布页](https://github.com/hk-modding/api/releases/tag/1.5.12620-78)将该版本标为预发布版。为旧游戏 1.5.78.11833 发布的 v77 不在本次验证范围内。

本项目提供 `adapters\hollowknight\DS4AnyGame.HollowKnight.dll`。插件通过公开事件和角色字段读取状态，使用本机 UDP 输出反馈。它不打开手柄、不监听命令、不访问游戏进程内存、不写入游戏数值或存档，也没有自行安装加载器、注入或修改游戏代码的逻辑。

## 安装与卸载

1. 完全退出游戏。若尚未安装 Modding API，先备份原游戏文件与存档，再按 [hk-modding 安装说明](https://github.com/hk-modding/api/blob/1.5.12620-78/README.ModdingApi.md)配置与 **1.5.12620** 匹配的 Windows API。使用管理器时核对实际 API 版本。若无法取得匹配版本，请暂缓安装。构建脚本下载的单个编译引用不能用来安装 API。
2. 在 Steam 的“浏览本地文件”中打开游戏根目录。按 [v78 加载器的扫描规则](https://github.com/hk-modding/api/blob/1.5.12620-78/Assembly-CSharp/ModLoader.cs#L112-L121)，将**唯一一份**自有 DLL 放在下列位置，缺少的插件子目录可以手动创建。

   ```text
   hollow_knight_Data\Managed\Mods\DS4AnyGame.HollowKnight\DS4AnyGame.HollowKnight.dll
   ```

3. 在 DS4AnyGame 启用输出，使用 Steam 或 Xbox 模式以及 `auto` 或 `mods` 配置，保持事件端口为 26761。原生和 USB 直通模式不会应用此通道。在游戏模组列表中确认 `DS4AnyGame.HollowKnight` 已启用，进入可玩场景后查看事件计数。主菜单、暂停和失去焦点时不持续发包。
4. 可通过模组菜单禁用。彻底卸载时先退出游戏，再移走上述 DLL。保留其他模组和共用依赖。若还需撤销 Modding API，使用原管理器的禁用或还原功能，或恢复安装前的备份。

只分发本项目的 DLL。游戏文件、API、Unity 程序集和其他第三方 DLL 均不随插件发布。无需将源码、测试程序或 `.research` 复制进游戏。

## 主程序接入

插件向 `127.0.0.1:26761` 单向发送 UTF-8 JSON，每个 UDP 数据报一个对象，固定 `game="hollowknight"`。沿用 `dsany/receivers.py` 的 `events` 和 `dsany/events.py` 的 `decode_event`、`SemanticEffects`。无需新增监听端口。若要显示安装状态，可按 Steam ID 367520 检查上述 DLL 路径，是否在工作则以实际事件为准。

```json
{"game":"hollowknight","event":"melee","weapon":"nail_up","intensity":0.65,"duration_ms":105,"side":"both","draw":0}
```

`weapon` 在此作为动作细分名。反馈强度、持续时间与左右分配为插件设定，原始血量、灵魂、场景名和存档信息不进入报文。现有的通用标签可能把移动显示为“脚步”、法术显示为“开火”。主程序后续可根据 `game` 和 `weapon` 提供专用名称。

| 游戏动作 | 协议事件和动作细分 | 证据与限制 |
| --- | --- | --- |
| 骨钉劈砍 | `melee` · `nail`、`nail_up`、`nail_down` | `AfterAttackHook` 提供方向，水平劈砍按角色朝向分配左右。挥空也有挥击反馈。 |
| 接触与命中 | `impact` · `nail_contact`、`terrain`、`soft_terrain`、`projectile_contact`、`grass`、`soul_hit` | `SlashHitHook` 按玩家骨钉归属和碰撞层分类。正值 `SoulGainHook` 作为更强的命中证据，原样返回灵魂参数。同一更新周期只保留最强接触。碰撞或回魂请求不能证明敌人实际扣血。 |
| 受伤 | `damage` · `masks` | 在 `OnTakenDamage` 及角色更新时检查普通面具与蓝血之和，只有减少才发包。无敌、被挡下或重复回调不直接产生受伤。死亡和切场景优先清空反馈。 |
| 招架与护壳 | `block` 和左侧 `impact` · `parry`、`baldur_shell` | 招架依据 `parryInvulnTimer` 正值区间。巴德尔之壳要求连续装备、聚集期间或刚结束、护壳计数变化一格且没有掉血，给出 105 ms 的短格挡。两者均由状态推断。 |
| 骨钉技蓄力 | `charge` · `nail_art` | 按 `nailCharging` 期间的游戏时间除以角色的普通或护符蓄力时长，冻结期间不累加，充满特效可提前确认满蓄。时长异常时才回退到 1.35 秒或 0.75 秒。取消蓄力不会自动虚构一次劈砍。 |
| 聚集与恢复 | `charge` · `focus`，`impact` · `focus_heal` | 按聚集期间灵魂与储备的净消耗除以 `focusMP_amount` 估算，异常值回退到 33。面具增加时给轻反馈。同步回魂、其他模组或护符可能影响进度。 |
| 施法 | `fire` · `spell_quake`、`spell_recoil`、`spell` | 以法术下砸、施法反冲，或施法状态伴随近 90 ms 至少 24 点灵魂消耗为证据，排除聚集。判定去重 150 ms。不会仅凭按键报告施法，也不保证判断法术等级或是否打中。 |
| 冲刺与移动 | `footstep` · `dash`、`shadow_dash`、`back_dash`、`crystal_dash`、`crystal_glide`、`jump`、`wall_jump`、`wings`、`bounce`、`spring`、`land` | 读取角色动作状态的变化。超级冲刺持续时每 160 ms 补一次较轻的移动反馈。普通落地按下落速度调强度。 |
| 重落地与下砸着地 | `impact` · `hard_land`、`quake_land` | 需要离地至少 100 ms 后重新触地，同时有重落地或下砸状态。 |

稳定空闲时约每 350 ms 发空武器 `state`，格挡和蓄力约每 33 ms 刷新。结束时马上替换为中性或仍有效的状态。暂停、失焦、换场景、死亡、禁用、退出时尽量发 `reset` 并丢弃旧基线。卸载时解除事件订阅并关闭套接字。进程突然终止、游戏挂起或丢包时依赖接收端 1.5 秒超时。UDP 非阻塞，失败后不补发旧动作。

## 编译与验证

在项目根目录使用 Windows 桌面版 Roslyn `csc.exe`、项目 Python 环境、`pefile` 和 `pytest`。构建脚本从 Steam 清单定位只读的 `hollow_knight_Data\Managed`，也可显式传 `--managed`、`--compiler`。下面第一条命令从上游下载 v78 Windows 发布包，核对发布页的 SHA-256 后，仅将编译引用写入 `.research\hollowknight\v78`。已有匹配引用时可省去 `--fetch-api`，或用 `--api` 指定对应的 `Assembly-CSharp.dll`。所有命令均不会将文件放入游戏目录。

```powershell
.\.venv\Scripts\python.exe -B scripts\build-hollowknight.py --fetch-api
.\.venv\Scripts\python.exe -B scripts\build-hollowknight.py --check
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests\test_hollowknight.py
```

**编译和离线验证已通过。** 使用 v78 的真实 API 引用和本机 Unity 及 .NET 程序集完成编译。重复构建的 DLL 字节一致。测试将同一份 C# 源码与模拟的游戏对象编译到独立进程，用本机临时端口将真实 UDP 报文交给项目解码和渲染逻辑。没有启动游戏或主程序。

**尚未进行游戏内验证。** 真实加载、各回调的游戏内顺序、低帧率、其他模组兼容性及手柄体感仍需实测。建议对比挥空与命中、蓄力取消与释放、普通和暗影冲刺、护壳吸收与实际受伤，再检查暂停、切出及卸载后能否释放扳机。

## 依据

- [ModHooks 事件目录](https://hk-modding.github.io/api/api/Modding.ModHooks.html)、[v78 事件定义](https://github.com/hk-modding/api/blob/1.5.12620-78/Assembly-CSharp/ModHooks.cs)与 [v78 角色事件位置](https://github.com/hk-modding/api/blob/1.5.12620-78/Assembly-CSharp/Patches/HeroController.cs)用于核实回调时序。`AfterTakeDamageHook` 仍发生在伤害应用前，故未直接用它报告掉血。
- [Mod 初始化](https://hk-modding.github.io/api/api/Modding.Mod.html)、[ITogglableMod 卸载](https://hk-modding.github.io/api/api/Modding.ITogglableMod.html)与 [Unity 焦点事件](https://docs.unity3d.com/ScriptReference/Application-focusChanged.html)用于生命周期处理。
- [护符编号](https://radiance.synthagen.net/apidocs/_images/Charms.html)、[骨钉大师的荣耀](https://hollowknight.wiki/w/Nailmaster%27s_Glory)、[聚集](https://hollowknight.wiki/w/Focus)、[法术扭曲者](https://hollowknight.wiki/w/Spell_Twister)和[巴德尔之壳](https://hollowknight.wiki/w/Baldur_Shell)用于核实机制与默认参数。
