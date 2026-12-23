import { Resvg } from '@resvg/resvg-js'
import { readFile, writeFile, mkdir } from 'node:fs/promises'

// Render the same vector mark at the sizes used by Explorer and the taskbar.
export async function makeIcon() {
  const svg = await readFile('web/logo.svg')
  const sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
  const images = sizes.map((width) =>
    new Resvg(svg, { fitTo: { mode: 'width', value: width } }).render().asPng(),
  )
  const header = Buffer.alloc(6 + 16 * images.length)
  header.writeUInt16LE(1, 2)
  header.writeUInt16LE(images.length, 4)
  let offset = header.length
  images.forEach((png, i) => {
    const entry = 6 + 16 * i
    header[entry] = header[entry + 1] = sizes[i] % 256
    header.writeUInt16LE(1, entry + 4)
    header.writeUInt16LE(32, entry + 6)
    header.writeUInt32LE(png.length, entry + 8)
    header.writeUInt32LE(offset, entry + 12)
    offset += png.length
  })
  await mkdir('build', { recursive: true })
  await writeFile('build/DS4AnyGame.ico', Buffer.concat([header, ...images]))
}
