import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  resolve: { alias: { '3dmol': '3dmol/build/3Dmol.es6-min.js' } },
  build: {
    outDir: '../client/src/cryox_client/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 750,
  },
})
