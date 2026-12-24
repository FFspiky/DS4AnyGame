# 每款游戏的震动曲线

在游戏库选中游戏，查看「本游戏的方案」。有原生桥接、车辆遥测或游戏事件时，优先使用对应数据。走 Xbox 通用方案且手感为自动时，下表的曲线会对游戏实际发出的两路马达指令分别整形。其他游戏使用基础动态反馈。

| 曲线 | 游戏 | 作用 |
| --- | --- | --- |
| 刀锋 | [只狼](https://www.fromsoftware.jp/manual/sekiroshadowsdietwice/win/operation.html) | 按住 L1 时让已有冲击更短、更清脆。左右扳机自由，不推断弹反成功 |
| 重击 | [艾尔登法环](https://www.fromsoftware.jp/manual/eldenring/win/operation.html) | 保留左握把低频重量。默认叠加[联机手感增强](eldenring.zh-CN.md)，关闭增强后只在 R2 按住且震动突增时回弹 |
| 棍势 | [黑神话：悟空](https://primagames.com/tips/black-myth-wukong-complete-controls-for-pc-controller) | 左侧偏重，右侧快速衰减。保留 R2 的法术组合键手感 |
| 快速射击 | [泰坦陨落 2](https://eaassets-a.akamaihd.net/eahelp/manuals/titanfall-2-pc-uk.pdf#page=3)、[雨中冒险 2](ror2.zh-CN.md) | 按住 R2 时跟随震动上升沿短促回弹，L2 不跟着抖 |
| 稳枪 | [生化危机 4 重制版](re4.zh-CN.md)、[荒野大镖客 2](rdr2.zh-CN.md) | 同时扣下 L2 和 R2 时响应马达冲击。专用插件能进一步区分武器和弹药或弓弦状态 |
| 双人冒险 | [双人成行](https://www.ea.com/able/resources/it-takes-two/ps5/game)、[双影奇境](https://www.ea.com/games/split-fiction/split-fiction/accessibility) | 保留跳跃和碰撞等短震。扳机轻弹只发生在正在按压的一侧 |
| 绳结 | [毛线小精灵 2](https://eaassets-a.akamaihd.net/eahelp/manuals/unravel-two-ps4-uk.pdf#page=2) | 配合默认收线和抛线操作，震动突增时给扣住的扳机短暂张力 |
| 落地 | 链在一起 | 保留低频起点，快速减轻尾震。不会根据跳跃键虚构落地 |
| 短刃 | [空洞骑士](hollowknight.zh-CN.md) | 突出短震，扳机不施加阻力。使用插件后可区分挥击和命中 |
| 轻触 | 女神异闻录 5 皇家版、王国保卫战、[杀戮尖塔](sts1.zh-CN.md)、[杀戮尖塔 2](sts2.zh-CN.md) | 降低长时间震动强度。卡牌插件另外提供出牌、格挡和掉血事件 |

## 调整方法

- 这些曲线依据常见按键布局设计。改过键位或不喜欢扳机联动时，可以在单款游戏里改成「自由扳机」或「双马达直映」。手动选择优先，不改变其他游戏。
- 控制台不会仅凭长按、轻触和按键组合宣称命中、击杀或蓄力成功。连续重复同一个马达值不会反复触发回弹。退出游戏、关闭输出或更换方案会清除历史状态。
- Xbox 通用反馈需要游戏接受虚拟 Xbox 手柄并向它发震动。只有键鼠输入、未启用震动、游戏没有此功能或接管了另一支手柄时，可能没有信号。没有确认每款游戏都支持震动。
- 《黑神话：悟空》等已有本地适配器的环境，可用[DSX Legacy UDP](game-events.md)发短触觉指令。不会自动下载、启动或安装外部模组。收到的是波形、频率、强度、时长，控制台不将这些数字反推为具体招式。

这些方案已经过合成信号回放。实际游戏验证范围见[验证记录](validation.zh-CN.md)。
