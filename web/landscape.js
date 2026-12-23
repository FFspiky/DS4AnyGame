// Small offline landscape prints for titles without local cover art. The seed
// selects colors and terrain only. No game or user strings enter the SVG.
const palettes = [
  ['162346', '4566b6', 'f69397', 'fff3c8', '59488d', '332d62', '161735'],
  ['261d61', '7758c6', 'fda19b', 'fff0cc', '8961b5', '413e8e', '1d1b48'],
  ['102c49', '24748a', '99ebd5', 'fff8d8', '387e85', '205464', '102c43'],
  ['382051', 'b95076', 'fdaf74', 'ffe8af', 'a74363', '692f59', '331e46'],
  ['0d214d', '3c56b2', 'a5dafe', 'fffbd7', '4c73c8', '2a3889', '151541'],
  ['153654', '488bc7', 'efb9b3', 'fff1ce', '6669a3', '3b477f', '1f294f'],
]
const cityGames = new Set([1091500, 730, 1817070, 2050650, 1237970])
const cached = new Map()

export function landscape(g) {
  const id = Number(g.steam_id || g.id)
  const key = id + '/' + g.adapter
  if (cached.has(key)) return cached.get(key)
  let seed = ((id ^ 0x51fa57) * 293) >>> 0
  const rand = (n) => {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0
    return Math.floor((seed / 4294967296) * n)
  }
  const array = (n, fn) => Array.from({ length: n }, (_, i) => fn(i)).join('')
  const road = ['forza', 'f1', 'assetto'].includes(g.adapter)
  const city = cityGames.has(id)
  const choice = { 1091500: 1, 730: 4, 2483190: 3, 1174180: 0, 1551360: 2, 1293830: 5, 367520: 2, 632360: 3 }[
    id
  ]
  const [sky, mid, haze, sun, back, hill, front] = palettes[choice ?? rand(palettes.length)]
  const cx = 530 + rand(153),
    cy = 132 + rand(27),
    r = 44 + rand(34)
  const stars = array(
    67,
    () =>
      '<circle cx="' +
      rand(900) +
      '" cy="' +
      rand(128) +
      '" r="' +
      (rand(12) / 10 + 0.3) +
      '" opacity=".' +
      (3 + rand(7)) +
      '"/>',
  )
  const ridge = (y, range, fill) => {
    let d = 'M-10 340'
    const phase = rand(28)
    for (let i = 0; i <= 80; i++) {
      const x = i * 12
      const dy = Math.sin(phase + i * 0.105) * 0.29 + Math.sin(phase + i * 0.35) * 0.32 + rand(24) / 100
      d += 'L' + x + ' ' + Math.round(y + range * dy - Math.abs(x - cx) * 0.11)
    }
    return '<path fill="#' + fill + '" d="' + d + 'V340Z"/>'
  }
  const clouds = array(11, () => {
    const w = 40 + rand(190)
    return (
      '<path fill="#' +
      sun +
      '" opacity="0.21" d="M' +
      (rand(900) - 60) +
      ' ' +
      (96 + rand(78)) +
      'l' +
      Math.round(w * 0.41) +
      ' -3 11 1 18 -4 26 4z"/>'
    )
  })
  const skyline = (count, max, fill) =>
    array(count, (i) => {
      const x = ((i * 900) / count) | 0,
        w = ((900 / count) | 0) + rand(14)
      const h = 15 + rand(max),
        y = 245 - h
      const windows = array((h / 14) | 0, (j) =>
        rand(3)
          ? '<rect x="' +
            (x + 3 + rand(w - 7)) +
            '" y="' +
            (y + 6 + 10 * j) +
            '" width="' +
            (2 + rand(5)) +
            '" height="2" fill="#' +
            sun +
            '" opacity=".6"/>'
          : '',
      )
      return (
        '<path fill="#' +
        fill +
        '" d="M' +
        x +
        ' 320V' +
        y +
        'h' +
        w +
        'V320Z"/><path stroke="#' +
        fill +
        '" stroke-width="2" d="M' +
        (x + 5) +
        ' ' +
        y +
        'v-' +
        rand(30) +
        '"/>' +
        windows
      )
    })
  // A low horizon leaves space for titles and preserves the sun on wide cards.
  let terrain = ridge(201, 75, back) + ridge(236, 65, hill)
  if (city) {
    terrain = ridge(209, 52, back) + skyline(60, 86, hill) + skyline(35, 116, front)
  } else if (road) {
    terrain +=
      ridge(265, 45, front) +
      '<path fill="#' +
      mid +
      '" d="M0 330Q580 260 570 245T450 215Q760 238 460 330Z"/>' +
      '<path stroke="#' +
      sun +
      '" stroke-width="4" fill="none" d="M73 320Q573 259 571 244T460 215M455 329Q755 238 452 215"/>' +
      '<path stroke="#' +
      haze +
      '" stroke-width="3" stroke-dasharray="30 14" fill="none" d="M278 324Q631 255 592 244"/>'
  } else {
    terrain += ridge(274, 52, front)
    terrain += array(56, () => {
      const x = rand(2) ? rand(265) : 728 + rand(180),
        h = 18 + rand(78)
      return (
        '<path fill="#' +
        front +
        '" transform="translate(' +
        x +
        ' ' +
        (260 - h + rand(22)) +
        ') scale(' +
        (h / 62).toFixed(2) +
        ')" d="M0 0l-8 23 4 -1 -10 17 7 -2 -13 21 16 -3v12h7V55l17 4 -13 -22 7 3 -11 -18 5 1Z"/>'
      )
    })
    terrain += array(
      5,
      () =>
        '<path d="M' +
        (cx - 178 + rand(87)) +
        ' ' +
        (117 + rand(52)) +
        'q4 -1 7 4q2 -4 7 -5" fill="none" stroke="#' +
        front +
        '" stroke-width="1.6"/>',
    )
  }
  const svg =
    '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="320" viewBox="0 0 900 320">' +
    '<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1">' +
    '<stop stop-color="#' +
    sky +
    '"/><stop offset=".38" stop-color="#' +
    mid +
    '"/><stop offset=".73" stop-color="#' +
    haze +
    '"/></linearGradient>' +
    '<radialGradient id="g"><stop stop-color="#' +
    sun +
    '" stop-opacity=".62"/><stop offset="1" stop-color="#' +
    haze +
    '" stop-opacity="0"/></radialGradient></defs>' +
    '<rect width="900" height="320" fill="url(#s)"/><g fill="#' +
    sun +
    '">' +
    stars +
    '<circle cx="' +
    cx +
    '" cy="' +
    cy +
    '" r="185" fill="url(#g)"/><circle cx="' +
    cx +
    '" cy="' +
    cy +
    '" r="' +
    r +
    '"/></g>' +
    clouds +
    terrain +
    '</svg>'
  const data = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg)
  if (cached.size >= 96) cached.delete(cached.keys().next().value)
  cached.set(key, data)
  return data
}
