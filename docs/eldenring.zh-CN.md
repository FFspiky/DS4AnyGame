# 《艾尔登法环》本体 · 联机手感与离线动作

## 正常从 Steam 启动

0.8.0 为 Steam 本体 1245620 默认开启 **联机手感增强**。保留控制台的自动匹配，选择通用方案或 Steam 协作，通用手感用 **动态联动**。不用改动游戏、存档、联机选项或反作弊。请保持 **读取离线战斗动作** 关闭。如果自行装过离线插件，先按相应宿主的说明退出并移除插件，关闭接收开关不会卸载它。这里不适用于《黑夜君临》。

在 **游戏库 → 艾尔登法环 → 联机手感增强** 选择武器与力度，点 **试手感 · 1.5 秒** 可在游戏外比较。演示模拟左侧支撑、右侧按压与松开、左扳机段落。切换方案后先松开两侧肩键和扳机。增强力度只调整这套额外手感，保留全局限制。选择 **关闭增强** 可恢复旧曲线。

| 你做的动作 | 反馈依据与手感 |
| --- | --- |
| R1、R2 近战 | R1 短点。R2 按压深度和时长共同改变阻力，到顶轻点一次，松手卸力。轻刃收尾短，重武器的冲击低沉。到顶只代表手感曲线到顶 |
| L1、L2 | L1 给左侧支撑，L2 有独立阻力点。若同时收到游戏震动突增，会加强对应侧，不能证明格挡或盾反成功 |
| 弓、弩 | 弓的 R1 和 R2 均可拉紧右侧，松开带短余振。L1 提供轻支撑。弩的 R2 越过中段后只响应该次扣压，R1 用短点 |
| 法杖 | 双扳机逐渐加压，R2 松开后柔和衰减，无法确认施法结果 |
| 翻滚、菜单、切换持法 | 圆圈、菜单、方向键、三角键等操作会取消附加阻力。按住圆圈进入冲刺后可重新按攻击键。切出游戏或输入中断时卸力，持续按住约 6 秒也会停止额外加压 |

