# 接入游戏事件

仅使用游戏公开的遥测、模组 API 或自有游戏逻辑。游戏插件不必访问手柄。DS4AnyGame 在本机 `127.0.0.1:26761` 接收 UTF-8 JSON，每个 UDP 数据报一个事件，最大 8192 字节。不从外部网卡接收。

## 最小示例

开发时保持“Steam 协作”和“自动识别”，确保已连接手柄。下面是可在 Python 3 运行的测试发送器，运行后会产生一次蓄力和松弦。事件不会替玩家向游戏发送按键。

```python
import json
import socket
import time

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    def send(kind, **values):
        msg = {"game": "demo", "event": kind, **values}
        sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 26761))

    for step in range(21):
        send("bow_draw", weapon="bow", draw=step / 20, aim=1)
        time.sleep(0.04)
    send("bow_release", intensity=0.5, duration_ms=140)
    time.sleep(0.2)
    send("reset")
```

## 事件和单位

| 字段 | 约定 |
| --- | --- |
| game | 游戏标识，非空字符串，最多 80 个字符。不要复用其他插件的标识 |
| event | 见下表。状态与瞬时事件分开发送 |
| weapon | 可选字符串，保留前 40 个字符。可使用 pistol、revolver、rifle、repeater、shotgun、sniper、smg、bow、unarmed 等 |
| draw、aim、intensity | 0 到 1，分别表示蓄力进度、瞄准程度、事件强度 |
| duration_ms | 瞬时事件持续 10 到 1000 毫秒，默认 100 |
| side | left、right 或 both |
| firing、rpm | 是否持续开火及每分钟发射次数，rpm 取值 60 到 1800。持续开火需定期更新 |

| 事件 | 发送时机 |
| --- | --- |
| state | 处于可操作状态时定期发送武器和瞄准信息。无武器可发送空的 state |
| fire、reload、melee | 已确认开火、换弹或挥击时发一次 |
| bow_draw、charge、block | 当前拉弓、蓄力或格挡状态。动作期间持续更新 |
| bow_release、bow_cancel | 实际放箭或取消。取消只释放阻力，不模拟放箭 |
| impact、damage | 碰撞和受伤，独立于射击层 |
| footstep、gallop | 脚步和马蹄，独立于射击和受击层 |
| reset | 进入菜单、失去角色控制、换存档或退出时发送。只清理同一游戏 |
| heartbeat | 仅确认链路，不延长旧扳机或动作 |

持续状态建议每秒发送 10～30 次，连续 1.5 秒未更新时释放。瞬时事件建议只在动作边沿发一次。不同动作层可同时发生。同一层的新动作会替换旧动作。程序按握把、扳机的用户设置缩放输出，不要求插件自己处理蓝牙报告。

## 现有 DSX 插件

`127.0.0.1:6969` 兼容 DSX Legacy UDP 的部分触发器、灯光、阈值与震动指令。索引为 0 或 -1。状态询问不刷新已设的扳机，连续 3 秒没有新的有效效果指令后释放。只支持公开的旧版 UDP 接口。依赖 DSX 专有服务、命名管道或其他版本接口的模组需要单独适配。

支持 [DSX UDP 示例](https://github.com/Paliverse/DSX/blob/main/Mod%20System%20%28DSX%20v3%29/Mod%20System%20%28DSX%20v3.1%2B%29/DSX_UDP_Example/Program.cs)中的 Type 10 短触觉预设与停止指令。启动参数依次为手柄索引、1、波形编号 0～5、频率 20～500 Hz、强度 0～255、时长 1～5000 毫秒。停止参数为手柄索引和 0。此类指令不会刷新独立的扳机超时，也不会打开音箱或麦克风。波形由本程序在手柄执行器端近似，音频路由指令不支持。

[WukongDSX 的发送格式](https://github.com/moltyhero/WukongDSX/blob/main/bridge/Program.cs)采用上述预设。仅验证同格式数据的接收和超时，没有安装或分发该外部模组。选择 Xbox 通用或 Steam 协作即可接收合法本机数据，启用原生后不叠加。

## 诊断

打开[连接诊断](http://127.0.0.1:26760/#system)查看接收数和错误。若多个插件同时向同一端口发送不同游戏标识，以当前有效状态为准。不可把信任边界扩大到局域网，UDP 端口不提供远端身份验证。不要在数据中发送账号、令牌或存档内容。
