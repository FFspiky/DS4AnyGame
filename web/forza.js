import { $, icon, txt } from './common.js'

const help = {
  kick: '深踩升挡时，R2 先卸力再往回顶一下。半油门保留短脉冲。握把只调换挡冲击，100% 为原版。',
  adaptive: '沿用 0.6.1 的手感。L2 和 R2 同时回弹 100 毫秒，接近踩到底的一侧改用分区反馈。',
  pulse: '两个扳机都用 20 Hz 短脉冲。即使把油门踩到底，也保持相同的回弹节奏。',
  release: '沿用旧版手感，换挡时 R2 短暂卸力 40 毫秒，L2 保持原来的刹车阻力。',
}
const levels = [
  ['fh6-shift-strength', 'shift-value', 'fh6_shift_strength', 1],
  ['fh6-shift-grip', 'shift-grip-value', 'fh6_shift_grip', 1.25],
]
const demos = [
  ['shift-demo', 'shift', '试换挡 · 1.5 秒'],
  ['shift-compare', 'shift_r2', '对比 R2'],
]
let saving = false
let playing = null

function showLevel(slider, output, value) {
  slider.value = value
  const percent = Math.round(slider.valueAsNumber) + '%'
  slider.style.setProperty('--fraction', (slider.valueAsNumber / Number(slider.max)) * 100 + '%')
  slider.setAttribute('aria-valuetext', percent)
  txt(output, percent)
}

export function initShift(change, redraw) {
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
  for (const [id, output, key] of levels) {
    const slider = $(id)
    slider.oninput = () => {
      slider.dataset.editing = '1'
      showLevel(slider, output, slider.valueAsNumber)
    }
    slider.onpointercancel = () => {
      delete slider.dataset.editing
      redraw()
    }
    slider.onchange = async () => {
      const value = slider.valueAsNumber / 100
      delete slider.dataset.editing
      await save('settings', { [key]: value })
    }
  }
  $('fh6-shift-mode').onchange = (e) => save('settings', { fh6_shift_mode: e.target.value })
  for (const [id, kind] of demos) {
    $(id).onclick = () => (playing === kind ? save('test/cancel', {}) : save('test', { kind }))
  }
}

export function showShift(s, visible) {
  $('fh6-shift').hidden = !visible || !s
  if (!visible || !s) return
  const mode = s.fh6_shift_mode || 'kick'
  const legacy = mode === 'release'
  const kick = mode === 'kick'
  const compare = s.test === 'shift_r2'
  const muted = !legacy && s.fh6_shift_strength === 0
  $('fh6-shift-mode').disabled = saving || compare
  if (!saving) $('fh6-shift-mode').value = mode
  for (const [id, output, key, fallback] of levels) {
    const slider = $(id)
    slider.disabled = saving || legacy || compare
    if (!saving && !slider.dataset.editing) showLevel(slider, output, (s[key] ?? fallback) * 100)
  }
  $('shift-level').hidden = legacy
  $('shift-grip').hidden = !kick
  $('shift-compare').hidden = !kick && !compare
  txt('shift-help', muted ? '换挡回弹已关闭，保留日常踏板阻力。握把冲击单独控制。' : help[mode])
  const hint = !$('offline').hidden
    ? '本机服务未连接'
    : !s.device.connected
      ? '请先连接手柄'
      : !s.enabled
        ? '请先恢复反馈'
        : ['native', 'usb'].includes(s.mode)
          ? '原生模式下不能试用'
          : s.telemetry?.active
            ? '请先暂停驾驶'
            : s.routing.game && (s.routing.game.steam_id || s.routing.game.id) !== 2483190
              ? '请先退出其他游戏'
              : s.test && !demos.some(([, kind]) => kind === s.test)
                ? '另一项测试正在运行'
                : !s.trigger_strength
                  ? '控制台的扳机力度为零'
                  : ''
  for (const [id, kind, label] of demos) {
    const live = s.test === kind
    const button = $(id)
    if ((playing === kind) !== live) {
      button.querySelector('svg').replaceWith(icon(live ? 'Square' : 'Play'))
    }
    button.disabled = saving || (!live && (!!s.test || !!hint || (kind === 'shift_r2' && muted)))
    txt(id + '-title', live ? '结束测试' : label)
  }
  playing = s.test
  const tip = legacy
    ? '按住 R2，体验两次卸力'
    : kick && !muted && s.test !== 'shift'
      ? '对比时按住 R2 到底，先旧版再新版，握把静音'
      : '轻扣或压到底，体验两次换挡'
  txt('shift-demo-hint', hint || tip)
}
