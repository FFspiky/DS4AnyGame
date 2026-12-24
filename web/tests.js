import { $, elem, icon, all, badge, txt, inputKey } from './common.js'

const trigger = (label) =>
  '<path d="M8 24.5c-3 0-4.2-2-3.4-5l2-8.5c.5-2 1.7-3 4-3.5l13-3c2.3-.4 3.4.5 4.1 2.6l3.6 12.4c1 3-.1 5-3 5z"/><path d="M10 28h16" opacity=".55"/><text x="17.6" y="19.5" text-anchor="middle" fill="currentColor" stroke="none" font-size="11" font-weight="740">' +
  label +
  '</text>'
const hand = (flip) =>
  '<g transform="' +
  (flip ? 'translate(36,0) scale(-1,1)' : '') +
  '"><path d="M21 6.5C17 6 13.4 6.9 12 11c-1.5 4-2.1 8.7-2.2 12-.1 4.8 3.2 6 5.8 2.4l3.7-5.2h6.4"/><path d="M21 6.5 19 13l4.6 7M13 12.3h4.5m-2.2-2.2v4.5"/><path d="M7 12.3q-3 3.5-1.2 8m-1.9-10q-4.7 4.6-2 11.6" opacity=".7"/><text fill="currentColor" stroke="none" x="' +
  (flip ? -30 : 29) +
  '" y="14.5" font-size="10" font-weight="720" text-anchor="middle" transform="' +
  (flip ? 'scale(-1,1)' : '') +
  '">' +
  (flip ? 'R' : 'L') +
  '</text></g>'
const art = {
  left: trigger('L2'),
  right: trigger('R2'),
  haptic_left: hand(false),
  haptic_right: hand(true),
  recoil:
    '<path d="M2 17h5l2-7 4 14 5-20 4.5 23 3.4-15 2.5 8 2-3H34"/><path d="M4 6h4m21 20h3" opacity=".6"/>',
  bow: '<path d="M8 3c16 4 17.5 20 0 26m0-26L14 16 8 29M4 16h27m-6-6 6 6-6 6"/><path d="m2.5 12 4 4-4 4" opacity=".6"/>',
  shift:
    '<path d="M8 26V7m10 19V7m9 9V7M8 16h19"/><circle cx="8" cy="5" r="2.3"/><circle cx="18" cy="5" r="2.3"/><circle cx="27" cy="5" r="2.3"/><path d="m23 24 4 4 5-8"/>',
  brake:
    '<circle cx="18" cy="16" r="9.5"/><path d="M7 6a15 15 0 0 0 0 20M29 6a15 15 0 0 1 0 20M18 11v6m0 4v.1"/>',
  road: '<path d="M3 28 12 4m21 24L24 4M18 5v4m0 5v4m0 6v4M4 15h4m20-3h3"/>',
  charge: '<path d="m20 2-14 17h10l-2 11 15-18H18z"/>',
  reload: '<path d="M29 13a11 11 0 0 0-19-5l-4 4m0 0V4m0 8h8M7 19a11 11 0 0 0 19 5l4-4m0 0v8m0-8h-8"/>',
  damage: '<path d="M18 3 6 7v9q1 9 12 14 11-5 12-14V7zM12 17h4l2-5 2 9 2-4h3"/>',
}
const tests = [
  ['left', '左扳机阻力', 'L2 分段阻力', 0],
  ['right', '右扳机击发', 'R2 扣动与突破', 0],
  ['haptic_left', '左握把触觉', '80 Hz 低频', 1],
  ['haptic_right', '右握把触觉', '150 Hz 高频', 1],
  ['recoil', '连发后坐力', '连续短脉冲', 2],
  ['bow', '弓弦张力', '逐渐拉满再松弦', 3],
  ['shift', '换挡冲击', '按住扳机，体验两次换挡', 3],
  ['brake', '紧急制动', '重刹打滑脉冲', 3],
  ['road', '左右路肩', '左侧到右侧', 3],
  ['charge', '蓄力释放', '振幅和频率上升', 0],
  ['reload', '更换弹匣', '三段机械反馈', 1],
  ['damage', '受击冲击', '低频快速衰减', 2],
]
const colors = ['var(--purple)', 'var(--aqua)', '#f09e75', '#75a7ff']
const keyNames = [
  '↑',
  '→',
  '↓',
  '←',
  '□',
  '×',
  '○',
  '△',
  'L1',
  'R1',
  'L2',
  'R2',
  'L3',
  'R3',
  '创建',
  '菜单',
  'PS',
  '触板',
]
let current = null,
  canTest = false
