import * as T from 'three'
import { loadController } from './bind.js'
import { makeController, setState } from './model.js'

// The renderer runs only on resize, motion or a visible change of controller state.
// Reflection cards on a neutral photographic surround. Only local Three.js primitives.
function lighting(renderer, scene) {
  const studio = new T.Scene()
  studio.background = new T.Color(0.12, 0.13, 0.15)
  function panel(x, y, z, w, h, power) {
    const mat = new T.MeshBasicMaterial({ color: new T.Color(power, power, power), side: T.DoubleSide })
    const card = new T.Mesh(new T.PlaneGeometry(w, h), mat)
    card.position.set(x, y, z)
    card.lookAt(0, 0, 0)
    studio.add(card)
  }
  panel(-6, 7, 5, 7, 5, 4.2)
  panel(8, 2, 5, 2, 8, 3.5)
  panel(0, 7, -5, 11, 2, 5.4)
  panel(-8, 0, -4, 1.6, 11, 4)
  panel(3, -6, 6, 8, 2, 0.85)
  const pmrem = new T.PMREMGenerator(renderer)
  const target = pmrem.fromScene(studio, 0.045)
  pmrem.dispose()
  studio.children.forEach((o) => {
    o.geometry.dispose()
    o.material.dispose()
  })
  scene.environment = target.texture
  scene.environmentIntensity = 0.72
  scene.add(new T.HemisphereLight(0xf7f9ff, 0x999da5, 0.41))
  function sun(x, y, z, color, power) {
    const light = new T.DirectionalLight(color, power)
    light.position.set(x, y, z)
    scene.add(light)
    return light
  }
  sun(-105, 135, 170, 0xfffbf6, 1.45)
  sun(145, -15, 100, 0xe7f0ff, 0.45)
  sun(105, 46, -84, 0xb0b3ff, 1.91)
  sun(-135, -29, -72, 0x9fa9ff, 1.55)
  return target
}

async function chooseModel(canvas) {
  try {
    const response = await fetch('/assets/dualsense.glb', { signal: AbortSignal.timeout(7500) })
    if (!response.ok) throw Error('No local GLB')
    const model = await loadController(await response.arrayBuffer())
    canvas.dataset.model = 'studio'
    return model
  } catch {
    const model = makeController()
    model.update = (s, fx, test) => setState(model, s, fx, test)
    canvas.dataset.model = 'procedural'
    return model
  }
}

