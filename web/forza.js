import { $, icon, txt } from './common.js'

const help = {
  adaptive: '换挡时 L2 和 R2 同时回弹 100 毫秒。油门或刹车接近踩到底时，对应扳机切换为强阻力。',
  pulse: '两个扳机都用 20 Hz 短脉冲。即使把油门踩到底，也保持相同的回弹节奏。',
  release: '沿用旧版手感，换挡时 R2 短暂卸力 40 毫秒，L2 保持原来的刹车阻力。',
}
let saving = false
let playing = false

function showLevel(value) {
  const slider = $('fh6-shift-strength')
  const percent = Math.round(value) + '%'
  slider.value = value
  slider.style.setProperty('--fraction', percent)
  slider.setAttribute('aria-valuetext', percent)
  txt('shift-value', percent)
}

export function initShift(change, redraw) {
  const slider = $('fh6-shift-strength')
  async function save(path, data) {
    if (saving || !$('offline').hidden) return
    saving = true
    redraw()
    try {
      await change(path, data)
    } finally {
      saving = false
      redraw()
    }
  }
  slider.oninput = () => {
    slider.dataset.editing = '1'
    showLevel(slider.valueAsNumber)
  }
  slider.onpointercancel = () => {
    delete slider.dataset.editing
    redraw()
  }
  slider.onchange = async () => {
    const value = slider.valueAsNumber / 100
    delete slider.dataset.editing
    await save('settings', { fh6_shift_strength: value })
  }
  $('fh6-shift-mode').onchange = (e) => save('settings', { fh6_shift_mode: e.target.value })
  $('shift-demo').onclick = () => (playing ? save('test/cancel', {}) : save('test', { kind: 'shift' }))
}

export function showShift(s, visible) {
  $('fh6-shift').hidden = !visible || !s
  if (!visible || !s) return
  const mode = s.fh6_shift_mode || 'adaptive'
  const slider = $('fh6-shift-strength')
  const button = $('shift-demo')
  const legacy = mode === 'release'
  $('fh6-shift-mode').disabled = saving
  slider.disabled = saving || legacy
  if (!saving) {
    $('fh6-shift-mode').value = mode
    if (!slider.dataset.editing) showLevel((s.fh6_shift_strength ?? 1) * 100)
  }
  $('shift-level').hidden = legacy
  txt(
    'shift-help',
    !legacy && s.fh6_shift_strength === 0 ? '换挡回弹已关闭，保留原有踏板阻力和握把震动。' : help[mode],
  )
  const live = s.test === 'shift'
  if (playing !== live) {
    playing = live
    button.querySelector('svg').replaceWith(icon(live ? 'Square' : 'Play'))
  }
  const hint = !s.device.connected
    ? '请先连接手柄'
    : !s.enabled
      ? '请先恢复反馈'
      : ['native', 'usb'].includes(s.mode)
        ? '原生模式下不能试用'
        : s.telemetry?.active
          ? '请先暂停驾驶'
          : s.routing.game && s.routing.game.id !== 2483190
            ? '请先退出其他游戏'
            : s.test && !live
              ? '另一项测试正在运行'
              : !s.trigger_strength
                ? '控制台的扳机力度为零'
                : ''
  button.disabled = saving || (!live && !!hint)
  txt('shift-demo-title', live ? '结束测试' : '试换挡 · 1.5 秒')
  txt('shift-demo-hint', hint || (legacy ? '按住 R2，体验两次卸力' : '轻扣或压到底，体验两次换挡'))
}
