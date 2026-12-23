# Assetto Corsa 与 ACC 的只读车辆遥测

`dsany.assettocorsa.AssettoReader` 支持 Windows 上的 Assetto Corsa（Steam 244210，简称 AC）和 Assetto Corsa Competizione（805550，简称 ACC）。**已完成离线测试，尚未用运行中的游戏或实车驾驶数据验证。**

## 接入主循环

每个控制循环持有一个读取器和一个 `ForzaEffects` 实例。以前台游戏识别结果传入整数 Steam ID，`now` 使用单调时钟的秒数。可按 60～90 Hz 调用。

项目现有的 `assetto_loop` 把新样本交给 `accept_vehicle('assetto', sample, now)`，由渲染循环计算反馈并设置来源。当前主循环使用 750 ms 的车辆样本有效期。下面是独立调用示例，示例采用 200 ms 超时。接入已有主循环时无需增加第二个轮询线程。

```python
from time import monotonic
from dsany.assettocorsa import AssettoReader
from dsany.telemetry import Effect, ForzaEffects

reader = AssettoReader()
effects = ForzaEffects()
last_sample = float("-inf")

def tick(game_id: int, road_gain: float):
    global last_sample
    now = monotonic()
    vehicle = reader.poll(game_id, now)
    if vehicle is not None:
        last_sample = now
        return effects.update(vehicle, now, road_gain)
    if reader.error or now - last_sample > 0.2:
        effects.reset()
        return Effect()
    return None

def leave_game():
    global last_sample
    reader.close()
    effects.reset()
    last_sample = float("-inf")
    return Effect()
```

- `poll(game_id: int, now: float) -> dict | None` 只发布新物理包和需要释放反馈的状态变化。`None` 表示本轮无新样本，勿更新上次采样时间。渲染循环可以在有效期内重复渲染上一帧。`active=False` 的字典要立即送入 `update`。
- 切出、切换游戏和退出时调用 `leave_game()`，由主循环应用返回的空效果。`close()` 可重复调用，后续 `poll` 可重新连接。`reader.error` 为错误说明或 `None`，不需要额外重试线程。
- `ForzaEffects` 生成的效果沿用原有的 `source` 标识。界面可以从车辆字典的 `layout` 区分 `AC` 和 `ACC`。

## 读取范围与恢复

两个游戏使用同名的会话内映射。读取器使用 [OpenFileMappingW](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-openfilemappingw) 打开已存在的对象，句柄不可继承。打开和 [MapViewOfFile](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-mapviewoffile) 都只请求 `FILE_MAP_READ`。它仅复制本进程只读视图中的公开字段，不打开游戏进程，不读写游戏进程地址空间，不创建映射，不写入共享页，不安装插件。

下表偏移按字节计算，采用小端、4 字节结构对齐和 Windows 2 字节 `wchar_t`。长度为本适配器需要的前缀，游戏实际结构可更长。

| 映射 | 映射长度 | 关键偏移 |
| --- | ---: | --- |
| `Local\acpmf_graphics` | 8 | `status` 在 4。0 关闭、1 回放、2 实时、3 暂停。只有 2 允许车辆反馈 |
| `Local\acpmf_static` | AC 436，ACC 416 | `smVersion` 0、`acVersion` 30、`carModel` 68、`maxRpm` 412。仅 AC 取 420 开始的四轮最大行程。跳过玩家名字等字段 |
| `Local\acpmf_physics` | 公共部分 420，ACC 扩展 788 | 包序号 0、油门 4、制动 8、挡位 16、转速 20、转向 24、车速 28、垂直 G 48、车轮滑移 56、悬架 184、离合 364、AI 控制 416。ACC 扩展的滑移率 640、侧偏角 656、路肩振动 784 |

Steam ID 决定读取分支。静态页的共享内存版本达到 1.8 时按 ACC 扩展处理，版本缺失时参考游戏版本，旧版或无法确认版本的 ACC 使用公共部分。请求 AC 却读到 1.8 及以上的共享内存版本，或请求 ACC 却读到 AC 1.16 的游戏版本时，拒绝发布并重试。版本检查只能排除明显冲突。两个游戏同时运行时，同名对象无法证明所属进程。

物理页连续两次复制一致才接受，每轮最多尝试两组。再检查画面状态与选用的静态字段，降低换车或暂停期间读到混合数据的概率。三页之间没有原子快照保证。按物理 `packetId` 去重，允许计数器回绕。全零页、重复包、连续变化的快照都不触发新效果。关闭、回放、暂停一经确认，即使物理包冻结也会发布一次静默样本。AI 接管时同样静默。仅凭低速、进站或静止无法判定菜单。

