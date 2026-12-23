import * as T from 'three'
import {
  lathe,
  ring,
  disc,
  pill,
  line,
  plate,
  group,
  PI,
  tau,
  sin,
  cos,
  wall,
  material,
} from './sculpt.js'

function symbol(parent, i, mat) {
  if (i === 1) return ring(parent, 'Circle', mat, 2.95, 0.28, 0, 0, 0.12, 48)
  const path = [
    [
      [0, 3.1, 0.12],
      [3.14, -2.52, 0.12],
      [-3.14, -2.52, 0.12],
    ],
    [],
    [
      [-2.32, 2.32, 0.12],
      [2.32, -2.32, 0.12],
    ],
    [
      [-2.53, 2.53, 0.12],
      [2.53, 2.53, 0.12],
      [2.53, -2.53, 0.12],
      [-2.53, -2.53, 0.12],
    ],
  ][i]
  if (i === 2)
    line(
      parent,
      'Cross',
      mat,
      [
        [2.32, 2.32, 0.12],
        [-2.32, -2.32, 0.12],
      ],
      0.29,
    )
  // Individual strokes keep the corners sharp.
  for (let k = 0; k < (i === 2 ? 1 : path.length); k++) {
    line(parent, 'Symbol', mat, [path[k], path[(k + 1) % path.length]], 0.29)
  }
}

const directionShape = () => {
  const s = new T.Shape()
  s.moveTo(-3.98, 1.84)
  s.bezierCurveTo(-4.24, 4.21, -3.13, 5.34, 0, 5.39)
  s.bezierCurveTo(3.13, 5.34, 4.24, 4.21, 3.98, 1.84)
  s.lineTo(3.64, -1.2)
  s.quadraticCurveTo(3.57, -1.92, 2.84, -2.61)
  s.lineTo(0.94, -4.22)
  s.quadraticCurveTo(0, -4.94, -0.94, -4.22)
  s.lineTo(-2.84, -2.61)
  s.quadraticCurveTo(-3.57, -1.92, -3.64, -1.2)
  s.closePath()
  return s
}

function buttons(parent, m, parts, side) {
  const left = side === -1
  const bank = group(parent, left ? 'D-pad' : 'Face buttons', side * 50.85, 18.62, 13.34)
  bank.rotation.y = side * 0.023
  bank.rotation.x = 0.014
  for (let i = 0; i < 4; i++) {
    const a = (i * PI) / 2,
      r = left ? 7.68 : 10.91
    let name = (left ? ['up', 'right', 'down', 'left'] : ['triangle', 'circle', 'cross', 'square'])[i]
    const axis = group(bank, name + ' socket', sin(a) * r, cos(a) * r, i === 0 || i === 2 ? -0.22 : -0.28)
    const keyMat = m.glass.clone()
    if (left) {
      axis.rotation.z = -a
      const arrow = directionShape()
      plate(axis, 'Well', m.gap, arrow, 1.38, 0.78, 0, 0, -1.9)
      plate(axis, 'Key rim', m.trim, arrow, 0.37, 0.67, 0, 0, -0.38)
      const button = group(axis, name, 0, 0, 0.25)
      plate(button, 'Edge', m.rim, arrow, 1.48, 0.54)
      plate(button, 'Crown', m.clear, arrow, 0.9, 0.35, 0, 0, 1.05)
      const cap = plate(button, 'Cap', keyMat, arrow, 0.72, 0.21, 0, 0, 1.49)
      cap.scale.set(0.93, 0.935, 1)
      const ns = cap.geometry.attributes.normal,
        ps = cap.geometry.attributes.position
      for (let k = 0; k < ns.count; k++) {
        const v = new T.Vector3().fromBufferAttribute(ns, k)
        if (v.z > 0.9) {
          v.set(ps.getX(k) * 0.063, ps.getY(k) * 0.072, 1).normalize()
          ns.setXYZ(k, v.x, v.y, v.z)
        }
      }
      parts.buttons[name] = { button, mat: keyMat, depth: 0.25, dir: i }
    } else {
      lathe(axis, 'Socket', m.gap, [
        [0, -2.4],
        [5.52, -2.4],
        [5.52, -0.35],
        [5.36, 0.38],
        [4.99, 0.48],
        [0, 0.48],
      ])
      ring(axis, 'Gasket', m.trim, 5.34, 0.18, 0, 0, 0.27)
      const button = group(axis, name, 0, 0, 0.18)
      lathe(button, 'Clear rim', m.rim, [
        [0, 0],
        [4.84, 0],
        [4.96, 0.6],
        [4.97, 2.41],
        [4.91, 2.78],
        [4.68, 3.18],
        [4.39, 3.26],
        [0, 3.2],
      ])
      lathe(button, 'Ceramic', keyMat, [
        [0, 2.99],
        [4.55, 2.98],
        [4.74, 3.1],
        [4.47, 3.36],
        [4.17, 3.5],
        [3.28, 3.55],
        [0, 3.58],
      ])
      ring(button, 'Key edge', m.clear, 4.7, 0.115, 0, 0, 3.25)
      const cap = group(button, 'Glyph', 0, 0, 3.53)
      symbol(cap, i, m.ink)
      parts.buttons[name] = { button, mat: keyMat, depth: 0.18, bit: [128, 64, 32, 16][i] }
    }
  }
  const mount = group(parent, left ? 'Create' : 'Options', side * 38.34, 35.04, 11.4)
  mount.rotation.z = -side * 0.244
  mount.rotation.x = -0.13
  pill(mount, 'Slot', m.gap, 4.08, 7.79, 2.04, 0.78, 0.14, 0, 0, -0.43)
  const key = group(mount, 'Key', 0, 0, 0.33)
  const mat = m.glass.clone()
  pill(key, 'Cap', mat, 2.95, 6.78, 1.46, 1.46, 0.32)
  parts.buttons[left ? 'create' : 'options'] = { button: key, mat, depth: 0.33, b1: left ? 16 : 32 }
  for (let i = -1; i <= 1; i++) {
    if (left)
      line(
        mount,
        'Create mark',
        m.ink,
        [
          [i * 0.87, 4.98, -0.04],
          [i * 1.29, 6.74, -0.32],
        ],
        0.17,
      )
    else
      line(
        mount,
        'Options mark',
        m.ink,
        [
          [-1.4, 5.84 + i * 0.68, -0.19 - i * 0.1],
          [1.4, 5.84 + i * 0.68, -0.19 - i * 0.1],
        ],
        0.135,
      )
  }
}

