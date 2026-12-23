import { api, button, dialog } from './common.js'

const serviceStates = {
  uninstalled: ['未安装', '为当前用户和蓝牙手柄授权，重启电脑后仍可自动切换。'],
  stopped: ['服务已停止', '修复授权服务后可恢复自动桥接。'],
  unreachable: ['服务无响应', '无法连接授权服务，请稍后重试或修复。'],
  checking: ['检查中', '正在核对授权服务和手柄。'],
  mismatch: ['手柄不匹配', '请连接已绑定的手柄，或重新授权绑定当前手柄。'],
  review: ['需核对', '未能确认登记归属。请在原 vDS 管理程序中核对并释放手柄。'],
  cleanup: ['恢复中', '后台正在恢复手柄连接，请稍候。'],
  busy: ['服务忙碌', '原生桥接正被占用，请稍后重试。'],
  ready: ['已授权', '仅绑定当前 Windows 用户和这只蓝牙手柄，重启电脑仍有效。'],
  incompatible: ['版本不兼容', '请修复授权服务以更新版本。'],
  disabled: ['服务已禁用', '当前环境未启用授权服务。'],
}
const transitions = ['checking', 'releasing', 'attaching', 'verifying', 'reconnecting', 'stopping']
const labels = {
  install: '一次授权',
  repair: '修复授权服务',
  rebind: '重新绑定',
  remove: '卸载授权服务',
  download: '获取 vDS',
}

// A running broker, a matching controller and permission for this process are distinct.
// Only can_bridge decides whether to skip authorization on a new server.
export function nativeView(s, task = '') {
  const n = s.native,
    b = n.broker,
    d = s.device
  const usb = d.connected && d.transport === 'USB' && !n.active
  const bluetooth = d.connected && d.transport === 'Bluetooth'
  const can = n.installed && n.can_bridge === true
  const pending = !!(b?.pending || task)
  const release = !!(n.cleanup_pending || n.state === 'cleanup_pending')
  const recovering = !!(b?.cleanup || b?.state === 'cleanup')
  const moving = transitions.includes(n.state)
  const busy = !!(b?.busy || b?.state === 'busy')
  const checking = b?.state === 'checking'
  const playing = !!s.routing.game
  const mismatch = b?.state === 'mismatch' || (b?.state === 'ready' && b.controller_matches === false)
  const ready = !!(b?.ready && !mismatch && !recovering)
  const service = b?.review ? 'review' : recovering ? 'cleanup' : mismatch ? 'mismatch' : b?.state
  let [serviceLabel, serviceNote] = serviceStates[service] || ['不可用', '请更新本机服务以使用一次授权。']
  if (service === 'ready' && b.controller_matches == null) {
    serviceLabel = '服务就绪'
    serviceNote = '仅对已绑定的手柄生效，重启电脑后仍有效。'
  }
  let progress = '',
    short = ''
  if (task === 'remove') [short, progress] = ['卸载中', '正在卸载授权服务']
  else if (task === 'mode' || moving) [short, progress] = ['切换中', '正在切换输入模式']
  else if (pending) [short, progress] = ['授权中', '正在等待 Windows 授权或服务响应']
  else if (b?.review) [short, progress] = ['需核对', '请先在 vDS 中核对登记状态']
  else if (recovering) [short, progress] = ['恢复中', '后台正在恢复手柄连接']
  else if (release) [short, progress] = ['待释放', '请先在诊断页释放手柄']
  else if (busy && !n.active) [short, progress] = ['桥接忙碌', '原生桥接正被占用，请稍后重试']
  else if (checking && !n.active) [short, progress] = ['核对中', '正在核对手柄授权']

  const operationLock =
    progress ||
    (n.active || n.registered || s.mode === 'native' || busy
      ? '请先退出原生桥接'
      : playing
        ? '请退出游戏后再授权'
        : '')
  const lock = operationLock || (!bluetooth ? '请先连接蓝牙手柄' : '')
  const actions = []
  const add = (id, reason = '') => {
    const needPad = !['remove', 'download'].includes(id)
    actions.push({ id, label: labels[id], reason: (needPad ? lock : operationLock) || reason })
  }
  const checkingService = b?.installed && (checking || busy || n.active || b.pending)
  if (!n.installed) add('download')
  else if (b && !ready && !release && !recovering && !checkingService) {
    const id = !b.installed ? 'install' : mismatch ? 'rebind' : 'repair'
    add(id, !b.setup_ready || service === 'disabled' ? '授权安装程序不可用' : '')
  }
  const primary = actions[0]
  if (b?.installed) add('remove', b.setup_ready ? '' : '授权安装程序不可用')

  let label = !n.installed ? '缺少 vDS' : !b || service === 'uninstalled' ? '待授权' : serviceLabel
  let guide = primary?.reason ? primary.reason + '。' : serviceNote
  let tone = 'warn'
  if (progress) {
    label = short
    guide = progress + '。'
  } else if (n.active || usb) {
    label = n.active ? '原生已连接' : 'USB 直连'
    guide = n.active ? '原生桥接已连接，保持手柄开启。' : '保持 USB 连接，无需授权。'
    tone = 'good'
  } else if (!bluetooth) {
    label = '等待蓝牙连接'
    guide = '连接蓝牙手柄以检查授权，也可通过 USB 直连。'
    tone = ''
  } else if (can) {
    label = b?.controller_matches == null ? '服务就绪' : '原生已授权'
    guide = '自动切换时无需再次授权，请保持已绑定的手柄连接。'
    tone = 'good'
  } else if (!n.installed && !primary.reason) {
    guide = '先安装 vDS 驱动，再为蓝牙手柄授权。'
  } else if (ready) {
    label = '桥接不可用'
    guide = '请在诊断页检查原生桥接状态。'
  }
  return {
    can,
    usb,
    label,
    guide,
    tone,
    progress,
    primary,
    setup: !can && !usb && !n.active ? primary : null,
    actions,
    lock,
    release,
    serviceLabel: pending && task !== 'mode' ? short : serviceLabel,
    serviceNote: pending && task !== 'mode' ? progress + '。' : serviceNote,
    ready,
    // Keep the exit path available while an active service owns the physical pad.
    switching: pending || moving || (busy && !n.active && !release),
    retry: release && !pending && !moving && !busy && !recovering,
    modeReason: !s.enabled
      ? '请先恢复反馈'
      : usb
        ? ''
        : progress || (!bluetooth ? '请先连接蓝牙手柄' : !can ? lock : ''),
  }
}

