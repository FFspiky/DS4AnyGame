# 生化危机 4 重制版 · 离线状态接入

适用于 [Steam 2050650](https://store.steampowered.com/app/2050650/Resident_Evil_4/) 的可选 REFramework Lua 脚本。仅用于用户主动启用模组的离线单机环境。没有实机验证，当前覆盖以公开接口和离线模拟为限。只读当前玩家的状态，不发送按键，不改玩法，不访问裸地址，不挂钩游戏函数，也不接触手柄、网络或存档。

## 用户选择与文件位置

- 本仓库只提供 [DS4AnyGame_RE4.lua](../adapters/re4/DS4AnyGame_RE4.lua)。加载器由用户自行选择和管理，未随项目分发。请先确认所用游戏版本允许并兼容该模组环境。未启用时无需建立目录。
- 用户已自行使用兼容的 [REFramework](https://github.com/praydog/REFramework) 时，可按[官方自动加载说明](https://cursey.github.io/reframework-book/)将脚本放在游戏根目录的 `reframework/autorun/DS4AnyGame_RE4.lua`。只启用一份。脚本会检查 `reframework:get_game_name() == "re4"`。
- 脚本通过 [json.dump_file](https://cursey.github.io/reframework-book/api/json.html) 写入 `DS4AnyGame_RE4.json`，由[框架绑定](https://github.com/praydog/REFramework/blob/d8f215acbb7c69edfe959a8c60730f6910b12e52/src/mods/bindings/Json.cpp#L101-L103)定位到 `reframework/data/`。读取器只观察游戏根目录下的这个相对路径。如果框架使用了其他持久化目录，读取器将保持静默。
- 停用时先退出游戏，再由用户移除这一个脚本。残留 JSON 可以删除，也可以等待自动过期。无需移除其他模组或加载器。

## 接入约定

`dsany.re4.RE4Reader()` 无启动副作用。持有一个实例，在同一轮询线程中按游戏生命周期调用。`configure(game_root_or_None)` 接受游戏根目录字符串或 Path，同路径重复调用保留进度。`poll(now)` 使用单调秒数，按列表顺序交给现有[游戏事件](game-events.md)处理层。所有字典均含 `game="re4"`，无需 UDP 中转。示例中的 `effects` 为现有事件处理器。

```python
from dsany.re4 import RE4Reader

reader = RE4Reader()
reader.configure(game_root)
# 游戏活动期间定期调用，now 来自 time.monotonic()
for event in reader.poll(now):
    effects.accept(event, now)

# 退出、失焦停用或切换游戏时，停止轮询前再取一次清理事件
reader.configure(None)
for event in reader.poll(now):
    effects.accept(event, now)
```

建议轮询频率 25–60 Hz。读取器不启动线程，轮询内不休眠。首次有效帧只恢复状态。菜单、角色不可用、死亡、禁用、文件消失或超时会对已激活的 RE4 返回一次 `reset`。恢复时重新建立基线。切换会话、角色、关卡或跳过暂停帧时，可能在同一批先返回 `reset` 再返回 `state` 或 `block`。

## 判定依据与边界

| 输出 | 取值和限制 |
| --- | --- |
| `state` | 通过[官方 RE4 玩家上下文示例](https://github.com/praydog/REFramework/blob/master/scripts/utility/RE4.lua)和[当前角色的装备组件](https://github.com/SilverEzredes/Advanced-Weapon-Framework/blob/2f8c9bb883e1b30bebc2223f466faae062f66f55/AWF_Holsters.lua#L40-L58)读取装备。按[武器编号对照](https://github.com/kagenocookie/REE-Content-Editor/blob/d665a8e658a0c6f59e0eda9bf4cf19d1bff466d1/configs/re4/enums/chainsaw.ItemID.json#L256-L325)和[社区分类](https://github.com/vingt-2/dualsense-companion/blob/6840578dcd6e69eff7c678e4cbce12249cb9e777/mods/re4-remake/reframework/autorun/dualsense_companion_re4.lua#L59-L72)选择手枪、左轮、霰弹、冲锋枪、步枪或通用枪械。刀、投掷物、切枪中和未知编号输出 `unarmed`，避免残留枪械阻力。举枪参考[主角瞄准状态](https://github.com/GreenComfyTea/RE4-Health-Bars/blob/ced8364fab14a30858a51c9ed1b5eede800652ac/reframework/autorun/Health_Bars/player_handler.lua#L47-L88)。 |
| `fire` | 只比较同一武器连续样本的[已装填数](https://github.com/vingt-2/dualsense-companion/blob/6840578dcd6e69eff7c678e4cbce12249cb9e777/mods/re4-remake/reframework/autorun/dualsense_companion_re4.lua#L229-L246)。排除已知换弹和空击，一次减少 1–6 发合并为一次反馈。两次均读不到弹数时，仅接受[射击动作](https://github.com/abarkera4/Universal-Lasers/blob/b93129f24455c56dd20a33f7522c8a80a5d9e68c/reframework/autorun/Universal%20Lasers.lua#L812-L819)从假变真且空击明确为假。只扣扳机不算开火。无限弹药数不变、极短动作或连续扫射可能漏报。 |
| `reload`、`block` | 根据[主角动作读取示例](https://github.com/Dimcirui/ShapeKeySystem/blob/0b64e956c27be64cd64f2cb8770cd97910144b5a/reframework/autorun/ShapeKeySystem_Games/RE4R/Conditions.lua#L19-L35)，换弹仅认 `get_IsReloading` 上升沿，单纯加弹不触发。普通招架和强招架期间持续发不同强度的 `block`，动作结束恢复当前武器状态。没有从按键猜测格挡。 |
| `damage` | [主角当前血量与基准血量](https://github.com/Dimcirui/ShapeKeySystem/blob/0b64e956c27be64cd64f2cb8770cd97910144b5a/reframework/autorun/ShapeKeySystem_Games/RE4R/Conditions.lua#L375-L402)连续可用且上限不变时，按下降比例输出。同伴、敌人、回血、上限改变不触发。死亡优先清理。 |
| `reset` | [剧情和界面输入层](https://github.com/GreenComfyTea/RE4-Health-Bars/blob/ced8364fab14a30858a51c9ed1b5eede800652ac/reframework/autorun/Health_Bars/gui_handler.lua#L43-L103)必须可读，沿用[输入层大于 0 时停止](https://github.com/GreenComfyTea/RE4-Health-Bars/blob/ced8364fab14a30858a51c9ed1b5eede800652ac/reframework/autorun/Health_Bars/enemy_handler.lua#L325-L333)的判据。另检查可用的暂停管理器、对话和控制锁。暂停时只需成功写一次停用帧。 |

### 传输和时效

使用 [re.on_frame 和 re.on_script_reset](https://cursey.github.io/reframework-book/api/re.html)、[受管对象方法](https://cursey.github.io/reframework-book/api/types/REManagedObject.html)和[框架提供的时钟](https://cursey.github.io/reframework-book/examples/Example-Snippets.html)。所有采样与写入尝试至少相隔 40 ms，不追赶漏帧。脚本重置落在限频窗口内、回调停止或写盘失败时，由读取器超时清理。

- 帧头为 `schema=1`、`game`、脚本会话 `session`、递增 `seq`、连续采样段 `segment`、毫秒 `tick`、整秒 `sent` 和 `active`。活动帧另含 `weapon_id`、可选 `ammo`、`aim`、`block`、最近一次开火、换弹和受击的毫秒标记 `fire/reload/hit` 及受击比例 `loss`。不写角色名、关卡、具体生命值、账号或机器信息。
- 最多读取 2048 字节。检查 UTF-8、字段集合、类型、数值范围、发送秒数和文件修改时间。重复或倒退的序号、时间和旧会话不续期。部分写入等待下次读取。时效从文件修改时间起算，最多 400 ms，单调时钟负责到期清理。
- 采样间隔超过 250 ms 时丢弃动作基线。只消费上次已读样本之后且年龄不超过 180 ms 的动作。同一动作层仅保留最新事件，受击可与开火同时送达。防重放用于本机去重，进程内保留最近 32 个已结束会话，不提供身份认证。
- 读档重置依赖界面、场景、主角变更或采样中断。若同一角色在同一场景瞬间读档且所有信号都未变化，公开轮询无法保证区分。遇到版本差异，缺失的动作保持静默。

## 离线验收

[专用测试](https://github.com/FFspiky/DS4AnyGame/blob/main/tests/test_re4.py)使用临时目录。仅运行该文件即可验证协议和现有效果处理层。可选测试依赖 `lupa.lua54` 在 Lua 5.4 中执行原脚本，模拟受管对象、时钟和 JSON 写入，缺少时仅跳过这一组。正式程序无需 Lupa。

仍需用户实机验证当前游戏构建的武器枚举、主槽位和装填数、暂停与背包、商人、过场、切换角色、读档及退出。DLC 和佣兵模式只覆盖已列出的部分编号。若只有武器状态而没有开火，优先检查活动帧是否有随实弹射击减少的 `ammo`，再检查 `fire` 是否改变。无需提供含个人信息的日志或存档。
