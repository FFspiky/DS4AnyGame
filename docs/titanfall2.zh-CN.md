# 《泰坦陨落 2》离线单人战役事件

Steam AppID 为 `1237970`，事件标识为 `titanfall2`。**原版保留 B。** 没有找到原版公开、可实时读取的逐枪或换弹输出。可选脚本从单人战役实体采集实际状态，只有读到新鲜、有效的快照才有 A 级事件依据。手柄按键、普通震动、动作时长和画面均不参与判定。尚未完成游戏内验证。

## 安装与移除

在兼容的单人离线环境中完全退出游戏。控制台检测到默认目录里的三个 Northstar 内置模组清单后，游戏库的插件区会提供 **安装游戏插件**。显式确认后只复制下述清单和脚本，不改其他模组或 `enabledmods.json`。在模组菜单检查启用状态。退出游戏后可在同一页面移除两个匹配文件。不会安装或启动加载器。 若有两份完整匹配的 0.4.0 文件，也可选择[更新离线脚本](game-signals.zh-CN.md)。

## 适用范围

仅供用户已有、可信、支持 Northstar 公共 Squirrel API 的**离线单人战役**环境使用。[Northstar 战役说明](https://docs.northstar.tf/Wiki/faq/#q-can-i-use-northstar-to-play-the-campaign)确认可玩战役，也建议使用原版。本适配不提供、安装或启动第三方运行环境、加载器或游戏。只玩原版时无需改动。

用户可在已有离线配置中，按 [Northstar 模组目录规范](https://docs.northstar.tf/Wiki/using-northstar/mods/#pre-installed-mods)自行启用 [DS4AnyGame.Campaign](../adapters/titanfall2/DS4AnyGame.Campaign/)。保留该目录名和内部结构，使 `DS4AnyGame.Campaign/mod.json` 位于该配置的模组目录下。停用时在同一离线配置中禁用此模组。请勿用于联机、私人服务器、合作战役或非原版地图。

* [清单](../adapters/titanfall2/DS4AnyGame.Campaign/mod.json)限定 `SERVER && SP && !MP`，仅注册 `ServerCallback.After`。[RunOn 规范](https://docs.northstar.tf/Modding/guides/gettingstarted/#runon)中的 SERVER 在单人战役中指本地游戏逻辑虚拟机。Northstar 将条件写入 [scripts.rson](https://github.com/R2Northstar/Northstar/blob/v1.31.16/launcher/primedev/mods/compiled/modscriptsrson.cpp#L29-L45)，并按虚拟机类型分发[地图加载回调](https://github.com/R2Northstar/Northstar/blob/v1.31.16/launcher/primedev/squirrel/squirrel.cpp#L557-L625)。
* [采集脚本](../adapters/titanfall2/DS4AnyGame.Campaign/mod/scripts/vscripts/ds4ag_tf2_campaign.nut)在启动和每帧检查 [IsSingleplayer、IsMultiplayer、GetMapName](https://docs.northstar.tf/Modding/reference/northstar/usefulfuncs/#gamemode-functions)。只接受[原版战役的 13 张地图](https://docs.northstar.tf/Wiki/hosting-a-server-with-northstar/server-settings/file-names/#vanilla-sp)，不接受 `sp_coop`。必须只有[一名玩家](https://docs.northstar.tf/Modding/reference/respawn/native_server/getent/#players)，且玩家实体有效、存活、生命值有效。过场标志、上下文动作或武器禁用时清理可操作状态。
* 脚本只读取游戏状态，通过 Safe I/O 覆写本模组的两份专用快照。没有调试命令、输入监听、游戏逻辑修改、网络端口或账号读取。单人判定来自游戏模式，不探测电脑是否已断网。不能确认离线单人前提时，请勿启用。

在控制台“游戏库 → 游戏状态”查看接收情况和[触觉映射](game-signals.zh-CN.md)。

## 主程序接口

[Reader](https://github.com/FFspiky/DS4AnyGame/blob/main/dsany/titanfall2.py) 提供 `configure(game_root_or_None)` 和 `poll(now)`。传入游戏根目录，随后用单调时钟秒数轮询。重复配置相同目录保留去重状态。撤销时传 `None` 并再轮询一次，以取回可能的复位。无新数据返回空列表。不要按进程、模组或文件存在直接启用 A。

每项为含 `game="titanfall2"` 和 `event` 的字典，沿用[已有事件名](game-events.md)。除 `reset` 外均带 `role` 和 `weapon`。扩展状态字段供主程序在通用事件规范化前使用。这里不指定扳机阻力、震动频率或游戏路由。

| event | 字段与触发条件 | 游戏端依据 |
| --- | --- | --- |
| `state` | `role` 为 `pilot` 或 `titan`，`health`、`max_health` 为受控实体生命值及上限，`cloaked` 为隐身状态。切换角色先复位，仅同一会话的相邻有效帧发生转换时附 `role_changed` | [IsTitan、GetHealth、GetMaxHealth、IsCloaked](https://docs.northstar.tf/Modding/reference/respawn/entities/#cbaseentity-c_baseentity)。新关卡第一帧直接控制泰坦时不发切换脉冲 |
| `wall_run`、`cloak` | 铁驭从非滑墙进入滑墙，或从可见进入隐身。分别给偏左、偏右短提示 | [IsWallRunning 和 IsCloaked](https://docs.northstar.tf/Modding/reference/respawn/entities/)。动作持续时不重发 |
| `shield_loss`、`shield_empty`、`doomed` | 已确认是当前受控泰坦。最大护盾不变且护盾下降，力度跟随下降比例。降至 0 时只发较深的破盾提示。濒毁由假变真给慢双击 | [GetTitanSoul、GetTitan、GetShieldHealth、GetShieldHealthMax 和 IsDoomed](https://docs.northstar.tf/Modding/reference/respawn/entities/#ctitansoul-c_titansoul)。护盾恢复不触发。未确认归属时不取护盾或濒毁状态 |
| `state` | `weapon` 为实际武器类名。无有效主手、副手技能或所有者不符时为 `unarmed`。`aim` 为 0 或 1，`reloading`、`melee_active` 为布尔值 | [GetActiveWeapon 和控制状态](https://docs.northstar.tf/Modding/reference/respawn/entities/#cbasecombatcharacter-c_basecombatcharacter)、[GetWeaponOwner、IsWeaponOffhand、GetWeaponClassName、IsWeaponInAds](https://docs.northstar.tf/Modding/reference/respawn/entities/#cweaponx-c_weaponx) |
| `fire` | 连续游戏帧中同一玩家、角色、武器实体及类名，非近战、非换弹。射击计数递增，且弹匣减少量精确等于计数增量乘以相同且为正的单发耗弹量 | [GetShotCount、GetWeaponPrimaryClipCount、GetAmmoPerShot](https://docs.northstar.tf/Modding/reference/respawn/entities/#cweaponx-c_weaponx)。计数清零、单独耗弹、零消耗或两项不一致时不发。不能推断命中 |
| `reload` | 同一武器的换弹标志从假变真 | [IsReloading](https://docs.northstar.tf/Modding/reference/respawn/entities/#cweaponx-c_weaponx)。不推断换弹成功 |
| `melee` | 同一角色的近战攻击活动标志从假变真 | [PlayerMelee_IsAttackActive](https://docs.northstar.tf/Modding/reference/respawn/entities/#cplayer-c_player)。不推断击中 |
| `damage` | 同一受控实体、同一角色、生命上限不变且实际失血，`intensity` 为最近一次减少量除以上限 | [生命值接口](https://docs.northstar.tf/Modding/reference/respawn/entities/#cbaseentity-c_baseentity)。不推断来源、方向、护盾消耗或致死一击 |
| `reset` | 已有有效状态时，死亡、控制失效、切换武器实体、角色或关卡、会话变化、超时、撤销配置时清理 | [玩家状态](https://docs.northstar.tf/Modding/reference/respawn/entities/#cplayer-c_player)、[WaitFrame](https://docs.northstar.tf/Modding/squirrel/async/#threads) 和 [Time、PlatformTime、GetUnixTimestamp](https://docs.northstar.tf/Modding/reference/respawn/native_server/time/) |

[Respawn 回调参考](https://docs.northstar.tf/Modding/reference/respawn/native_server/codecallback/)明确标注 `CodeCallback_OnWeaponAttack` 失效。[Northstar 的攻击监听](https://docs.northstar.tf/Modding/reference/northstar/callbacks/#mp_codecallbacksgnut)列在多人脚本下。两者均未接入。没有推断泰坦核心启动、技能命中、处决或射速。

## Safe I/O 快照

[Safe I/O 文档](https://docs.northstar.tf/Modding/reference/northstar/safeio/#saving-a-file)给出了 `NSSaveFile(string file, string data)`。正式版 v1.31.16 为 [SERVER、CLIENT、UI 注册此函数](https://github.com/R2Northstar/Northstar/blob/v1.31.16/launcher/primedev/mods/modsavefiles.cpp#L252-L304)，[校验调用模组](https://github.com/R2Northstar/Northstar/blob/v1.31.16/launcher/primedev/squirrel/squirrel.h#L212-L226)后使用该模组目录名。脚本传入固定 ASCII 文件名。每次保存由[异步线程写入并关闭文件](https://github.com/R2Northstar/Northstar/blob/v1.31.16/launcher/primedev/mods/modsavefiles.cpp#L71-L137)，没有完成顺序或实时延迟保证。

文档示例目录写作 `saves`。本实现依据 v1.31.16 的[实际目录初始化](https://github.com/R2Northstar/Northstar/blob/v1.31.16/launcher/primedev/mods/modsavefiles.cpp#L580-L584)和[默认配置名](https://github.com/R2Northstar/Northstar/blob/v1.31.16/launcher/primedev/config/profile.cpp#L5-L34)，只读取游戏根目录下的两个相对路径。

- `R2Northstar/save_data/DS4AnyGame.Campaign/ds4ag_tf2_0.txt` 接收偶数序号。
- `R2Northstar/save_data/DS4AnyGame.Campaign/ds4ag_tf2_1.txt` 接收奇数序号。

每份最多 512 字节，合计最多 1024 字节，不追加历史，不扫描日志。模组目录改名、自定义配置目录或不兼容版本可能没有输出。读取器不建目录、不写文件。两个名称专供此模组使用，请勿存放其他内容。本地文件无法认证写入者，限可信环境使用。

### 格式和时效

每份快照均为一行 ASCII，字段以单个空格分隔。下面是字段顺序，尖括号表示占位符。

```text
DS4AG_TF2/3 SP <map> <born> <origin> <seq> <segment> <second> <phase> <clock> <tick> <data> END <seq>
<data> = reset
<data> = <role> <hp> <max> <cloak> <melee> <weapon> <equipment> <aim> <reload> <actions> <kind> <actionAt> <hits> <loss> <hitAt> <wallRunning> <hasSoul> <shield> <shieldMax> <doomed>
```

读取器仍接受 `DS4AG_TF2/2` 旧快照，旧格式没有最后五项。新脚本只在 `GetTitanSoul()` 对应当前操控实体时报告护盾与濒毁。机体改变后重新建立基线。滑墙、隐身、护盾和濒毁的边沿要求序号连续、时钟前进，采样间隔加当前帧年龄不超过 250 毫秒。换地图、复位、乱序或断流不回补。


* 每帧比较游戏实体，平稳时每隔约 100 毫秒保存，发生变化时最短间隔约 50 毫秒。失效只需一份复位快照。若在两次保存之间恢复控制，`segment` 的变化仍会清掉前一段状态。实体句柄仅在脚本内比较，不写入文件。
* 地图、会话起始 Unix 秒 `born` 和起始平台时间 `origin` 组成会话标识。游戏时钟 `tick` 回退、平台时钟 `clock` 回退或帧间隔超过 0.4 秒会重建会话。新会话允许序号和时钟从小值重新开始。若同秒启动的两个会话无法排序，先复位并等待两个槽位一致。
* `seq` 为会话内保存序号，首尾必须匹配。只处理完整的新快照，跳过重复、乱序、过期和已退出会话的记录。单次漏写不会重复播放动作。`equipment` 在武器实体变化时递增，包括同型号换枪。
* `second` 为当前 Unix 整秒。`phase` 是自首次观察到该整秒以来的平台时间差。两者之和给出采集时间下界。读取器同时限制采集年龄和文件修改年龄，迟到的写入不能靠新修改时间延长有效期。首次连接可能等待下一个整秒。没有有效更新时，最迟在 0.4 秒后首次轮询复位。
* `actions` 为当前装备的动作计数，`kind`、`actionAt` 保存最近一次动作及平台时间。`hits`、`loss`、`hitAt` 独立记录当前角色的失血次数、最近一次失血量及时间。无动作时类型为 `-`。首次接收只建立基线，后续按计数和发生时间去重。每次最多返回一个动作和一次失血，超过 0.25 秒的瞬时事件直接丢弃。计数跳变不会补打一串震动。

## 验证范围

[专用测试](https://github.com/FFspiky/DS4AnyGame/blob/main/tests/test_titanfall2.py)可通过 `python -B -m pytest -q -p no:cacheprovider tests/test_titanfall2.py` 单独运行。测试使用自行构造的协议数据和真实临时文件，覆盖双槽写入、分段和会话切换、乱序、半写入、过期、动作合并、模式拒绝和复位。测试也从脚本提取格式串进行协议往返检查，不执行游戏脚本。 另用 [Respawn Squirrel 解析检查](https://github.com/FFspiky/DS4AnyGame/tree/main/scripts/check-titanfall2)读取实际脚本，并用缺少结尾括号的样本验证能拒绝错误。解析通过仍需在游戏 VM 中编译与执行。

**尚待离线实机验证**的是战役虚拟机编译、回调启动、Safe I/O 实际延迟和帧率开销、平台时钟精度、过场覆盖、读档及各武器计数更新顺序。公开资料没有保证所有武器逐发递增。连射计数清零、耗弹不同步、无限弹药或特殊能量武器可能漏报。不能用按键、普通震动或动作时长补齐。不要上传真实日志、游戏文件或截图。