export async function mount(container, ready) {
  const canvas = container.querySelector('canvas')
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-88, 88, 57, -57, 1, 800)
  const renderer = new T.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: true,
    powerPreference: 'low-power',
    preserveDrawingBuffer: false,
  })
  renderer.setClearColor(0, 0)
  renderer.outputColorSpace = T.SRGBColorSpace
  renderer.toneMapping = T.NeutralToneMapping
  renderer.toneMappingExposure = 0.97
  const target = lighting(renderer, scene)
  const model = await chooseModel(canvas)
  const turntable = new T.Group()
  const centered = new T.Group()
  centered.position
    .copy(new T.Box3().setFromObject(model.object, true).getCenter(new T.Vector3()))
    .negate()
  centered.add(model.object)
  turntable.add(centered)
  scene.add(turntable)
  turntable.updateMatrixWorld(true)
  // A sparse set of points on the actual shell bounds the projection as the device turns.
  const hull = [],
    v = new T.Vector3()
  model.object.traverse((part) => {
    if (!part.isMesh || !part.visible) return
    const p = part.geometry.attributes.position
    const stride = Math.max(7, Math.floor(p.count / 560))
    for (let i = 0; i < p.count; i += stride) {
      v.fromBufferAttribute(p, i).applyMatrix4(part.matrixWorld)
      hull.push(v.x, v.y, v.z)
    }
  })
  const project = new T.Matrix4()
  function fit() {
    const q = project.makeRotationFromEuler(turntable.rotation).elements
    let y0 = 1e3,
      y1 = -1e3,
      w = 0
    for (let j = 0; j < hull.length; j += 3) {
      const px = q[0] * hull[j] + q[4] * hull[j + 1] + q[8] * hull[j + 2]
      const py = q[1] * hull[j] + q[5] * hull[j + 1] + q[9] * hull[j + 2]
      y0 = Math.min(y0, py)
      y1 = Math.max(y1, py)
      w = Math.max(w, Math.abs(px))
    }
    turntable.position.y = -(y0 + y1) / 2
    camera.zoom = Math.min(1, (camera.top * 1.91) / (y1 - y0), (camera.right * 0.96) / w)
    camera.updateProjectionMatrix()
  }
  camera.position.set(0, 0, 320)
  const start = [0.115, 0]
  let [pitch, yaw] = start,
    nextPitch = pitch,
    nextYaw = yaw
  let lastKey = '',
    drag = null,
    frame = 0,
    dirty = true,
    visible = true,
    disposed = false
  let input = {},
    levels = {},
    test = null
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)')
  function draw() {
    frame = 0
    if (disposed || !visible || document.hidden) return
    let k = reduce.matches ? 1 : drag ? 0.54 : 0.19
    pitch += (nextPitch - pitch) * k
    yaw += (nextYaw - yaw) * k
    const moving = Math.abs(nextPitch - pitch) + Math.abs(nextYaw - yaw) > 0.001
    if (!moving) {
      pitch = nextPitch
      yaw = nextYaw
    }
    if (dirty) {
      model.update(input, levels, test)
      dirty = false
    }
    turntable.rotation.set(pitch, yaw, 0, 'XYZ')
    fit()
    renderer.render(scene, camera)
    if (moving) request()
    if (!canvas.dataset.ready) {
      canvas.dataset.ready = 'true'
      container.classList.add('has-model')
      ready?.()
    }
  }
  function request() {
    if (!frame && visible && !document.hidden && !disposed) frame = requestAnimationFrame(draw)
  }
  function size() {
    let w = canvas.clientWidth,
      h = canvas.clientHeight
    if (!w || !h) return
    const density = Math.min(2, Math.max(window.devicePixelRatio, 1.45), 1360 / w)
    renderer.setPixelRatio(density)
    renderer.setSize(w, h, false)
    const width = Math.max(167, (112 * w) / h)
    camera.left = -width / 2
    camera.right = width / 2
    camera.top = (width * h) / w / 2
    camera.bottom = -camera.top
    camera.updateProjectionMatrix()
    request()
  }
  const resize = new ResizeObserver(size)
  resize.observe(canvas)
  const intersection = new IntersectionObserver((entries) => {
    visible = entries[0].isIntersecting
    if (visible) {
      size()
      request()
    }
  })
  intersection.observe(canvas)
  function orientation(name) {
    nextPitch = name === 'back' ? -0.12 : name === 'top' ? 1.15 : start[0]
    const a = name === 'back' ? Math.PI : 0
    nextYaw = a + Math.round((yaw - a) / (2 * Math.PI)) * 2 * Math.PI
    container.classList.toggle('rotated', name !== 'front')
    request()
  }
  function rotate(x, y) {
    nextYaw = x
    nextPitch = Math.min(1.47, Math.max(-1.37, y))
    container.classList.add('rotated')
    request()
  }
  canvas.addEventListener('pointerdown', (event) => {
    if (event.button !== 0 || !event.isPrimary) return
    drag = { x: event.clientX, y: event.clientY, p: pitch, a: yaw }
    canvas.setPointerCapture(event.pointerId)
    canvas.classList.add('grabbing')
  })
  canvas.addEventListener('pointermove', (event) => {
    if (!drag || !event.isPrimary) return
    const gain = 4.2 / canvas.clientWidth
    rotate(drag.a + (event.clientX - drag.x) * gain, drag.p + (event.clientY - drag.y) * gain)
  })
  canvas.addEventListener('lostpointercapture', () => {
    drag = null
    canvas.classList.remove('grabbing')
  })
  canvas.addEventListener('dblclick', () => orientation('front'))
  canvas.addEventListener('keydown', (e) => {
    const delta = {
      ArrowUp: [0, -0.19],
      ArrowDown: [0, 0.19],
      ArrowLeft: [-0.28, 0],
      ArrowRight: [0.28, 0],
    }[e.key]
    if (delta) {
      e.preventDefault()
      rotate(nextYaw + delta[0], nextPitch + delta[1])
    }
    if (e.key === 'Home' || e.key === 'Enter') orientation('front')
  })
  canvas.addEventListener('webglcontextlost', (e) => {
    e.preventDefault()
    container.classList.remove('has-model')
    delete canvas.dataset.ready
  })
  canvas.addEventListener('webglcontextrestored', () => {
    dirty = true
    size()
  })
  document.addEventListener('visibilitychange', request)
  function update(s = {}, fx = {}, kind = null) {
    // Clip stick drift in the render key so a resting pad never keeps the GPU awake.
    const quantize = (x) => (x === undefined || Math.abs(x - 127.5) < 5 ? 128 : Math.round(x / 2) * 2)
    const key = [
      quantize(s.lx),
      quantize(s.ly),
      quantize(s.rx),
      quantize(s.ry),
      s.b0,
      s.b1,
      s.b2,
      s.l2,
      s.r2,
      s.touch?.active && s.touch.x,
      s.touch?.active && s.touch.y,
      fx.color?.join(':'),
      kind,
    ].join(',')
    if (key === lastKey) return
    lastKey = key
    input = s
    levels = fx
    test = kind
    dirty = true
    request()
  }
  size()
  return {
    orientation,
    update,
    dispose() {
      disposed = true
      resize.disconnect()
      intersection.disconnect()
      document.removeEventListener('visibilitychange', request)
      model.dispose?.()
      scene.traverse((o) => {
        if (o.isMesh) {
          o.geometry.dispose()
          o.material.dispose()
        }
      })
      target.dispose()
      renderer.dispose()
    },
  }
}
