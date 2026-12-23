import { $, all, elem, icon, badge, txt, toast, api, dialog } from './common.js'
import { initGames, gamesStatus, setGames } from './games.js'
import { initTests, testsStatus, playing, labFrame } from './tests.js'
import { diagnostics, initDiagnostics, clearNativeDiagnostics, activityLabel } from './diagnostics.js'
import { nativeView, confirmNative, sendNative } from './native.js'

const pages = { home: '控制台', games: '游戏库', lab: '手感测试', system: '连接诊断' }
const levels = [
  ['strength', '握把强度', 'AudioWaveform'],
  ['trigger_strength', '扳机力度', 'Mouse'],
  ['road_strength', '路感强度', 'CarFront'],
]
const notes = {
  usb: 'USB 直连，游戏直接控制扳机和触觉。',
  steam: '保留 Steam 输入，由游戏数据驱动反馈。',
  xinput: '模拟 Xbox 手柄，接收游戏的震动信号。',
  native: '由游戏直接控制扳机和触觉，暂时停用自定义设置。',
}
let s = null,
  online = false,
  nativeOnline = false,
  stream = null,
  stage = null,
  loadingModel = false,
  page = 'home',
  latest = null
let pending = 0,
  nativeTask = '',
  seq = 0,
  refreshing = false,
  quitting = false,
  nextTimer = null,
  sessionID = null,
  receivedAt = 0
let libVersion = null,
  refreshGames = false,
  points = [],
  lastDraw = 0,
  holdLabel = '',
  holdUntil = 0,
  prevKey = ''
