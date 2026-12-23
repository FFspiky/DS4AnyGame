import { $, badge, dialog, txt } from './common.js'
import { equipmentPanel, initEquipment } from './equipment.js'

const demos = {
  demo_eldenring: '右手弓阻力与三种条长变化',
  demo_sekiro: '两次架势上涨与生命减少',
  demo_wukong: '棍势升层与蓄力转重棍',
  demo_titanfall2: '铁驭连射与泰坦开火',
}
let demo = null
let pendingDemo = false
const states = {
  waiting: ['等待中', ''],
  active: ['接收中', 'good'],
  off: ['已关闭', ''],
  unavailable: ['不可用', 'warn'],
}
const saving = new Set()
let hudGame = null
let equipment = null

export const hasSignals = (g) => !!g?.signals && Object.keys(g.signals).length > 0

function syncSwitch() {
  const input = $('game-hud')
  const pending = saving.has(hudGame?.id)
  const checked = hudGame?.signals.enabled === true
  if (input.checked !== checked) input.checked = checked
  input.disabled = !hudGame || pending
  $('hud-option').hidden = !hudGame
  equipmentPanel(equipment, pending)
}

export function initGameSignals(postChange, refresh) {
  initEquipment(postChange)
  $('signals-demo').onclick = async () => {
    const selected = demo
    if (pendingDemo || !selected || $('signals-demo').disabled || !$('offline').hidden) return
    pendingDemo = true
    $('signals-demo').disabled = true
    try {
      await postChange('test', { kind: selected }, '正在演示手感 · 1.5 秒后自动结束')
    } finally {
      pendingDemo = false
      await refresh()
    }
  }
  $('game-hud').onchange = async (event) => {
    const g = hudGame
    const hud = event.target.checked
    // Keep the switch on the saved value until consent and the write both succeed.
    syncSwitch()
    if (!g || saving.has(g.id) || !$('offline').hidden || hud === (g.signals.enabled === true)) return
    if (hud) {
      const icons = equipment?.game.id === g.id
      const confirmed = await dialog(
        '开启状态栏识别？',
        '仅限单人离线使用。此授权只适用于「' +
          g.title +
          '」。\n\n' +
          (icons
            ? '仅在游戏位于前台时读取生命、专注和精力条的局部区域。如已记住装备图标，还会读取已录入侧的图标区域。'
            : '只在本游戏窗口位于前台时读取状态栏局部区域，识别生命和自身架势条的长度变化。') +
          '切出窗口即停止，不保存或上传画面。\n\n' +
          (icons ? '状态条不能确认动作结果。记住装备图标需另行确认。' : '无法确认完美格挡或武器类别。') +
          '可随时在本游戏的“游戏状态”中关闭。',
        '仅为本游戏开启',
        true,
      )
      if (
        !confirmed ||
        !hudGame ||
        hudGame.id !== g.id ||
        hudGame.title !== g.title ||
        icons !== (equipment?.game.id === g.id) ||
        hudGame.signals.enabled === true ||
        !$('offline').hidden ||
        saving.has(g.id)
      )
        return
    }
    saving.add(g.id)
    syncSwitch()
    try {
      const ok = await postChange(
        'routing',
        { key: g.id, hud },
        '已' + (hud ? '开启' : '关闭') + '「' + g.title + '」的状态栏识别',
      )
      if (ok) {
        // A library refresh may have replaced the object while the dialog was open.
        const saved = hudGame?.id === g.id ? hudGame : g
        saved.signals.enabled = hud
        await refresh()
      }
    } finally {
      saving.delete(g.id)
      syncSwitch()
    }
  }
}

// Update live text independently of the route cache. The switch keeps its DOM identity.
export function gameSignals(g, status, examples) {
  const live = status?.game_signals
  const info = hasSignals(g) ? g.signals : null
  const panel = $('game-signals')
  if (!info && panel.hidden) return
  panel.hidden = !info
  hudGame = info?.hud === true && !examples ? g : null
  // Top-level equipment has no game ID of its own and belongs only to Elden Ring.
  equipment = !examples && g?.id === 1245620 && info?.equipment === true ? { game: g, status } : null
  syncSwitch()
  if (!info) return

  demo = Object.hasOwn(demos, info.demo) ? info.demo : null
  const direct = ['native', 'usb'].includes(status?.mode)
  const ready = !examples && !direct && !!status?.enabled && !!status?.device?.connected
  const demoButton = $('signals-demo')
  demoButton.disabled = !ready || !demo || pendingDemo
  const notice = examples
    ? '预览模式'
    : direct
      ? '原生模式由游戏控制'
      : !status?.enabled
        ? '请先恢复反馈'
        : !status?.device?.connected
          ? '等待手柄'
          : ''
  txt('signals-demo-label', '试手感 · 1.5 秒')
  txt('signals-demo-caption', (notice ? notice + ' · ' : '') + '模拟演示　' + (demos[demo] || ''))
  const guide = $('signals-guide')
  const link =
    demo && info.demo === 'demo_' + info.guide
      ? 'https://github.com/FFspiky/DS4AnyGame/blob/main/docs/' + info.guide + '.zh-CN.md'
      : ''
  guide.hidden = !link
  if (link && guide.href !== link) guide.href = link
  txt('signals-title', info.title)
  txt('signals-description', info.description)
  txt('signals-notes', info.notes)
  $('signals-notes').hidden = !info.notes

  const match = !examples && live && live.id === g.id && Object.hasOwn(states, live.state) ? live : null
  const idle = examples ? '示例' : info.hud && !info.enabled ? '已关闭' : '等待游戏'
  const [label, tone] = match ? states[match.state] : [idle, '']
  badge('signals-state', label, tone)
  const last = match?.state === 'active' || match?.state === 'waiting' ? match.last : ''
  txt('signals-source', match?.source)
  txt('signals-message', match?.message)
  txt('signals-last', last)
  $('signals-current').hidden = !match?.source && !match?.message
  $('signals-event').hidden = !last
  $('signals-live').hidden = $('signals-current').hidden && !last
}
