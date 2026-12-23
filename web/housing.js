import * as T from 'three'
import { TessellateModifier } from 'three/addons/modifiers/TessellateModifier.js'
import {
  wall,
  section,
  loop,
  gauss,
  abs,
  max,
  min,
  PI,
  material,
  group,
  line,
  pill,
  plate,
  disc,
  ring,
} from './sculpt.js'

// y | border with the central black panel | outside | front | back | inside
const rail = [
  [-50.4, 64.5, 64.55, -9.2, -9.3, 64.45],
  [-50, 62.8, 67.1, -7.4, -12, 62.1],
  [-48.8, 60.7, 70.4, -4.6, -15.4, 58.9],
  [-46.3, 59.3, 73.1, -1.7, -18.7, 56.1],
  [-42.5, 58.1, 75.4, 0.4, -21.8, 53.7],
  [-35, 55.8, 77.7, 3.9, -24.5, 50.5],
  [-25, 52.3, 78.6, 7.9, -25.2, 46.1],
  [-17, 49.1, 78.5, 10.2, -24, 42.2],
  [-8, 45, 77.5, 11.9, -21.8, 36.4],
  [3, 38.8, 75.8, 12.9, -19.5, 29.4],
  [14, 30.75, 73.1, 13.2, -18.4, 24.3],
  [18.5, 29.9, 71.8, 13.3, -18.2, 24.1],
  [26, 31.25, 69.6, 13, -18.4, 25.5],
  [37, 33.6, 65.4, 11.3, -17.9, 27.5],
  [42, 35.1, 62.2, 9.6, -17, 29],
  [44.7, 36.9, 55.6, 7.9, -15, 31],
  [45.8, 38.8, 49.2, 6.4, -11.8, 34],
  [46.6, 41, 43.5, 3.7, -7.4, 38.5],
  [46.85, 41.1, 41.17, -1.9, -2, 41.05],
]
const core = [
  [-20.8, 26.4, 0.05, -2.8, -2.9],
  [-20.6, 26.4, 6, -0.5, -6.6],
  [-20, 26.1, 10.5, 2, -8.6],
  [-18.7, 24.2, 13.8, 5.5, -10.25],
  [-17, 21.3, 19.0, 7.9, -11.7],
  [-15.6, 19.5, 23.7, 8.8, -12.4],
  [-14, 0, 46.6, 9.8, -13],
  [-9, 0, 47.1, 10.65, -13.8],
  [-3, 0, 43.9, 11.2, -14],
  [4, 0, 40.1, 11.5, -14],
  [13, 0, 33.7, 11.55, -14.7],
  [23, 0, 33.6, 11.65, -15.2],
  [36, 0, 36.9, 10.7, -15.7],
  [42.6, 0, 39.3, 9.1, -15.7],
  [45.1, 0, 38.2, 7.6, -14.1],
  [46.5, 0, 36, 4.75, -11.4],
  [47, 0, 31, 1, -8],
  [47.12, 0, 30, -2.7, -2.8],
]
// A single continuous bridge with a soft double arch below the stick sockets.
function bridge(parent) {
  const mat = material('#ffffff', 0.45, 0.04, { vertexColors: true })
  const black = new T.Color('#30323a'),
    ivory = new T.Color('#dfe2ec')
  const make = (f) => {
    const y = -20.8 + (47.12 + 20.8) * (0.5 - 0.5 * Math.cos(f * PI))
    const [cx, r, z, base] = section(core, y)
    const width = cx + r,
      depth = z - base,
      mid = (z + base) / 2
    const half = [
      [0, z - 0.15],
      [width * 0.45, z],
      [width * 0.78, z - 0.1],
      [width * 0.9, z - 0.035 * depth],
      [width * 0.975, z - 0.11 * depth],
      [width, mid],
      [width * 0.96, base + 0.12 * depth],
      [width * 0.78, base + 0.025 * depth],
      [width * 0.45, base],
      [0, base],
    ]
    const profile = loop(
      [
        ...half,
        ...half
          .slice(1, -1)
          .reverse()
          .map(([x, z]) => [-x, z]),
      ],
      1,
      y,
    )
    return (q) => {
      let [x, y1, z1] = profile(q)
      // Roll up the centre of the apron, extending the outside under both grips.
      if (y1 < -8) y1 += gauss(x, 16) * 2.05 * min(1, (-8 - y1) / 10)
      return [x, y1, z1]
    }
  }
  const tint = ([x, y, z], q) => {
    const rear = q > 0.289 && q < 0.711
    const ao = gauss(Math.hypot(abs(x) - 25.7, y + 3.5) - 11.7, 3.25)
    const dark = rear ? 0.96 : 1 - 0.6 * ao - 0.2 * gauss(y - 12, 2) - 0.2 * gauss(abs(x) - 30, 2.4)
    return (rear ? ivory : black).clone().multiplyScalar(dark).toArray()
  }
  wall(parent, 'Centre bridge', mat, make, 80, 144, tint)
}
function handle(parent, side) {
  const skin = material('#ffffff', 0.49, 0.025, { vertexColors: true })
  const white = new T.Color('#f0f1f6'),
    black = new T.Color('#2d2d36')
  function sectionAt(y) {
    const [a, b, h, l, inner] = section(rail, y)
    const w = b - a,
      d = h - l
    const exposed = min(1, max(0, (-y - 5) / 15))
    const edge = h - d * (0.033 + exposed * 0.045)
    return [
      [a, edge - 0.046 * d],
      [a + 0.014 * w, edge - 0.009 * d],
      [a + 0.068 * w, edge],
      [a + 0.28 * w, h - 0.009 * d],
      [a + 0.5 * w, h],
      [a + 0.705 * w, h - 0.014 * d],
      [a + 0.825 * w, h - 0.055 * d],
      [a + 0.921 * w, h - 0.155 * d],
      [a + 0.985 * w, h - 0.33 * d],
      [b, h - 0.489 * d],
      [b - 0.009 * w, h - 0.56 * d],
      [b - 0.008 * w, h - 0.575 * d],
      [a + 0.925 * w, h - 0.74 * d],
      [a + 0.77 * w, h - 0.891 * d],
      [a + 0.54 * w, l + 0.01 * d],
      [a + 0.29 * w, l + 0.018 * d],
      [a - 0.7 * (a - inner), l + 0.185 * d],
      [inner, l + 0.41 * d],
      [inner + 0.045 * (a - inner), l + 0.615 * d],
      [inner + 0.12 * (a - inner), l + 0.73 * d],
      [inner + 0.32 * (a - inner), l + 0.854 * d],
      [inner + 0.76 * (a - inner), edge - 0.077 * d],
      [a - 0.014 * w, edge - 0.066 * d],
    ]
  }
  const make = (f) => {
    const y = -50.4 + 97.25 * (0.5 - 0.5 * Math.cos(f * PI))
    return loop(sectionAt(y), side, y)
  }
  const tint = ([x, y, z], q) => {
    const u = q * 23,
      rear = u > 10 && u < 18.6
    const seam = u >= 18.6 || u < 0.59
    const gap = u >= 10 && u < 10.37
    const dark = seam || gap
    const edge = gauss(u - 1.4, 0.62)
    const dist = Math.hypot(abs(x) - 50.8, y - 18.7)
    const dx = abs(x) - 50.85,
      dy = y - 18.62,
      f = x > 0 ? 10.91 : 7.68
    const ringDist = Math.min(Math.hypot(abs(dx) - f, dy), Math.hypot(dx, abs(dy) - f))
    const controls = gauss(dist, 15) + 2.35 * gauss(ringDist - 5.1, 1.8)
    const shoulder = gauss(abs(x) - 38.1, 2.7) * gauss(y - 35, 5)
    const ao = rear ? 0.79 : 1 - 0.08 * controls - 0.36 * shoulder - 0.24 * edge
    const light = (dark ? black : white).clone().multiplyScalar(ao)
    if (!dark && !rear) light.b += edge * gauss(y - 28, 12) * 0.4
    return light.toArray()
  }
  wall(parent, side < 0 ? 'Left grip' : 'Right grip', skin, make, 100, 138, tint, side < 0)
}

