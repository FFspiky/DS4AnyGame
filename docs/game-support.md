# Windows 游戏的 DualSense 支持

0.8.0 新增[法环联机手感增强](eldenring.zh-CN.md)，普通启动使用手柄输入与已有震动，不加载插件。仍属 B 级，未实测联机。

0.7.0 为[《艾尔登法环》本体](eldenring.zh-CN.md)加入离线动作接收和独立插件源码。普通启动仍保留 B 级，待完成实际存档验证。该功能不会改变原生控制器支持列表。

0.6.0 在[游戏状态接入](game-signals.zh-CN.md)中加入了《只狼》离线战斗记录，改进了《艾尔登法环》的弹药数字识别。另有《黑神话：悟空》和《泰坦陨落 2》单人脚本。这四项均待实际游戏验收。下表列出游戏自身的原生能力。

[完整能力表](../dsany/capabilities.json)按 Steam AppID 收录 Windows 版。资料核对日期为 2026-12-23，此表中的逐款原生能力是资料核对结果。硬件和游戏实际验收范围见[本机验证记录](validation.zh-CN.md)。部分中文名采用常用译名，核对版本时以 AppID 和英文别名为准。

本次核对覆盖 223 项。其中 102 款同时支持扳机和高清触觉，51 款只确认扳机，37 款只确认高清触觉。另有 4 款优先使用 Forza 遥测，29 款没有确认原生增强，默认保留通用反馈。程序还会单独匹配专用插件和赛车适配器，例如 F1 23～25 默认走赛车遥测。190 款原生游戏中，38 款有明确的蓝牙扳机记录。145 款的原生判定仅依据 PCGamingWiki 逐游戏资料，后续补丁可能改变结论。