按[官方默认布局](https://www.fromsoftware.jp/manual/eldenring/win/operation.html)和[弓弩操作](https://www.fromsoftware.jp/manual/eldenring/win/action2.html)设计。自定义按键、菜单切页、没有弹药或精力不足时，可能感觉到按压而角色没有出招。**仍为 B 级**。控制台只把按压与可用的游戏震动用于塑造手感，不能据此判断真实武器、命中、蓄满、取消或伤害来源。Steam 协作未收到 Xbox 震动时仍有按压反馈。不会自动按键、改动输入阈值、注入游戏、读取游戏内存、监听游戏网络流量或更改保护设置。

### 可选信号

- 默认仅核对前台窗口所属的游戏路径，使用手柄与已有震动。无需读取画面或音频。建议先保持默认设置。
- 手动开启 **识别本游戏状态栏** 后才会读取自己的局部界面。均衡模式可随已标注的右手图标和精确瞄准画面切换，按压期间保持当前类别。弹药变化优先于模拟余振。具体范围和删除方式见[局部识别](game-signals.zh-CN.md)。0.7.0 的离线画面授权不会自动扩展到普通启动，已有图标标注保留。
- 若已主动开启系统音频增强，仅让按键附近的低频突变补充短点。它无法区分游戏与其他播放声音，不能提供战斗判定。
- 该工具未经发行商或反作弊服务认证。尚未完成真实存档、合作或入侵验收，不能保证所有环境都可联机。请遵守[游戏使用条款](https://www.eldenring.jp/eula/w_en.html)。遇到保护提示请退出工具并按官方方式启动游戏，不要修改保护设置。

## 仅供离线单人的实验插件

**0.7.0 的自动匹配仍为 B 级。** [Steam 1245620](https://store.steampowered.com/app/1245620/ELDEN_RING/) 新增独立的离线动作插件和两段模拟手感。插件读取社区接口中的游戏状态，已通过编译、合成回放与跨进程测试。实际存档中的动作覆盖率、时序和手感仍待验证。普通 Steam 启动不会加载这个插件。这里不适用于[《黑夜君临》](https://store.steampowered.com/app/2622380/ELDEN_RING_NIGHTREIGN/)。

### 试用离线场景

1. 连接 DualSense，在 **游戏库 → 艾尔登法环 → 游戏状态** 选择 **重击、格挡与盾反** 或 **拉弓、松弦与受击**，点 **试手感 · 1.5 秒**。演示使用合成输入，不需要授权或打开游戏，也不会增加接收计数。
2. 有已获许可的单人离线模组环境时，先查看[独立插件的编译、接入与移除](../adapters/eldenring/README.md)。便携包只附插件源码，不提供宿主，不改 Steam 启动方式。不要在联机、受保护或环境不明的会话加载。没有适合的环境时可直接跳到下方的状态栏方案。
3. 保持自动匹配，开启 **读取离线战斗动作**。它只授权控制台接收插件数据。看到 **符合插件版本要求** 只说明产品版本相符。进入存档后，来源应切到 **离线插件 · 战斗状态**，显示武器、持法和最新帧年龄。**接收记录** 会列出这一轮观察到的姿态和事件次数。
4. 手柄按键映射不变。游戏中的举盾键通常为 L1，L2 提供左手阻力提示。R2 负责表现重击和开弓。不要让两个触觉工具同时控制同一只手柄。

## 各动作的判定与手感

下表的可信度描述证据种类。**直接值** 来自单一游戏字段，**动作** 来自经过筛选的动作轨道，**相关** 表示多个信号在短时间内同时符合条件。三者均未做这台电脑上的存档验收。

| 场景 | 来源与可信度 | 输出及限制 |
| --- | --- | --- |
| 武器和持法 | 直接值。[装备槽与持法](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/player_game_data.rs)及[武器参数](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/solo_param_repository.rs)的 `wepType`，按 [ERDB 分类](https://github.com/EldenRingDatabase/erdb/blob/master/src/erdb/typing/categories.py)解释 | 左右手分别处理。双手持左或右武器时仅采用实际持用侧。小盾、中盾、大盾阻力递增，短剑和重武器 R2 重量不同。未知类别不从编号或图标猜测 |
| 重击准备、挥出 | 动作。[十槽动作队列](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/chr_ins/module/time_act.rs)中的准备、播放时间、长度及匹配的后续挥出片段 | R2 随片段进度加重，重击挥出时松开并有右侧冲击。缺少前序只给普通挥击。进度不等同满蓄力，挥出不等同打中 |
| 变招、中断与取消 | 动作或相关。少量刺剑有成对的蓄力变招编号。其余以蓄力后新出现的闪避、受击反应或防御崩溃为依据 | 变招给轻双侧提示，转入闪避或受击立即卸力，原因不明的消失只静默回落。不能确定玩家是否主动取消 |
| 举盾、格挡受力、防御崩溃 | 直接值及动作。[防御标记与受击参数](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/chr_ins/module/action_flag.rs)、防御参考手、格挡受力及崩溃片段 | 举盾给 L2 阻力，受力时左侧短震，精确防御更清脆，破防低频双击。举盾本身不产生碰撞感，防御反击单独判定 |
| 盾反起手、目标反应 | 动作或相关。要求生效盾牌和指定战技动作。起手后 620 毫秒内，同一锁定目标新进入特定被弹开动作才给第二段 | 起手左侧轻点，目标反应双侧清脆。精确防御、一般架势崩溃和可被弹反标记都不算盾反成功。并非所有敌人都共用这些编号 |
| 拉弓、开弓保持、松弦 | 动作。限定弓的动作组及相应片段，弩另有空发、装填和发射动作 | R2 逐步加重并保持，松弦动作给轻提示。转闪避时解除张力。快速出箭可能没有完整的准备阶段 |
| 实际出现玩家箭矢 | 多字段直接值。[新弹体](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/bullet_manager.rs)归属本地角色，且弹体关联的玩家攻击参数标记为箭类 | 右侧较清脆。只看新出现且年龄很短的对象。同帧多箭合并，同帧有松弦时合并为一次。极短寿命、超密集弹幕、特殊箭种及首帧已有对象可能漏报，不能证明命中 |
| 目标失血和玩家来源 | 直接值及相关。[锁定目标与最后受击来源](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/chr_ins.rs)和同目标生命。新来源变为本地角色时给较强反馈。来源已经是玩家时，还要有近期攻击和受击参数或[伤害数值](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/fe_man.rs)的新变化 | 只有失血时给很轻提示。绝不单凭目标掉血判定玩家命中。持续伤害、召唤物、多人来源、同招连续命中和未锁定目标均可能造成归因缺失，不能断言具体哪一击命中 |
| 自身受击、失血、资源变化 | 直接值及相关。[角色数据](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/cs/chr_ins/module/data.rs)和来源变化、受击参数或受击反应 | 新受击证据伴随失血时左侧更重。单纯掉血较轻。专注与精力的明显消耗只给次要短提示，不推断法术或命中 |

[旧版帧资料](https://github.com/sovietspaceship/elden-ring-frame-data-explorer-data/blob/main/1.08/weapon-animation-id.json)用于对照动作名称，尤其是重击、变招和跳跃重击落地。动作编号跨版本没有兼容承诺。程序核对动作组、前后阶段和装备，忽略静止的历史槽位。效果逻辑见[判定模块](https://github.com/FFspiky/DS4AnyGame/blob/main/dsany/elden_combat.py)与[手感映射](https://github.com/FFspiky/DS4AnyGame/blob/main/dsany/elden_feedback.py)。

## 版本和回退

本轮检查的 Steam 构建为 `25827938`，Windows 全球版产品版本 `2.7.2.0`，对应[官方补丁 1.17.2](https://en.bandainamcoent.eu/elden-ring/news/elden-ring-patch-notes-version-1172)。插件[锁定接口修订](https://github.com/vswarte/fromsoftware-rs/blob/8f76807d4bb5df9e71cedf35592a12cb11c7888c/crates/eldenring/src/rva.rs)并在注册前检查目标版本。安装目录及游戏公开设置未提供可直接订阅的战斗流。只安装 DS4AnyGame 主程序不会让原版游戏产生动作数据。

- 读取器只接收本机前台、完整路径与授权安装相同的本体。切窗、进程变化、断流、队列意外跳转、角色切换会释放旧反馈或重建基线。数据发生错误不补播。接收帧过期约 110 毫秒后放弃。
- 明确收到非离线、场景未就绪或游戏弹窗状态时停止动作反馈。插件能识别部分弹窗，不能识别所有菜单。无插件或断流时，如另行授权则启用局部画面识别及标注，否则保留通用反馈。没有游戏震动或有效信号时可能安静。
- 关闭 **读取离线战斗动作** 只停止控制台接收，已加载的游戏内插件仍在运行。完整退出游戏后再移除。该开关与 **识别本游戏状态栏** 独立，安装路径变更需重新授权。

## 不加载插件时的画面方案

按[官方界面说明](https://www.fromsoftware.jp/manual/eldenring/win/screen.html)测量左上方生命、专注和精力条。三条对齐并连续可见时，明显的消耗分别对应双侧低频、偏右高频和偏左轻点。首次显示只建立基线。支持 16∶9、默认界面缩放。启用条件和排错见[状态栏与装备操作指南](game-signals.zh-CN.md)。

[发行商指南](https://en.bandainamcoent.eu/elden-ring/news/elden-ring-starter-guide-tips-know-playing-the-game)说明左右装备格对应的手别。可在“游戏状态”展开“记住装备图标”，按手别标注最多 12 个图标。匹配轻刃时阻力较轻，重武器逐段加重，盾牌为中等持续阻力，弓有张力，弩有击发点，法杖为平缓分段阻力。仅在游戏前台、HUD 连续可辨且两次匹配同一类别时起效。手动类别只描述可见格子，无法确认双持、武器战技、松弦或命中。

### 精确瞄准与弹药

[官方弓弩说明](https://www.fromsoftware.jp/manual/eldenring/win/action2.html)区分精确瞄准和两个弹药槽。进入瞄准时，即使左上三条隐藏，程序仍可通过窗口中央上下两块细长区域寻找准星的四条斜线。连续确认后，R2 获得渐进张力，优先于已标注的装备阻力。退出准星或切出游戏时解除这一层。无需先标注武器。

准星可见时，从左下角两格分别尝试读取一至两位数字。看不清的格子显示“—”。只有变化前两次读数一致、变化后两次也一致、一格正好减少 1、另一格不变且无断流时，右握把才给一次提示。默认手柄布局下，第二格对应 R2，因此第二格减少时还会短暂卸力约 60 毫秒。改键后仍按格子区分。数字被挡、两格一起变化、连续快速消耗或最后一支用完后数字消失时都可能漏读。

[公开的瞄准画面](https://www.gamespecifications.com/how-to-use-bow-in-elden-ring/)用于核对准星和两格数字的位置。静态样本只能校验该画面，不能证明每套界面都能识别，也不能确认箭矢已经射出。

## 其他来源的核查与可用范围

| 项目 | 核实结果 | 本项目处理 |
| --- | --- | --- |
| [EldenGym 客户端](https://github.com/dhmnr/eldengym/blob/main/docs/api/elden-client.md)与[实现](https://github.com/dhmnr/eldengym/blob/main/eldengym/client/elden_client.py) | MIT 项目。玩家和目标动作、生命属性有读取入口。[安装示例](https://github.com/dhmnr/eldengym/blob/main/docs/getting-started/installation.md)列出 1.16.1，未确认同一配置可在本机 1.17.2 使用。多次读属性没有同帧保证，环境另含控制、写入和恢复存档等能力 | 只读用户已导出的 [Siphon 记录](https://github.com/dhmnr/siphon/blob/main/src/process_recorder.cpp)。保留动作整数精度，按记录内相对时间回放。失败时可能写零，记录器分批刷新，不能直接当实时来源。环境选定 NPC 与玩家锁定目标分开统计。不启动客户端或训练程序 |
| [Webberkami GitHub](https://github.com/webberkami/elden-ring-dualsense-releases) · [发布 0.2.0-alpha.21](https://github.com/webberkami/elden-ring-dualsense-releases/releases/tag/v0.2.0-alpha.21) · [Nexus 12023](https://www.nexusmods.com/eldenring/mods/12023) | GitHub 仓库侧重发布指南。发布物含脚本与数据，未核实有可供再分发的开源许可或稳定的第三方战斗事件订阅协议。`feedback.log` 用于排障，调试队列记录不保证每次会话产生且可能延迟。作者说明默认可能更改游戏震动选项 | 不运行、不打包第三方程序，不接私有通道。仅解析用户已有的 `state-*.jsonl` 离线样本。无受击归属或弹体数据时不能确认玩家命中或出箭。今后可与作者确认无手柄输出的只读导出协议 |
| [EldenRingWatcher 代码](https://github.com/karlittoSR/EldenRingWatcher/blob/main/Program.cs) | `latest.json` 及 `events.txt` 使用 `ts`、`token`、`flag`。记录进度和位置里程碑，有去抖 | 只计数。即使 token 名称像战斗事件也不会据此驱动反馈 |
| [ERDB](https://github.com/EldenRingDatabase/erdb)、[Elden Ring API](https://github.com/deliton/eldenring-api)、[Compass Plus](https://github.com/Kolbxyz/elden-ring-compass-plus)、[存档分析工具](https://github.com/arfipod/eldenring-savegame-analyzer) | 静态装备资料或非逐帧快照 | 仅参考装备分类。控制台不读取存档、不查询远程物品目录 |

### 在源码仓库中检查已有记录

以下离线工具按明确指定的本地文件处理，只打印汇总，不接管手柄。示例文件名是输入占位符，项目不提供也不自动采集这些记录。

```powershell
python scripts/replay-eldenring.py eldengym memory_data.csv
python scripts/replay-eldenring.py er-state state-example.jsonl
python scripts/replay-eldenring.py watcher events.txt
```

EldenGym 至少需要 `timestamp_us,HeroHp,HeroMaxHp,HeroAnimId`，可追加 `NpcId,NpcHp,NpcMaxHp,NpcAnimId`。ER-State 需要毫秒时间、读写索引和十槽队列。只验证公开字段对应的合成样本，暂未验证外部作者实战原始记录。原始调试文件可能含其他个人数据，请勿公开上传。

## 实际存档验收清单

1. 确认前台有持续动作帧，换槽、单手和双手持左右武器，核对界面类别和两侧阻力。
2. 对照轻按、长蓄力、变招、被打断、落地挥空和真实伤害。观察 R2 是否及时回落，未打中时不应出现归因提示。
3. 依次举盾、挡住攻击、防御崩溃、空挥盾反和盾反后敌人被弹开。记录哪些敌人缺少第二段。
4. 对照开弓保持、闪避取消、射空、射中以及弩装填和空发。松弦和新箭矢应有不同计数。
5. 观察同一敌人连续受击、环境伤害、换目标、死亡重生、切窗恢复和退出后普通手感。只分享汇总计数和手感，不提交存档或原始日志。

完成稳定的真实动作对照后再评定 A 级。[验证记录](validation.zh-CN.md)单独标注编译、回放、硬件输出和游戏实测。
