import { makeIcon } from './icon.mjs'
import { build } from 'esbuild'
import { readFile, writeFile, copyFile, mkdir } from 'node:fs/promises'
import path from 'node:path'
const output = process.argv[2] || 'ui'
await mkdir(output, { recursive: true })
const options = {
  bundle: true,
  format: 'esm',
  platform: 'browser',
  target: 'es2021',
  minify: true,
  charset: 'utf8',
  legalComments: 'none',
  logLevel: 'warning',
}
await Promise.all([
  makeIcon(),
  build({
    ...options,
    entryPoints: ['web/app.js'],
    outfile: path.join(output, 'app.js'),
    external: ['/assets/stage.js'],
  }),
  build({ ...options, entryPoints: ['web/stage.js'], outfile: path.join(output, 'stage.js') }),
  ...['index.html', 'logo.svg', 'dualsense.glb', 'controller.png'].map((f) =>
    copyFile('web/' + f, path.join(output, f)),
  ),
  copyFile(
    'node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2',
    path.join(output, 'inter.woff2'),
  ),
  copyFile('node_modules/three/LICENSE', 'licenses/Three.txt'),
  copyFile('node_modules/lucide/LICENSE', 'licenses/Lucide.txt'),
  copyFile('node_modules/@fontsource-variable/inter/LICENSE', 'licenses/Inter.txt'),
])
const css = await Promise.all(
  ['base', 'dashboard', 'views', 'responsive'].map((f) => readFile('web/' + f + '.css', 'utf8')),
)
await writeFile(path.join(output, 'app.css'), css.join('\n'))
console.log('Built offline UI at ' + output)
