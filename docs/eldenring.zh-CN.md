# 《艾尔登法环》本体单人战斗遥测核查

[Steam 1245620](https://store.steampowered.com/app/1245620/ELDEN_RING/) 保留 B 级普通震动。可选识别状态栏、装备图标、精确瞄准准星与两格弹药。0.6.0 增加一种数字 2 的底部横笔位置，保留原有置信度和相邻数字的分差要求。尚未核实本体有可供订阅的实时战斗判定。图标、准星与数值变化没有计入 A 级动作事件。

## 当前可用

按[官方界面说明](https://www.fromsoftware.jp/manual/eldenring/win/screen.html)测量左上方生命、专注和精力条。三条对齐并连续可见时，明显的消耗分别对应双侧低频、偏右高频和偏左轻点。首次显示只建立基线。支持 16∶9、默认界面缩放。启用条件和排错见[状态栏与装备操作指南](game-signals.zh-CN.md)。

[发行商指南](https://en.bandainamcoent.eu/elden-ring/news/elden-ring-starter-guide-tips-know-playing-the-game)说明左右装备格对应的手别。可在“游戏状态”展开“记住装备图标”，按手别标注最多 12 个图标。匹配轻刃时阻力较轻，重武器逐段加重，盾牌为中等持续阻力，弓有张力，弩有击发点，法杖为平缓分段阻力。仅在游戏前台、HUD 连续可辨且两次匹配同一类别时起效。手动类别只描述可见格子，无法确认双持、武器战技、松弦或命中。

### 精确瞄准与弹药

[官方弓弩说明](https://www.fromsoftware.jp/manual/eldenring/win/action2.html)区分精确瞄准和两个弹药槽。进入瞄准时，即使左上三条隐藏，程序仍可通过窗口中央上下两块细长区域寻找准星的四条斜线。连续确认后，R2 获得渐进张力，优先于已标注的装备阻力。退出准星或切出游戏时解除这一层。无需先标注武器。

准星可见时，从左下角两格分别尝试读取一至两位数字。看不清的格子显示“—”。只有变化前两次读数一致、变化后两次也一致、一格正好减少 1、另一格不变且无断流时，右握把才给一次提示。默认手柄布局下，第二格对应 R2，因此第二格减少时还会短暂卸力约 60 毫秒。改键后仍按格子区分。数字被挡、两格一起变化、连续快速消耗或最后一支用完后数字消失时都可能漏读。

[公开的瞄准画面](https://www.gamespecifications.com/how-to-use-bow-in-elden-ring/)用于核对准星和两格数字的位置。静态样本只能校验该画面，不能证明每套界面都能识别，也不能确认箭矢已经射出。

## 本机核查

只读检查了 Windows Steam 构建 `25827938` 的安装布局。游戏根目录及 `Game` 顶层未发现公开脚本开发目录、战斗日志或常见结构化状态文件。在 `movie`、`sd` 子目录按文件名和扩展名复核，也未发现候选输出。未检查反作弊目录、程序二进制、存档、用户目录或其他进程，未探测本机端口。安装目录检查不能排除其他位置存在第三方工具的私有输出。

## 候选来源与排除依据

| 来源 | 已公开的能力 | 不能用于这次升级的原因 |
| --- | --- | --- |
| [FromSoftware PC 操作说明](https://www.fromsoftware.jp/manual/eldenring/win/action1.html)与[特殊攻击和弓弩说明](https://www.fromsoftware.jp/manual/eldenring/win/action2.html) | 可切换左右手武器和双手持用，动作随武器类型、持法和弹药而变。 | 手册解释操作与结果，未列出供本地程序订阅的战斗事件、脚本回调或日志格式。没有依据把按键直接映射为成功动作。 |
| [Steam 用户统计](https://partner.steamgames.com/doc/webapi/ISteamUserStats)与[丰富状态](https://partner.steamgames.com/doc/api/ISteamFriends#SetRichPresence) | 成就、统计及游戏主动设置的状态键。 | 未核实到本作发布当前手持武器、格挡、盾反或箭矢发射的公开键，也未找到可在离线状态下确定当前战斗会话的契约。 |
| [Elden Ring Compass Plus](https://github.com/Kolbxyz/elden-ring-compass-plus)与[只读存档分析工具](https://github.com/arfipod/eldenring-savegame-analyzer) | 前者轮询存档显示装备和进度，后者可导出 JSON 快照。 | [官方保存说明](https://www.fromsoftware.jp/manual/eldenring/win/start.html)只承诺在特定时机自动保存。轮询频率无法保证数据新鲜度。快照不能证明 0.4 秒内的实际持用、取消、射出或菜单状态。 |
| [EldenRingWatcher 作者说明](https://github.com/karlittoSR/EldenRingWatcher#readme) | 明确列出 `events.txt` 和 `latest.json`。公开用途包括首领、拾取和位置里程碑。 | 未见目标战斗动作字段或单人离线标志，且作者说明的采集前提超出本项目允许范围。已有日志也不能据此还原出招。 |
| [Game Information Counter 作者说明](https://www.nexusmods.com/eldenring/mods/10658?tab=description) | 为 OBS 展示首领、死亡、等级、符文和进度统计。 | 未见面向第三方的带动作时序、持用武器及会话归属的只读接口。直播页面不作为采集源。 |
| [DualSense 模组作者说明](https://www.nexusmods.com/eldenring/mods/12023?tab=description)与[作者的故障排查文档](https://github.com/webberkami/elden-ring-dualsense-releases#native-vibration-and-troubleshooting) | 作者提到与游戏进程关联的本地反馈通道，也提到排障用 `feedback.log`。 | 未见经作者公开授权的第三方订阅方法、战斗消息字段、会话边界或诊断日志事件格式。没有连接私有通道，也没有将特效倒推为动作。 |
| [DSX 作者的 UDP 示例](https://github.com/Paliverse/DSX/blob/main/Mod%20System%20%28DSX%20v3%29/Mod%20System%20%28DSX%20v3.1%2B%29/DSX_UDP_Example/Program.cs)与 [bHaptics 游戏说明](https://www.bhaptics.com/games/experiences/elden-ring/) | 前者示范查询控制器和设置扳机效果，后者说明触觉支持来自社区模组。 | 相同的反馈参数可能来自多种动作，缺少本作真实武器、命中结果和取消原因。 |
| [Overwolf 游戏事件文档](https://dev.overwolf.com/ow-native/live-game-data-gep/supported-games/elden-ring-nightreign/) | 标明支持 ELDEN RING NIGHTREIGN。 | [《黑夜君临》是独立游戏，Steam 2622380](https://store.steampowered.com/app/2622380/ELDEN_RING_NIGHTREIGN/)。该文档不能作为本体 1245620 的事件依据。 |

## 各动作还缺什么证据

- **武器类别**需确认本地角色当前生效的手、槽位、持法和武器类别。[物品资料 API](https://github.com/deliton/eldenring-api#readme)可以解释武器数据，无法指出玩家当前使用哪件武器。
- **蓄力**需有游戏确认的进入、进度或阶段，以及释放、中断等结果。长按时长、普通震动和阻力曲线都不能确认蓄力。
- **格挡与盾反**需分别确认举盾、防住攻击、尝试盾反和成功盾反。[发行商战斗指南](https://en.bandainamcoent.eu/elden-ring/news/elden-ring-starter-guide-tips-know-playing-the-game)说明武器可切换，部分敌人也不能被盾反。受击、硬直或反击无法单独证明盾反成功。
- **拉弓与放箭**需区分弓和弩，确认拉弓、取消、中断与真实发射。离开蓄力状态、弹药快照减少或扳机回弹都不足以判定箭已射出。

后续需验证实际战斗中的读数、连续消耗、取消、切换武器及菜单恢复。当前只做公开画面样本、合成连续帧和反馈映射测试，尚未运行游戏完成动作验收。
