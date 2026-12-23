// For the pinned DualSense Studio GLB only. Attribution and modifications in ATTRIBUTION.md.
import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

const v = (...args) => new T.Vector3(...args)
const bounds = (mesh) => new T.Box3().setFromObject(mesh, true)
const clamp = (x, max = 1) => Math.max(0, Math.min(max, x))
const axis = (x = 127.5) => Math.sign(x - 127.5) * clamp((Math.abs(x - 127.5) - 5) / 122.5)
const directions = ['up', 'right', 'down', 'left']
const face = ['square', 'cross', 'circle', 'triangle']
const inputs = [
  ...directions,
  ...face,
  'create',
  'options',
  'ps',
  'mute',
  'touchpad',
  'l1',
  'r1',
  'l2',
  'r2',
  'left-stick',
  'right-stick',
]

// Physical ink strokes projected onto the caps. No external fonts, images or shaders.
function marks(group, surface, name, material, origin) {
  group.updateWorldMatrix(true, true)
  const shoulder = /^[lr][12]$/.test(name)
  const center = origin ?? bounds(surface).getCenter(v())
  const r = 2.66
  const paths = {
    square: [
      [
        [-r, -r],
        [r, -r],
        [r, r],
        [-r, r],
        [-r, -r],
      ],
    ],
    triangle: [
      [
        [0, 3.16],
        [-3, -2.32],
        [3, -2.32],
        [0, 3.16],
      ],
    ],
    circle: [
      Array.from({ length: 33 }, (_, i) => [
        Math.cos((i * Math.PI) / 16) * 3,
        Math.sin((i * Math.PI) / 16) * 3,
      ]),
    ],
    cross: [
      [
        [-2.32, 2.32],
        [2.32, -2.32],
      ],
      [
        [-2.32, -2.32],
        [2.32, 2.32],
      ],
    ],
    create: [-1, 0, 1].map((i) => [
      [i * 0.86, -0.82],
      [i * 1.33 + 0.36, 0.82],
    ]),
    options: [-1, 0, 1].map((i) => [
      [-1.42, i * 0.69 + 0.27],
      [1.42, i * 0.69 - 0.27],
    ]),
  }
  const lines = shoulder
    ? [
        name[0] === 'l'
          ? [
              [-2.8, 1.9],
              [-2.8, -1.9],
              [-0.44, -1.9],
            ]
          : [
              [-2.8, -1.9],
              [-2.8, 1.9],
              [-1, 1.9],
              [-0.4, 1.32],
              [-0.4, 0.5],
              [-1, -0.05],
              [-2.7, -0.05],
            ],
        ...(name[0] === 'r'
          ? [
              [
                [-1.7, -0.05],
                [-0.34, -1.9],
              ],
            ]
          : []),
        name[1] === '1'
          ? [
              [0.64, 0.95],
              [1.75, 1.9],
              [1.75, -1.9],
            ]
          : [
              [0.53, 0.98],
              [0.88, 1.64],
              [1.6, 1.9],
              [2.45, 1.65],
              [2.84, 0.8],
              [2.55, 0.06],
              [0.58, -1.9],
              [2.92, -1.9],
            ],
      ]
    : paths[name]
  const cast = new T.Raycaster()
  const project = ([x, y]) => {
    if (shoulder) cast.set(v(center.x + x, 80, center.z - y), v(0, -1, 0))
    else cast.set(v(center.x + x, center.y + y, 60), v(0, 0, -1))
    const hit = cast.intersectObject(surface, false)[0]
    if (!hit) throw new Error('Missing cap surface for ' + name)
    return group.worldToLocal(hit.point.addScaledVector(cast.ray.direction, -0.035))
  }
  const segments = []
  for (const line of lines) {
    const points = []
    for (let i = 1; i < line.length; i++) {
      const from = line[i - 1],
        to = line[i]
      const n = Math.ceil(Math.hypot(from[0] - to[0], from[1] - to[1]) / 0.7)
      for (let j = i === 1 ? 0 : 1; j <= n; j++)
        points.push(project(from.map((x, k) => x + ((to[k] - x) * j) / n)))
    }
    const path = new T.CurvePath()
    for (let i = 1; i < points.length; i++) path.add(new T.LineCurve3(points[i - 1], points[i]))
    const radius = origin ? 0.135 : shoulder ? 0.185 : 0.265
    segments.push(new T.TubeGeometry(path, points.length * 2, radius, 6))
  }
  const stroke = new T.Mesh(mergeGeometries(segments), material)
  for (const part of segments) part.dispose()
  stroke.name = name + ' ink'
  group.add(stroke)
}

