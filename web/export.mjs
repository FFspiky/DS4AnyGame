// Export only our procedural backup. The third-party GLB stays unchanged.
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js'
import { writeFile, mkdir } from 'node:fs/promises'
import { makeController } from './model.js'

if (!globalThis.FileReader) {
  globalThis.FileReader = class {
    readAsArrayBuffer(blob) {
      blob.arrayBuffer().then((buffer) => {
        this.result = buffer
        this.onloadend?.()
      })
    }
  }
}
const { object } = makeController()
object.scale.setScalar(0.001) // millimetres to metres
const scene = await new GLTFExporter().parseAsync(object, { binary: true, trs: true, onlyVisible: false })
const bytes = Buffer.from(scene)
if (bytes.toString('ascii', 0, 4) !== 'glTF' || bytes.readUInt32LE(8) !== bytes.length)
  throw Error('Invalid binary scene')
await mkdir('build', { recursive: true })
await writeFile('build/DS4AnyGame-procedural.glb', bytes)
console.log('Exported procedural controller with ' + bytes.length + ' bytes')
