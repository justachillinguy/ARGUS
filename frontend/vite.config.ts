import { defineConfig, type ViteUserConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react() as unknown as NonNullable<ViteUserConfig['plugins']>[number]],
  server: { host: '0.0.0.0', port: 5173, strictPort: true, allowedHosts: ['.e2b.app'], proxy: { '/api': 'http://127.0.0.1:8000' } },
  preview: { host: '0.0.0.0', port: 4173 },
  test: { environment: 'jsdom', setupFiles: './src/test-setup.ts' },
})
