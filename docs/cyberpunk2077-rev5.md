# 赛博朋克 2077 只读适配器 rev5

目标版本为游戏 2.51 和 [CET 1.39.2](https://github.com/maximegmd/CyberEngineTweaks/releases/tag/v1.39.2)。本版沿用 `init.lua` 入口，入口按 `revision.txt` 重新加载脚本。新安装可从游戏库管理插件。手动升级时先退出游戏并备份，再替换 `telemetry.lua`，最后更新 `revision.txt` 为 5。此前游戏内验收的是早期版，rev5 的新增事件已做回放测试，尚未逐项在游戏中验证。Lua 只查询游戏对象，在模组目录写入 `telemetry.json`，无需添加运行时依赖。

## 主程序接口

现有 `Engine` 调用方式可直接沿用。时钟使用 `time.monotonic()`，所有超时单位为秒。

| 调用 | 接入位置与约定 |
| --- | --- |
| `CyberpunkSource(runtime)` 和 `source.configure(root)` | 构造时自动读取 `games.json`。已知游戏根目录时对实例调用 `configure(root)`。 |
| `read()` | 在 HID 锁外读盘并校验。新帧返回字典，重复、过期、半帧或不可读时返回 `None`。 |
| `accept(sample, now)` | 仅对有效新帧在引擎锁内调用。重复或倒序帧不会延长有效期。 |
| `fresh(now)` | 判断数据通道是否仍在线，菜单期间也会有心跳。游戏是否可用看 `data["active"]` 或 `status()["in_game"]`。 |
| `render(now, inputs, road_gain=1.)` | `inputs` 仍用 0–255 的 `l2`、`r2`，第三个参数传 `road_strength`。菜单返回已释放的 `Effect`，断流 300 ms 释放反馈，600 ms 或收到 `shutdown` 后返回 `None`。 |
| `reset_pulses()` | 暂停、切换配置、设备释放时调用。清掉瞬态反馈，下一份新帧只建立比较基线。 |
| `status()` | 可附加展示 `revision`、`status`、`degraded`、`upper_body`、`weapon_state`、`melee_state`、`vehicle_state` 和 `health`。缺失通道为 `None`。 |

## 实际游戏字段与含义

本机的 `r6/cache/final.redscripts` 为 REDS v14，构建号 14050533。按 [redscript 容器格式](https://github.com/jac3km4/redscript/blob/e785429640dad0b9ac783d8334afd4cf49445d18/crates/io/src/bundle.rs) 和 [定义表格式](https://github.com/jac3km4/redscript/blob/e785429640dad0b9ac783d8334afd4cf49445d18/crates/io/src/definition.rs) 只读核对了 26 个方法、21 个字段及 5 组枚举。以下行号是核对时使用的参考脚本位置。游戏补丁会改变行号，应以方法名和字段名为准。

- **远程武器按右手槽匹配。** 安装版的 `PlayerStateMachineDef` 有 `RightWeapon`、`LeftWeapon`、`ShootState`，缺少参考脚本第 53697 行的 `Weapon`。rev5 对应右手槽 `AttachmentSlots.WeaponRight`，先取 `RightWeapon`，旧版回退到 `Weapon`。外层 `defs.Weapon` 仍是弹匣共享黑板的定义。按武器类型名称分类，避免依赖发生过变化的物品编号。双持时未单独统计左手弹匣。
- **瞄准和换弹分开读取。** 上身 6 表示瞄准，3 表示换弹。远程状态 1 为蓄能、2 换弹、3 快速近战、6 保险、7 过热、8 射击。字段缺失或上身为 7 双持时，准星 4 和 5 可辅助识别瞄准和换弹。见第 6662、6751、6917、542803、547607、548153 行及 [远程状态枚举](https://edgemodders.github.io/REDnode/game/t/gamePSMRangedWeaponStates.html)、[上身状态枚举](https://edgemodders.github.io/REDnode/game/t/gamePSMUpperBodyStates.html)。
- **开火以弹匣扣减为主。** 同一把枪用 `GetSharedData():GetUint` 读取弹匣数量、容量。以扣弹累计 `shots`，排除装弹、保险、过热和快近战。只有连续两帧都缺少弹数、前态为 0、1 或 5，进入 8 才补一次。恒定的 8 不会重复触发。一次扣多发、多发合并或两次读盘间发生多枪时，计数变化只触发一次反馈。单发仍为 110 ms，原手枪右侧峰值 0.32。重叠连发保留原扳机模式，机身振幅在两枪间回落。
- **蓄能使用当前武器的上限。** 优先读 `WeaponObject.GetWeaponChargeNormalized(w)`。原版用武器蓄能点数除以当前上限并限幅到 0–1。辅助路径按通用 HUD 的阈值方式，使用 `GetFloat(defs.Weapon.Charge) / w:GetMaxChargeTreshold()`，仅在分母为正时有效。该方法拼写与安装版一致。见第 54318、54483–54494、279209–279245、287241、554398 行。未假定所有武器上限都为 100。
- **近战使用细分动作状态。** 读取 `MeleeWeapon`，第 6829–6853 行。6、7 是蓄力档位，8 格挡，5 和 10 是被招架与偏转，11–21 是各类攻击。攻击只按状态进入触发 120 ms，持续蓄力或格挡仅给扳机阻力。持枪进入 3 单独触发枪托近战。
- **受击由生命值变化推断。** 先通过 `Game['Cast;EntityID;StatsObjectID']` 转换玩家 ID，再调用 `Game.GetStatPoolsSystem():GetStatPoolValue(id, gamedataStatPoolType.Health, false)` 读取生命点数。旧绑定可直接传实体 ID。参见第 83547、123080 行、[CET 完整函数名解析](https://github.com/maximegmd/CyberEngineTweaks/blob/v1.39.2/src/reverse/RTTIHelper.cpp#L304-L352) 和 [Lua 用例](https://github.com/Marco4413/Cyberpunk2077RPC/blob/master/GameUtils.lua#L42-L49)。连续样本掉血至少 0.75 点时输出 160 ms 衰减脉冲。掉血可来自环境或超频消耗，无法区分伤害来源。恢复、缺测和基线帧不会补发。
- **菜单和加载时释放反馈。** 检查玩家是否存在且已挂接、`UI_System.IsInMenu`、`TimeSystem.IsPausedState()`、`PhotoModeSystem.IsPhotoModeActive()` 及 `DisplayDeathMenu`。菜单与暂停来源同时不可用时停止输出。单项采集异常由 `pcall` 隔离，`degraded` 列出异常通道。未知弹数和生命值保持缺失，避免以零填补。
- **驾驶优先使用驾驶座身份。** 从 `GetMountedVehicle()` 和 `IsPlayerDriver()` 确认驾驶员，后者缺失时回退到 `MountedToVehicleInDriverSeat`。车速按 m/s 读取并乘 3.6 显示 km/h。使用车辆黑板获取转速、上限、挡位、滑移和手刹，车体提供线速度、腾空、引擎及打滑状态。见第 40497、87735–87942、182345–182368、420125 行。
- **左右路感由颠簸和车身姿态共同决定。** 只有垂向速度变化已经产生向上冲击时，才用 `GetWorldRight().z` 的变化率减弱另一侧。它估计车身哪一侧抬高，无法直接测量某个轮胎。单纯车身侧倾、恒定碰撞标志、悬架横向力均不会单独起振。缺少方向数据时保留第二版的左右比例 1∶0.75。踏板曲线、换挡峰值和带油门的微弱引擎质感沿用第二版。打滑和限转的额外提示分别限于 200 ms、120 ms，持续状态不会续振。停车、平稳松油滑行时机身安静，熄火或腾空释放踏板。

## 文件与连续性

保留 `schema=1`、`session`、`seq`、`active` 和 `shots`。新增的 `revision`、`segment`、`sample_ms`、`player_id`、`degraded` 等字段都是可选项，旧脚本仍能使用。Lua 只缓存 ID、类型字符串和普通数值快照，不持有玩家或车辆对象。

[CET 1.39.2 的更新实现](https://github.com/maximegmd/CyberEngineTweaks/blob/v1.39.2/src/scripting/LuaVM_Hooks.cpp#L513-L524) 传入秒数。每次更新至多采一次，采样间隔至少约 20 ms，低帧率下随游戏帧率降低。变化即写，静止时累计 150 ms 后在下次采样写心跳，停车时去除低于 0.1 m/s 的车速抖动。初始化和关闭立即写入。

[CET 的文件沙箱](https://github.com/maximegmd/CyberEngineTweaks/blob/v1.39.2/src/scripting/LuaSandbox.cpp#L553-L605) 拒绝重命名覆盖已有目标。因此先完成 JSON 编码，再以二进制模式短开、写入并关闭同一文件。这个过程存在短暂的空文件窗口。读端限制为 16 KiB，读前后大小或时间戳变化时同轮最多重试一次。校验失败不缓存文件指纹，同大小同时间戳也会约每 100 ms 复查一次。重复序号不会延长有效期。

`sample_ms` 表示 Lua 会话内采样时间，车辆差分优先用该间隔，旧帧回退到接收间隔。更换会话、玩家、驾驶座、菜单恢复、写入故障恢复或 300 ms 断流会重建基线。`segment` 使读端即使错过菜单帧也能识别恢复。文件只保存最新状态，极短动作可能落在两次采样之间。

## 2026-12-23 验证

| 来源 | 检查结果 |
| --- | --- |
| D 盘只读日志 | `cyber_engine_tweaks.log` 记录 CET v1.39.2 和游戏 3.0.88.65183。`scripting.log` 在 09:38:26（UTC+8）载入 rev4。最后快照为 `shutdown`、序号 8687。安装目录三个插件文件在核对前后哈希相同。 |
| 旧步枪记录 | `runtime/cyberpunk-live-verification.json` 的两帧分别为 0/24 和 24/24，扳机字节与机身输出均匹配旧记录。没有扣弹实录。 |
| 旧停车记录 | `runtime/cyberpunk-driving-verification.json` 包含 8.217 秒、80 帧，碰撞标志始终为真。原记录峰值 0.028，本次重放峰值 0。没有高速或单轮颠簸实录。 |
| LuaJIT 2.1 模拟 CET | 使用工作区 CET 自带 JSON 库执行入口和模块，覆盖新旧黑板、缺失通道和编码、打开、写入、关闭四种错误。挑选 27 个快照交给 Python 处理。模拟 200 FPS，每种状态持续 5 秒，静止、停车、菜单各写 31 次，连续变化写 250 次。 |
| Windows 临时目录 | 顺序写读 300 次通过。并发定时回放每 20 ms 写入、每轮等待 12 ms 轮询。最终一轮 250 次更新读到 143 个不同快照，最长接收间隔 54.4 ms，50 次模拟扣弹都产生了开火反馈。关闭后停止。线程调度和磁盘会影响结果。 |
| Python 专项 | 67 项通过。包含旧版兼容、射击与连发间隙、近战、生命值、断流、乱序、半帧、左右路感、打滑和限转。 |

以上振幅是适配器产生的逻辑值，尚未乘全局强度。仍需在游戏中逐项核对不同充能武器的上限、真实颠簸方向和手柄主观强度。

### 安装和回放

先按 [CET 官方发布页](https://github.com/maximegmd/CyberEngineTweaks/releases/tag/v1.39.2)的说明安装兼容版本并完成首次按键绑定。退出游戏后，在游戏库中选择《赛博朋克 2077》并安装插件。若要体验插件效果，请将该游戏的方案指定为“游戏插件”。原生桥接成功时，游戏直接控制手柄，插件不会叠加输出。

以下测试使用仓库内的样例，不需要游戏存档或 CET。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_cyberpunk.py tests/test_cyberpunk_replay.py tests/test_driving.py tests/test_driving_replay.py
```