**想用高清触觉，优先用 USB 数据线。** 蓝牙能玩游戏、能震动、能感到扳机阻力，是三件不同的事。[PlayStation 的 PC 配件说明](https://www.playstation.com/en-gb/pc/pc-accessories/)将高清触觉列为需要 USB 的功能。下表的蓝牙栏只表示直接连接手柄时游戏能否提供增强反馈，不包含虚拟 USB 桥接。

## 重点游戏

以下八款均有 PC 版自适应扳机和 DualSense 高清触觉记录。蓝牙可用扳机的四款仍需 USB 才有高清触觉。

| 游戏和 Steam AppID | 直连蓝牙 | 使用条件和证据 |
| --- | --- | --- |
| [赛博朋克 2077](https://www.pcgamingwiki.com/wiki/Cyberpunk_2077#Input) · 1091500 | 官方仅支持 USB | [2.1 更新](https://www.cyberpunk.net/en/news/49597/update-2-1-patch-notes)加入 DualSense。PCGamingWiki 有无线输入记录，[CDPR 的 PC 外设表](https://support.cdprojektred.com/en/cyberpunk/pc/gameplay/issue/2722/supported-peripherals)只列 USB。默认走原生，另可选择插件。 |
| [神秘海域：盗贼传奇合辑](https://www.pcgamingwiki.com/wiki/Uncharted:_Legacy_of_Thieves_Collection#Input) · 1659420 | 需 USB | [PlayStation 的 PC 版说明](https://www.playstation.com/en-us/games/uncharted-legacy-of-thieves-collection/pc/)明确列出有线动态扳机和触觉。 |
| [漫威蜘蛛侠：重制版](https://www.pcgamingwiki.com/wiki/Marvel%27s_Spider-Man_Remastered#Input) · 1817070 | 可用扳机 | [2.512.0.0 补丁](https://steamcommunity.com/games/1817070/announcements/detail/3693560831855001186)改善蓝牙兼容性，并支持 Steam Input 下的扳机。手柄扬声器和高清触觉需 USB。 |
| [死亡搁浅 导演剪辑版](https://www.pcgamingwiki.com/wiki/Death_Stranding_Director%27s_Cut#Input) · 1850570 | 可用扳机 | [发行商 PC FAQ](https://steamcommunity.com/games/1850570/announcements/detail/3122688999870764624)确认触觉。1.003 起增加无线扳机。[2020 年原版](https://www.pcgamingwiki.com/wiki/Death_Stranding#Input)另计。 |
| [最后生还者 第一部](https://www.pcgamingwiki.com/wiki/The_Last_of_Us_Part_I#Input) · 1888930 | 可用扳机 | [顽皮狗](https://feedback.naughtydog.com/hc/en-us/articles/14368204754708-What-controllers-are-supported-when-playing-The-Last-of-Us-Part-I-on-PC)确认无线支持扳机和普通震动，高清触觉需 USB。 |
| [巫师 3：狂猎](https://www.pcgamingwiki.com/wiki/The_Witcher_3:_Wild_Hunt#Input) · 292030 | 增强反馈用 USB | 4.0 起有线扳机可用。[重制版更新的 PC 专节](https://www.thewitcher.com/us/en/news/52041/see-whats-new-in-the-witcher-3-wild-hunt-remastered)另行加入高清触觉，旧版本请分别核对。 |
| [剑星](https://www.pcgamingwiki.com/wiki/Stellar_Blade#Input) · 3489700 | 可用扳机 | [Steam 商店正文](https://store.steampowered.com/app/3489700/?l=english)分列两项功能。蓝牙或启用 Steam Input 时只有普通震动。 |
| [影之刃零](https://www.pcgamingwiki.com/wiki/Phantom_Blade_Zero#Input) · 4115450 | 仅确认输入 | PCGamingWiki 的扳机栏列出有线，DualSense 触觉栏列出原生支持。此项依据社区资料。 |

### Forza 遥测优先

[地平线 4](https://www.pcgamingwiki.com/wiki/Forza_Horizon_4#Input)（1293830）、[地平线 5](https://www.pcgamingwiki.com/wiki/Forza_Horizon_5#Input)（1551360）、[地平线 6](https://www.pcgamingwiki.com/wiki/Forza_Horizon_6#Input)（2483190）和 [Forza Motorsport](https://www.pcgamingwiki.com/wiki/Forza_Motorsport#Input)（2440510）走 `forza`。工具可根据游戏输出的车辆遥测生成反馈，能力表不把它记作游戏原生扳机。协议细节见 [地平线 6 Data Out](https://support.forza.net/hc/en-us/articles/51744149102611-Forza-Horizon-6-Data-Out-Documentation) 和 [Motorsport Data Out](https://support.forza.net/hc/en-us/articles/21742934024211-Forza-Motorsport-Data-Out-Documentation)。其他赛车游戏按各自的 PC 支持情况记录。

### 保留通用路由的游戏

`generic` 表示目前证据不足以推荐游戏原生增强反馈。游戏可能仍有手柄输入、按键图标、普通震动或独立插件。

| 游戏 | 核对结果 |
| --- | --- |
| [反恐精英 2](cs2.zh-CN.md) | 启用 GSI 后按游戏状态反馈，控制器输入另由 Steam 映射。 |
| [黑神话：悟空](https://www.pcgamingwiki.com/wiki/Black_Myth:_Wukong#Input) | 资料页将有线 R2 列为支持，同时说明它只有固定两段阻力，与游戏事件无关。保留这一限制，暂不推荐动态扳机。 |
| [双影奇境](https://www.pcgamingwiki.com/wiki/Split_Fiction#Input) | 蓝牙可输入并控制灯条。菜单中的扳机震动对应 Xbox Impulse Triggers。 |
| [生化危机 4 重制版](<https://www.pcgamingwiki.com/wiki/Resident_Evil_4_(2023)#Input>) | 支持体感瞄准和灯条，资料页对两项增强反馈均标为无原生支持。 |
| [荒野大镖客：救赎 2](https://www.pcgamingwiki.com/wiki/Red_Dead_Redemption_2#Input) | 扳机方案依赖外部配置。程序可另行提供专用插件。 |
| [空洞骑士](https://www.pcgamingwiki.com/wiki/Hollow_Knight#Input)、[雨中冒险 2](https://www.pcgamingwiki.com/wiki/Risk_of_Rain_2#Input) | 有 PlayStation 手柄输入记录。普通震动不计入高清触觉。 |
| [女神异闻录 5 皇家版](https://www.pcgamingwiki.com/wiki/Persona_5_Royal#Input)、[只狼：影逝二度](https://www.pcgamingwiki.com/wiki/Sekiro:_Shadows_Die_Twice#Input)、[双人成行](https://www.pcgamingwiki.com/wiki/It_Takes_Two#Input) | 仅凭手柄输入或 Steam Input 兼容无法确认两项增强反馈。 |
| [艾尔登法环](https://www.pcgamingwiki.com/wiki/Elden_Ring#Input)、[泰坦陨落 2](https://www.pcgamingwiki.com/wiki/Titanfall_2#Input)、[毛线小精灵 2](https://www.pcgamingwiki.com/wiki/Unravel_Two#Input) | 未找到能确认这两项原生功能的 PC 版资料。 |
| [王国保卫战](https://www.pcgamingwiki.com/wiki/Kingdom_Rush)、[链在一起](https://www.pcgamingwiki.com/wiki/Chained_Together#Input)、[杀戮尖塔](https://www.pcgamingwiki.com/wiki/Slay_the_Spire#Input)、[杀戮尖塔 2](https://www.pcgamingwiki.com/wiki/Slay_the_Spire_2#Input) | 公开输入资料有限，保留未知。 |

## 其他游戏怎么判断

- **版本会改变结论。** [战神](https://www.pcgamingwiki.com/wiki/God_of_War#Input)的扳机方案依赖外部配置，[诸神黄昏](https://www.playstation.com/en-us/games/god-of-war-ragnarok/pc/)提供原生扳机和触觉。[地平线：零之曙光 重制版](https://store.steampowered.com/app/2561580/?l=english)与 [PC 原版](https://www.pcgamingwiki.com/wiki/Horizon_Zero_Dawn#Input)分开记录。
- **有些游戏只支持一项。** [GTA V 增强版](https://www.rockstargames.com/newswire/article/7551a7k917554a/free-upgrade-for-grand-theft-auto-v-on-pc-now-available)只确认自适应扳机。[乐高地平线大冒险](https://www.pcgamingwiki.com/wiki/Lego_Horizon_Adventures#Input)只确认有线高清触觉。[银河破裂者开发者说明](https://steamcommunity.com/games/780310/announcements/detail/703268342556787360)把高清触觉限定在 PS5，PC 只记扳机。
- **Steam Input 按游戏决定。** [瑞奇与叮当：时空跳转](https://www.pcgamingwiki.com/wiki/Ratchet_%26_Clank:_Rift_Apart#Input)需关闭 Steam Input 才有完整触觉。[怪物猎人：荒野](https://www.pcgamingwiki.com/wiki/Monster_Hunter_Wilds#Input)两项效果都依赖 Steam Input，[无人深空](https://www.pcgamingwiki.com/wiki/No_Man%27s_Sky#Input)的 Steam 版扳机也需要它。
- **支持范围可能很窄。** [最终幻想 VII 重制版 INTERGRADE](https://www.pcgamingwiki.com/wiki/Final_Fantasy_VII_Remake_Intergrade#Input)的扳机只用于摩托车小游戏。[EA SPORTS FC 26](https://www.ea.com/games/ea-sports-fc/fc-26/news/pitch-notes-fc26-pc-deep-dive)蓝牙只有普通震动。

## 能力表的读法和维护

每个键都是十进制 AppID 字符串，每个值包含以下八个字段。

| 字段 | 含义 |
| --- | --- |
| `title`、`aliases` | 中文显示名和英文别名。版本有差异时保留发行年份或版本后缀。 |
| `route` | `native` 至少确认一项原生增强反馈，`forza` 优先使用 Forza 遥测，`generic` 保留通用方案。独立插件可由主程序另行提供。 |
| `exe` | 通过公开的 Windows 启动配置或发行文件清单核对的文件名。多个版本可能共用名称，如两版《地铁：离乡》均用 `MetroExodus.exe`。缺乏可靠的游戏进程名时留空。 |
| `features` | `triggers` 表示 DualSense 自适应阻力，`haptics` 表示 DualSense 高清触觉。空数组表示本表未确认两项原生效果。 |
| `bluetooth` | `true` 表示游戏直连蓝牙可提供至少一项增强反馈，目前均为扳机。`false` 表示所列效果按资料需有线或官方仅支持 USB。`null` 表示缺少明确证据、资料冲突或不适用。该字段不判断手柄能否配对。 |
| `note`、`sources` | 记录版本、连接、设置和生效场景。首条链接供界面展示，其余链接用于补充核对。 |

资料优先采用发行商的 PC 页面、开发商补丁、Steam 正文与官方公告。再核对 PCGamingWiki 各游戏 **Input → PlayStation controllers** 下的 **Adaptive trigger support** 和 **DualSense haptic feedback support** 两行及脚注。可从[扳机索引](https://www.pcgamingwiki.com/wiki/List_of_games_that_support_PlayStation_adaptive_triggers)和[触觉索引](https://www.pcgamingwiki.com/wiki/List_of_games_that_support_Dualsense_haptic_feedback)查找候选游戏。索引也包含依赖外部工具的条目，需要逐页复核。

只有游戏制作的效果才计入，允许游戏通过 Steam Input API 输出专门设计的反馈。排除自定义映射、模组、音频转换、普通震动和 Xbox 扳机震动。PS5 版介绍、手柄兼容标签、图标或蓝牙输入记录均不足以单独证明 PC 版增强反馈。没有公开资料时保留未知。

在仓库根目录运行 `python -B -m pytest -q -p no:cacheprovider tests/test_capabilities.py` 可离线检查数据结构、重复键、名称冲突、链接格式与重点游戏的路由。测试不会访问 Steam、联网或连接控制器。来源内容、链接可用性和更新后的实际效果需要另行核对。
