# 《泰坦陨落 2》战役脚本的离线检查

这两组测试都面向开发者，使用便携版无需安装测试工具。测试程序不启动游戏、不访问游戏目录、不连接手柄。请从仓库根目录执行命令。

## 直接检查原始脚本

使用 Rust 和 [sqparse 0.3.0](https://docs.rs/sqparse/0.3.0/sqparse/)，按 Respawn Squirrel 方言解析[战役脚本](../../adapters/titanfall2/DS4AnyGame.Campaign/mod/scripts/vscripts/ds4ag_tf2_campaign.nut)。第二项检查故意截断脚本，确认解析器能拒绝错误。

```powershell
cargo test --locked --manifest-path scripts/check-titanfall2/Cargo.toml
```

## 从模拟的游戏状态检查到反馈输出

先按[开发环境指南](../../docs/development.zh-CN.md)准备 Python 依赖。使用可信的标准 [Squirrel 3.2](https://github.com/albertodemichelis/squirrel/tree/f92bc298784ceea459b12e2de33bdff672bfeb83) 命令行解释器，把下方示例路径换成本机解释器的绝对路径。测试只使用显式指定的程序，避免误用系统环境里其他名为 `sq` 的软件。若没有设置该变量，pytest 会跳过这组测试。

```powershell
$env:DS4AG_TEST_SQUIRREL = 'C:\Tools\Squirrel32\sq.exe'
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -rs -W error scripts/check-titanfall2/test_logic.py
```

1. [测试程序](test_logic.py)读取原始脚本，只在临时副本中转换类型声明、线程入口和数组查询。[结构体按引用传递](https://docs.northstar.tf/Modding/squirrel/types/structs/)，测试中为每个实例建立独立表，保留字段默认值。
2. [模拟对象](mock-campaign.nut)按帧提供时间、铁驭、武器和泰坦状态。脚本照常调用自己的采样、动作比较、限频与快照编码函数。模拟的 `NSSaveFile` 把结果发给测试进程。
3. 测试在独立临时目录中依次写入两个文件，调用项目的[双槽读取器](../../dsany/titanfall2.py)和[反馈引擎](../../dsany/game_signals.py)。逐项检查事件、扳机指令、握把强度和断流复位。模拟输出不会发送到手柄。

| 检查场景 | 验收条件 |
| --- | --- |
| 13 张原版单人地图、合作与多人场景 | 单人基线不误触发，多人或非目标地图不产生快照 |
| 射击、换弹、换枪、近战 | 计数增量与耗弹量必须匹配。同型号换枪清空旧计数，下一枪仍可识别 |
| 轻武器、步枪、重武器、泰坦武器 | 持枪阻力有区别。瞄准时 L2 加重，射击时 R2 回弹，换弹时卸力 |
| 滑墙、隐身、登机与离机 | 只有连续有效状态才报告切换。忽略不属于当前玩家的泰坦 |
| 护盾、濒毁、自身受伤 | 分开验证护盾损失、破盾和濒毁，失血与近战可以同时触发 |
| 暂停、过场、失控与写入失败 | 失控只复位一次，恢复后不补发旧动作，写入被拒时停止 |
| 30、60、120、144、240 FPS | 每轮 6 秒，以 200 毫秒间隔模拟 28 次有效射击。五轮各接收 28 次。更密集的多次射击可合并为一次反馈 |

**本次结果**　两项语法测试和 66 项模拟联测通过。模拟器没有执行 [Northstar 使用的 Respawn 虚拟机](https://docs.northstar.tf/Modding/squirrel/)。游戏内编译、实际武器计数、参数类型、异步保存时序和真实手感仍需在允许的离线单人战役中确认。详见[安装与验证范围](../../docs/titanfall2.zh-CN.md)。