function sticks(parent, m, parts, s) {
  const base = group(parent, s < 0 ? 'Left thumbstick' : 'Right thumbstick', s * 25.7, -3.58, 10.84)
  lathe(base, 'Thumbwell', m.graphite, [
    [14.66, -1.8],
    [14.19, -0.02],
    [13.5, 0.62],
    [13, 1.14],
    [12.56, 1.52],
    [12, 1.61],
    [11.62, 1.48],
    [11.35, 1.07],
    [11.24, -1.92],
    [0, -1.92],
  ])
  disc(base, 'Well shadow', m.gap, 11.43, 0, 0, 0.84)
  ring(base, 'Well seam', m.gap, 11.44, 0.24, 0, 0, 1.26)
  const indicator = material('#313341', 0.46)
  ring(base, 'Travel', indicator, 11.78, 0.23, 0, 0, 1.54)
  const pivot = group(base, 'Gimbal', 0, 0, -4)
  lathe(pivot, 'Ball', m.rubber, [
    [0, 2],
    [10.97, 2.73],
    [10.61, 5.15],
    [9.6, 6.9],
    [8, 8.85],
    [5.34, 10.32],
    [0, 10.37],
  ])
  const cap = group(pivot, 'Thumb cap', 0, 0, 12.1)
  lathe(cap, 'Stick', m.gap, [
    [0, -4.22],
    [4.7, -4.22],
    [4.6, -1.32],
    [7.54, -0.8],
    [8.41, -0.24],
    [8.84, 0.16],
    [8.72, 1.2],
    [0, 1],
  ])
  lathe(cap, 'Rubber top', m.rubber, [
    [0, -0.33],
    [7.82, -0.39],
    [8.99, 0.24],
    [9.37, 0.85],
    [9.64, 1.7],
    [9.62, 2.12],
    [9.35, 2.73],
    [8.9, 3.14],
    [8.34, 3.29],
    [7.57, 3.17],
    [7, 2.85],
    [6.48, 2.58],
    [5.6, 2.37],
    [4.2, 2.13],
    [2.2, 1.96],
    [0, 1.91],
  ])
  // Real, shallow circumferential ribs rather than a bitmap normal map.
  wall(
    cap,
    'Knurling',
    m.knurl,
    (t) => {
      const angle = (t - 0.4) * PI * 0.84
      return (q) => {
        const h = 0.085 * (0.55 + 0.45 * cos(q * tau * 84)) * sin(t * PI)
        const radius = 8.13 + (1.55 + h) * cos(angle)
        return [radius * cos(q * tau), radius * sin(q * tau), 1.71 + (1.61 + h) * sin(angle)]
      }
    },
    8,
    336,
  )
  ring(cap, 'Inner tactile edge', m.graphite, 6.7, 0.13, 0, 0, 2.71)
  parts[s < 0 ? 'ls' : 'rs'] = { pivot, cap, indicator }
}

