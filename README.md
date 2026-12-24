<div align="center">

<img src="docs/images/cover.png" width="100%" alt="DS4AnyGame · Windows 上的 DualSense 蓝牙反馈控制台">

**[下载 Windows x64 便携版](https://github.com/FFspiky/DS4AnyGame/releases/download/v0.8.0/DS4AnyGame-0.8.0-win64.zip)**　 · 　[发布说明与校验值](https://github.com/FFspiky/DS4AnyGame/releases/tag/v0.8.0)　 · 　[游戏支持表](docs/game-support.md)　 · 　[English](README.en.md)

</div>

**DS4AnyGame** 在 Windows 上识别你正在玩的游戏，自动为 DualSense 选择反馈方式。开车时能分辨哪一侧压过路肩，射击时能感到扳机的击发点。游戏退出后，控制台会释放本次创建的虚拟设备，恢复之前的输入模式。

![深色控制台的 3D 手柄、扳机行程、握把通道与反馈设置](docs/images/console.png)

## 三步开始

1. **连接手柄。** 用蓝牙配对 DualSense，按 PS 键唤醒。也可通过支持数据传输的 USB 线连接。
2. **启动控制台。** 完整解压便携包，双击 `DS4AnyGame.exe`。在[本机控制台](http://127.0.0.1:26760/)分别试一下左扳机、右扳机和两侧握把。普通启动无需管理员权限。
3. **选游戏。** 打开“游戏库”，查看所需设置，保留“自动匹配游戏”。按平时的方式启动游戏即可。未收录的游戏可以手动添加 EXE，并单独指定反馈方案。

> [!TIP]
> **只想试手感？** 不必先装虚拟手柄驱动。在“手感测试”里试试弓弦张力、换挡冲击或连续射击。每项 1.5 秒，随时可以停止。

**《地平线 6》换挡扳机**　打开 **游戏库 → 极限竞速：地平线 6 → 换挡扳机**，选择 **强力回顶**。地板油升挡时 R2 先卸力再顶一下，半油门仍有短脉冲。按住 R2 到底，点 **对比 R2**，先试 0.6.1 再试新版，握把全程静音。握把换挡冲击和扳机回弹可分开调节。[设置和使用范围](docs/getting-started.zh-CN.md#地平线-6-换挡扳机)

**《艾尔登法环》联机手感增强**　从 Steam 正常启动，在 **游戏库 → 艾尔登法环 → 联机手感增强** 比较轻刃、重武器、弓弩和法杖。R2 随按压加重，松开卸力。默认只用手柄输入和可用震动，不加载游戏插件。属于 B 级增强，尚未实测联机。[设置与限制](docs/eldenring.zh-CN.md)

**《艾尔登法环》离线动作预览**　打开 **游戏库 → 艾尔登法环 → 游戏状态**，可直接试 **重击、格挡与盾反** 和 **拉弓、松弦与受击**。两段演示无需插件。要接收游戏动作，请先阅读[适用环境和判定依据](docs/eldenring.zh-CN.md)。

## 游戏会用哪种反馈？

| 游戏提供的信号 | 手柄上的效果 | 第一次使用 |
| --- | --- | --- |
| 原生 DualSense 输出 | 游戏直接控制扳机与触觉，USB 直连或通过蓝牙桥接 | 蓝牙使用 [vDS](docs/native-bridge.zh-CN.md)，按游戏要求关闭 Steam 输入 |
| 赛车遥测 | 换挡冲击、踏板阻力、轮胎滑移、分侧悬挂和路肩 | Forza 开启 Data Out，默认端口 `5301`。[F1](docs/f1.zh-CN.md) 使用 `20777`，[AC / ACC](docs/assettocorsa.zh-CN.md) 使用共享内存 |
| 射击与动作事件 | 根据武器、弹药、弓弦、受击或驾驶状态生成反馈 | [CS2](docs/cs2.zh-CN.md) · [赛博朋克 2077](docs/cyberpunk2077-rev5.md) · [荒野大镖客 2 故事模式](docs/rdr2.zh-CN.md) · [生化危机 4 重制版](docs/re4.zh-CN.md) · [空洞骑士](docs/hollowknight.zh-CN.md) · [雨中冒险 2 单人模式](docs/ror2.zh-CN.md) |
| 卡牌战斗事件 | 区分攻击、格挡、生命损失和回合变化 | [杀戮尖塔](docs/sts1.zh-CN.md) · [杀戮尖塔 2 单人模式](docs/sts2.zh-CN.md) |
| 普通 Xbox 震动与扳机输入 | [16 款游戏的震动曲线](docs/game-feel.zh-CN.md)，可另选射击、弓箭、近战或踏板预设 | 虚拟 Xbox 模式需要单独安装 [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0) |

赛车专用适配优先使用车辆数据。其他游戏优先使用已确认的原生能力，桥接不可用时尝试专用插件，最后使用通用反馈。你可以在游戏库覆盖任一游戏的自动选择。

> [!IMPORTANT]
> 离线表有 **223 条游戏记录**，其中 **190 条**有原生扳机或触觉的资料依据。逐款支持程度见[能力表](docs/game-support.md)和[实测范围](docs/validation.zh-CN.md)。仅有震动与输入时，扳机预设属于模拟，无法知道玩家拿的是哪把武器。只接受键鼠的游戏仍需要按键映射。

<table>
  <tr>
    <td width="50%"><a href="docs/images/library.png"><img src="docs/images/library.png" alt="浅色主题的游戏库示例，查看地平线 6 的遥测配置"></a></td>
    <td width="50%"><a href="docs/images/lab.png"><img src="docs/images/lab.png" alt="手感测试页的 12 种动作和实时输入"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>游戏库</strong>　查看每款游戏的接入步骤</td>
    <td align="center"><strong>手感测试</strong>　试用 12 种动作，查看实时输入</td>
  </tr>
</table>

## 四款 Steam 游戏的实验接入

在 **游戏库 → 游戏状态** 选场景，点 **试手感 · 1.5 秒**。11 段演示无需启动游戏。玩完展开 **接收记录**，能看到程序在本次运行中收到了哪些状态和变化。演示不会写入记录。四款均有离线回放，**游戏内实测仍待完成**。无有效数据时回退到普通震动。

| 游戏 | 信号与手感 |
| --- | --- |
| [黑神话：悟空](docs/wukong.zh-CN.md) | 单人脚本读取棍势、部分蓄力和收招、精准闪避、识破与退寸标记、法术起手。标记不足时保留共用提示。锁定目标失血无法确认伤害来自玩家。 |
| [泰坦陨落 2](docs/titanfall2.zh-CN.md) | 单人战役脚本读取武器、射击计数和实际耗弹、换弹、近战、滑墙与隐身。铁驭和泰坦手感不同，护盾减少、耗尽、进入濒毁各有一段反馈。 |
| [只狼](docs/sekiro.zh-CN.md) | 可选读取兼容的实时 `fights` CSV，按玩家弹开、格挡、架势崩溃、忍杀、识破、接雷后挥出六类动作反馈。原版不生成这份日志。没有日志也能单独识别敌我状态栏。 |
| [艾尔登法环](docs/eldenring.zh-CN.md) | 常规启动使用手柄增强，另有[实验性离线插件源码](adapters/eldenring/README.md)。区分持法、重击与变招、格挡与盾反动作、松弦与玩家箭矢。目标失血与玩家来源分别判断。仍为 B 级，待存档验证。普通 Steam 启动可选状态栏、装备标注与瞄准反馈。 |

[接入说明与隐私选项](docs/game-signals.zh-CN.md)　仅限许可的离线单人环境。脚本需要已有的兼容模组环境。程序不会安装加载器或日志导出工具。离线动作、日志和画面读取分别授权，默认关闭。画面不保存、不上传。0.5.0 的状态栏授权和装备标注继续有效。

## 蓝牙原生桥接

已安装 [vDS 0.4.0-rc1 x64](https://github.com/hurryman2212/vds/releases/tag/0.4.0-rc1) 的电脑，在控制台点 **原生一次授权**，按 Windows 提示安装本机服务。它绑定当前用户和一只蓝牙手柄。日常切换无需提权，勾选“登录后在后台启动”可以在下次登录时自动恢复游戏识别。

接管后可以看到最近 6 秒的输入、HID 回传和 PCM 活动，方便排查游戏没有反馈的原因。首次安装第三方驱动有独立的系统提示，可能需要重启。重新绑定、修复或卸载服务也需要确认。游戏内原生触觉、音频和配件支持取决于游戏、驱动和设备。详见[桥接与卸载](docs/native-bridge.zh-CN.md)。

## 本机运行

- 自动读取 Steam、Epic、GOG 和 Xbox 的本机安装记录。识别方式和盲区见[游戏发现](docs/discovery.md)。
- 控制台与遥测监听只使用回环地址。模型、字体和游戏能力表随包提供，游戏封面取自本机缓存，缺图时用本地生成的风景插画。可选播放音频分析默认关闭。
- 关闭浏览器会保留后台。暂停输出用“暂停反馈”，完全退出用页面底部的“退出服务”。

**[配置与排错](docs/getting-started.zh-CN.md) · [开发和构建](docs/development.zh-CN.md) · [接入游戏事件](docs/game-events.md) · [参考项目](docs/dualsense-feasibility.zh-CN.md) · [反馈问题](https://github.com/FFspiky/DS4AnyGame/issues) · [第三方组件与模型署名](THIRD-PARTY-NOTICES.md)**

<sub>独立社区项目。主图与控制台使用 Taohid Animation 的 [PS5 Controller](https://sketchfab.com/3d-models/ps5-controller-b7bb9c5102a04cb0b1966c6d02bad7d6)，基于 SafaElmali 的可动版本调整材质、灯光与按键，遵循 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。</sub>
