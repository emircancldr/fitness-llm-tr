import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

// Geliştirirken: `uv run python demo/app.py` açıkken `npx vite`. Yayın: `npm run build` → dist/
export default {
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve('src') } },
  server: { proxy: { '/api': 'http://127.0.0.1:7860' } },
}