function shoulders(parent, m, parts, s) {
  const label = s < 0 ? 'L' : 'R'
  const base = group(parent, label + ' shoulder', s * 48.02, 41.18, -0.34)
  base.rotation.z = -s * 0.194
  pill(base, 'Housing', m.gap, 23.4, 8.9, 3.4, 16.2, 1.1, 0, 0, -12.3)
  const one = group(base, label + '1', 0, 0, 0)
  const cap = m.trigger.clone()
  const button = pill(one, 'Bumper', cap, 21.25, 7.7, 2.95, 9.92, 1.2, 0, 3.02, -4.92)
  button.rotation.x = 0.16
  const two = group(base, label + '2', 0, 1.95, -5.5)
  const trigger = m.trigger.clone()
  const form = pill(two, 'Lever', trigger, 20.4, 10.15, 3.56, 14.4, 1.18, 0, -2.1, -15.37)
  form.rotation.x = 0.255
  pill(two, 'Tip', trigger, 19.5, 6.64, 2.93, 2.6, 1.18, 0, 1.97, -17.25)
  parts[label + '1'] = { object: one, mat: cap }
  parts[label + '2'] = { object: two, mat: trigger }
  for (const n of [1, 2]) {
    const labelBase = group(
      n === 1 ? one : two,
      label + n + ' mark',
      0,
      n === 1 ? 8.08 : 6.25,
      n === 1 ? 0.29 : -11.1,
    )
    labelBase.rotation.x = -PI / 2 + (n === 1 ? 0.16 : 0.255)
    const stroke = (path) =>
      line(
        labelBase,
        'Mark',
        m.silver,
        path.map((a) => [...a, 0]),
        0.16,
      )
    if (s < 0)
      stroke([
        [-2.52, 1.38],
        [-2.52, -1.38],
        [-0.61, -1.38],
      ])
    else {
      stroke([
        [-2.52, -1.38],
        [-2.52, 1.38],
        [-1.15, 1.38],
        [-0.65, 0.81],
        [-0.65, 0.38],
        [-1.2, -0.12],
        [-2.52, -0.12],
      ])
      stroke([
        [-1.45, -0.12],
        [-0.57, -1.38],
      ])
    }
    if (n === 1)
      stroke([
        [0.44, 0.56],
        [1.49, 1.38],
        [1.49, -1.38],
      ])
    else
      stroke([
        [0.48, 0.65],
        [0.68, 1.13],
        [1.61, 1.42],
        [2.34, 1.13],
        [2.54, 0.57],
        [2.19, -0.07],
        [0.48, -1.38],
        [2.59, -1.38],
      ])
  }
}
function home(parent, m, parts) {
  const g = group(parent, 'Home', 0, -2.38, 11.63)
  const homeMat = m.home.clone()
  const s = new T.Shape()
  s.moveTo(-1.31, 4.23)
  s.lineTo(1.41, 3.36)
  s.bezierCurveTo(3.58, 2.73, 3.55, 1.17, 3.27, 0.08)
  s.bezierCurveTo(3.03, -0.64, 2.09, -1, 1.15, -0.51)
  s.lineTo(1.12, 2.3)
  s.quadraticCurveTo(0.75, 2.87, 0.57, 2.44)
  s.lineTo(0.57, -4.12)
  s.lineTo(-1.31, -3.47)
  s.closePath()
  plate(g, 'Home key', homeMat, s, 0.84, 0.15)
  line(
    g,
    'Home key',
    homeMat,
    [
      [1, -1.47, 0.36],
      [3.01, -0.87, 0.36],
      [5, -1.64, 0.36],
      [1.14, -3.42, 0.36],
    ],
    0.57,
    false,
    true,
  )
  line(
    g,
    'Home key',
    homeMat,
    [
      [-1.9, -1.19, 0.36],
      [-5.07, -2.72, 0.36],
      [-3.62, -3.37, 0.36],
      [-1.85, -3.06, 0.36],
    ],
    0.57,
    false,
    true,
  )
  parts.buttons.ps = { button: g, mat: homeMat, depth: 11.63, b2: 1 }
}
export function controls(parent, m, parts) {
  parts.buttons = {}
  for (const s of [-1, 1]) {
    buttons(parent, m, parts, s)
    sticks(parent, m, parts, s)
    shoulders(parent, m, parts, s)
  }
  home(parent, m, parts)
}
