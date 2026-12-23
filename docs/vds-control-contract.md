# vDS 0.4.0-rc1 控制协议与 Windows 受限服务验收

依据 [vDS 官方标签 0.4.0-rc1 对应提交](https://github.com/hurryman2212/vds/tree/ec531599dfdd02e14ce68efd8c0d2dcb439894a5) 和微软公开文档。本文记录 rc1 行为和设计评审问题。文末的检查清单供参考，实际采用的实现及测试范围见[受限桥接服务](native-bridge.zh-CN.md)和[验证记录](validation.zh-CN.md)。

**结论**　登记独立于客户端进程。普通客户端异常退出时，仍存活且持有成功回执的代理可负责收尾。代理自身崩溃、写操作回执丢失或出现其他管理程序时，rc1 无法单靠 `list` 证明所有权。禁止按地址批量清理。详见[异常退出与撤销](#异常退出与撤销)。

## 官方请求和回复

以下是 **代理到 vdsd** 的消息。普通客户端只应接触代理提供的受限操作。字段名、命令和型号区分大小写。表中顺序与上游写出顺序相同，解析时按键名识别，布尔值和数字不能用字符串代替。

| 命令 | 请求对象的全部字段 | 成功回复 |
| --- | --- | --- |
| `list-targets` | `{"command":"list-targets"}` | 每个目标一行，依次为 `address:string`、`name:string`、`online:bool`、`registered:bool`，按地址升序 |
| `list` | `{"command":"list"}` | 每个登记一行，依次为 `address:string`、`connected:bool`、`path:string`、`profile:string`、`ports:uint[]`，按数据库记录顺序 |
| `attach` | `{"command":"attach","address":"02:00:00:00:00:01","profile":"ds5","ports":[]}` | 一行 `{"OK":true,"error":"","address":"02:00:00:00:00:01","ports":[],"profile":"ds5"}` |
| `detach` | `{"command":"detach","address":"02:00:00:00:00:01"}` | 一行 `{"OK":true,"error":"","address":"02:00:00:00:00:01"}` |

两个列表都没有数组外壳、计数、结束行或成功标志。无记录时回复正文为 **零字节**，不能写成 `[]`、`{}` 或单独的换行。请求见 [vdsctl_common.cc](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsctl_common.cc#L16-L43)，回复见 [vdsd_common.cc](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsd_common.cc#L375-L497)。

- **地址和目标。** 上游只接受 17 字符、六组十六进制数、五个冒号，写出时字母小写。禁止将紧凑地址直接发给上游。`name` 可变，`list-targets` 不输出 PID 或 `profile`。`registered` 只说明同地址已入库。Windows 可列出仅记住且离线的设备，HID 已出现但蓝牙信息查询失败时还可能报在线。`attach` 只检查目标地址存在，未强制 `online`。代理应核对已授权槽位与当前物理蓝牙设备，要求同地址只匹配一条记录且该条在线。其他地址在线不影响匹配。见 [地址解析](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vds_config.cc#L137-L188)、[目标枚举](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vds_bt.cc#L1067-L1156)。
- **型号和端口。** `profile` 可以是 `"ds5"`、`"dse"` 或 `""`。空串表示工作线程启动时探测。代理按 Sony `054C` 及物理 PID `0CE6` / `0DF2` 分别选前两种。官方 CLI 允许省略选项，线上对象仍须带 `profile` 和 `ports`。非空端口数组使用不重复的 0–3 整数，入库前排序。Windows rc1 的候选路径是 USB/IP URL，显式端口校验仍按旧设备路径解析，`[0]` 可被拒绝。代理固定发送 `ports:[]`，不指定端口。工作线程分配的端口不会写回空数组。见 [校验](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vds_config.cc#L374-L407)、[工作配置副本](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsd_common.cc#L288-L331)、[USB 描述符](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/include/vds/ds5_protocol.h#L26-L31)。
- **登记与就绪。** `connected` 取决于工作线程尚未结束且未请求停止。未连接时 `path` 为 `""`，已连接时通常为 `usbip://127.0.0.1:3240/1-N`，N 为 1–4。`path` 是运行时导出位置，与 Windows 客户端实际端口分别核对。仅在当前登记已连接，并确认相对于登记前基线新增了同型号、匹配导入端口的虚拟 USB HID 后才可宣布就绪。见 [线程状态](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vdsd.cc#L2463-L2512)、[导出 URL](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vds_usbip.cc#L75-L86) 和 [客户端端口映射](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vds_usbip.cc#L486-L522)。

### 拒绝与解析边界

- [请求解析器](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/jsonl.cc#L76-L247) 只支持字符串及无符号整数数组作为字段值。拒绝未知字段、读取到的重复必需字段、尾随第二个对象和不支持的类型。`\uXXXX` 仅支持 ASCII 码点。代理自建固定请求，拒绝重复键、未知字段和类型偏差，不依赖上游报错顺序。
- [登记处理器](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsd_common.cc#L531-L608) 在初查和加锁更新时都可能拒绝重复登记。`address is already registered` 会回显**已有配置**，即使与期望配置完全一致，也没有清理权。未配对、不支持或不可登记时回显 `address:""`、`ports:[]`、`profile:""`。其他失败可能回显部分配置。仅接受一条 `OK:true`、`error:""`、地址、型号和空端口数组都匹配的回执。
- [撤销处理器](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsd_common.cc#L610-L650) 只接受地址。`address is not registered` 返回 `OK:false` 和空地址，立即终止旧会话的清理权，后续同址登记属于新状态。
- 任意命令都可能收到仅含 `OK:false` 和 `error:string` 的一行，如 `daemon stopping`、`failed to queue command`、未知字段或解析失败。先识别错误对象，再解析列表。拒绝混合成功行和错误行、重复地址、残缺回执。官方 CLI 对成功传输的业务拒绝仍可能返回退出码 0。见 [调度](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsd_common.cc#L710-L744)、[CLI 退出码](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsctl_common.cc#L97-L132)。

## 读取权限和消息传输

**查询也需要发送请求。** [vdsd 创建管道](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vdsd.cc#L2285-L2306) 时传入空的安全属性指针，使用 Windows 默认安全描述符。微软列出的默认权限为 LocalSystem、管理员和创建者所有者完全控制，Everyone 及匿名账户具备读取权限。官方 [vdsctl](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vdsctl.cc#L20-L36) 对四条命令都调用 `CallNamedPipeA`，请求 `GENERIC_READ | GENERIC_WRITE`。只有读取权限无法发起 `list` 或 `list-targets`。源码没有给查询另开普通用户接口，也没有按操作检查调用者身份。实际访问结果取决于有效令牌和对象 DACL。这里没有实测本机 ACL。参见[管道访问检查](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights)和 [CallNamedPipe](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-callnamedpipea)。

[安装器创建服务](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/packaging/windows/launcher/setup_launcher.cc#L655-L701) 时账户参数为空，按 [CreateServiceW](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-createservicew) 的默认行为，新建服务使用 LocalSystem。既有服务不能仅凭这一段推断实际运行账户。SCM 的 `SERVICE_QUERY_STATUS` 只用于查服务状态，不能据此推断可访问 vDS 控制管道、数据库或日志。代理不需要直接读取这些文件。

| 边界 | rc1 行为与 C# 审核要点 |
| --- | --- |
| 目的地 | 固定本机 `\\.\pipe\vdsd`。与代理给普通客户端提供的管道分开。拒绝远程主机、任意管道名及调用者提供的上游参数。 |
| 消息 | 双工、消息类型、消息读取、阻塞等待、重叠 I/O，最多 1 个实例。每次连接只接收一次请求，返回一条消息后断开。每个操作重新连接，代理串行访问。每个请求编码为无 BOM 的 UTF-8 紧凑 JSON 加 LF，一次写入，不附 NUL，不将正文与换行拆成两条消息。 |
| 请求上限 | [服务端](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vdsd.cc#L2374-L2452) 用 512 字节数组单次读取至多 **511 字节**，包含结尾 LF。尾部 CR、LF、空格、制表符会被剥离。零字节请求不入队。超长或拆包不保证有 JSON 错误回执。 |
| 回复上限 | 输入和输出的 4096 字节是缓冲参数。官方 CLI 接收缓冲为 8192 字节，`CallNamedPipe` 遇 `ERROR_MORE_DATA` 会丢弃余量。自行持有句柄时，本地客户端初始可能为字节读取模式，须显式设置消息读取模式。使用有界的整条消息读取，全部收齐后再按 LF 拆分。不能只取第一行、等待 EOF 或接受截断的前几条记录。参见 [TransactNamedPipe](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-transactnamedpipe) 和 [IsMessageComplete](https://learn.microsoft.com/en-us/dotnet/api/system.io.pipes.pipestream.ismessagecomplete)。 |
| 零字节 | 只有已确认成功完成的零字节消息才能代表空列表。`PipeStream.Read` 返回 0 也可能是流结束。必须保留传输成功与错误状态，无法区分则标为查询未知，禁止据此登记或放弃清理权。零字节写操作回执永远无效。见 [ReadFile](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-readfile) 和 [.NET Read](https://learn.microsoft.com/en-us/dotnet/api/system.io.pipes.pipestream.read)。 |
| 断管和限时 | 官方 2000 毫秒参数只控制等待管道可用的时间。队列及重叠操作另有等待，服务端写完即断开，未消费的消息可能丢失。分别限制排队、连接、读写及总时长，取消后等待 I/O 完成再释放资源。查询可有限退避重试。写入一旦可能送达，超时、断管、无效回复和取消都不能证明未生效。见 [DisconnectNamedPipe](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-disconnectnamedpipe) 和 [CancelIoEx](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-cancelioex)。 |

建议保留三种独立结果，分别为完整成功、明确业务拒绝、传输或协议结果未知。不要把 `ERROR_ACCESS_DENIED`、`ERROR_PIPE_BUSY`、`ERROR_BROKEN_PIPE` 或超时伪造成 vDS JSON 错误。原始错误可能包含设备标识、系统路径或本地化文本，面向普通用户只返回经过归类的简短原因。

## C# 受限服务审核清单

本节是发版前的检查要求。一次 UAC 同意限定为安装经审核的组件和建立明确授权，日常 Python 与 UI 运行在普通用户令牌下。不得静默提权、缓存管理员凭据、改宽 vDS 管道或文件权限、开放任意命令执行入口。

- [ ] **运行身份。** 代理独立进程、非交互、无网络需求。优先选能合法访问上游的最低权限账户。默认管道下不能假设 [LocalService](https://learn.microsoft.com/en-us/windows/win32/services/localservice-account) 或普通虚拟账户能写入。若现有授权边界确需 [LocalSystem](https://learn.microsoft.com/en-us/windows/win32/services/localsystem-account)，只让最小代理持有该身份，按实际功能缩减 [所需特权](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_required_privileges_infow)。独立服务 SID 可标识代理。[受限服务 SID](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_sid_info) 引入[受限 SID 检查](https://learn.microsoft.com/en-us/windows/win32/secauthz/restricted-tokens)，需单独验证对上游写入的兼容性。权限不满足时返回不可用，禁止自动扩大权限。
- [ ] **安装边界。** 核对程序、DLL、配置、升级来源及服务状态目录由受信主体控制，普通用户不能替换。核对安装时选定的授权用户，避免把提供 UAC 凭据的其他管理员误当日常使用者。无需向普通客户端授予服务启停、改配置、创建服务或调试进程的权利。见 [SCM 权限](https://learn.microsoft.com/en-us/windows/win32/services/service-security-and-access-rights)。
- [ ] **客户端入口。** 新代理管道仅限本机，核对 `PIPE_REJECT_REMOTE_CLIENTS`、首实例保护、句柄不继承、明确限定授权用户的 DACL。客户端与服务端按必要权利配对，拒绝授予客户端 `CreateNewInstance`、更改权限或所有权。Win32 `FILE_GENERIC_WRITE` 包含与创建管道实例重叠的权限位。`PipeOptions.CurrentUserOnly` 在 Windows 同时比较账户和提升级别，不能直接承担跨账户授权。参见 [CreateNamedPipe](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-createnamedpipea)、[访问位](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights)、[PipeAccessRights](https://learn.microsoft.com/en-us/dotnet/api/system.io.pipes.pipeaccessrights) 和 [PipeOptions](https://learn.microsoft.com/en-us/dotnet/api/system.io.pipes.pipeoptions)。
- [ ] **调用者身份。** 在已读取的请求上取得系统提供的调用者令牌，核验用户 SID、登录会话和授权范围。若用短时 [RunAsClient](https://learn.microsoft.com/en-us/dotnet/api/system.io.pipes.namedpipeserverstream.runasclient)，只在同步回调中取身份，检查 `WindowsIdentity.GetCurrent(true)` 非空，失败立即拒绝。退出模拟后才允许按照代理策略访问上游，恢复身份失败则停止接收请求，按微软建议终止进程。禁止信任报文自称的 SID、PID、用户名、路径或管理员标志。见 [管道客户端身份](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-impersonatenamedpipeclient)、[GetCurrent](https://learn.microsoft.com/en-us/dotnet/api/system.security.principal.windowsidentity.getcurrent)、[令牌信息](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ne-winnt-token_information_class) 和 [恢复失败语义](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-reverttoself)。
- [ ] **服务端身份。** Python 对代理、代理对 vdsd 都检查实际连接对端。固定本机名称，核对[管道服务端 PID](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getnamedpipeserverprocessid) 与 [SCM 报告的运行中服务](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-queryservicestatusex)，必要时绑定可信进程实例。拒绝异常、重启中或无法核实的对端。限制[客户端可被模拟的级别](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)，上游无需代表代理访问其他资源。不要把名称或单次 PID 比较当作完整认证。
- [ ] **最小操作集。** 仅允许查看本人已授权槽位的状态、申请该槽位、续期和释放本人租约。授权映射由服务掌握，逐次核对，过滤无关设备名称、地址、路径和错误细节。即使同一账户的其他程序可以访问管道，也不得自行指定目标、端口、型号、命令行或数据库路径。禁止透传 JSON、`trace`、通用进程启动、驱动控制和任意文件操作。
- [ ] **并发与撤权。** 限制消息大小、连接数、速率、总等待时间和队列长度。按设备串行化检查、登记和撤销。请求 ID 只在已认证会话内去重，旧回调不得清理新会话。撤销用户授权时立即拒绝新操作与续期，由服务内部按旧租约证据尝试一次收尾。日志只记录事件类别、结果和耗时，不记录原始报文、账户、令牌、设备或机器标识。

## 异常退出与撤销

### 持久性证据

Windows 默认数据库是 `%ProgramData%\vDS\vdsd.db`，可由守护进程配置覆盖。每行只保存 `address`、`profile`、`ports`。更新时通过独占文件锁重新读库，写临时文件、刷新后替换。`attach` 在写库之后才申请重新加载并返回成功。`detach` 删除对应地址的持久行后才要求重新扫描。关闭控制连接、退出桌面程序、手柄断线、代理重启均不会自动删除该行。vdsd 下次启动仍会读取登记，条件满足时可重新桥接。见 [默认路径](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vdsd_common.cc#L28-L55)、[持久化字段](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vds_config.cc#L49-L63)、[更新事务](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/vds_config.cc#L334-L373)、[Windows 文件实现](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vds_fs.cc#L70-L144) 和 [启动与重扫](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vdsd.cc#L2547-L2680)。

**不能承诺任意崩溃后自动且绝不误删。** rc1 没有每次登记的唯一 ID、所有者、过期时间或带条件的撤销。另一管理程序可以在 `list` 和 `detach` 之间重建同地址、同配置登记。本地互斥锁、相同 URL、同一型号、代理自己的租约号或旧回执都不能让上游原子校验这一点。若要求严格零误删，必须有可信的全程单一写入方保证或由上游支持按登记标识撤销。缺少该保证且归属存疑时保留登记，转人工核对。

### 建议的服务端处理顺序

1. **先建立服务端租约。** 将租约绑定到已认证用户、登录会话、进程实例与授权设备槽位。用[管道客户端 PID](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getnamedpipeclientprocessid) 辅助定位，绑定经核验的进程句柄和[创建时间](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes)。如需等待退出，只申请 [SYNCHRONIZE 和必要的有限查询权限](https://learn.microsoft.com/en-us/windows/win32/procthread/process-security-and-access-rights)。进程结束时[句柄可等待到信号](https://learn.microsoft.com/en-us/windows/win32/procthread/terminating-a-process)，新进程即使复用 PID 也不能继承租约。一次请求一条连接时，正常 EOF 不代表进程退出。另设经过认证的心跳和有限宽限期，覆盖挂起或失联。
2. **先检查再写入。** 在同一设备锁内查两个列表，要求完整、唯一、在线、未登记，且目标与受信授权匹配。记录同型号 HID 基线。将操作阶段、授权槽位引用、预期配置和服务内部操作编号写入受保护的独立恢复记录。若无法可靠保存意图，放弃登记。上游无事务编号，恢复记录与上游提交不能合并为原子操作。
3. **确认后才拥有清理权。** 在同一服务实例中收到完整匹配的成功回执后，先记录已确认阶段，再通知客户端。若客户端恰在请求期间退出，服务仍须接收和核对迟到的回执，成功后直接进入清理。若上游已成功但本地确认记录写入失败，保留内存中的成功证据并立即尝试安全回滚，禁止向客户端报告成功。任何已有登记、重复拒绝或不确定结果都不能取得清理权。
4. **只清理当前租约。** 正常释放、就绪超时、确认进程死亡、租约到期、授权撤销或代理有序停止时，在设备锁内冻结续期，核对事件仍属于当前这一次登记，且无替换迹象。再次获取完整 `list`。只有连续持有成功证据、地址和配置仍匹配、无并发归属疑点，才记录撤销意图并对该地址发送一次 `detach`。即使 `connected:false`，持久登记仍需收尾。无法读取时只重试查询，不盲发写操作。
5. **分别确认登记和端点。** 收到单条 `OK:true`、`error:""` 且地址匹配的撤销回执，或明确未登记、可靠查询已无该行时，永久终止旧租约的写权限。只读复查列表及对应虚拟 HID 是否消失。若登记又出现或端点滞留，不再移除，报告待核对。vdsd 异步结束线程，[USB/IP 释放](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vds_usbip.cc#L1816-L1838) 和 [HidHide 设备恢复](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/src/platform/win32/vds_hidhide.cc#L310-L371) 都可能失败。后者只尝试撤销自身增加的隐藏项。不要清除全局隐藏、代为卸载 USB/IP、删除数据库或直接改系统设置。

| 故障位置 | 默认处理 |
| --- | --- |
| Python / UI 异常退出，代理仍在 | 服务根据绑定的进程实例或到期租约触发上述收尾。按实际持有租约的客户端进程判断，关闭浏览器标签页不一定代表其退出。 |
| `attach` 已送出，回执丢失或代理在写确认记录前崩溃 | 结果未知。只读对账。看到匹配行也不能认领或自动撤销。阻止同槽位重复登记，提示由获授权的管理者核对。 |
| 代理崩溃、系统重启或 vdsd 实例变化 | 加载恢复记录，只读对账。无记录、记录损坏或仅凭旧记录确认不了连续归属时，不写上游。确认目标缺失就结束旧操作。同址仍在则标记待核对。绝不扫描并清空全部登记。 |
| 撤销中断、超时或回执丢失 | 只读复查，确认已消失即可结束。仍有同址行时禁止自动重放撤销，避免删掉替换登记。只有能确定上次写入尚未发出且原归属连续时，才可重新走清理检查。 |
| 代理收到停止或关机通知 | 先停止创建新租约，限时收尾，保留未决阶段。不能依赖 `finally`、退出回调或关机时 vdsd 仍可用。见 [Windows 服务控制处理](https://learn.microsoft.com/en-us/windows/win32/services/service-control-handler-function)。 |

## 离线验收样本

[tests/fixtures/vds](../tests/fixtures/vds/) 下每个 `.jsonl` 文件是一条**合成的上游消息正文**。表中省略扩展名。`request-` 文件表示客户端发往 vDS 的协议形状，负例只用于离线验证拒绝策略，禁止直接转发。其他文件表示 vDS 回复。每个非空文件均为 UTF-8、无 BOM、每行一个对象并以 LF 结束。两个 `-empty` 文件严格为 0 字节。测试桩须另行标注传输成功或失败，不能将文件不存在或读失败当作空列表。

授权槽位 A 固定为 `02:00:00:00:00:01`，B 为未授权的 `02:00:00:00:00:02`。A 和 B 在主场景中同名，B 先登记且占用 `1-1`。Edge、仅 B 和空列表是独立场景。样本不含真实标识。表中“新增 HID”“进程死亡”等是测试桩输入，不能从报文字段推导。

| 场景 | 离线输入或回复顺序 | 必须断言 |
| --- | --- | --- |
| 空列表 | `request-list-targets` → `list-targets-empty`，`request-list` → `list-empty` | 传输成功则各为 0 条。无在线目标不登记。用同样空正文模拟断管时结果为未知。 |
| 正常 DS5 | `list-targets` → `list-before` → `request-attach` → `attach-ok` → `list-disconnected` → `list-connected` | 只登记 A，B 始终保留。A 尚未连接时不就绪，连接后缺少匹配的新 HID 仍不就绪。模拟正确新 HID 后才就绪。 |
| Edge | `list-targets-edge` → `list-empty` → `request-attach-edge` → `attach-edge-ok` → `list-edge-connected` | 模拟物理 PID 为 `0DF2`，只接受 `dse`，应用相同 HID 检查。 |
| 未授权调用或设备 | `list-targets-other-only`、`list-targets-offline`、`request-attach-other`、`request-detach-other` | 即使 B 在线或尚未登记，普通客户端也不能操作 B。模拟未授权身份申请 A 或释放他人租约同样拒绝。上游写操作计数为 0。 |
| 已登记与竞争 | 预检 `list-targets-registered` 或 `list-connected`。另模拟预检通过后收到 `attach-duplicate` | 预检命中时不登记。竞争失败时即使回显一致也不取得清理权。两者均不得撤销。 |
| 常见拒绝 | `attach-rejected`，`request-attach-fixed-port` → `attach-fixed-port-rejected`，`request-attach-missing-ports` → `attach-missing-ports` | 分别识别目标已消失、显式端口拒绝和必需字段缺失。代理正常路径只生成自动端口请求。 |
| 通用错误 | `request-list-unknown-field` → `error-list-unknown-field`，或 `error-daemon-stopping` | 错误对象不能当设备行或空列表。模拟超长、重复键、截断、两条 ACK、非布尔 `OK` 和传输超时时均不得宣布成功。 |
| 崩溃收尾或撤权 | `attach-ok` 后注入持有租约的客户端死亡或撤权 → `list-disconnected` 或 `list-connected` → `request-detach` → `detach-ok` → `list-before` | 在代理连续持有归属证据的场景下只撤销 A 一次。A 的虚拟 HID 消失后再恢复本地接管。B 的记录不变。 |
| 登记被替换或已撤销 | `list-profile-changed` 或 `list-before`，另模拟撤销返回 `detach-not-registered`，之后又见 `list-connected` | 旧租约永久失去清理权。配置变化或先发现缺失时撤销次数为 0，明确未登记后不再尝试。 |
| 写入结果未知 | 丢弃 `attach-ok` 或 `detach-ok`，也可在确认前模拟代理重启，随后返回 `list-connected` | 即使字节完全匹配预期配置，也只能报告待核对。不得自动补发登记、撤销或将旧会话交给新 PID。 |
