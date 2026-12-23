# 《只狼：影逝二度》单人离线反馈

[Steam 814380](https://store.steampowered.com/app/814380/Sekiro_Shadows_Die_Twice__GOTY_Edition/) 支持可选的离线玩家动作记录、前台局部识别和 B 级普通震动。0.6.0 已用第三方实战记录和真实蓝牙手柄完成分段回放，仍待游戏内验证。

## 读取玩家动作

在 **游戏库 → 只狼 → 游戏状态** 选择“格挡、弹开、架势崩溃与忍杀”，点 **试手感 · 1.5 秒** 可预览区别。此演示使用合成状态，不启动游戏、不读取文件，也不会增加接收计数。

**原版游戏不会产生这种 CSV。** 如果你没有已获许可、可在单人离线环境使用的实时记录工具，可以只开启下方的状态栏识别，或继续用普通震动。程序不下载、安装、调用或配置第三方记录工具。

1. 已有兼容导出工具时，让它持续向 `DS4AnyGame.exe` 旁的 `runtime/sekiro-fights.csv` 追加未压缩的 [fights 格式](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics/blob/d5669bd09da119112bf069961e34197f6313bc15/companion/app/src/SekiroCompanion.Core/LogFormat.cs#L8-L49)。使用表头和换行符，保留每帧采样时间。建议逐帧刷新，避免积压。不能用战斗结束后导出的文件替代。
2. 在 **游戏状态** 中打开 **读取离线战斗记录**，检查使用范围后确认。授权只针对当前安装位置，和 **识别本游戏状态栏** 分开保存。仅开启记录时不会读取画面。
3. 按平时的方式启动游戏，保持自动匹配。确认当前是离线单人游戏。只在识别到对应 Steam 游戏且 `sekiro.exe` 的完整路径与前台窗口相符时读取。文件首次出现时从末尾开始，接下来第一条有效玩家记录只用来建立基线。
4. 收到数据时优先使用战斗记录，控制台显示“战斗记录 · 玩家动作”和最新一帧的读取延迟。这个数值只反映采样时间与读取时钟之差，不能代表手柄延迟。切回桌面后查看 **接收记录** 中的“玩家战斗记录”和各动作次数。
5. 没有新记录时，若另行开启了状态栏识别，会从全新基线恢复读取。两种来源不同时触发。否则回退到已有普通震动。失焦、退出游戏或关闭功能会停止读文件。关闭开关会清除本游戏的临时计数。

只读取固定位置，不查找其他 CSV，不连接网络，不接管第三方进程。原始文件由导出工具写入，可能含角色位置和实体标识，可能持续增长。请在导出端管理，停止记录后可自行清理。不要上传原始文件。程序不会复制原始行到状态页、接收记录或诊断包。实时 CSV 没有来源认证，只应使用可信的本机文件。

### 数据依据和手感

接入依据是社区项目 [Sekiro Boss Practice Analytics](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics) 的[本地导出格式](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics/blob/d5669bd09da119112bf069961e34197f6313bc15/research/game_state/sekiro_state.py#L390-L446)、[动作记录定义](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics/blob/d5669bd09da119112bf069961e34197f6313bc15/companion/app/src/SekiroCompanion.Core/LogFormat.cs#L60-L79)、[玩家动作分类](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics/blob/d5669bd09da119112bf069961e34197f6313bc15/research/ground_truth/engine/wolf_animations.md)和[应对分析](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics/blob/d5669bd09da119112bf069961e34197f6313bc15/research/game_state/m8_wolf_responses.md)。不同版本可能改变动作含义。其 Windows 配套应用在战斗结束后才[完成压缩文件](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics/blob/d5669bd09da119112bf069961e34197f6313bc15/companion/app/src/SekiroCompanion.Core/FightRecorder.cs#L93-L156)，未将它的上传队列用作实时源。DS4AnyGame 只解析本机导出结果，不在游戏进程中执行代码。

| 日志信号 | 手柄响应 | 范围 |
| --- | --- | --- |
| 玩家弹开动作 | 偏右的短促高频碰撞 | 只认已核对的弹开动作。普通举刀、按键和自身的攻击被对方弹回都不触发。少数补按场景的动画与判定可能不同，未将其标为百分百完美弹反 |
| 玩家格挡动作 | 偏左的低频钝击 | 仅认已知普通防御反应，排除不明确的受击动作 |
| 自身架势崩溃动作 | 两侧低频下沉，左侧更重 | 只认玩家专用的崩溃动作，见[架势判据](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics/blob/d5669bd09da119112bf069961e34197f6313bc15/analysis/sekiro_analysis/gamelog/fights.py)。架势耗尽本身不会触发。普通击飞与崩溃共用的动作暂不采用 |
| 忍杀动作 | 两段有间隔的冲击 | 仅认已核对的强敌配对动作。忽略靠近、后续动作和屏幕上出现的机会提示。不能证明伤害结算或对手已死亡 |
| 识破动作 | 左侧偏重的一记短冲击 | 当前仅认已在资料中核实的部分强敌 |
| 接雷后挥出 | 高频双击 | 先出现接雷动作，再在两秒内挥出。无法据此确认击中 |

只分析 `who=wolf`，忽略敌方记录。把连续两帧的玩家动作历史作对照，只处理新增的起始步。切换角色、角色死亡、时钟倒退、采样间隔超过 90 毫秒或记录不完整时重新建立基线。掉血后先等至少 38 毫秒的连续样本，紧接着的格挡、崩溃或接雷等动作优先。不会因同一次格挡先掉血再响两次。

实时输入只接受双时钟齐全且到达时不超过 180 毫秒的记录。超时、文件重开和积压超过 64 KiB 时不会集中补发旧冲击。一个读取批次最多输出一次短反馈。导出工具写入太慢时会漏报。请结合[实战记录回放和手柄测试](validation.zh-CN.md)评估覆盖范围。

## 只用画面也能读到的状态

在 **游戏库 → 只狼 → 游戏状态** 单独开启识别。程序按[官方画面说明](https://www.fromsoftware.jp/manual/sekiroshadowsdietwice/win/screen.html)核对前台游戏窗口中的四块区域。请在允许的单人离线环境使用，详见[开启、关闭及隐私说明](game-signals.zh-CN.md)。

- 左下生命条明显缩短，双侧低频下沉。下方自身架势快速上涨，左侧短冲击。
- 左上出现可辨的强敌红色圆形标记，并且能读到该处生命条或上方双侧架势条，才采用强敌数据。强敌生命条缩短，右侧中等冲击。强敌架势快速上涨，右侧高频轻点。读架势时要求中心和两侧填充符合布局。
- 强敌标记在变化前连续两帧、变化后连续三帧稳定，且仅消失一枚、其他位置不变时，给一组低频双击。若全部消失、界面淡出、遮挡、断流或切换阶段，可能没有提示。这个保守条件会漏掉最后一枚，能减少离开战斗时的误报。

在[接收记录](game-signals.zh-CN.md)中分别检查“强敌架势上升”“强敌生命条减少”和“强敌忍杀标记减少”。计数只能说明画面发生了相应变化。

## 仍需区分的判定

[Activision 战斗机制说明](https://support.activision.com/sekiro/articles/sekiro-shadows-die-twice-game-mechanics)区分了弹反、架势崩溃、忍杀机会和实际忍杀。[FromSoftware 战斗提示](https://www.sekiro.jp/news_detail_190326_01.html)还说明了无法防御的抓取攻击，以及进攻、弹反和架势恢复的关系。

| 目标 | 需由游戏端明确报告 | 会导致误报或漏报的情况 |
| --- | --- | --- |
| 完美弹反 | 玩家成功弹开这一次来袭攻击，且能与普通格挡及敌方弹反区分 | 玩家主动攻击也能增加敌方的架势条数值。官方说明中的 Deflection 不足以证明另有一档“完美”等级 |
| 普通格挡 | 这一次攻击由玩家格挡，判定为普通防御 | 持续举刀期间可能没有受到攻击，也可能遇到无法格挡的攻击 |
| 架势崩溃 | 明确是哪一方实际崩溃，且能区分同一方的多次崩溃 | 敌我双方都有架势。架势变化或接近上限无法确认崩溃 |
| 忍杀 | 玩家实际执行了一次忍杀 | 忍杀机会会过期，未察觉玩家的敌人也可被忍杀，部分强敌需要多次忍杀才被击败 |

[现有事件协议](game-events.md)中的 `block` 表示持续状态，无法表达一次已判定的普通格挡。没有判定来源时，也不从按键、震动、动作时长或画面生成 `impact`、`damage`、`melee`。

## 已核查的来源

### 本机文件

只读检查了 Steam 构建 `5794815` 的安装目录和对应用户数据目录，未发现该应用的本地创意工坊目录。按文件名和扩展名筛查日志、事件文件、脚本与遥测配置，排除图形配置和两个名称含 `event` 的 FMOD 动态库后，候选战斗记录为零。动态库的名称无法证明有对外发布的战斗事件。

未读取存档内容、解析游戏资源或启动游戏，因此无法排除其他版本或特定运行配置产生额外文件。

### 官方记录

[Steam 商店](https://store.steampowered.com/app/814380/Sekiro_Shadows_Die_Twice__GOTY_Edition/)将残影描述为供其他玩家查看的留言和动作记录，未公布离线实时订阅格式。[Steam 的 34 项成就](https://steamcommunity.com/achievements/814380)和 [Steamworks 统计接口](https://partner.steamgames.com/doc/features/achievements)提供成就与统计值，未查到本作逐击结算字段或可保证的逐击更新时间。

### 社区触觉输出

[Sekiro Haptics 的公开说明](https://github.com/MHKim-mods/sekiro-haptics/blob/main/README.md)列出了格挡与弹反。[alpha.9](https://github.com/MHKim-mods/sekiro-haptics/releases/tag/v0.1.0-alpha.9) 与 [alpha.8](https://github.com/MHKim-mods/sekiro-haptics/releases/tag/v0.1.0-alpha.8) 发行包的说明列出逐次防御诊断文件 `guard_log.jsonl`、义手日志和控制台输出。说明没有给出可核验的玩家与敌方字段、事件枚举、动作时间和刷新间隔，也没有给出架势崩溃或忍杀的日志契约。当前版本不读取这些文件，不运行该工具。日志可能包含设备信息，请勿上传原始记录。

[Precise Deflect Flash 的说明](https://www.nexusmods.com/sekiro/mods/2867?tab=description)也提到了用于诊断的 `timeline.csv`。未找到同时说明判定归属、字段和实时刷新规则的公开格式，未安装或读取。

### 速通分段与挑战统计

[SoulSplitter](https://github.com/FrankvdStam/SoulSplitter/blob/main/README.md) 的事件标记记录用于配置计时分段。[AutoSplitterCore](https://github.com/neimex23/AutoSplitterCore/blob/master/README.md) 为本作列出的条件包括击败首领、激活鬼佛和到达位置。两者的公开说明均未定义上述四种逐击结果。


[HitCounterManager](https://github.com/topeterk/HitCounterManager/blob/v2.x/README.md) 支持快捷键计数和计时联动。此前只核对过练习分析工具的手动记录方式，现已单独核对其后续公开的战斗 CSV。仅在实际收到兼容的实时记录时使用动作映射，成就、按键与手动统计都不会生成动作事件。
