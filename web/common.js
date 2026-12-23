import {
  createElement,
  LayoutDashboard,
  LibraryBig,
  Activity,
  AudioLines,
  Sun,
  Moon,
  Pause,
  Play,
  Square,
  Radio,
  Rotate3d,
  FlipHorizontal2,
  RotateCcw,
  Maximize,
  Minimize,
  SlidersHorizontal,
  Gamepad2,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  ArrowRight,
  ArrowUpRight,
  RefreshCw,
  Search,
  Download,
  Bluetooth,
  Cable,
  ScrollText,
  Power,
  X,
  WifiOff,
  AudioWaveform,
  CarFront,
  Mouse,
  Check,
  TriangleAlert,
  Settings2,
  ShieldCheck,
  Satellite,
  ExternalLink,
  LoaderCircle,
  PlugZap,
  MapPin,
  Plus,
  Trash2,
} from 'lucide'
const library = {
  LayoutDashboard,
  LibraryBig,
  Activity,
  AudioLines,
  Sun,
  Moon,
  Pause,
  Play,
  Square,
  Radio,
  Rotate3d,
  FlipHorizontal2,
  RotateCcw,
  Maximize,
  Minimize,
  SlidersHorizontal,
  Gamepad2,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  ArrowRight,
  ArrowUpRight,
  RefreshCw,
  Search,
  Download,
  Bluetooth,
  Cable,
  ScrollText,
  Power,
  X,
  WifiOff,
  AudioWaveform,
  CarFront,
  Mouse,
  Check,
  TriangleAlert,
  Settings2,
  ShieldCheck,
  Satellite,
  ExternalLink,
  LoaderCircle,
  PlugZap,
  MapPin,
  Plus,
  Trash2,
}
export const $ = (id) => document.getElementById(id)
export const all = (selector, root = document) => [...root.querySelectorAll(selector)]
export const icon = (name) => createElement(library[name], { class: 'lucide', 'aria-hidden': 'true' })
export const txt = (node, value) => {
  if (typeof node === 'string') node = $(node)
  const s = String(value ?? '')
  if (node.textContent !== s) node.textContent = s
}
export const elem = (tag, cls, label) => {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (label != null) node.textContent = label
  return node
}
export function badge(node, text, style = '') {
  if (typeof node === 'string') node = $(node)
  if (node.textContent === text && node.dataset.style === style) return
  node.className = 'pill' + (style ? ' ' + style : '')
  node.dataset.style = style
  node.replaceChildren(elem('b'), text)
}
export const button = (label, name, action, cls = 'button') => {
  const b = elem('button', cls)
  if (name) b.append(icon(name))
  b.append(label)
  b.addEventListener('click', action)
  return b
}
export const fmtTime = (seconds) => {
  const n = Math.max(0, Math.floor(seconds || 0))
  return n < 60
    ? n + ' 秒'
    : n < 3600
      ? Math.floor(n / 60) + ' 分 ' + (n % 60) + ' 秒'
      : Math.floor(n / 3600) + ' 小时 ' + (Math.floor(n / 60) % 60) + ' 分'
}
let timer
export function toast(message, error = false, time = 3200) {
  clearTimeout(timer)
  const node = $('toast')
  txt(node, message)
  node.hidden = false
  node.classList.toggle('error', !!error)
  timer = setTimeout(() => (node.hidden = true), error ? Math.max(5200, time) : time)
}
export async function api(path, body, timeout = 16000) {
  const options = { cache: 'no-store', signal: AbortSignal.timeout(timeout) }
  if (body !== undefined) {
    options.method = 'POST'
    options.headers = { 'Content-Type': 'application/json', 'X-DSAny-Token': window.DSANY_TOKEN }
    options.body = JSON.stringify(body)
  }
  let result
  try {
    result = await fetch('/api/' + path, options)
  } catch (err) {
    throw Error(err.name === 'TimeoutError' ? '服务响应超时，请检查连接' : '无法连接本机服务')
  }
  if (result.status === 403) {
    location.reload()
    throw Error('服务已更新，正在刷新')
  }
  const data = await result.json()
  if (!result.ok) {
    throw Error(
      typeof data.detail === 'string'
        ? data.detail
        : result.status === 422
          ? '参数格式有误，请检查输入'
          : '请求失败，请查看连接诊断',
    )
  }
  return data
}
export function dialog(title, copy, ok = '知道了', canCancel = false, launch = null) {
  const box = $('dialog')
  if (box.open) return Promise.resolve(false)
  box.returnValue = ''
  txt('dialog-title', title)
  txt('dialog-copy', copy)
  $('login-confirm').hidden = launch == null
  $('confirm-launch').checked = !!launch
  txt('dialog-ok', ok)
  $('dialog-cancel').hidden = !canCancel
  $('dismiss').onclick = $('dialog-cancel').onclick = () => box.close('cancel')
  $('dialog-ok').onclick = () => box.close('confirm')
  return new Promise((resolve) => {
    box.addEventListener('close', () => resolve(box.returnValue === 'confirm'), { once: true })
    box.showModal()
  })
}
export const modes = { usb: 'USB 直连', steam: 'Steam 协作', xinput: 'Xbox 通用', native: '原生桥接' }
export const routes = {
  re4: '生化危机 4 插件',
  sts1: '杀戮尖塔插件',
  sts2: '杀戮尖塔 2 插件',
  native: '原生桥接',
  forza: '赛车遥测',
  cyberpunk: '2077 插件',
  cs2: 'CS2 游戏状态',
  ror2: '雨中冒险 2 插件',
  rdr2: '大镖客 2 插件',
  hollowknight: '空洞骑士插件',
  generic: '通用反馈',
  plugin: '游戏插件',
  steam: 'Steam 协作',
}
export const inputKey = (s = {}) => {
  const h = (s.b0 ?? 8) & 15
  return [
    h === 7 || h <= 1,
    h >= 1 && h <= 3,
    h >= 3 && h <= 5,
    h >= 5 && h <= 7,
    s.b0 & 16,
    s.b0 & 32,
    s.b0 & 64,
    s.b0 & 128,
    s.b1 & 1,
    s.b1 & 2,
    s.l2 > 2,
    s.r2 > 2,
    s.b1 & 64,
    s.b1 & 128,
    s.b1 & 16,
    s.b1 & 32,
    s.b2 & 1,
    s.b2 & 2,
  ]
}
