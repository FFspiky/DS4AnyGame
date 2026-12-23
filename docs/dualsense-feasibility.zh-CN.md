# DualSense 蓝牙方案与参考项目

原生触觉、扳机阻力和普通双马达震动是三种不同的信号。游戏为 Windows 提供了原生触觉时，可以让它看到虚拟 USB 手柄。只有车辆遥测或动作事件时，可以据此生成反馈。只有震动和输入时，控制台必须把效果标为模拟。

## 同类项目

以下为设计时参考的公开资料。表内描述属于对应项目，各版本的行为可能变化。DS4AnyGame 的实际结果见[验证记录](validation.zh-CN.md)。

| 项目 | 与目标有关的能力 | 已确认的边界 | 建议用途 |
| --- | --- | --- | --- |
| [vDS](https://github.com/hurryman2212/vds) | 虚拟 USB DualSense/Edge 到物理蓝牙手柄的桥接，项目列出原生触觉、扳机、扬声器、麦克风和耳机输出 | 依赖游戏原生支持，Windows 依赖 usbip-win2、HidHide，仍须测试本机音频与无线稳定性 | **优先验证的底层候选**，MIT |
| [DualPulse](https://github.com/elvisgraho/DualPulse) | 虚拟 DualSense/X360/DS4，蓝牙触觉、音频、扳机、配置、陀螺仪和触摸板 | 详细文档明确，蓝牙麦克风尚未收到音频，现有麦克风处理用于有线，首页概述不能当作蓝牙全功能验收 | 完整应用结构、配置和界面参考，MIT |
| [ds5haptics](https://github.com/dieldosh/ds5haptics) | 普通蓝牙适配器上的虚拟有线 DualSense，原生反馈、扬声器、X360/DS4 模式、音频生成触觉、实验性 DSX 模组接口 | FAQ 明确不支持蓝牙麦克风，目前只使用一个手柄 | C++ 蓝牙与音频实现的第二参考，MPL-2.0 |
| [DS5Link](https://github.com/Q1W1RTY/DS5Link) | 基于 vDS 的 Windows 应用，PS5/Xbox 模式、音频触觉、配置与诊断 | README 限定 Windows 11 x64、普通 DualSense，不支持 Edge，未找到明确的根项目许可证 | 安装流程和产品体验参考，暂不选作直接复制的代码底座 |
| [DualSenseY v2](https://github.com/WujekFoliarz/DualSenseY-v2) | X360/DS4 模拟、扳机配置、音频、陀螺仪、触摸板、DSX UDP 模组 | README 没有提供足以确认“虚拟原生 DualSense + 蓝牙全部音频输入输出”的完整承诺 | 通用映射和插件兼容参考，MIT |
| [DSX / DSX+](https://github.com/Paliverse/DualSenseX) | 商业成品，提供蓝牙音频/触觉和虚拟 DualSense 功能 | [Steam DLC 页面](https://store.steampowered.com/app/2345650/)仍将虚拟设备的音频/触觉透传描述为开发中，不能将蓝牙音频生成触觉等同于完整原生透传 | 功能与手感对照，不将旧版公开源码当作当前商业版实现 |
| [DS5Dongle](https://github.com/awalol/DS5Dongle) | Pico 2 W 将无线手柄呈现为 USB 设备 | 需要额外硬件，[文档](https://github.com/awalol/DS5Dongle/blob/master/README.CN.md)仍列出音频卡顿等问题 | 软件路线效果不理想时的硬件候选，亦可参考协议实现 |
| [Forza Horizon DualSense Python](https://github.com/HamzaYslmn/Forza-Horizon-DualSense-Python) | 根据 Forza Data Out 驱动赛车扳机效果，你本地安装的来源 | 赛车效果插件，不是通用虚拟手柄和完整蓝牙音频桥接，许可证随版本变化 | 赛车效果与遥测参考 |

## 采用的方式

- [vDS 的 Windows 文档](https://github.com/hurryman2212/vds/tree/ec531599dfdd02e14ce68efd8c0d2dcb439894a5)与控制协议用于原生桥接。程序会分别确认登记、USB/IP 导入及新出现的虚拟手柄接口。
- 参考 [Forza Horizon DualSense Python](https://github.com/HamzaYslmn/Forza-Horizon-DualSense-Python) 的 Data Out 使用方式。赛车反馈在本项目中独立实现，按换挡、路肩、左右悬挂、制动和滑移拆分。停车或遥测中断时退回安静状态。
- 专用插件尽量使用真实游戏事件。其他程序可以通过[游戏事件接口](game-events.md)接入。高速震动只作为通用手感的信号，不能据此判断玩家一定在射击。

其他组件、模型的作者及对应许可见[第三方说明](../THIRD-PARTY-NOTICES.md)。
