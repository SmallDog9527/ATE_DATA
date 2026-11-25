import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

const CHIPAGENT_ONLY_API_RE = /^\/api\/(paths|config(\/|$)|projects(|\/|-default-dir)|agent(\/|$)|diag(\/|$)|ocr$|document(\/|$)|export(\/|$)|mail(\/|$)|tms(\/|$))/

function chipAgentApiRouterPlugin() {
  return {
    name: 'chipagent-api-router',
    configureServer(server: any) {
      server.middlewares.use((req: any, _res: any, next: () => void) => {
        const rawUrl = String(req.url || '')
        const pathname = rawUrl.split('?')[0]
        if (pathname === '/api' || pathname.startsWith('/api/')) {
          let refPath = ''
          try {
            const ref = String(req.headers.referer || '')
            if (ref) refPath = new URL(ref).pathname
          } catch {}
          const fromChipAgentFrame = refPath === '/chat' || refPath === '/projects' || refPath.startsWith('/subagent-chat')
          if (fromChipAgentFrame || CHIPAGENT_ONLY_API_RE.test(pathname)) {
            req.url = rawUrl.replace(/^\/api(?=\/|\?|$)/, '/chipagent-api')
          }
        }
        next()
      })
    },
  }
}

export default defineConfig({
  plugins: [vue(), chipAgentApiRouterPlugin()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    host: '0.0.0.0',
    port: 5174,
    watch: {
      usePolling: true,
      interval: 1000,
    },
    proxy: {
      '/api': {
        target: 'http://backend:8000',
        changeOrigin: true,
        xfwd: true
      },
      '/chipagent-api': {
        target: 'http://chip_agent:1234',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/chipagent-api/, '/api')
      },
      '/dsh': {
        target: 'http://chip_agent:1234',
        changeOrigin: true,
        ws: true
      },
      '/chat': {
        target: 'http://chip_agent:1234',
        changeOrigin: true,
        headers: { 'X-ChipAgent-Proxy': '1' }
      },
      '/projects': {
        target: 'http://chip_agent:1234',
        changeOrigin: true,
        headers: { 'X-ChipAgent-Proxy': '1' }
      },
      '/subagent-chat': {
        target: 'http://chip_agent:1234',
        changeOrigin: true,
        headers: { 'X-ChipAgent-Proxy': '1' }
      },
      '/chipagent-runtime.js': {
        target: 'http://chip_agent:1234',
        changeOrigin: true
      },
      '/logo.png': {
        target: 'http://chip_agent:1234',
        changeOrigin: true
      },
      '/assets': {
        target: 'http://chip_agent:1234',
        changeOrigin: true
      }
    }
  }
})