const root = document.documentElement
all('[data-i]').forEach((node) => node.replaceWith(icon(node.dataset.i)))
const setTheme = (name) => {
  root.dataset.theme = name
  const dark = name === 'dark'
  $('theme').replaceChildren(icon(dark ? 'Sun' : 'Moon'))
  const next = dark ? '切换到浅色' : '切换到深色'
  $('theme').setAttribute('aria-label', next)
  $('theme').title = next
  document.querySelector('meta[name=theme-color]').content = dark ? '#0d0e13' : '#f2f3f8'
  plot(true)
}
$('credits').onclick = () => $('credits-dialog').showModal()
$('close-credits').onclick = () => $('credits-dialog').close()
$('theme').onclick = () => {
  const name = root.dataset.theme === 'dark' ? 'light' : 'dark'
  setTheme(name)
  try {
    localStorage.setItem('dsa.theme', name)
  } catch {
    // Theme still applies for this tab when browser storage is disabled.
  }
}
setTheme(root.dataset.theme || 'dark')
function rangeValue(key, n) {
  $(key).value = n
  $(key).style.setProperty('--fraction', n + '%')
  txt(key + '-value', n + '%')
  $(key).setAttribute('aria-valuetext', n + '%')
}
for (const [key, name, glyph] of levels) {
  const row = elem('div', 'range-field')
  const labels = elem('div', 'split')
  const label = elem('label', 'field-title')
  label.htmlFor = key
  label.append(icon(glyph), name)
  const value = elem('output')
  value.setAttribute('for', key)
  value.id = key + '-value'
  labels.append(label, value)
  const input = elem('input')
  input.id = key
  input.type = 'range'
  input.min = '0'
  input.max = '100'
  input.oninput = () => {
    input.dataset.editing = '1'
    rangeValue(key, input.value)
  }
  input.onchange = async () => {
    const v = input.value
    await change('settings', { [key]: Number(v) / 100 })
    if (v === input.value) delete input.dataset.editing
  }
  input.onpointercancel = () => delete input.dataset.editing
  row.append(labels, input)
  $('levels').append(row)
  rangeValue(key, key === 'strength' ? 65 : 100)
}
function navigate() {
  const next = location.hash.substring(1)
  page = next === 'bridge-panel' ? 'system' : Object.hasOwn(pages, next) ? next : 'home'
  all('[data-page]').forEach((node) => (node.hidden = node.dataset.page !== page))
  all('nav a').forEach((link) => {
    if (link.hash === '#' + page) link.setAttribute('aria-current', 'page')
    else link.removeAttribute('aria-current')
  })
  document.title = 'DS4AnyGame · ' + pages[page]
  if (page === 'home') model()
  else enlarge(false)
  if (s) render(s)
  if (latest) frame(latest)
  connect()
  if (next === 'bridge-panel') {
    const panel = $('bridge-panel')
    panel.focus({ preventScroll: true })
    panel.scrollIntoView({ block: 'start' })
  } else if (next !== 'content') window.scrollTo({ top: 0, behavior: 'instant' })
}
async function model() {
  if (stage || loadingModel) return
  loadingModel = true
  try {
    const { mount } = await import('/assets/stage.js')
    stage = await mount($('viewer'))
    if (latest) stage.update(latest.input, latest, latest.test)
  } catch {
    $('viewer').classList.add('unavailable')
    $('viewer').querySelector('canvas').tabIndex = -1
    all('[data-view]').forEach((b) => (b.hidden = true))
    txt($('view-hint').querySelector('span'), '静态视图 · WebGL 不可用')
  }
}
all('[data-view]').forEach((b) => (b.onclick = () => stage?.orientation(b.dataset.view)))
function enlarge(on) {
  $('device').classList.toggle('big', on)
  document.body.classList.toggle('zoomed', on)
  $('enlarge').replaceChildren(icon(on ? 'Minimize' : 'Maximize'))
  $('enlarge').title = on ? '退出放大' : '放大模型'
  $('enlarge').setAttribute('aria-label', $('enlarge').title)
  for (const node of all('.settings, .quick, .top, .footer,.session')) node.inert = on
}
$('enlarge').onclick = () => enlarge(!$('device').classList.contains('big'))
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !$('dialog').open) {
    if ($('device').classList.contains('big')) enlarge(false)
    else if (latest?.test) play(null)
  }
})
function plot(force = false) {
  if (page !== 'home' || nativeOnline) return
  const t = performance.now()
  if (!force && t - lastDraw < 32) return
  lastDraw = t
  const end = latest?.t || 0
  const sample = points.filter((p) => p[0] > end - 1750)
  const active = sample.some((p) => p[1] || p[2])
  const key = [active ? end : 0, root.dataset.theme, $('scope-l').clientWidth].join(',')
  if (!force && prevKey === key) return
  prevKey = key
  for (const [id, idx] of [
    ['scope-l', 1],
    ['scope-r', 2],
  ]) {
    const canvas = $(id),
      ctx = canvas.getContext('2d'),
      dpr = Math.min(2, devicePixelRatio)
    const w = canvas.clientWidth,
      h = canvas.clientHeight
    if (!w || !h || !ctx) continue
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr)
      canvas.height = Math.round(h * dpr)
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)
    const color = getComputedStyle(canvas).color
    ctx.lineWidth = 1.5
    ctx.fillStyle = ctx.strokeStyle = color
    ctx.lineCap = 'round'
    ctx.globalAlpha = 0.27
    ctx.beginPath()
    ctx.moveTo(0, h / 2)
    ctx.lineTo(w - 2, h / 2)
    ctx.stroke()
    ctx.globalAlpha = 0.86
    for (const p of sample) {
      if (!p[idx]) continue
      const x = ((p[0] - end + 1750) * (w - 3)) / 1750,
        amp = Math.min(h / 2 - 2, (p[idx] * h) / 128)
      ctx.beginPath()
      ctx.moveTo(x, h / 2 - amp)
      ctx.lineTo(x, h / 2 + amp)
      ctx.stroke()
    }
    ctx.beginPath()
    ctx.arc(w - 3, h / 2, 2.3, 0, Math.PI * 2)
    ctx.fill()
  }
}
window.addEventListener('resize', () => plot(true))
function cue(fx) {
  if (!s || !online || nativeOnline) return
  const now = performance.now()
  if (
    fx.source === 'test' ||
    (fx.source !== 'idle' && fx.cue && /开火|受击|放箭|换挡|挥击|碰撞/.test(fx.cue))
  ) {
    holdLabel = fx.label
    holdUntil = fx.source === 'test' ? now : now + 360
  }
  let label = now < holdUntil ? holdLabel : fx.label
  if (!s.enabled) label = '自定义反馈已暂停'
  else if (s.mode === 'usb') label = '游戏控制 USB 反馈'
  else if (s.mode === 'native') label = '等待原生桥接'
  else if (!s.device.connected) label = '请按 PS 键连接手柄'
  else if (fx.source === 'idle' && now >= holdUntil)
    label = s.routing.game ? '等待游戏反馈' : s.routing.enabled ? '等待游戏启动' : '等待反馈信号'
  txt('cue', label)
  $('cue').title = label
}
function triggerMeters(input) {
  for (const side of ['l', 'r']) {
    const v = input[side + '2']
    const value = v == null ? 0 : Math.round(v / 2.55)
    txt(side + '-num', v == null ? '—' : value + '%')
    $(side + '-meter').style.width = value + '%'
  }
}
function nativeActivity(n) {
  // Only active confirms the virtual USB endpoint. The bridge owns the six-second window.
  const active = n?.active === true
  if (nativeOnline !== active) {
    nativeOnline = active
    $('native-activity').hidden = !active
    $('device').classList.toggle('native-online', active)
    points = []
    prevKey = ''
    holdUntil = 0
    if (!active) {
      triggerMeters(online ? s.device.input : {})
      plot(true)
    }
  } else if (!active) return
  for (const key of ['input', 'hid', 'pcm']) {
    const value = active ? n.activity?.[key] : null
    const node = $('activity-' + key)
    node.classList.toggle('detected', value === true)
    txt(node, activityLabel(value))
  }
}
function frame(f) {
  latest = f
  receivedAt = performance.now()
  const input = f.input || {}
  if (page === 'lab') labFrame(input)
  if (page === 'lab' || page === 'home') playing(f.test)
  if (page !== 'home') return
  stage?.update(input, f, f.test)
  if (nativeOnline) return
  triggerMeters(input)
  cue(f)
  const incoming = f.points || []
  if (!f.connected) points = []
  if (incoming.length) {
    points = points.filter((p) => p[0] < incoming[0][0] && p[0] >= f.t - 2900)
    points.push(...incoming)
  }
  plot()
}
function closeStream() {
  stream?.close()
  stream = null
}
function connect() {
  if (document.hidden || !online || !['home', 'lab'].includes(page) || quitting) {
    closeStream()
    return
  }
  if (stream) return
  stream = new EventSource('/api/stream')
  stream.onmessage = (e) => frame(JSON.parse(e.data))
}
function updateConnection(up, message) {
  online = up
  $('bridge-actions').inert = $('route-actions').inert = !up
  for (const node of all('[data-native-action]')) node.disabled = !up || node.hasAttribute('data-locked')
  $('offline').hidden = up
  if (!up) txt($('offline').querySelector('span'), message || '本机服务未连接，正在尝试重连')
  $('health').classList.toggle('good', up)
  $('health').replaceChildren(elem('b'), up ? '本机服务运行中' : '本机服务离线')
  if (!up) {
    nativeActivity(null)
    clearNativeDiagnostics()
    testsStatus(s, false)
    $('pause').disabled = true
    badge('link-state', '服务离线', 'warn')
    txt('hz', '—')
    txt('charge', '—')
    txt('cue', quitting ? '服务已退出' : '正在重连本机服务')
    $('battery').querySelector('b').style.width = '0'
    for (const node of all(
      '.settings input,.settings select,.settings button,#matching,#keep,#login-start,#rule,#rescan,#add-game,.port-form button',
    ))
      node.disabled = true
    closeStream()
    frame({ t: 0, input: {}, connected: false })
  }
}
function render(data) {
  s = data
  if (!online) return
  const d = s.device,
    n = s.native,
    bt = d.transport === 'Bluetooth',
    native = s.mode === 'native'
  const battery = d.input.battery
  $('pause').disabled = false
  $('pause').classList.toggle('resume', !s.enabled)
  if ($('pause').dataset.state !== String(s.enabled)) {
    $('pause').dataset.state = String(s.enabled)
    $('pause').replaceChildren(
      icon(s.enabled ? 'Pause' : 'Play'),
      elem('span', '', s.enabled ? '暂停反馈' : '恢复反馈'),
    )
  }
  txt('model-name', d.model?.includes('Edge') ? 'DualSense Edge' : 'DualSense')
  nativeActivity(n)
  badge(
    'link-state',
    n.active
      ? '虚拟 USB 在线'
      : native
        ? '正在桥接'
        : d.connected
          ? bt
            ? '蓝牙已连接'
            : 'USB 已连接'
          : '未连接',
    d.connected || n.active ? 'good' : '',
  )
  txt('hz', d.connected && d.input_hz ? d.input_hz : '—')
  txt('charge', battery == null ? '—' : battery + '%')
  $('battery').classList.toggle('charging', !!d.input.charging)
  $('battery').classList.toggle('good', battery != null && battery > 15)
  $('battery').classList.toggle('low', battery != null && battery <= 15)
  $('battery').title = d.input.charging ? '正在充电' : '手柄上报的估算电量'
  $('battery').querySelector('b').style.width = (battery ?? 0) + '%'
  if (s.version) txt('version', 'v' + s.version)
  for (const node of all('.settings .help,#keep,#login-start,#rule,#rescan,#add-game,.port-form button'))
    node.disabled = false
  const bridge = nativeView(s, nativeTask)
  const shortcut = $('native-quick')
  const { setup } = bridge
  const action = setup && !setup.reason ? setup : null
  shortcut.hidden = false
  shortcut.disabled = !bridge.retry && (!!bridge.progress || (!!setup && !!bridge.lock))
  shortcut.dataset.tone = action ? 'action' : bridge.tone
  shortcut.title = shortcut.disabled ? bridge.lock : action ? bridge.guide : '查看输入与桥接'
  txt('native-label', action?.id === 'install' ? '原生一次授权' : action?.label || bridge.label)
  shortcut.onclick = action ? () => requestNative(action.id) : showBridge
  for (const b of all('[data-mode]')) {
    const isNative = b.dataset.mode === 'native'
    const selected = b.dataset.mode === (s.mode === 'usb' ? 'native' : s.mode)
    b.setAttribute('aria-pressed', String(selected))
    b.disabled = bridge.switching || (isNative && !selected && !!bridge.modeReason)
    if (isNative) b.title = selected ? '' : bridge.modeReason || bridge.guide
  }
  txt(
    'mode-note',
    bridge.progress ||
      (setup && bridge.lock) ||
      (d.xinput_error && s.mode === 'xinput' ? '虚拟手柄创建失败，请检查 ViGEmBus。' : notes[s.mode]),
  )
  const blocked = native || s.mode === 'usb'
  for (const [key] of levels) {
    if (!$(key).dataset.editing) rangeValue(key, Math.round(s[key] * 100))
    $(key).disabled = blocked
  }
  if (document.activeElement !== $('profile')) $('profile').value = s.effective_profile || s.profile
  $('profile').disabled = blocked
  $('defaults').disabled = blocked
  $('audio').disabled = blocked || !s.enabled
  $('audio').checked = s.audio_enabled
  $('keep').checked = s.keep_alive
  $('login-options').hidden = !s.login
  $('login-start').disabled = !s.login?.available || !!nativeTask
  $('login-start').checked = !!s.login?.enabled
  if (s.login)
    txt(
      'login-note',
      s.login.error ||
        (s.login.moved
          ? '启动项指向旧版目录。关闭可移除，重新开启可改用当前目录。'
          : '仅当前 Windows 用户生效，后台识别游戏，不打开浏览器。'),
    )
  $('matching').disabled = false
  $('matching').checked = !!s.routing.enabled
  testsStatus(s, online)
  gamesStatus(s, bridge)
  if (page === 'system') diagnostics(s, change, bridge, requestNative)
  if (page === 'home') cue(latest || s.effect)
  if ((!latest || performance.now() - receivedAt > 2000) && ['home', 'lab'].includes(page)) {
    frame({ ...s.effect, t: 0, input: d.input, connected: d.connected })
  }
}

