# 从源码运行与构建

主程序面向 Windows x64。推荐使用 Python 3.13、uv、带 npm 的 Node.js 和 Windows PowerShell 7。Windows 自带的 .NET Framework 4.x x64 编译器用于构建一次授权服务。完整的插件回放测试还使用 Visual Studio Build Tools 中的 Roslyn 与 C++ 工具链。

## 准备环境

在项目根目录打开普通权限 PowerShell。设置环境变量以阻止 Python 游戏手柄依赖在安装时自动启动第三方驱动安装器。

```powershell
$env:VGAMEPAD_SKIP_VIGEMBUS_INSTALL = 'true'
uv venv --python 3.13
uv pip install -r requirements-lock.txt
npm.cmd ci --no-audit --no-fund
npm.cmd run build
.\.venv\Scripts\python.exe scripts/build-bridge.py
```

构建脚本生成 `ui/`、应用图标、原生管理服务、内嵌服务的安装器与 `dsany/_setup_hash.py`。安装器只有在用户明确确认后才运行。生成文件不需要提交到 Git。Windows 程序默认使用 WebGL 展示模型，缺少 WebGL 时使用仓库自带的备用图。

## 运行

```powershell
.\.venv\Scripts\python.exe launch.py
```

默认地址为 [127.0.0.1:26760](http://127.0.0.1:26760/)。`--no-browser` 静默启动。重复运行默认复用已有的控制台。只有在确认游戏已关闭时才使用 `--restart` 请求旧实例释放硬件并退出。

只预览界面时运行 `python scripts/preview.py`。这个进程使用端口 26763，不启动手柄读写或遥测监听。附加 `--examples` 可预览仅含示例条目的游戏库，不读取实际的商店清单或封面。浏览器访问 `/cover`，视口设为 1680 × 600，等待三维模型就绪即可复现项目横幅。

## 测试

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -W error
.\.venv\Scripts\python.exe scripts/build-bridge.py --test-only
```

原生服务测试使用本机专用测试管道和模拟手柄，不注册 Windows 服务，不操作正在运行的 vDS。部分适配器测试在临时目录编译 Windows 代码。无硬件测试不会尝试申请管理员权限。

以下验收命令只在 **实际连接手柄、退出游戏、输出开启、Steam 协作、自动匹配开启、关闭音频增强** 时按需单独运行。把手柄放在桌面，硬件测试会暂时驱动扳机和握把。切换脚本现场编译一个只等待标准输入的测试进程，注册临时游戏，清理时移除该条目。带 `--native` 的命令需要完成一次授权，并会真实切换蓝牙与虚拟 USB。加上 `--separate-games` 将在每次选择方案前编译不同的临时程序，只让进程检测触发切换和退出恢复。

```powershell
.\.venv\Scripts\python.exe scripts/verify-title-demos.py
.\.venv\Scripts\python.exe scripts/verify-hardware.py
.\.venv\Scripts\python.exe scripts/verify-routing.py
.\.venv\Scripts\python.exe scripts/verify-routing.py --separate-games
.\.venv\Scripts\python.exe scripts/verify-routing.py --native
.\.venv\Scripts\python.exe scripts/verify-routing.py --native --separate-games
```

安装 Playwright CLI 后，可在运行 `scripts/preview.py --examples` 时检查窄屏、筛选、开关、对话框和离线插画。脚本使用端口 26763，检查示例标识后才会操作，不会与真实手柄交互。

```powershell
playwright-cli -s=preview open http://127.0.0.1:26763/
playwright-cli -s=preview run-code --filename=scripts/test-dashboard.js
playwright-cli -s=preview run-code --filename=scripts/test-signals.js
playwright-cli -s=preview run-code --filename=scripts/test-fh6.js
playwright-cli -s=preview run-code --filename=scripts/test-native-view.js
playwright-cli -s=preview close
```

可选的开发检查使用 Rust 和 [sqparse 0.3.0](https://docs.rs/sqparse/0.3.0/sqparse/)。在仓库根目录执行 `cargo test --locked --manifest-path scripts/check-titanfall2/Cargo.toml`，读取战役脚本并检查 Respawn Squirrel 语法及截断样本。此检查不会调用游戏虚拟机，便携版也不需要 Rust。

可通过[离线核对脚本](https://github.com/FFspiky/DS4AnyGame/blob/main/scripts/verify-sekiro-log.py)检查已有的本机 `fights` CSV 或单个 gzip 压缩记录。脚本只输出计数，不连接手柄或游戏。示例命令为 `.\.venv\Scripts\python.exe scripts/verify-sekiro-log.py <本机记录路径>`。历史样本缺失 Unix 时间戳时可显式使用 `--relative` 按相对时间核对。该选项只用于离线分析。正式接收始终要求双时钟，不接受旧记录回灌。

完整回放还需 JDK 8（或支持 `--release 8` 的较新 JDK）和 Python 测试依赖 `lupa==2.9`。不需要在用户电脑安装这两项。可用 `uv pip install --target build/test-support lupa==2.9` 单独准备，再在运行测试的 PowerShell 进程中设置 `$env:PYTHONPATH=(Resolve-Path build/test-support).Path` 与 `JAVA_HOME`。缺少这些依赖时查看 `pytest -rs` 列出的跳过项。

## 打包

```powershell
.\scripts\build.ps1
```

构建程序先检查 UI 和本机服务，使用 PyInstaller 生成独立目录，校验资源、插件与授权安装器，最后写出 `dist/DS4AnyGame-<版本>-win64.zip` 和 SHA-256 校验文件。正式替换本地程序前，旧目录会移入 `runtime/backups/`。仅需暂存副本时可传入 `-StageOnly`。验证 ZIP 之前不要运行暂存副本。

已附项目自己的插件及对应源文件。重新编译时参阅 [RDR2](rdr2.zh-CN.md)、[Hollow Knight](hollowknight.zh-CN.md)、[雨中冒险 2](ror2.zh-CN.md)、[杀戮尖塔](sts1.zh-CN.md)和[杀戮尖塔 2](sts2.zh-CN.md)。分发包不含游戏文件、第三方 SDK、驱动或模组加载器。

## 每个版本都同步到 GitHub

每次发布新版本，更新[公开仓库](https://github.com/FFspiky/DS4AnyGame)和 [GitHub Releases](https://github.com/FFspiky/DS4AnyGame/releases)。以下步骤适用于小版本和修复版本。

1. 统一程序、控制台、Windows 文件属性和项目清单的版本号，更新中英文首页的下载链接、使用说明和验证记录。
2. 测试并打包。检查源码和 ZIP 均不包含本机设置、用户路径、设备标识、凭据或游戏文件。单独说明模拟回放、实体手柄和实际游戏的验证范围。
3. 推送对应源码，以同一提交创建 `v<版本>` 标签和发行版。发布说明附升级步骤、主要变化、已知限制和 SHA-256。上传 `DS4AnyGame-<版本>-win64.zip` 及对应的 `.zip.sha256`。
4. 核对标签提交、附件、校验值和首页链接，再从未登录的浏览器或客户端重新下载。确认文件完整且与本机发布包一致。保留旧版，方便回退。

## 代码地图

| 入口 | 负责内容 |
| --- | --- |
| `launch.py`、`dsany/server.py` | 本机单实例、控制台与请求校验 |
| `dsany/discovery.py`、`library.py`、`running.py`、`routing.py` | 发现已安装游戏、辨认进程、切换及恢复输入 |
| `dsany/engine.py`、`device.py`、`protocol.py` | 反馈合成、蓝牙 HID 输出、手柄状态 |
| `dsany/native.py`、`native_usb.py`、`broker.py`、`bridge_win.py` | 普通权限的原生接管和虚拟 USB 身份验证 |
| `bridge/` | 受限的 Windows 管理服务、一次性安装器和独立测试 |
| `adapters/`、`dsany/events.py` | 游戏侧事件及接收端 |
| `web/` | 本地控制台、交互模型、离线资源与构建工具 |