// Accept the local GLB as ArrayBuffer. An outer Group provides the same +Z face and millimetres as web/model.js.
export async function loadController(buffer, { finish = true } = {}) {
  if (!(buffer instanceof ArrayBuffer)) throw new TypeError('Expected dualsense.glb ArrayBuffer')
  const manager = new T.LoadingManager()
  manager.setURLModifier((url) => {
    if (!url.startsWith('blob:')) throw new Error('Only embedded GLB textures are supported')
    return url
  })
  const { scene } = await new GLTFLoader(manager).parseAsync(buffer, '')
  // GLTFLoader sanitizes the scene and root node names to the same string.
  const root = scene.children[0]
  const object = new T.Group(),
    parts = {},
    lit = {},
    materials = new Set(),
    textures = new Set()
  let disposed = false
  function dispose() {
    if (disposed) return
    disposed = true
    object.removeFromParent()
    const resources = new Set()
    for (const parent of [object, scene])
      parent.traverse((m) => {
        if (m.isMesh) {
          resources.add(m.geometry)
          materials.add(m.material)
        }
      })
    for (const mat of materials) {
      for (const entry of Object.values(mat)) if (entry?.isTexture) textures.add(entry)
      mat.dispose()
    }
    for (const texture of textures) {
      texture.dispose()
      texture.image?.close?.()
    }
    for (const geo of resources) geo.dispose()
  }
  try {
    if (root?.children.length !== 81 || !root.children.every((m) => m.isMesh))
      throw new Error('Expected the 81-mesh split model')
    object.name = 'DualSense · Taohid Animation'
    const factor = 160 / bounds(root).getSize(v()).x
    const ink = new T.MeshStandardMaterial({ color: 0x464953, roughness: 0.46 })
    const silver = new T.MeshStandardMaterial({ color: 0xb1b4bd, roughness: 0.48 })
    materials.add(ink)
    materials.add(silver)
    for (const name of [...inputs, 'lights']) {
      const g = (parts[name] = new T.Group())
      g.name = name
      object.add(g)
    }
    let led, panel
    for (const mesh of [...root.children]) {
      const { control, part } = mesh.userData
      materials.add(mesh.material)
      mesh.scale.setScalar(factor)
      const group = parts[control] ?? object
      group.add(mesh)
      if (part === 'touchpad-surround') led = mesh.material
      if (part === 'surface') panel = mesh
      if (control && /^(cap|head-and-shaft|bumper|trigger|button|logo|surface)$/.test(part)) {
        mesh.material = lit[control] ??= mesh.material.clone()
      }
      if (!finish) continue
      const m = mesh.material
      if (
        /^white-shell-detail-(?:[789]|1[0-5])$/.test(part) ||
        ['ps-mount', 'mute-mount'].includes(part)
      ) {
        mesh.material = ink
      } else if (part === 'back-shell') {
        m.roughness = 0.62
        m.metalness = 0
        m.normalScale.multiplyScalar(0.46)
      } else if (part === 'head-and-shaft' || part === 'trigger' || part === 'bumper') {
        m.color.setHex(part === 'head-and-shaft' ? 0x393a3c : 0x262629)
        m.roughness = part === 'head-and-shaft' ? 0.61 : 0.38
        m.metalness = 0.02
      } else if (part === 'black-front-shell' || part === 'logo') {
        m.color.setHex(part === 'logo' ? 0x18191c : 0x38393c)
        m.roughness = part === 'logo' ? 0.28 : 0.46
      } else if (part === 'cap' || ['create', 'options'].includes(control)) {
        m.color.setHex(0xc6cad2)
        m.roughness = 0.27
        m.metalness = 0.09
      } else if (part === 'surface' || /^white-shell-(left|right)$/.test(part)) {
        m.color.setHex(part === 'surface' ? 0xe0e2e6 : 0xededee)
        m.roughness = 0.47
        m.metalness = 0.03
      }
    }
    for (const name of inputs) {
      const g = parts[name]
      if (!lit[name]) throw new Error('Missing control ' + name)
      if (name.endsWith('-stick') || name.endsWith('2')) {
        const p = bounds(g).getCenter(v())
        if (name.endsWith('2')) p.set(p.x, 46.8, 0.36)
        else p.z = 18
        g.position.copy(p)
        for (const m of g.children) m.position.sub(p)
      }
      if (finish && (face.includes(name) || /^[lr][12]$/.test(name))) {
        const surface = g.children.find((m) => m.material === lit[name])
        marks(g, surface, name, face.includes(name) ? ink : silver)
      }
      if (finish && (name === 'create' || name === 'options')) {
        const left = name === 'create'
        const shell = object.children.find(
          (m) => m.userData.part === 'white-shell-' + (left ? 'left' : 'right'),
        )
        marks(object, shell, name, ink, v(left ? -36.35 : 36.35, 44.7, 0))
      }
    }
    const finger = (parts.finger = new T.Mesh(
      new T.SphereGeometry(1.95, 20, 12),
      new T.MeshBasicMaterial({ color: 0x7760ff }),
    ))
    finger.name = 'Touch contact'
    parts.touchpad.add(finger)
    const ledBase = led.color.clone(),
      ledGlow = led.emissive.clone()
    const ray = new T.Raycaster()
    function update(state = {}, levels = {}, test = null) {
      const { b0 = 8, b1 = 0, b2 = 0, touch } = state
      const glow = (name, on) =>
        lit[name].emissive.setHex(on ? (name === 'mute' ? 0xff4100 : 0x5139ff) : 0)
      const press = (name, on, travel = 0.48) => {
        parts[name].position.z = on ? -travel : 0
        glow(name, on)
      }
      const hat = b0 & 15
      for (let i = 0; i < 4; i++) {
        const dist = Math.abs(hat - 2 * i)
        press(directions[i], hat < 8 && Math.min(dist, 8 - dist) <= 1, 0.66)
        press(face[i], b0 & (16 << i))
      }
      press('create', b1 & 16)
      press('options', b1 & 32)
      press('ps', b2 & 1, 0.4)
      press('touchpad', b2 & 2, 0.55)
      press('mute', b2 & 4, 0.36)
      for (const [side, s, mask] of [
        ['left', 'l', 1],
        ['right', 'r', 2],
      ]) {
        const name = side + '-stick',
          stick = parts[name]
        const x = axis(state[s + 'x']),
          y = axis(state[s + 'y'])
        const gain = 0.26 / Math.max(1, Math.hypot(x, y))
        stick.rotation.set(y * gain, x * gain, 0)
        const click = b1 & (mask << 6)
        stick.position.z = click ? 17.42 : 18
        glow(name, click || Math.abs(x) + Math.abs(y) > 0.06)
        const t = clamp((state[s + '2'] ?? (b1 & (mask << 2) ? 255 : 0)) / 255)
        parts[s + '1'].position.y = b1 & mask ? -1 : 0
        parts[s + '2'].rotation.x = -0.25 * t
        glow(s + '1', b1 & mask)
        glow(s + '2', t > 0.015 || test === side)
      }
      finger.visible = !!touch?.active
      if (finger.visible) {
        // Raycast in panel coordinates so external rotations never affect touch coordinates.
        ray.set(v((clamp(touch.x / 1919) - 0.5) * 48, 42 - clamp(touch.y / 1079) * 23, 50), v(0, 0, -1))
        parts.touchpad.updateWorldMatrix(true, true)
        ray.ray.applyMatrix4(parts.touchpad.matrixWorld)
        const hit = ray.intersectObject(panel, false)[0]
        if (hit) finger.position.copy(parts.touchpad.worldToLocal(hit.point))
        else finger.visible = false
      }
      if (levels.color) {
        const [r, g, b] = levels.color
        led.emissive.setRGB(clamp(r / 255), clamp(g / 255), clamp(b / 255), T.SRGBColorSpace)
        led.color.copy(led.emissive).multiplyScalar(0.45)
      } else {
        led.color.copy(ledBase)
        led.emissive.copy(ledGlow)
      }
    }
    update()
    object.updateMatrixWorld(true)
    return { object, parts, update, dispose }
  } catch (error) {
    dispose()
    throw error
  }
}
