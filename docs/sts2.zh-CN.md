# 《杀戮尖塔 2》单人战斗反馈

可选本地模组 `DS4AnyGameSTS2`，版本 `1.0.0`。目标为 Windows Steam 版 Slay the Spire 2（2868840），实编版本 `v0.115.0` 测试分支，Steam 构建 `27301894`，GodotSharp `4.5.1`，.NET `9.0.7`。已用游戏公开程序集编译并完成无游戏回放，尚未进入游戏验证加载和手感。

## 安装与移除

1. 先退出游戏。仅在自己的离线单人配置使用。模组加载由游戏自带的加载器负责，无需安装第三方框架。游戏可能提示启用模组或使用单独的模组存档，请先确认提示和存档安排。若不接受，保持未安装即可。
2. 在游戏可执行文件旁的 `mods` 下创建 `DS4AnyGameSTS2` 文件夹。只将项目 `adapters/sts2/` 下的以下两个文件按原名放进去。

```text
mods/DS4AnyGameSTS2/DS4AnyGameSTS2.json
mods/DS4AnyGameSTS2/DS4AnyGameSTS2.dll
```

3. 使用支持游戏事件的 DS4AnyGame 模式并启用对应适配。进入单人战斗后，可在诊断页查看收到的事件数。主菜单、地图或空闲时不持续发包。其他版本须重新核对 API；本版遇到版本不符时不采集。
4. 卸载时退出游戏，删除上面的两个文件，若文件夹已空可一并删除。不要移动或删除存档、游戏程序集和其他模组。

## 采集边界

入口使用 `ModInitializerAttribute`。通过 `CombatManager.CombatBegan`、`CombatEnded`、`TurnStarted` 和 `CombatHistory.Changed` 观察原生战斗，Godot 帧信号只负责绑定、检查可见状态和定时释放。不会启动外部程序、改写游戏对象、注册玩法修改、打补丁或读取用户日志。游戏公开的 `ModHelper.GetLogText` 提供经过处理的有限长度日志，未验证它能逐条还原战斗，因此没有实现日志解析器。

只有 `NetService.Type == NetGameType.Singleplayer`、战斗仍有效、玩家恰好一人且 `LocalContext.IsMe` 匹配时才允许反馈。多人主机即使只剩一人也会被拒绝，客户端、录像、未知网络类型同样拒绝。这个判断针对游戏会话，无法证明 Steam 客户端是否联网。请主动使用离线单人模式。

战斗结束、离开战斗房间、打开菜单或覆盖层、暂停、失焦、死亡和退出时，若有过输出就发送一次 `reset`。绑定前已存在的战斗记录以及界面遮挡期间的记录不会在恢复后补发。遇到读取异常时停止当前战斗的观察。每次握把反馈都有独立的结束时间，接收器的 1.5 秒超时只用于清理失联的事件源。

## 信号映射

每包一条 UTF-8 JSON，经 `127.0.0.1:26761` 发送。`game` 固定为 `sts2`。复用[游戏事件协议](game-events.md)，`weapon` 是固定的动作标签。主程序的 `dsany/spire.py` 按标签生成卡牌专用反馈和中文名称。**所有动作只驱动握把，左右自适应扳机始终关闭。** 包中没有卡名、牌组、种子、账号、路径或存档内容。

| 公开依据 | event | weapon | 处理 |
| --- | --- | --- | --- |
| `CardPlayStartedEntry.CardPlay` | `melee` | `card_attack`、`card_skill`、`card_power`、`card_other` | 本人手动打出且为系列第一张时触发。排除自动打牌和同一张牌的重复结算，出牌本身不保证命中。 |
| `BlockGainedEntry` | `block` | `block_gain` | 获得正数格挡时，左握把在 180 毫秒内先强后弱振动两次。再次获得会重新计时。 |
| `DamageReceivedEntry.Result` | `impact` | `blocked` | 格挡量为正且没有穿透伤害时，左握把短振 94 毫秒。 |
| 同上 | `damage` | `hp_loss` | 本人承受正数 `UnblockedDamage` 时，双握把反馈 156 毫秒。部分格挡只报一次穿透伤害，强度按穿透量与最大生命的比例开方后缩放。 |
| 同上 | `impact` | `enemy_hit` | 伤害来源是本人且怪物收到穿透伤害时反馈右侧。反伤也可能符合条件。最近一次本人受伤的 156 毫秒内优先保留受伤反馈。 |
| `TurnStarted` | `footstep` | `turn_player`、`turn_enemy` | 玩家回合右侧、敌方回合左侧。玩家按个人 `TurnNumber` 区分额外回合，敌方按 `RoundNumber` 去重。 |

格挡只提示本次变化，角色仍有格挡值时也不会持续振动。插件在最后一次获得格挡约 180 毫秒后发送空武器 `state`，接收器只清除格挡层，掉血反馈继续按原强度曲线播放到期。即使这条释放消息丢失，格挡也会按包内时长自动结束。卡牌模型将单次反馈限制在 300 毫秒以内。战斗进入结束状态后优先释放，最后一次致命结算可能不产生脉冲。

## 构建与验证

在项目根目录使用项目 Python 环境、`pefile` 和支持 C# 12 的 Visual Studio 桌面 Roslyn 编译器。脚本只读定位目标游戏的 `data_sts2_windows_x86_64`，也可通过 `--managed` 和 `--compiler` 指定引用目录和编译器。中间产物仅在 `build/sts2/` 下生成。

```powershell
.\.venv\Scripts\python.exe -B scripts\build-sts2.py
.\.venv\Scripts\python.exe -B scripts\build-sts2.py --check
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --basetemp=build/sts2/pytest tests/test_sts2.py
```

构建脚本校验本机 `sts2.dll` 的 SHA-256，当前值为 `395dc11003ea6abed934d9ce13cec62c151715b30399a0d7805978a4e3bdbbf0`。升级游戏后先核对事件签名、清单格式和单人判定，再更新构建摘要和插件版本门控。禁止随模组分发引用程序集。`--check` 仅静态检查清单和成品元数据，无需游戏。

pytest 使用自写的合成对象发布战斗事件，编译相同插件入口和发送逻辑。回放程序只允许临时回环端口，拒绝正式端口；接收后在测试进程中调用 `decode_event`、`Receivers.receive` 和 `SemanticEffects`。测试不加载游戏或连接服务。缺少桌面 Roslyn 时回放会跳过。游戏内仍需验证原生加载器能否发现清单、实际历史通知与菜单时序，以及真实设备反馈。

## 资料

- Mega Crit 的 [v0.115.0 官方公告](https://steamcommunity.com/games/2868840/announcements/detail/1851729137116760)及[官方模组规则和只读 API](https://megacrit.com/sts2-mod-rules/)。本项目提供用户主动安装的本地模组，不涉及创意工坊上传。
- 核心依据是目标游戏随附的 `data_sts2_windows_x86_64/sts2.xml` 和 `sts2.dll` 公开签名，重点为 `Modding.ModInitializerAttribute`、`Modding.ModManager.Initialize`、`Combat.CombatManager`、`Combat.History.Entries`、`Entities.Cards.CardPlay`、`Entities.Creatures.DamageResult`。清单同名约定另见[社区开发文档](https://sts2-ritsulib.ritsukage.com/guide/getting-started)，无需其运行库。
- Godot 4.5 官方 [SceneTree](https://docs.godotengine.org/en/4.5/classes/class_scenetree.html) 和 [C# 信号订阅](https://docs.godotengine.org/en/4.5/tutorials/scripting/c_sharp/c_sharp_signals.html)。
