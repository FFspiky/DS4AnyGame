# 黑神话悟空 · 单人离线状态接入

[Steam 2358720](https://store.steampowered.com/app/2358720/Black_Myth_Wukong/) 的可选事件源。面向已经自行准备、确认许可且兼容 UE4SS 的离线单机环境。当前只完成源码核查和离线模拟，尚未在游戏中验收。A 级依据限于成功读取的游戏状态。某个标记未出现时，不从按键、震动、动画名、动作时长或画面推算。核心原有 B 级支持可独立保留。

在控制台“游戏库 → 游戏状态”查看接收情况和[触觉映射](game-signals.zh-CN.md)。

## 手动安装与移除

退出游戏后，在本机控制台 **游戏库 → 黑神话：悟空** 的插件区选择安装。仅检测现有 UE4SS 主组件和 UEHelpers。确认后放入本项目的 `Scripts/main.lua` 和 `enabled.txt`，后者依照 [UE4SS 的启用规则](https://github.com/UE4SS-RE/RE-UE4SS/blob/main/UE4SS/src/UE4SSProgram.cpp) 可独立加载该模组，不修改 `mods.txt`。不希望加载时请在控制台移除这两个文件。遇到同名文件冲突会停止。程序不会下载、安装或更改加载器。 如果检测到完整的 0.4.0 文件组，可选择[更新离线脚本](game-signals.zh-CN.md)。

## 边界和文件位置

- [Lua 生产端](../adapters/wukong/Scripts/main.lua) 只读当前本机角色、当前施放技能、特定状态标记和已锁定敌人的生命值。使用 [UEHelpers](https://github.com/UE4SS-RE/RE-UE4SS/blob/b35c8f212044dd8159ccc5c6e43f878280230a69/assets/Mods/shared/UEHelpers/UEHelpers.lua#L66-L94)、[StaticFindObject](https://docs.ue4ss.com/dev/lua-api/global-functions/staticfindobject.html) 和公开 Lua 调用。无自定义游戏函数挂钩、网络、按键、控制台命令、内存读写接口或加载器。本仓库不提供 UE4SS 或第三方模组。
- 由用户决定是否启用。仅对已有兼容环境约定脚本的相对位置为 `b1/Binaries/Win64/ue4ss/Mods/DS4AnyGame_Wukong/Scripts/main.lua`，相对于 Steam 游戏根目录。脚本仅在自身目录覆盖 `DS4AnyGame_Wukong.json`，其余路径不写。无法确定脚本目录、文件接口不可用或其他布局时不尝试另找目录。停用后残留帧会过期。
- 使用 [LoopInGameThreadWithDelay](https://docs.ue4ss.com/dev/lua-api/global-functions/delayedactions.html) 在游戏线程采样。旧版支持 [LoopAsync](https://docs.ue4ss.com/dev/lua-api/global-functions/loopasync.html) 时只用它定时，由 [ExecuteInGameThread](https://docs.ue4ss.com/dev/lua-api/global-functions/executeingamethread.html) 读取对象，同时最多排队一次。没有可用调度接口时停止。常规采样间隔至少 50 ms，卸载时可另写一次停用帧。
- 要求 [IsStandAlone](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/Engine.lua#L21721-L21727)、[单个本机玩家](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/Engine.lua#L16246-L16253)、本地控制器及[悟空角色类型](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/MoreEffects/Scripts/main.lua#L12-L18)。这是游戏运行模式检查，不判断 Steam 联机状态。仅限离线使用。变身、序章或特殊关卡使用其他角色类型时可能无输出。
- [暂停](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/Engine.lua#L16162-L16166)、显示鼠标、同时禁用移动和视角、[忽略所有输入或处于剧情序列](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/b1-Managed_enums.lua#L1745-L1798)、死亡、核心查询失败会中止采样并写一次停用帧。世界时钟停止时不续期。角色切换、世界时间回退、棍势上限变化或采样间断超过 250 ms 时重建基线。没有任何可观测状态变化的瞬间同场景读档无法保证识别。

## 接口与事件证据

[Reader](https://github.com/FFspiky/DS4AnyGame/blob/main/dsany/wukong.py) 无启动副作用，单实例在同一轮询线程使用。返回顺序为可选的 `reset`、持续状态、动作和独立冲击。沿用[通用事件](game-events.md)名称，`game` 固定为 `wukong`。请在统一映射前保留额外数值字段，通用 UDP 解码器可能过滤它们。

```python
from dsany.wukong import Reader

reader = Reader()
reader.configure(game_root)
events = reader.poll(now)  # now 为 time.monotonic() 秒，建议每秒轮询 25 至 60 次

# 停用或切换游戏时，停止轮询前消费这一次返回值
reader.configure(None)
cleanup = reader.poll(now)
```

**数值来源**　[已公开的 Lua 属性读法](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/MoreEffects/Scripts/stats_buff.lua#L37-L69)通过 `BGUFunctionLibraryCS.GetAttrValue` 读取 [EBGUAttrFloat 上限](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/GSE-ProtobufDB_enums.lua#L632-L656) 和 [当前值](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/GSE-ProtobufDB_enums.lua#L726-L763)。开源 [PlayerStatus](https://github.com/xyzkljl1/MyBlackMythWukongMods/blob/66eb62453e81a62b8fa7eafdaafc7ee7ad6485d2/CSharpMods/PlayerStatus/Program.cs#L326-L347) 也按当前值和上限分别显示棍势。脚本使用 [BGUGetCastingSkillID](https://github.com/narknon/WukongB1/blob/4f28717a4313c937ca46e7400b9b779e7ae40239/Source/b1Managed/Public/BGUFuncLibSkillCS.h#L16-L23) 查询当前施放，使用 [BGUHasBuffByID](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/b1-Managed.lua#L20205-L20211) 判断标记。社区编号是特定版本的公开资料，更新可能使映射失效。

| `event` / `weapon` | 条件与含义 |
| --- | --- |
| `state` / 空字符串 | `focus_level`、`focus_max_level` 对应 Pelevel 187、PelevelMax 37。`focus`、`focus_max` 对应 Pevalue 191、PevalueMax 39，保留千分位。层数直接取属性，绝不按数值除以常量或持续时间生成。 |
| `charge` / `staff` | 同上四个字段，附 `skill_id` 和 `draw=focus/focus_max`。仅在当前施放属于 10835–10839 或 10870–10879 且无重棍后摇标记时报告。依据为[棍势天赋关联 10511](https://github.com/STDquantum/heishenhua_jiebao/blob/0473899b22c39040c876352938c691b13645edab/protodata/TalentSDesc.data.json#L1574-L1744)、[10511 的技能集合](https://github.com/STDquantum/heishenhua_jiebao/blob/0473899b22c39040c876352938c691b13645edab/protodata/FUStPassiveSkillDesc.data.json#L408-L450)及[修改项 20 的蓄力等级语义](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/GSE-ProtobufDB_enums.lua#L1595-L1618)。`draw` 表示真实棍势槽比例，不能解释为按键时长或招式完成率。 |
| `melee` / `charged_heavy`、`heavy_recovery` | [重棍后摇标记 1990](https://github.com/STDquantum/heishenhua_jiebao/blob/0473899b22c39040c876352938c691b13645edab/protodata/FUStBuffDesc-Talent.data.json#L4438-L4445) 从无到有。只有前一连续样本正在施放上述蓄力技能时才标为 `charged_heavy`，否则为 `heavy_recovery`。`focus_level_before` 为前一采样的实测层数，不能当成消耗量。确认时点在后摇，可能晚于出招。蓄力消失或棍势下降本身不会触发。 |
| `melee` / `light_recovery` | [轻棍后摇标记 1993](https://github.com/STDquantum/heishenhua_jiebao/blob/0473899b22c39040c876352938c691b13645edab/protodata/FUStBuffDesc-Talent.data.json#L4558-L4565) 上升沿。证明轻棍进入后摇，不证明击中。 |
| `impact` / `precise_dodge` | [精准闪避标记 1020](https://github.com/STDquantum/heishenhua_jiebao/blob/0473899b22c39040c876352938c691b13645edab/protodata/FUStBuffDesc-Talent.data.json#L632-L660) 从明确不存在变成存在，左侧高频轻点。首次出现、查询失败或持续存在不会反复提示。 |
| `impact` / `see_through`、`smash_counter`、`retreat_counter` | 只有 288 和 [1007 成功标记](https://github.com/STDquantum/heishenhua_jiebao/blob/0473899b22c39040c876352938c691b13645edab/protodata/FUStBuffDesc-Talent.data.json#L227-L234) 同时存在的条件由假变真，才检查这一帧的分支。依据为[社区标记注释](https://github.com/xyzkljl1/MyBlackMythWukongMods/blob/66eb62453e81a62b8fa7eafdaafc7ee7ad6485d2/CSharpMods/EffectDetailDescription/Data.cs#L1032-L1036)。仅有判定窗口不触发。 |
| `fire` / `spell` | 施放 ID 变化并进入[社区法术集合](https://github.com/xyzkljl1/MyBlackMythWukongMods/blob/66eb62453e81a62b8fa7eafdaafc7ee7ad6485d2/CSharpMods/EffectDetailDescription/DescTr.cs#L25-L31)，附 `skill_id`。当前白名单为 10095、10505、10507、10509、10516、10518、10519、10520、10521。只确认开始施放，可能被打断。法力减少不触发。 |
| `impact` / `locked_target_hp` | [锁定目标](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/b1-Managed.lua#L20461-L20464)经[敌对关系](https://github.com/Ferrochrom3/Black-Myth-Wukong-Lua-Mods/blob/aaff4aa9f2cf858900f581114358ad9bcad2d0c0/shared/types/b1-Managed.lua#L20205-L20207)确认，同一目标且生命上限不变，当前生命属性 151 下降。**只确认该敌人掉血**。分身、友方或持续伤害也可能造成下降，不能用作玩家本人命中或连击计数。无法观测未锁定目标。 |
| `damage` / `player_hp` | 角色生命上限 1 不变，当前生命 151 下降且仍存活。治疗、换人或死亡不作受伤脉冲。 |
| `reset` | 菜单、退出、禁用、文件消失、会话切换、基线变化或超过 350 ms 未收到有效帧时，对已激活状态清理一次。首帧和恢复帧只发送状态。 |

`branch=1` 要求 287 存在且 293、295 均不存在，提示“劈棍识破标记”，偏右双击。`branch=2` 要求 287 不存在且 293、295 均存在，提示“戳棍退寸标记”，偏左单击。反击已满足、分支重叠或信息不足时使用 `branch=0`，给共用双击。取样间隙可能错过短暂标记，分支含义与触发时点仍待游戏内对照。

瞬时事件带 `intensity`、`duration_ms` 和 `side="both"` 等建议值，手感由主程序映射。棍势层数和施放 ID 取自游戏。重进场景、换角色或恢复连接时，当前棍势只建立基线。锁定敌人掉血、自身掉血和识破可以同帧返回。

## 时效与验证

单个 JSON 对象以 LF 结束，最多 1536 字节。头部有 `schema=2`、`session`、`seq`、`segment`、`tick`、`sent` 和 `active`。不输出角色名、地图、具体生命值、目标标识、账号或路径。检测重复键、截断、坏类型、序号回退和文件时间。保留最近 32 个已结束会话，接收后只交付晚于前一有效样本、年龄不超过 160 ms 的动作。坏帧不续期。去重仅在当前读取器实例内有效，不提供身份认证。

0.5.0 的活动帧增加 `dodge` 和 `branch`。停用帧用 `reason` 表示上次停用的原因，1 到 6 依次为等待本机角色、未确认单人模式、暂停或过场、属性不可用、接口不可用、脚本已卸载。脚本只在停用状态变化或卸载时写入，显示的是上次报告，不能据此判定游戏仍在运行。读取器仍接受旧的 `schema=1`，旧帧只有共用识破提示，缺少闪避和分支。

[WukongDSX 的事件说明](https://github.com/moltyhero/WukongDSX#event-mapping)包含动画名称匹配和按时间递进的蓄力提示。此接入不依赖其队列或 DSX Type 10。若 UE4SS 环境不兼容或接口无法核实，不用这类提示补出 A 级动作。

[独立测试](https://github.com/FFspiky/DS4AnyGame/blob/main/tests/test_wukong.py)包括纯 Python 协议校验和可选 `lupa.lua54` 测试。后者实际运行脚本，模拟 UE4SS 与游戏对象，并在临时目录验证 Lua 写盘到 Python 读取。真实游戏的版本匹配、上述标记的触发覆盖率、菜单切换、变身与场景重载仍待用户在许可的离线环境验证。脚本不执行安装或更新。
