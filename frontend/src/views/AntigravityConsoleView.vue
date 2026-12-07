<template>
  <div class="antigravity-console-page">
    <div v-if="!authStore.isAdmin" class="permission-guard">
      <div class="guard-card">
        <div class="guard-icon">🔒</div>
        <h2>仅管理员可访问</h2>
        <p>Antigravity 控制台仅对管理员开放，请联系管理员获取权限。</p>
        <RouterLink to="/" class="btn-primary">返回首页</RouterLink>
      </div>
    </div>

    <template v-else>
      <div class="console-header">
        <div class="header-left">
          <span class="console-title">🛰️ Antigravity 控制台</span>
          <span class="console-badge">内网代理模式</span>
        </div>
        <div class="header-actions">
          <button type="button" class="btn-action" @click="reloadConsole" title="重新加载控制台">
            🔄 刷新控制台
          </button>
          <RouterLink to="/settings" class="btn-action btn-link">
            ⬅ 返回系统设置
          </RouterLink>
        </div>
      </div>

      <div class="console-frame-wrap">
        <div v-if="!iframeLoaded" class="frame-loading">
          正在连接 Antigravity 控制台...
        </div>
        <iframe
          ref="iframeRef"
          :key="iframeKey"
          src="/antigravity-proxy/"
          class="console-iframe"
          title="Antigravity Console"
          @load="iframeLoaded = true"
        />
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
const iframeRef = ref<HTMLIFrameElement | null>(null)
const iframeKey = ref(0)
const iframeLoaded = ref(false)

function reloadConsole() {
  iframeLoaded.value = false
  iframeKey.value += 1
}
</script>

<style scoped>
.antigravity-console-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #f8fafc;
  overflow: hidden;
  box-sizing: border-box;
  padding: 10px 14px;
  gap: 8px;
}

.console-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 8px 14px;
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.console-title {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
}

.console-badge {
  font-size: 11px;
  font-weight: 600;
  color: #0369a1;
  background: #e0f2fe;
  border: 1px solid #bae6fd;
  padding: 2px 8px;
  border-radius: 999px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.btn-action {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  color: #334155;
  background: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  cursor: pointer;
  text-decoration: none;
  transition: background 0.15s, border-color 0.15s;
}

.btn-action:hover {
  background: #f1f5f9;
  border-color: #94a3b8;
}

.console-frame-wrap {
  position: relative;
  flex: 1;
  min-height: 0;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  overflow: hidden;
}

.frame-loading {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #ffffff;
  color: #64748b;
  font-size: 14px;
  z-index: 1;
}

.console-iframe {
  width: 100%;
  height: 100%;
  border: 0;
  display: block;
}

.permission-guard {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

.guard-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 36px 44px;
  text-align: center;
  box-shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
}

.guard-icon {
  font-size: 40px;
  margin-bottom: 10px;
}

.guard-card h2 {
  margin: 0 0 8px;
  font-size: 18px;
  color: #0f172a;
}

.guard-card p {
  margin: 0 0 20px;
  font-size: 13px;
  color: #64748b;
}

.btn-primary {
  display: inline-block;
  padding: 8px 18px;
  background: #2563eb;
  color: #ffffff;
  border-radius: 6px;
  text-decoration: none;
  font-size: 13px;
  font-weight: 500;
}

.btn-primary:hover {
  background: #1d4ed8;
}
</style>
