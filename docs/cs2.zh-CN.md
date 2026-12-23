# 反恐精英 2 的本机游戏状态反馈

使用游戏的 Game State Integration（GSI）接收本地玩家的武器、弹匣和生命值变化。控制台对不同枪械使用不同的阻力和后坐力。游戏操作需要另行在 Steam 输入中设置键鼠映射。

## 启用与移除

1. 完全退出 CS2。用默认端口 `26760` 启动 DS4AnyGame。
2. 打开“游戏库 → 反恐精英 2 → 启用游戏状态”。会在游戏的 `game/csgo/cfg` 目录新建一份 `gamestate_integration_ds4anygame.cfg`，保留其他配置。同名文件不匹配时停止操作。
3. 重新启动游戏，保持自动匹配。在个人练习中尝试短点射、换弹和切换武器，游戏库会显示弹匣余量和射击计数。
4. 无需此功能时退出游戏，在同一位置选择“移除游戏状态配置”。移除前会核对内容并备份至本机 `runtime/backups`。

## 信号如何转化成手感

| 信号 | 反馈方式 |
| --- | --- |
| 手枪、冲锋枪、步枪、机枪、狙击枪或霰弹枪有弹药 | 根据类别给 R2 设置击发点 |
| 连续两帧中同一武器弹药减少 | 短促的扳机与右握把后坐力。合并上报多发时加重一次冲击，计数按减少量累加 |
| 装填开始 | 放松扳机并给出机械动作反馈。装填期间不把弹药变化当成射击 |
| 生命值下降 | 独立的受击反馈，可以与同一帧的射击叠加 |
| 旁观、菜单、阵亡、切枪或断流 | 清除旧武器状态。恢复时第一帧只建立基准。信号超过 1.5 秒未更新即失效 |

游戏的状态推送有延迟，也可能在一帧内合并多个动作。弹匣减少是一种推断。同型号武器互换或特殊游戏模式可能导致误判。空仓扣扳机、刀击和未上报的动作无法由弹匣推断。

## 隐私与排错

游戏向 `http://127.0.0.1:26760/integration/cs2` 发送 HTTP POST。配置仅订阅 `provider`、`player_id`、`player_state` 和 `player_weapons`。不订阅他人信息、位置、地图或比赛历史。本程序在解析当前帧时比较客户端与所控玩家的标识，以排除旁观，随后丢弃身份字段。程序只在识别到正在运行的 CS2、当前用户匹配、本机配置密钥正确时处理反馈。未启用配置时使用普通方案。

请勿公开 GSI 配置、备份和原始游戏数据。如果更改了配置文件，先备份后手动移走，再从控制台启用以重新生成密钥。如更换控制台端口，请先移除此配置，恢复默认端口后重新启用。其他本机程序也可能占用端口，仅在可信的 Windows 账户和控制台环境使用。

## 依据和验证范围

配置格式参见 [Valve GSI 说明](https://developer.valvesoftware.com/wiki/Counter-Strike:_Global_Offensive_Game_State_Integration)和[配置示例](https://github.com/JoshuaJKrueger/cs2_gsi/blob/master/gamestate_integration_example.cfg)。CS2 的[安装目录及订阅项](https://github.com/antonpup/CounterStrike2GSI/blob/master/CounterStrike2GSI/CS2GSIFile.cs)、[武器状态](https://github.com/antonpup/CounterStrike2GSI/blob/master/CounterStrike2GSI/Nodes/PlayerProvider/Weapon.cs)和[玩家字段](https://github.com/antonpup/CounterStrike2GSI/blob/master/CounterStrike2GSI/Nodes/Player.cs)另有社区实现可参考。

`tests/test_cs2.py` 使用合成帧检查安装、移除、身份匹配、HTTP 接收、连续射击、重复帧、旁观和超时。目前没有实际对局验收。
