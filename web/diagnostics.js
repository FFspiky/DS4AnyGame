import { $, elem, button, fmtTime, badge, modes, txt } from './common.js'
import { nativeButton } from './native.js'
let lastLog = '',
  bridgeKey = ''
const names = { forza: 'Forza 遥测', f1: 'F1 遥测', dsx: 'DSX 插件', events: '游戏事件' }
const states = {
  idle: '待机',
  checking: '检查设备',
  releasing: '释放手柄',
  attaching: '正在注册',
  verifying: '等待 USB 设备',
  active: '已验证',
  reconnecting: '正在重连',
  error: '未连接',
  cleanup_pending: '待清理',
  stopping: '正在退出',
}
function fill(id, items) {
  const list = $(id)
  const key = JSON.stringify(items)
  if (list.dataset.key === key) return
  list.dataset.key = key
  list.replaceChildren(
    ...items.map(([name, value]) => {
      const item = elem('div')
      item.append(elem('dt', '', name), elem('dd', '', value))
      return item
    }),
  )
}
export function activityLabel(value) {
  return value === true ? '有活动' : value === false ? '未检出' : '未知'
}
export function clearNativeDiagnostics() {
  if ($('activity-note').hidden) return
  $('activity-note').hidden = true
  badge('diag-link', '服务离线', 'warn')
  fill('device-details', [])
  fill('bridge-details', [])
  txt('bridge-note', '')
}
export function initDiagnostics(change) {
  $('f1-form').onsubmit = async (e) => {
    e.preventDefault()
    const field = $('f1-port'),
      value = Number(field.value)
    if (await change('settings', { f1_port: value }, '已更新 F1 遥测端口')) {
      if (value === Number(field.value)) {
        delete field.dataset.editing
        field.blur()
      }
    }
  }
  $('f1-port').oninput = () => ($('f1-port').dataset.editing = '1')
  $('port-form').onsubmit = async (e) => {
    e.preventDefault()
    const next = Number($('port').value)
    if (await change('settings', { forza_port: next }, '已更新赛车遥测端口')) {
      if (next === Number($('port').value)) {
        delete $('port').dataset.editing
        $('port').blur()
      }
    }
  }
  $('port').oninput = () => {
    $('port').dataset.editing = '1'
    const port = Number($('port').value)
    txt(
      'port-note',
      port >= 5200 && port <= 5300 ? '地平线 6 建议避开 5200 至 5300。' : '游戏中的端口需要与此处一致。',
    )
  }
}
export function diagnostics(s, change, bridge, requestNative) {
  const d = s.device,
    n = s.native
  const connected = d.connected || n.active
  badge(
    'diag-link',
    n.active
      ? '虚拟 USB 在线'
      : d.connected
        ? d.transport === 'Bluetooth'
          ? '蓝牙已连接'
          : 'USB 已连接'
        : '未连接',
    connected ? 'good' : '',
  )
  $('activity-note').hidden = !n.active
  const readings = n.active
    ? [
        ['输入转发', activityLabel(n.activity?.input)],
        ['HID 回传', activityLabel(n.activity?.hid)],
        ['PCM 数据', activityLabel(n.activity?.pcm)],
      ]
    : [
        ['本次连接', d.connected ? fmtTime(d.connected_seconds) : '—'],
        ['输入频率', d.connected ? d.input_hz + ' Hz' : '—'],
        ['剩余电量', d.input.battery == null ? '—' : d.input.battery + '%'],
      ]
  fill('device-details', [
    ...readings,
    ['蓝牙保活', d.keepalives + ' 次'],
    ['意外断开', d.disconnects + ' 次'],
    ['输入异常', d.invalid_reports + ' 包'],
    ['输出报告', d.writes + ' 包'],
    ['触觉输出', d.haptic_packets + ' 包'],
    ['振动间隔超 25 ms', (d.active_gaps ?? 0) + ' 次'],
    ['振动最长间隔', d.active_max_ms ? d.active_max_ms + ' ms' : '—'],
  ])
  if (document.activeElement !== $('port') && !$('port').dataset.editing) $('port').value = s.forza_port
  if (document.activeElement !== $('f1-port') && !$('f1-port').dataset.editing)
    $('f1-port').value = s.f1_port
  const rec = $('receivers')
  rec.replaceChildren(
    ...Object.entries(s.sources).map(([key, info]) => {
      const row = elem('div', 'receiver')
      const label = info.active ? '接收中' : info.bound ? '监听中' : '未监听'
      row.append(
        elem('span', '', names[key]),
        elem('span', 'note', 'UDP ' + info.port),
        elem(
          'span',
          'right ' + (info.error ? 'warning' : info.active ? 'ok' : ''),
          label + ' · ' + info.packets,
        ),
      )
      if (info.error) row.append(elem('div', 'small', info.error))
      return row
    }),
  )
  if (s.assetto?.watching) {
    const row = elem('div', 'receiver')
    row.append(
      elem('span', '', 'AC / ACC'),
      elem('span', 'note', '共享内存'),
      elem(
        'span',
        'right',
        s.vehicle_source === 'assetto' ? '接收中 · ' + s.assetto.samples : '等待车辆',
      ),
    )
    if (s.assetto.error) row.append(elem('div', 'small', s.assetto.error))
    rec.append(row)
  }
  const broker = n.broker
  let bridgeState = bridge.can ? '可用' : '不可用'
  if (n.state !== 'idle' && states[n.state]) bridgeState = states[n.state]
  if (bridge.usb) bridgeState = 'USB 直连'
  if (n.active) bridgeState = '已连接'
  fill('bridge-details', [
    ['输入模式', modes[s.mode]],
    ['虚拟 Xbox', d.xinput ? '已连接' : d.xinput_error ? '不可用' : '未启用'],
    ['vDS 驱动', n.installed ? '已安装' : '未安装'],
    ['原生桥接', bridgeState],
    ['本次进程', n.admin ? '管理员' : '普通权限'],
    ['音频增强', s.audio_status],
    ...(broker?.version ? [['授权服务版本', broker.version]] : []),
  ])
  const message =
    (n.cleanup_pending && n.error) ||
    d.error ||
    d.xinput_error ||
    n.error ||
    (n.active ? '已确认原生桥接和虚拟 USB 手柄。' : '使用原生反馈时，请为对应游戏关闭 Steam 输入。')
  txt('bridge-note', message)
  const tone = bridge.ready && !bridge.progress ? 'good' : broker?.installed ? 'warn' : ''
  badge('service-state', bridge.serviceLabel, tone)
  const error = broker?.error
  $('service-error').hidden = !error || error === message
  txt('service-error', error)
  const reason = bridge.actions.find((a) => a.reason)?.reason
  let note = !n.installed ? '蓝牙原生桥接需要先安装 vDS 驱动。' : bridge.serviceNote
  if (error && n.installed && !broker.pending) note = ''
  if (reason && !bridge.progress) note += ' ' + reason + '。'
  $('service-note').hidden = !note
  txt('service-note', note.trim())
  const key = JSON.stringify([bridge.actions, bridge.release, bridge.retry])
  if (key !== bridgeKey) {
    bridgeKey = key
    const buttons = bridge.actions.map((a) => nativeButton(a, requestNative, a !== bridge.primary))
    if (bridge.release) {
      const retry = button('重试释放手柄', 'RotateCcw', () => change('mode', { mode: 'steam' }))
      retry.disabled = !bridge.retry
      buttons.unshift(retry)
    }
    $('bridge-actions').replaceChildren(...buttons)
  }
  const current = JSON.stringify(s.logs)
  if (lastLog !== current) {
    $('logs').replaceChildren(
      ...s.logs.map(({ time, text }) => {
        const row = elem('li')
        row.append(elem('time', '', time), elem('span', '', text))
        return row
      }),
    )
    lastLog = current
  }
}
