import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // Contract-preview requests are fulfilled by the browser fixture harness. Never proxy them to Django.
  const proxy =
    mode === 'contract-preview'
      ? undefined
      : { '/api': env.DJANGO_ORIGIN || 'http://127.0.0.1:8000' }
  return { plugins: [react()], server: { proxy }, preview: { proxy } }
})
