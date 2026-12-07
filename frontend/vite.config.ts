import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

const CHIPAGENT_ONLY_API_RE = /^\/api\/(paths|config(\/|$)|projects(|\/|-default-dir)|agent(\/|$)|diag(\/|$)|ocr$|document(\/|$)|export(\/|$)|mail(\/|$)|tms(\/|$))/

function chipAgentApiRouterPlugin() {
  return {
    name: 'chipagent-api-router',
    configureServer(server: any) {
      server.middlewares.use((req: any, res: any, next: () => void) => {
        const rawUrl = String(req.url || '')
        const queryIdx = rawUrl.indexOf('?')
        const pathname = queryIdx >= 0 ? rawUrl.slice(0, queryIdx) : rawUrl
        const search = queryIdx >= 0 ? rawUrl.slice(queryIdx) : ''

        // Ensure trailing slash on /antigravity-proxy so relative ./assets/* resolve under /antigravity-proxy/
        if (pathname === '/antigravity-proxy') {
          res.statusCode = 302
          res.setHeader('Location', `/antigravity-proxy/${search}`)
          res.end()
          return
        }

        let refPath = ''
        try {
          const ref = String(req.headers.referer || '')
          if (ref) refPath = new URL(ref).pathname
        } catch {}

        const fromAntigravityFrame =
          refPath === '/antigravity-proxy' || refPath.startsWith('/antigravity-proxy/')

        // Prioritize Antigravity iframe traffic before ChipAgent / backend rules
        // because paths such as /api/config overlap between services.
        if (fromAntigravityFrame) {
          if (pathname === '/api' || pathname.startsWith('/api/')) {
            req.url = rawUrl.replace(/^\/api(?=\/|\?|$)/, '/antigravity-api')
            next()
            return
          }
          if (
            pathname === '/v1' ||
            pathname.startsWith('/v1/') ||
            pathname === '/v1beta' ||
            pathname.startsWith('/v1beta/')
          ) {
            req.url = rawUrl.replace(/^\/(v1beta|v1)(?=\/|\?|$)/, '/antigravity-v1/$1')
            next()
            return
          }
        }

        if (pathname === '/api' || pathname.startsWith('/api/')) {
          const fromChipAgentFrame =
            refPath === '/chat' || refPath === '/projects' || refPath.startsWith('/subagent-chat')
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
      '/antigravity-proxy': {
        target: 'http://antigravity-manager:8045',
        changeOrigin: true,
        ws: true,
        rewrite: (path) => path.replace(/^\/antigravity-proxy/, '') || '/',
      },
      '/antigravity-api': {
        target: 'http://antigravity-manager:8045',
        changeOrigin: true,
        ws: true,
        rewrite: (path) => path.replace(/^\/antigravity-api/, '/api'),
      },
      '/antigravity-v1': {
        target: 'http://antigravity-manager:8045',
        changeOrigin: true,
        ws: true,
        rewrite: (path) => path.replace(/^\/antigravity-v1/, ''),
      },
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
