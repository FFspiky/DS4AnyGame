# Windows 本机游戏发现

调用 `dsany.discovery.discover()` 可重新读取本机安装信息，返回 `list[dict]`。使用 Python 3.13 标准库即可。模块不启动游戏、商店或控制器，不访问网络，不写注册表，也不保存安装记录。

```python
from dsany.discovery import discover

for game in discover():
    root = game["path"]
    candidates = [root / relative for relative in game["executables"]]
```

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| store | str | steam、epic、gog 或 xbox |
| id | str | Steam AppID、Epic AppName（缺失时用 CatalogItemId）、GOG 游戏 ID、Xbox StoreId（缺失时用包标识 Identity.Name） |
| name | str | 清单或注册表中的原名。Xbox 名称为空或指向 ms-resource 时用目录名 |
| path | pathlib.Path | 实际安装目录的本机绝对路径。Xbox 配置在 Content 里时以 Content 为根 |
| executables | list[str] | 已核实存在的候选程序，相对路径统一用 / 分隔，例如 bin/x64/Game.exe |

同商店同 ID 或同一安装目录只保留第一条有效记录。来源依次为 Steam、Epic、GOG、Xbox，结果按商店和字符串 ID 排序。每次调用独立读取，建议在启动和游戏库刷新时调用。进程匹配时应同时核对安装路径，多个游戏可能共用同一程序名。

## 发现范围

| 平台 | 读取范围与条件 |
| --- | --- |
| Steam | 从注册表和 Program Files 定位客户端。合并默认库及 steamapps、config 下两份 libraryfolders.vdf，兼容数字键直接指向路径和带 path 的分组。逐库读取 appmanifest_*.acf，校验文件名、AppID、安装状态和 common 下的单级安装目录。保留已安装待更新的游戏，排除 Steamworks 共享组件、运行库、SteamVR、Wallpaper Engine 等已知工具。 |
| Epic | 读取 %ProgramData%/Epic/EpicGamesLauncher/Data/Manifests 下的 .item，排除已标记的未完成安装、DLC、非应用和引擎。优先验证 LaunchExecutable。 |
| GOG | 只读 HKLM 和 HKCU 下 Software/GOG.com/Games 的 32 位与 64 位注册表视图。按游戏 ID、gameName、path 和 exe、exeFile 核对，跳过依赖主游戏的条目。 |
| Xbox | 读取固定磁盘上的 XboxGames 和 .GamingRoot 指定的相对目录。只检查直接子目录及其 Content 下的 MicrosoftGame.config 或 AppxManifest.xml。必须具备商店 ID 或包标识。 |

只接受本地固定磁盘。拒绝 UNC、父目录跳转、重解析点以及系统目录和常见的上级容器。读不到的条目会单独跳过。不会扫描 WindowsApps、遍历整盘、读取账号配置或执行清单内的命令。

每份文本清单最多 1 MiB。单个清单目录最多检查 8192 项，Xbox 每个库最多检查 1024 项。每个游戏检查根目录和常用启动目录，包括 bin/x64、Game、Steam、项目名/Binaries/Win64。最多枚举 24 个目录，每个最多 1024 项，目录深度最多 3 层。商店明确提供的程序路径可单独验证，最多 12 个路径分量。已验证的商店程序优先，其次优先保留 Shipping 程序及较大的文件，每个根目录最多返回 16 条。

## 验证方式

扫描器使用多库 Steam 清单做过实机检查，单独排除 Steamworks 共享组件和工具类应用。Epic、GOG 和 Xbox 的解析使用模拟清单和注册表测试。扫描仅识别安装记录，不会根据一条清单判定原生触觉支持。

## 局限与测试

仅凭安装信息无法确定进程是否正在运行。未登记的便携版、受保护的商店包、联接目录、仅含启动器的安装和程序藏在非常规目录中的游戏可能漏检。工具过滤和候选程序排序使用启发规则，仍可能保留辅助程序。任何返回项都不能单独证明手柄功能或游戏兼容性。

在项目根目录运行以下独立测试。测试只使用临时文件和模拟注册表。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_discovery.py
```

## 自动匹配和自定义路径

后台约每 90 秒复查一次安装记录，也可在游戏库手动重新扫描。列表没有变化时保留当前浏览位置。检测游戏时优先使用前台进程的完整安装路径，其次参考 Steam 当前 AppID 和仍在运行的上一个游戏。只用有限查询权限读取进程映像路径，不读取游戏进程的内存。游戏退出的短暂空档会延后约两秒处理，避免切换窗口时重复创建虚拟设备。

未进入启动器清单的游戏可通过“添加游戏”粘贴本机 EXE 完整路径，记录保存在程序旁的 `runtime/local-games.json`。手动项只匹配指定路径和程序名，支持同一目录的不同 EXE。移除条目不会删除任何程序或存档。手动路径不会被用作启动命令。卸载、移动或重命名程序后，失效条目会在下次扫描时隐藏。

原生能力资料、专用遥测或插件、逐游戏覆盖是不同层次的判定。具有专用车辆协议的 F1 23～25 优先选用赛车遥测，仍能通过每款游戏的设置改为原生桥接。玩家的手动方案和通用手感选项单独保存在 `runtime/routing.json`。