function touchShape(width = 1) {
  const f = width
  let s = new T.Shape()
  s.moveTo(0, 44.4)
  s.bezierCurveTo(14 * f, 44.45, 23.4 * f, 44, 28.6 * f, 43.15)
  s.bezierCurveTo(31.7 * f, 42.6, 32.7 * f, 40.6, 31.9 * f, 37.35)
  s.lineTo(27.15 * f, 18.8)
  s.bezierCurveTo(25.96 * f, 14.6, 23 * f, 12.75, 19.15 * f, 12.75)
  s.lineTo(-19.15 * f, 12.75)
  s.bezierCurveTo(-23 * f, 12.75, -25.96 * f, 14.6, -27.15 * f, 18.8)
  s.lineTo(-31.9 * f, 37.35)
  s.bezierCurveTo(-32.7 * f, 40.6, -31.7 * f, 42.6, -28.6 * f, 43.15)
  s.bezierCurveTo(-23.4 * f, 44, -14 * f, 44.45, 0, 44.4)
  return s
}

function bendPad(part) {
  const flat = part.geometry
  const g = (part.geometry = new TessellateModifier(6, 9).modify(flat))
  flat.dispose()
  const a = g.attributes.position,
    n = g.attributes.normal
  const v = new T.Vector3()
  for (let i = 0; i < a.count; i++) {
    const y = a.getY(i),
      x = a.getX(i)
    a.setZ(i, a.getZ(i) - 0.00055 * x * x - 0.0053 * (y - 22) ** 2)
    v.fromBufferAttribute(n, i)
    v.set(v.x + 0.0011 * x * v.z, v.y + 0.0106 * (y - 22) * v.z, v.z).normalize()
    n.setXYZ(i, v.x, v.y, v.z)
  }
  n.needsUpdate = true
}
export function shell(parent, m, parts) {
  bridge(parent)
  for (const s of [-1, 1]) handle(parent, s)
  bendPad(plate(parent, 'Touchpad recess', m.gap, touchShape(1.045), 2.4, 1.12, 0, 0, 9.1))
  const light = plate(parent, 'Light guide', m.led, touchShape(1.043), 1.6, 0.59, 0, 0.31, 10.78)
  bendPad(light)
  parts.pad = group(parent, 'Touchpad')
  const panel = plate(parts.pad, 'Ceramic touch surface', m.panel, touchShape(), 2.55, 0.66, 0, 0.35, 10.76)
  bendPad(panel)
  for (const s of [-1, 1]) {
    const ps = [
      [s * 32.7, 40.4, 10.6],
      [s * 32.7, 38, 11.25],
      [s * 30.35, 28, 12.5],
      [s * 28.15, 19.1, 12.35],
      [s * 26, 15, 12.21],
    ]
    line(parent, 'LED channel', m.led, ps, 0.54, false, true)
  }
  parts.finger = disc(parts.pad, 'Finger', m.active, 2.05, 0, 23, 14.7, 0.15)
  parts.finger.visible = false
  // Speaker holes, mic switch and its recessed indicator
  for (const [n, y] of [
    [5, 8.44],
    [4, 5.84],
  ]) {
    for (let i = 0; i < n; i++) {
      const x = (i - (n - 1) * 0.5) * 2.85
      disc(parent, 'Speaker', m.gap, 0.89, x, y, 11.65, 0.32, 16)
      ring(parent, 'Perforation', m.graphite, 0.95, 0.09, x, y, 11.64, 16)
    }
  }
  pill(parent, 'Mute recess', m.gap, 7.5, 2.4, 1.17, 0.2, 0.15, 0, -10.72, 10.35)
  parts.mute = pill(parent, 'Mute switch', m.mute, 6.25, 1.28, 0.63, 0.65, 0.22, 0, -10.65, 10.53)
  pill(parent, 'Mute LED', m.silver, 3.4, 0.24, 0.1, 0.01, 0.02, 0, -10.72, 11.42)
  const mic = group(parent, 'Mic symbol', 0, -13.55, 9.93)
  mic.rotation.x = 0.28
  pill(mic, 'Mic', m.silver, 0.64, 1.36, 0.3, 0.04, 0.015, 0, 0.13, 0)
  line(
    mic,
    'Mic',
    m.silver,
    [
      [-0.8, 0.1, 0],
      [-0.55, -0.64, 0],
      [0, -0.83, 0],
      [0.6, -0.58, 0],
      [0.82, 0.1, 0],
    ],
    0.09,
    false,
    true,
  )
  line(
    mic,
    'Slope',
    m.silver,
    [
      [-1, 1, 0.05],
      [1, -1, 0.05],
    ],
    0.09,
  )
  // Connectors and rear case details
  const usb = group(parent, 'USB-C', 0, 47.04, -3)
  usb.rotation.x = -PI / 2
  pill(usb, 'Port rim', m.graphite, 9.3, 3, 1.46, 0.12, 0.1)
  pill(usb, 'Port', m.gap, 8.65, 2.5, 1.24, 0.1, 0.07, 0, 0, 0.2)
  pill(usb, 'Connector', m.silver, 6.8, 0.58, 0.29, 0.14, 0.05, 0, 0, 0.36)
  const jack = group(parent, 'Headset', 0, -18.72, -3)
  jack.rotation.x = PI / 2
  disc(jack, 'Socket', m.gap, 2.34, 0, 0, 0.45)
  ring(jack, 'Headset rim', m.graphite, 2.39, 0.28, 0, 0, 0.54)
  for (const s of [-1, 1]) {
    pill(jack, 'Contacts', m.silver, 3.2, 0.8, 0.3, 0.15, 0.08, 6.5 * s, 0, 0.2)
    const seam = []
    for (let i = 0; i <= 36; i++) {
      const y = -44 + i * 2.4
      const [a, b, h, l] = section(rail, y)
      seam.push([s * (a + 0.54 * (b - a)), y, l + 0.01 * (h - l) - 0.025])
    }
    line(parent, 'Panel seam', m.trim, seam, 0.079, false, true)
  }
  const rear = group(parent, 'Rear plate', 0, 4, -14.32)
  rear.rotation.y = PI
  rear.rotation.x = -0.05
  pill(rear, 'Rear label', m.back, 36, 12, 2, 0.25, 0.15)
  // Shallow tooling and the console mark on the rear service cover.
  for (let j = 0; j < 4; j++) {
    const w = [12, 17, 14, 8][j]
    pill(rear, 'Rear relief', m.silver, w, 0.22, 0.1, 0.06, 0.02, -12 + w / 2, -1.15 - j * 0.9, 0.45)
  }
  const mark = [
    [-11, 2.3],
    [-8, 2.3],
    [-7, 3.34],
    [-5.6, 0.7],
    [-3.84, 4.13],
    [-2.28, 1.45],
    [-1.4, 2.3],
    [0.75, 2.3],
  ]
  line(
    rear,
    'Rear relief',
    m.trim,
    mark.map(([x, y]) => [x, y, 0.46]),
    0.21,
  )
  for (let i = 0; i < 9; i++) {
    const x = 6.4 + i * 0.87
    pill(rear, 'Rear ribs', m.silver, i % 3 === 2 ? 0.44 : 0.26, 5.8, 0.12, 0.04, 0.02, x, 0.45, 0.46)
  }
  for (const s of [-1, 1]) {
    disc(rear, 'Rear screw', m.trim, 1.2, s * 20, 2, 0.66)
    line(
      rear,
      'Slot',
      m.gap,
      [
        [s * 20 - 0.72, 2, 0.75],
        [s * 20 + 0.72, 2, 0.75],
      ],
      0.14,
    )
  }
  disc(rear, 'Reset', m.gap, 0.7, -17, -3.8, 0.68)
}
