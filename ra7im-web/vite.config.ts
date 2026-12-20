import react from '@vitejs/plugin-react'
import { copyFileSync, existsSync, mkdirSync, readdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'

function copyOnnxWasmAssets() {
  return {
    name: 'copy-local-onnx-wasm-assets',
    closeBundle() {
      const source = resolve(process.cwd(), 'node_modules/onnxruntime-web/dist')
      const target = resolve(process.cwd(), 'dist/assets/ort')
      if (!existsSync(source)) throw new Error('onnxruntime-web dist directory is missing')
      const files = readdirSync(source).filter(name =>
        /^ort-wasm-simd-threaded(\.asyncify)?\.(wasm|mjs)$/.test(name)
      )
      if (!files.some(name => name.endsWith('.wasm'))) {
        throw new Error('ONNX Runtime SIMD WASM binary was not found')
      }
      mkdirSync(target, { recursive: true })
      for (const file of files) copyFileSync(resolve(source, file), resolve(target, file))
      console.info('Copied local ONNX Runtime assets:', files.join(', '))
    }
  }
}

export default defineConfig({
  base: './',
  plugins: [react(), copyOnnxWasmAssets()],
})
