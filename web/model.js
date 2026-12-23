import * as T from 'three'
import { material } from './sculpt.js'
import { shell } from './housing.js'
import { controls } from './controls.js'

export function makeController() {
  const materials = {
    gap: material('#080a11', 0.55),
    graphite: material('#353640', 0.46),
    trim: material('#525564', 0.44),
    home: material('#0b0c13', 0.24, 0.32),
    silver: material('#999eac', 0.46, 0.24),
    ink: material('#575b68', 0.34, 0.06),
    panel: material('#ebedf5', 0.62),
    back: material('#c8cbd5', 0.68),
    glass: material('#d1d4e0', 0.235, 0.12),
    rim: material('#838ba2', 0.19, 0.37),
    clear: material('#ecf1ff', 0.17, 0.28),
    mute: material('#313440', 0.4),
    led: material('#344fff', 0.22, 0.04, { emissive: 0x264bff, emissiveIntensity: 1.45 }),
    active: material('#887bff', 0.32, 0.01, { emissive: 0x664bfc }),
    rubber: material('#272731', 0.59),
    knurl: material('#353640', 0.64),
    trigger: material('#171924', 0.3, 0.12),
  }
  const object = new T.Group(),
    parts = {}
  object.name = 'DS4AnyGame · DualSense'
  shell(object, materials, parts)
  controls(object, materials, parts)
  object.updateMatrixWorld(true)
  return { object, parts, materials }
}
const center = (value) => {
  const v = (value ?? 127.5) - 127.5
  return Math.abs(v) < 5 ? 0 : Math.sign(v) * Math.min(1, (Math.abs(v) - 5) / 122.5)
}
const black = new T.Color(0)
const lit = new T.Color(0x5139ff)
const lift = (mat, on) => mat.emissive.copy(on ? lit : black)
export function setState(model, state = {}, levels = {}, test = null) {
  const { parts: p, materials: m } = model
  const { b0 = 8, b1 = 0, b2 = 0 } = state
  for (const b of Object.values(p.buttons)) {
    const hat = b0 & 15
    const on =
      b.dir !== undefined
        ? hat < 8 && Math.min(Math.abs(hat - 2 * b.dir), 8 - Math.abs(hat - 2 * b.dir)) <= 1
        : b.bit & b0 || b.b1 & b1 || b.b2 & b2
    b.button.position.z = b.depth - (on ? 0.81 : 0)
    lift(b.mat, on)
  }
  for (const s of ['l', 'r']) {
    let left = s === 'l',
      stick = p[s + 's']
    let dx = center(state[s + 'x']),
      dy = center(state[s + 'y'])
    stick.pivot.rotation.set(dy * 0.34, dx * 0.34, 0)
    const pressed = b1 & (left ? 64 : 128)
    stick.cap.position.z = pressed ? 11.05 : 12.1
    lift(stick.indicator, pressed || Math.abs(dx) + Math.abs(dy) > 0.06)
    const one = p[s.toUpperCase() + '1'],
      two = p[s.toUpperCase() + '2']
    let bumper = b1 & (left ? 1 : 2),
      trigger = (state[s + '2'] || 0) / 255
    one.object.position.y = bumper ? -1.28 : 0
    two.object.rotation.x = -trigger * 0.42
    lift(one.mat, bumper)
    lift(two.mat, trigger > 0.015 || test === (left ? 'left' : 'right'))
  }
  p.pad.position.z = b2 & 2 ? -0.71 : 0
  if (state.touch?.active) {
    p.finger.visible = true
    p.finger.position.set((state.touch.x / 1919 - 0.5) * 52, 42 - (state.touch.y / 1079) * 27, 14.6)
  } else p.finger.visible = false
  lift(m.panel, b2 & 2)
  m.mute.emissive.setHex(b2 & 4 ? 0xff4100 : 0)
  if (levels.color) {
    let [r, g, b] = levels.color
    m.led.emissive.setRGB(r / 255, g / 255, b / 255, T.SRGBColorSpace)
    m.led.color.copy(m.led.emissive).multiplyScalar(0.45)
  }
}
