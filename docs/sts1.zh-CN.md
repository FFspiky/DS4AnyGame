# 杀戮尖塔一代 · 单人战斗事件

适用 [Steam 646570《Slay the Spire》](https://store.steampowered.com/app/646570/Slay_the_Spire/)。成品 [DS4AnyGame.StS1.jar](../adapters/sts1/DS4AnyGame.StS1.jar) 由本项目两个 Java 类和一份模组描述组成，只观察战斗，不发送游戏输入或修改数值。二代不使用这个 JAR。

## 安装与移除

1. 退出游戏。在 Steam 创意工坊自行订阅 [ModTheSpire](https://steamcommunity.com/sharedfiles/filedetails/?id=1605060445) 和 [BaseMod](https://steamcommunity.com/sharedfiles/filedetails/?id=1605833019)，等待 Steam 下载完成。无需安装 StSLib，也无需把工坊文件复制到游戏目录。
2. 在 Steam 中浏览游戏本地文件，在含 `desktop-1.0.jar` 的根目录下创建或打开 `mods`，仅复制 `DS4AnyGame.StS1.jar`。路径规则见 [ModTheSpire 的说明](https://github.com/kiooeht/ModTheSpire#readme)与[本地模组发现逻辑](https://github.com/kiooeht/ModTheSpire/blob/master/src/main/java/com/evacipated/cardcrawl/modthespire/Loader.java#L706-L710)。
3. 从 Steam 选择 **With Mods**，在加载器里只勾选 **BaseMod** 和 **DS4AnyGame - Slay the Spire**，再开始单人战斗。控制台使用自动方案或游戏插件方案。普通启动不会加载本插件。
4. 停用时取消勾选本插件即可。彻底移除时先退出游戏，只删除 `mods/DS4AnyGame.StS1.jar`，保留其他文件和工坊订阅。

只接受 BaseMod、本插件及加载器自身的 ID。启用其他模组、无法确认模组列表、每日挑战时均不输出战斗反馈。这样可以排除引入联网玩法的组合，代价是其他纯单人模组也不能同时启用。游戏和加载器本身的联网设置不由插件控制。

## 接收和集成

- 控制台可按 App ID `646570`、适配器 `sts1`、路由 `plugin`、方案 `mods` 接入。用游戏根目录下的 `mods/DS4AnyGame.StS1.jar` 判断文件存在，启用情况仍需以实际事件确认。安装器只需管理这个文件。
- [Steam Windows 启动配置](https://steamdb.info/app/646570/config/)中的模组入口是 `jre/bin/javaw.exe` 加 `-jar mts-launcher.jar`。识别时结合 Steam App ID 或游戏安装目录，避免只按通用的 `javaw.exe` 文件名匹配。启用游戏来源隔离时，当前适配器标识须为 `sts1`。
- 使用[既有事件协议](game-events.md)，固定发往本机 IPv4 `127.0.0.1:26761`。每个数据报只有一条 UTF-8 JSON，`game` 固定为 `sts1`。按 `game`、`event` 和 `weapon` 联合分派，尤其要区分四种 `impact`。不传牌名、种子、精确生命值、玩家信息或存档内容。

| 观察到的状态 | event | weapon | side | 毫秒 |
| --- | --- | --- | --- | ---: |
| 使用攻击牌 | melee | card_attack | right | 110 |
| 使用技能牌 | impact | card_skill | right | 54 |
| 使用能力牌 | impact | card_power | both | 105 |
| 玩家回合开始 | impact | turn_player | left | 65 |
| 玩家格挡净增加 | block | block_gain | left | 140 |
| 玩家生命净减少 | damage | hp_loss | both | 145 |
| 战斗结束且确认敌方已败 | impact | victory | both | 210 |

`state` 和 `reset` 不带 `weapon`。两代共用的卡牌接收端按标签分别处理出牌、回合、格挡和受伤，使用短握把脉冲，保持扳机自由。获得格挡后约 140 毫秒再发空 `state`，只清理格挡，不打断同帧受伤。界面遮挡、换人、换房、死亡、放弃或重开时清理旧反馈。胜利脉冲在清理后发送，依靠时长自行结束。没有常驻震动或心跳。UDP 为尽力传递，游戏突然停止更新或丢包时依赖接收端的超时释放。

## 观察依据与限制

通过 [ModTheSpire 元数据](https://github.com/kiooeht/ModTheSpire/wiki/ModInfo)声明 BaseMod 依赖，用 [SpireInitializer](https://github.com/kiooeht/ModTheSpire/blob/master/src/main/java/com/evacipated/cardcrawl/modthespire/Loader.java#L499-L501) 注册一次。只实现 [BaseMod 公开订阅](https://github.com/daviscook477/BaseMod/wiki/Hooks)，注册分派可查 [BaseMod.subscribe](https://github.com/daviscook477/BaseMod/blob/master/mod/src/main/java/basemod/BaseMod.java#L2891-L2944)。本项目没有补丁或返回战斗数值的回调。

- [OnStartBattle](https://github.com/daviscook477/BaseMod/blob/master/mod/src/main/java/basemod/patches/com/megacrit/cardcrawl/rooms/AbstractRoom/StartBattleHook.java) 绑定当前房间和角色。OnCardUse 表示实牌已使用，可能包含自动打出，不保证命中。只区分攻击、技能、能力三类。OnPlayerTurnStart 标记玩家回合起点。
- BaseMod 的 OnPlayerDamaged 在格挡结算前触发，OnPlayerLoseBlock 也用于回合清除。插件通过 PostUpdate 只读比较同一场战斗相邻更新的 `currentHealth` 和 `currentBlock`。生命净减少也包含自损，不能判定攻击来源。**不发 `blocked`**，也不把打出防御牌当成已获得格挡。画面恢复后重新取基准。同一帧内抵消的变化、致死结算和极短间隔的多段动作可能合并或省略。
- [PostBattle](https://github.com/daviscook477/BaseMod/blob/master/mod/src/main/java/basemod/patches/com/megacrit/cardcrawl/rooms/AbstractRoom/EndBattleHook.java) 还需同房间、角色存活、无逃跑且敌方判定基本死亡，才发 `victory`。PostDeath 和 StartGame 只清理状态。战斗外没有事件。

## 源码、构建与验证

[监听器](../adapters/sts1/Sts1Mod.java)、[非阻塞发送器](../adapters/sts1/Loopback.java)、[元数据](../adapters/sts1/ModTheSpire.json)、[构建脚本](https://github.com/FFspiky/DS4AnyGame/blob/main/scripts/build-sts1.py)和[专用测试](https://github.com/FFspiky/DS4AnyGame/blob/main/tests/test_sts1.py)均在本项目内。使用 JDK 8 或支持 `--release 8` 的新版 JDK。Windows 可从现有 Steam 库定位三份只读引用，其他布局可传入 `--jdk`、`--game` 和 `--workshop`，分别指向 JDK 根目录、游戏根目录及工坊的 `content/646570` 目录。

```powershell
.\.venv\Scripts\python.exe -B scripts/build-sts1.py
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/test_sts1.py
```

已用 Steam 本体、ModTheSpire 3.30.3 和 BaseMod 5.56.0 编译 Java 8 字节码。构建关闭注解处理，按白名单打包，不复制任何第三方类。离线回放使用成品监听类、手写的最小公开接口替身和内存接收器，覆盖触发、去重、格挡释放、受伤、菜单、胜利及错误上下文。无 JDK 时只运行静态检查。尚未实机验证加载器启用、游戏内时序、UDP 传输及手柄手感。