export function nativeButton(action, request, secondary = false) {
  const glyph = action.id === 'download' ? 'Download' : action.id === 'remove' ? 'Trash2' : 'ShieldCheck'
  const node = button(
    action.label,
    glyph,
    () => request(action.id),
    secondary ? 'text secondary' : 'button primary',
  )
  node.dataset.nativeAction = action.id
  node.disabled = !!action.reason
  node.toggleAttribute('data-locked', node.disabled)
  if (action.reason) node.title = action.reason
  return node
}

// Called only by a user action. Never request elevation from polling or routing.
export function confirmNative(id, login) {
  if (id === 'remove')
    return dialog(
      '卸载授权服务',
      '确认 Windows 授权后，将移除后台桥接服务、手柄绑定及本程序的登录启动项。保留 vDS 驱动，其他反馈功能可继续使用。',
      '确认卸载',
      true,
    )
  const install = id === 'install'
  return dialog(
    install ? '原生桥接一次授权' : labels[id],
    (install ? '请在 Windows 授权窗口确认安装。' : '需再次确认 Windows 授权，将替换原绑定。') +
      '仅绑定当前 Windows 用户和当前蓝牙手柄。\n\n' +
      '重启电脑后授权仍有效。登录后运行控制台即可自动切换，游戏识别和反馈使用普通权限。可在“诊断 → 输入与桥接”卸载。',
    install ? '安装并授权' : labels[id],
    true,
    login?.available ? install || login.enabled : null,
  )
}

export function sendNative(id, startAtLogin) {
  if (!['install', 'repair', 'rebind', 'remove'].includes(id)) throw new Error('未知的授权操作')
  return api(
    'native/setup',
    { action: id === 'remove' ? 'remove' : 'install', start_at_login: startAtLogin },
    120000,
  )
}
