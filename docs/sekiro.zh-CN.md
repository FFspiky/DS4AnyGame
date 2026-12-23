# 《只狼：影逝二度》离线战斗事件核查

[Steam 814380](https://store.steampowered.com/app/814380/Sekiro_Shadows_Die_Twice__GOTY_Edition/) 继续保留 B 级普通震动。0.4.0 新增独立的局部状态栏识别。当前未找到可直接验证以下四种战斗判定的实时事件格式，未将其列为 A 级。

## 游戏中可用的状态

在 **游戏库 → 只狼 → 游戏状态** 单独开启识别。根据[官方画面说明](https://www.fromsoftware.jp/manual/sekiroshadowsdietwice/win/screen.html)，只测量左下角生命条和画面下方自身架势条。生命条明显下降时双侧给出低频短反馈。架势条要求中心标记与左右两边的填充同时可辨，快速上涨时给偏左的短促反馈。隐藏、只剩单边或画面切换均可能漏读。请在单人离线环境使用，详见[开启、关闭及隐私说明](game-signals.zh-CN.md)。

## 四种判定需要哪些证据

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

### 速通分段与挑战统计

[SoulSplitter](https://github.com/FrankvdStam/SoulSplitter/blob/main/README.md) 的事件标记记录用于配置计时分段。[AutoSplitterCore](https://github.com/neimex23/AutoSplitterCore/blob/master/README.md) 为本作列出的条件包括击败首领、激活鬼佛和到达位置。两者的公开说明均未定义上述四种逐击结果。

[HitCounterManager](https://github.com/topeterk/HitCounterManager/blob/v2.x/README.md) 支持快捷键计数和计时联动，[首领练习统计 V1](https://github.com/CanYouTeachMeHowToCode/Sekiro-boss-practice-analytics) 由玩家手动记录尝试。这些记录不能确认某次攻击的实际判定。

## 重新评估条件

若游戏或用户已有的合法离线组件公开了可复核的输出格式，可按动作分别核验。先确认判定主体和结果，再验证能否区分连续两次同类事件、排除启动前的旧记录，并在菜单、换局、断流恢复时清空旧状态。以约 0.4 秒为新鲜度目标，无法确认时丢弃，不补发历史瞬时事件。