打开、映射、复制或解析失败时清理已取得的资源，约 0.5 秒后再试。实时包连续 1 秒无进展会释放旧映射并等待更新，重连时不重放同一包。暂停状态会定期释放旧视图，下一轮即可重开。收尾逐页调用 [UnmapViewOfFile](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-unmapviewoffile) 和 [CloseHandle](https://learn.microsoft.com/en-us/windows/win32/api/handleapi/nf-handleapi-closehandle)。拒绝访问时报告错误，不请求提权。

## 与 Forza 字段的对应

输出键集合对齐 `dsany.telemetry.parse_forza`。轮序统一为左前、右前、左后、右后。下列估算用于匹配现有反馈阈值，仍需实车校准。

| 输出 | 对应关系与限制 |
| --- | --- |
| `timestamp`、`bytes`、`car` | 单调秒数转 32 位毫秒。`bytes` 表示选用的物理前缀长度，仅有状态时为 8。用车型与游戏 ID 生成稳定整数，用于换车时重置历史 |
| `speed`、`rpm`、`max_rpm`、`idle_rpm` | 车速直接使用 km/h，转速使用 rpm。静态最高转速不可信时暂用 9000，缺少怠速数据时填 0 |
| `gear`、踏板、`steer` | 原始 0 倒挡、1 空挡、2 一挡，映射为 0、11、1，后续前进挡减一。油门、制动、离合限制到 0～1，转向限制到 −1～1。AC 缺少每辆车的转向锁角，离合方向也待实测 |
| `accel_y`、`suspension` | 垂直 G 乘 9.80665 得 m/s²，ACC 坐标系与 Forza 的车体坐标可能存在差异。AC 优先按各轮最大行程归一化。ACC 未提供该上限，或 AC 上限无效时，以 0.15 m 为参考。ACC 至少两轮行程绝对值超过 1 时暂按毫米换算。输出限制在 0～1 |
| `slip`、`slip_angle`、`combined_slip` | 公共部分用 `wheelSlip` 绝对值近似滑移与综合滑移，侧偏角填零。ACC 扩展按 `abs(slipRatio) / 0.15` 和 `abs(slipAngle) / 0.14` 估算相对抓地阈值，限制到 0～3。官方格式未给出逐轮峰值抓地曲线 |
| `surface`、`strip`、`water` | ACC 的 `kerbVibration` 只有全车标量，取绝对值并限制到 0～1，作为四轮共同路面强度。无法定位单个车轮压路肩，`strip` 均为假。没有逐轮水深，`water` 均为零 |
| `drivetrain`、`torque`、`handbrake`、碰撞字段 | 驱动形式未知，取 2 让当前算法检查四轮，不据此判断车辆为四驱。缺少实时扭矩、手刹及 Forza 撞碎障碍物数据，使用零或假。未将峰值扭矩、累计损伤或 AC 的 ABS/TC 设定值作为实时事件 |

## 判断依据

- Kunos 在 [AC 更新公告](https://store.steampowered.com/news/posts/?appids=244210&enddate=1406191308) 和 [ACC 更新公告](https://store.steampowered.com/news/posts/?appids=805550&enddate=1576605193&feed=steam_community_announcements) 中分别指向 [AC 共享内存参考](https://www.assettocorsa.net/forum/index.php?threads/shared-memory-reference.3352/) 和 [ACC 共享内存文档](https://www.assettocorsa.net/forum/index.php?threads/acc-shared-memory-documentation.59965/)。论坛旧链接可能跳转到首页或需要登录。
- AC 的页名、字段次序、挡位与状态对照 [AC Japan 的结构表](https://labs.assettocorsa.jp/documents/reference/shared_memory)。ACC 依照 [Kunos 共享内存规范 v1.8.12 的公开镜像](https://github.com/rrennoir/PyAccSharedMemory/blob/main/ACCSharedMemoryDocumentationV1.8.12.pdf) 第 1～4、7、10～11 页，并与[独立读取器的布局](https://github.com/rrennoir/PyAccSharedMemory/blob/main/src/pyaccsharedmemory.py)交叉核对。规范将 ACC 的 `suspensionMaxTravel`、`currentMaxRpm` 和 `maxTorque` 标为未使用。
- 目标单位和归一化依据 [Forza Motorsport Data Out](https://support.forza.net/hc/en-us/articles/21742934024211-Forza-Motorsport-Data-Out-Documentation)。挡位编码和两款游戏的版本识别参考 [PadForge 的遥测说明](https://padforge.org/docs/reference/game-telemetry-internals/)。ACC 行程单位存在资料差异，[另一份实现说明](https://docs.rs/crate/acc_shared_memory_rs/latest/source/PHYSICS_MAP.md)使用毫米，因此保留上表的量级判断。

## 离线验证

```powershell
& .venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider tests/test_assettocorsa.py
```

测试使用字节数组及模拟 Win32 接口，覆盖布局、单位、状态变化、坏值、读取竞争、计数器回绕、失效重连、分阶段失败和资源释放。用真实 `ForzaEffects.update` 计算效果对象，不调用设备输出。两款游戏各模拟 10,000 帧、时间步长为 1/90 秒，本机轮询中位耗时均约 20 微秒。此数字包含模拟读取和 Python 解析，不包含真实游戏、Windows 映射建立或设备输出。