async function refresh() {
  if (refreshing || quitting) return
  refreshing = true
  const before = seq
  clearTimeout(nextTimer)
  try {
    const data = await api('status', undefined, 3500)
    if (quitting) return
    if (sessionID && sessionID !== data.session) {
      location.reload()
      return
    }
    sessionID = data.session
    if (!online) updateConnection(true)
    if (before === seq && !pending) render(data)
    if ((libVersion !== data.routing.revision || libVersion == null) && !refreshGames) {
      refreshGames = true
      try {
        const library = await api('library')
        setGames(library)
        libVersion = library.revision
      } finally {
        refreshGames = false
      }
    }
    connect()
  } catch (e) {
    if (!quitting) updateConnection(false, e.message)
  } finally {
    refreshing = false
    if (!quitting) nextTimer = setTimeout(refresh, document.hidden ? 4800 : online ? 900 : 1800)
  }
}
async function change(path, body = {}, message) {
  if (!online || quitting) return false
  if (path === 'mode') {
    if (nativeTask) return false
    nativeTask = 'mode'
    render(s)
  }
  pending++
  const id = ++seq
  try {
    const response = await api(path, body, path === 'mode' ? 30000 : 16000)
    if (response.device && id === seq) render(response)
    if (message) toast(message)
    return true
  } catch (e) {
    toast(e.message, true)
    return false
  } finally {
    pending--
    if (path === 'mode') {
      nativeTask = ''
      render(s)
    }
    if (!pending) refresh()
  }
}
function showBridge() {
  location.hash = 'bridge-panel'
}
async function requestNative(id, fromMode = false) {
  if (!online || quitting || nativeTask) return
  const action = nativeView(s).actions.find((a) => a.id === id)
  if (!action || action.reason) return
  if (id === 'download') {
    window.open('https://github.com/hurryman2212/vds/releases/tag/0.4.0-rc1', '_blank', 'noopener,noreferrer')
    toast('请下载 vDSSetup-0.4.0-rc1-x64.exe，安装后返回控制台。', false, 8500)
    return
  }
  const device = s.device
  if (!(await confirmNative(id, s.login)) || !online || quitting || nativeTask) return
  const launch = $('login-confirm').hidden ? undefined : $('confirm-launch').checked
  nativeTask = id
  seq++
  render(s)
  try {
    // A game or a different controller may have appeared while the dialog was open.
    const current = await api('status', undefined, 3500)
    const view = nativeView(current)
    const next = view.actions.find((a) => a.id === id)
    if (
      !online ||
      quitting ||
      current.session !== sessionID ||
      !next ||
      next.reason ||
      (id !== 'remove' &&
        (current.device.model !== device.model ||
          current.device.connected_seconds < device.connected_seconds)) ||
      (fromMode && (view.can || !current.enabled))
    ) {
      toast(next?.reason || '连接或授权状态已变化，请重新确认。')
      return
    }
    const result = await sendNative(id, launch)
    const hint = fromMode ? ' 手动切换请再点“原生”。' : ''
    const message = result.message || '操作已完成'
    toast(message + hint, false, 5200)
  } catch (e) {
    toast(e.message, true)
  } finally {
    seq++
    await refresh()
    nativeTask = ''
    render(s)
  }
}
async function play(id) {
  if (!id) {
    playing(null)
    await change('test/cancel')
    return
  }
  const trigger = ['left', 'right', 'bow', 'recoil', 'brake', 'shift', 'charge'].includes(id)
  if (s.strength === 0 && (!trigger || s.trigger_strength === 0)) {
    toast('对应强度为零，请先在控制台调高强度')
    return
  }
  if (['left', 'right'].includes(id) && s.trigger_strength === 0) {
    toast('扳机力度为零，请先调高力度')
    return
  }
  playing(id)
  if (!(await change('test', { kind: id }))) playing(null)
}
$('pause').onclick = async () => {
  $('pause').disabled = true
  if (s.enabled) {
    if (await change('stop', {}, '已释放自定义反馈')) {
      playing(null)
      holdUntil = 0
      render({ ...s, enabled: false })
    }
  } else await change('settings', { enabled: true }, '已恢复反馈')
  $('pause').disabled = !online
}
$('profile').onchange = (e) => change('settings', { profile: e.target.value })
$('defaults').onclick = () =>
  change(
    'settings',
    { profile: 'auto', strength: 0.65, trigger_strength: 1, road_strength: 1 },
    '已恢复默认反馈方案和强度',
  )
