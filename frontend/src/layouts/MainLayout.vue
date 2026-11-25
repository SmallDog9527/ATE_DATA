<template>
  <div class="layout">
    <aside
      :class="['sidebar', { collapsed }]"
      :title="collapsed ? '点击展开菜单' : ''"
      @click.capture="handleSidebarCaptureClick"
    >
      <div class="logo">
        <span class="logo-icon">⚡</span>
        <span v-if="!collapsed" class="logo-text">Data & Knowledge Platform</span>
      </div>

      <nav class="menu">
        <RouterLink to="/" class="menu-item">
          <span class="icon">📋</span>
          <span v-if="!collapsed" class="label">数据列表</span>
        </RouterLink>
        <RouterLink to="/analysis" target="_blank" class="menu-item" :class="{ 'router-link-active': isAnalysisActive }">
          <span class="icon">📊</span>
          <span v-if="!collapsed" class="label">CP良率</span>
        </RouterLink>
        <RouterLink to="/ft-yield" target="_blank" class="menu-item" :class="{ 'router-link-active': route.path.startsWith('/ft-yield') }">
          <span class="icon">📈</span>
          <span v-if="!collapsed" class="label">FT良率</span>
        </RouterLink>
        <RouterLink to="/reports" target="_blank" class="menu-item">
          <span class="icon">📑</span>
          <span v-if="!collapsed" class="label">报表中心</span>
        </RouterLink>
        <RouterLink to="/program-changes" target="_blank" class="menu-item" :class="{ 'router-link-active': $route.path.startsWith('/program-changes') }">
          <span class="icon">📄</span>
          <span v-if="!collapsed" class="label">程序变更</span>
        </RouterLink>
        <RouterLink to="/tools" target="_blank" class="menu-item" :class="{ 'router-link-active': $route.path.startsWith('/tools') }">
          <span class="icon">🛠️</span>
          <span v-if="!collapsed" class="label">小工具集</span>
        </RouterLink>
        <RouterLink to="/ai-assistant" target="_blank" class="menu-item" :class="{ 'router-link-active': $route.path.startsWith('/ai-assistant') }">
          <span class="icon">🤖</span>
          <span v-if="!collapsed" class="label">AI助手</span>
        </RouterLink>
        <RouterLink v-if="authStore.isAdmin || authStore.isEng" to="/settings" target="_blank" class="menu-item">
          <span class="icon">⚙</span>
          <span v-if="!collapsed" class="label">系统设置</span>
        </RouterLink>
      </nav>

      <div class="sidebar-footer" v-if="!collapsed">
        <div class="user-info">
          <RouterLink to="/profile" class="username username-link">{{ authStore.user?.username }}</RouterLink>
          <button class="logout-btn" @click="handleLogout">退出</button>
        </div>
      </div>

      <button
        v-if="!collapsed"
        class="sidebar-collapse-btn"
        type="button"
        title="收起左侧菜单"
        @click.stop="collapsed = true"
      >
        ◀
      </button>
    </aside>

    <div class="main">
      <main class="content">
        <RouterView />
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
const router = useRouter()
const route = useRoute()

const collapsed = ref(false)

const isAnalysisActive = computed(() => {
  return route.path === '/analysis' ||
    route.path.startsWith('/lot') ||
    route.path.startsWith('/multi-analysis') ||
    route.path.startsWith('/multi-param') ||
    route.path.startsWith('/multi-bin')
})

function handleSidebarCaptureClick(e: MouseEvent) {
  if (collapsed.value) {
    e.preventDefault()
    e.stopPropagation()
    collapsed.value = false
  }
}

function handleLogout() {
  authStore.logout()
  router.push('/login')
}
</script>

<style scoped>
.layout {
  display: flex;
  height: 100vh;
  overflow: hidden;
}

.sidebar {
  position: relative;
  width: 220px;
  background: #1a1a2e;
  color: white;
  display: flex;
  flex-direction: column;
  transition: width 0.2s, background 0.2s;
  flex-shrink: 0;
  z-index: 20;
}
.sidebar.collapsed {
  width: 56px;
  cursor: pointer;
}
.sidebar.collapsed:hover {
  background: #23233d;
}
.sidebar-collapse-btn {
  position: absolute;
  top: 50%;
  right: 0;
  transform: translateY(-50%);
  width: 20px;
  height: 56px;
  background: #2a2a45;
  border: 1px solid rgba(255,255,255,0.18);
  border-right: none;
  border-radius: 8px 0 0 8px;
  color: rgba(255,255,255,0.8);
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  padding: 0;
  transition: background 0.2s, color 0.2s;
}
.sidebar-collapse-btn:hover {
  background: #3b82f6;
  color: #ffffff;
}
.logo {
  height: 45px;
  display: flex;
  align-items: center;
  padding: 0 10px;
  gap: 6px;
  border-bottom: 1px solid rgba(255,255,255,0.1);
  font-size: 16px;
  font-weight: bold;
}
.sidebar.collapsed .logo {
  justify-content: center;
  padding: 0;
}
.logo-icon { font-size: 20px; }
.logo-text {
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.menu { flex: 1; padding: 8px 0; }
.menu-item {
  display: flex;
  align-items: center;
  padding: 12px 16px;
  gap: 10px;
  color: rgba(255,255,255,0.7);
  text-decoration: none;
  transition: background 0.2s;
  font-size: 14px;
}
.sidebar.collapsed .menu-item {
  justify-content: center;
  padding: 12px 0;
}
.menu-item:hover,
.menu-item.router-link-active {
  background: rgba(255,255,255,0.1);
  color: white;
}
.icon { font-size: 18px; width: 20px; text-align: center; }

.sidebar-footer {
  padding: 16px;
  border-top: 1px solid rgba(255,255,255,0.1);
}
.user-info {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.username { font-size: 13px; color: rgba(255,255,255,0.8); }
.logout-btn {
  background: transparent;
  border: 1px solid rgba(255,255,255,0.3);
  color: white;
  padding: 4px 8px;
  border-radius: 4px;
  cursor: pointer;
  font-size: 12px;
}

.main {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #f0f2f5;
}
.username-link {
  font-size: 13px; color: rgba(255,255,255,0.8);
  text-decoration: none;
  transition: color 0.2s;
}
.username-link:hover { color: #93c5fd; }

.content {
  flex: 1;
  overflow-y: auto;
  padding: 0;
}
</style>