export function initTests(action) {
  const append = (list, values, lab) => {
    for (const [id, title, desc, color] of values) {
      const btn = elem('button', 'test-button')
      btn.style.setProperty('--tint', colors[color])
      btn.dataset.test = id
      const img = elem('span', 'test-icon')
      img.innerHTML =
        '<svg viewBox="0 0 36 32" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        art[id] +
        '</svg>'
      const play = elem('span', 'play')
      play.append(icon('Play'))
      const caption = elem('span')
      caption.append(elem('strong', '', title))
      if (lab) caption.append(elem('small', '', desc))
      btn.append(img, play, caption)
      btn.onclick = () => action(current === id ? null : id)
      btn.disabled = true
      list.append(btn)
    }
  }
  append($('quick-list'), tests.slice(0, 6), false)
  append($('lab-tests'), tests, true)
  for (const side of ['l', 'r']) {
    const stick = elem('div', 'stick'),
      plane = elem('div', 'stick-plane'),
      dot = elem('b')
    dot.id = side + '-stick'
    plane.append(dot)
    const note = elem('span')
    note.id = side + '-axes'
    stick.append(plane, note)
    $('sticks').append(stick)
  }
  $('keys').append(...keyNames.map((n) => elem('span', '', n)))
  $('vector').append(
    ...['', 'X', 'Y', 'Z', '陀螺仪', '—', '—', '—', '加速度', '—', '—', '—'].map((x) =>
      elem('span', '', x),
    ),
  )
  $('cancel').onclick = () => action(null)
}
export function testsStatus(s, online) {
  const d = s?.device
  canTest = online && s?.enabled && d?.connected && !['native', 'usb'].includes(s?.mode)
  const why = !online
    ? '本机服务未连接'
    : !s.enabled
      ? '请先恢复反馈'
      : ['native', 'usb'].includes(s.mode)
        ? '原生模式下由游戏控制手感'
        : !d.connected
          ? '请先连接手柄'
          : ''
  for (const b of all('[data-test]')) {
    b.disabled = !canTest
    b.title = why || '点击播放 1.5 秒，再次点击结束'
  }
  badge('lab-state', why || '已连接', canTest ? 'good' : '')
  if (!canTest) playing(null)
}
export function playing(id) {
  if (current === id) return
  current = id
  for (const b of all('[data-test]')) {
    const on = id === b.dataset.test
    b.classList.toggle('playing', on)
    b.setAttribute('aria-pressed', String(on))
    b.querySelector('.play').replaceChildren(icon(on ? 'Square' : 'Play'))
  }
  $('cancel').disabled = !id
}
export function labFrame(s) {
  for (const side of ['l', 'r']) {
    const x = s[side + 'x'],
      y = s[side + 'y']
    const dot = $(side + '-stick')
    dot.style.left = ((x ?? 127.5) * 100) / 255 + '%'
    dot.style.top = ((y ?? 127.5) * 100) / 255 + '%'
    txt(side + '-axes', (side === 'l' ? '左' : '右') + '摇杆  ' + (x ?? '—') + ' / ' + (y ?? '—'))
  }
  const flags = inputKey(s)
  for (let i = 0; i < flags.length; i++) $('keys').children[i].classList.toggle('down', !!flags[i])
  const finger = $('touch').firstElementChild
  finger.hidden = !s.touch?.active
  if (!finger.hidden) {
    finger.style.left = (s.touch.x / 1919) * 100 + '%'
    finger.style.top = (s.touch.y / 1079) * 100 + '%'
  }
  txt('touch-label', finger.hidden ? '未触摸' : s.touch.x + ' / ' + s.touch.y)
  for (let k = 0; k < 3; k++) {
    txt($('vector').children[k + 5], s.gyro?.[k] ?? '—')
    txt($('vector').children[k + 9], s.accel?.[k] ?? '—')
  }
}