$('audio').onchange = (e) => change('settings', { audio_enabled: e.target.checked })
$('keep').onchange = (e) => change('settings', { keep_alive: e.target.checked })
$('login-start').onchange = (e) =>
  change('login', { enabled: e.target.checked }, e.target.checked ? '登录后将在后台启动' : '已关闭登录启动')
$('matching').onchange = (e) => change('routing', { enabled: e.target.checked })
$('matching-info').onclick = () =>
  dialog(
    '自动匹配游戏',
    '按游戏库方案自动切换，退出游戏后恢复。手动调整优先保留到游戏结束。\n\n蓝牙原生桥接可在诊断页一次授权。重启电脑仍有效，自动匹配不会请求提权。',
  )
$('audio-info').onclick = () =>
  dialog(
    '音频增强',
    '提取默认播放设备的 30–350 Hz 低频信号，驱动左右握把。没有适配器反馈时才会使用。\n\n所有系统声音都可能触发，包括音乐和语音。音频仅在本机内存中处理，退出后自动关闭。',
  )
all('[data-mode]').forEach(
  (b) =>
    (b.onclick = async () => {
      const mode = b.dataset.mode
      if (!online || !s || quitting || nativeTask || mode === s.mode) return
      const bridge = nativeView(s)
      if (bridge.switching) return
      if (mode === 'native') {
        if (s.mode === 'usb' || bridge.modeReason) return
        if (bridge.usb) {
          await change('mode', { mode }, '已交给游戏直接控制')
          return
        }
        if (!bridge.can) {
          if (bridge.setup && !bridge.setup.reason) await requestNative(bridge.setup.id, true)
          else showBridge()
          return
        }
      }
      if (mode === 'native') toast('正在核对蓝牙身份和虚拟 USB 设备…', false, 8000)
      await change('mode', { mode }, '输入模式已更新')
    }),
)
$('reconnect').onclick = () => {
  quitting = false
  refresh()
}
$('quit').onclick = async () => {
  if (
    !(await dialog(
      '退出本机服务',
      '将释放扳机、停止握把反馈并移除本次创建的虚拟手柄。仅关闭浏览器标签页可以让服务继续运行。',
      '退出服务',
      true,
    ))
  )
    return
  quitting = true
  closeStream()
  clearTimeout(nextTimer)
  try {
    await api('quit', {})
    updateConnection(false, '服务已退出，重新启动 DS4AnyGame 即可使用。')
  } catch (e) {
    quitting = false
    toast(e.message, true)
    refresh()
  }
}
document.addEventListener('visibilitychange', () => {
  connect()
  if (!document.hidden) refresh()
})
window.addEventListener('hashchange', navigate)
window.addEventListener('pagehide', closeStream)
window.addEventListener('pageshow', (e) => {
  if (e.persisted) {
    connect()
    refresh()
  }
})
initTests(play)
initGames(change, refresh, requestNative)
initDiagnostics(change)
navigate()
refresh()
