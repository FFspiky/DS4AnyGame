// Cross-section lofts and lathed parts. Model dimensions are in millimetres.
// Closed rings share vertices. This gives the injection-moulded shells continuous normals.
import * as T from 'three'

export const { sin, cos, PI, sqrt, abs, max, min } = Math
export const tau = PI * 2
export const v3 = (x = 0, y = 0, z = 0) => new T.Vector3(x, y, z)
export function material(color, roughness = 0.44, metalness = 0.01, options = {}) {
  const m = new T.MeshStandardMaterial({ color, roughness, metalness, side: T.DoubleSide, ...options })
  m.name = String(color)
  return m
}
export function place(parent, part, name, x = 0, y = 0, z = 0) {
  part.name = name
  part.position.set(x, y, z)
  parent.add(part)
  return part
}
export const group = (parent, name, ...p) => place(parent, new T.Group(), name, ...p)
export const mesh = (parent, geo, mat, name, ...p) => place(parent, new T.Mesh(geo, mat), name, ...p)
export function lathe(parent, name, mat, profile, x = 0, y = 0, z = 0, count = 64) {
  const g = new T.LatheGeometry(
    profile.map(([r, h]) => new T.Vector2(r, h)),
    count,
  )
  g.rotateX(PI / 2)
  return mesh(parent, g, mat, name, x, y, z)
}
export function plate(parent, name, mat, shape, depth, bevel, x = 0, y = 0, z = 0, curveSegments = 8) {
  let g = new T.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: bevel > 0,
    bevelSize: bevel,
    bevelThickness: bevel,
    bevelSegments: 4,
    steps: 1,
    curveSegments,
  })
  return mesh(parent, g, mat, name, x, y, z)
}
export function rounded(w, h, r) {
  const a = w / 2,
    b = h / 2
  r = min(r, a, b)
  let s = new T.Shape()
  s.moveTo(-a + r, b)
  s.lineTo(a - r, b)
  s.quadraticCurveTo(a, b, a, b - r)
  s.lineTo(a, -b + r)
  s.quadraticCurveTo(a, -b, a - r, -b)
  s.lineTo(-a + r, -b)
  s.quadraticCurveTo(-a, -b, -a, -b + r)
  s.lineTo(-a, b - r)
  s.quadraticCurveTo(-a, b, -a + r, b)
  return s
}
export function pill(parent, name, mat, w, h, r, d, b, ...p) {
  return plate(parent, name, mat, rounded(w, h, r), d, b, ...p)
}
export function line(parent, name, mat, points, r = 0.22, closed = false, smooth = false) {
  const ps = points.map((a) => v3(...a))
  let curve
  if (smooth) curve = new T.CatmullRomCurve3(ps, closed)
  else {
    curve = new T.CurvePath()
    if (closed) ps.push(ps[0])
    for (let i = 1; i < ps.length; i++) curve.add(new T.LineCurve3(ps[i - 1], ps[i]))
  }
  return mesh(
    parent,
    new T.TubeGeometry(
      curve,
      (closed ? points.length : points.length - 1) * (smooth ? 5 : 6),
      r,
      6,
      closed,
    ),
    mat,
    name,
  )
}
export function ring(parent, name, mat, radius, tube, x = 0, y = 0, z = 0, segments = 56) {
  return mesh(parent, new T.TorusGeometry(radius, tube, 8, segments), mat, name, x, y, z)
}
export function disc(parent, name, mat, r, x, y, z, h = 0.16, count = 32) {
  return lathe(
    parent,
    name,
    mat,
    [
      [0, -h],
      [r, -h],
      [r, 0],
      [0, 0],
    ],
    x,
    y,
    z,
    count,
  )
}
export function wall(parent, name, mat, profile, rows, cols, tint = null, flip = false) {
  const positions = [],
    colors = [],
    indices = []
  for (let i = 0; i <= rows; i++) {
    const points = profile(i / rows)
    for (let j = 0; j < cols; j++) {
      const q = j / cols,
        pt = points(q)
      positions.push(...pt)
      if (tint) colors.push(...tint(pt, q, i / rows))
      if (i === 0) continue
      const a = (i - 1) * cols + j,
        b = (i - 1) * cols + ((j + 1) % cols),
        c = a + cols,
        d = b + cols
      if (!flip) indices.push(a, b, c, b, d, c)
      else indices.push(a, c, b, b, c, d)
    }
  }
  const geom = new T.BufferGeometry()
  geom.setAttribute('position', new T.Float32BufferAttribute(positions, 3))
  if (tint) geom.setAttribute('color', new T.Float32BufferAttribute(colors, 3))
  geom.setIndex(indices)
  geom.computeVertexNormals()
  return mesh(parent, geom, mat, name)
}

// Cubic interpolation with slope limiting at extrema. The individual handles
// taper to a rounded heel without introducing kinks at the sampled heights.
export function section(keys, y) {
  let i = 0
  while (i < keys.length - 2 && keys[i + 1][0] < y) i++
  const a = keys[i],
    b = keys[i + 1],
    pre = keys[max(0, i - 1)],
    post = keys[min(keys.length - 1, i + 2)]
  const h = b[0] - a[0],
    t = max(0, min(1, (y - a[0]) / h))
  const slope = (p, q, k) => (q[k] - p[k]) / (q[0] - p[0] || 1)
  const deriv = (x, y) => (x * y > 0 ? (2 * x * y) / (x + y) : 0)
  return a.slice(1).map((value, j) => {
    let k = j + 1,
      d = slope(a, b, k)
    const left = pre === a ? d : deriv(slope(pre, a, k), d)
    const right = post === b ? d : deriv(d, slope(b, post, k))
    return value + (b[k] - value) * t * t * (3 - 2 * t) + h * t * (t - 1) * ((t - 1) * left + t * right)
  })
}
export function loop(points, sign, y) {
  const curve = new T.CatmullRomCurve3(
    points.map(([x, z]) => v3(sign * x, y, z)),
    true,
    'centripetal',
  )
  return (q) => curve.getPoint(q).toArray()
}
export const mix = (a, b, t) => a + (b - a) * t
export const shade = (k, c = 0) => [k * (1 - c * 0.7), k * (1 - c * 0.4), k * (1 + c * 0.5)]
export const gauss = (d, w) => Math.exp(-((d / w) ** 2))
