<template>
  <div class="feedback-board">
    <!-- 顶部工具栏 -->
    <div class="board-toolbar">
      <div class="toolbar-filters">
        <div class="search-box">
          <svg class="search-icon" viewBox="0 0 16 16" width="15" height="15" fill="currentColor">
            <path d="M10.68 11.74a6 6 0 0 1-7.922-8.982 6 6 0 0 1 8.982 7.922l3.04 3.04a.749.749 0 0 1-.326 1.275.749.749 0 0 1-.734-.215ZM11.5 7a4.499 4.499 0 1 0-8.997 0A4.499 4.499 0 0 0 11.5 7Z" />
          </svg>
          <input
            v-model="searchQuery"
            type="text"
            class="search-input"
            placeholder="搜索 #编号、标题、内容或提交人..."
            @input="debouncedLoad"
            @keyup.enter="loadIssues"
          />
          <button v-if="searchQuery" class="search-clear" type="button" @click="clearSearch">✕</button>
        </div>

        <select v-model="categoryFilter" class="filter-select" @change="loadIssues">
          <option value="">全部分类</option>
          <option value="bug">Bug 反馈</option>
          <option value="feature">功能建议</option>
          <option value="question">使用疑问</option>
          <option value="other">其他</option>
        </select>

        <label class="mine-toggle">
          <input v-model="mineOnly" type="checkbox" @change="loadIssues" />
          <span>只看我的</span>
        </label>

        <button class="btn-icon" type="button" title="刷新列表" :disabled="loading" @click="loadIssues">
          ↻
        </button>
      </div>

      <button class="btn-new-issue" type="button" @click="openCreateModal">
        <span>＋</span>
        <span>新建留言 / 提问题</span>
      </button>
    </div>

    <!-- GitHub Issues 风格列表盒子 -->
    <div class="issue-box">
      <div class="issue-box-header">
        <div class="status-tabs">
          <button
            type="button"
            :class="['status-tab', { active: statusFilter === 'all' }]"
            @click="setStatusFilter('all')"
          >
            全部
            <span class="status-count">{{ openCount + fixedCount }}</span>
          </button>
          <button
            type="button"
            :class="['status-tab', { active: statusFilter === 'open' }]"
            @click="setStatusFilter('open')"
          >
            <svg class="st-icon open" viewBox="0 0 16 16" width="14" height="14" fill="currentColor">
              <path d="M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z" />
              <path d="M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Z" />
            </svg>
            <span>Open</span>
            <span class="status-count">{{ openCount }}</span>
          </button>
          <button
            type="button"
            :class="['status-tab fixed-tab', { active: statusFilter === 'fixed' }]"
            @click="setStatusFilter('fixed')"
          >
            <svg class="st-icon fixed" viewBox="0 0 16 16" width="14" height="14" fill="currentColor">
              <path d="M11.28 6.78a.75.75 0 0 0-1.06-1.06L7.25 8.69 5.78 7.22a.75.75 0 0 0-1.06 1.06l2 2a.75.75 0 0 0 1.06 0l3.5-3.5Z" />
              <path d="M16 8A8 8 0 1 1 0 8a8 8 0 0 1 16 0Zm-1.5 0a6.5 6.5 0 1 0-13 0 6.5 6.5 0 0 0 13 0Z" />
            </svg>
            <span>Fixed</span>
            <span class="status-count green">{{ fixedCount }}</span>
          </button>
        </div>

        <div class="header-hint">
          <span v-if="authStore.isAdmin">管理员可一键标记问题为 Fixed</span>
          <span v-else>欢迎反馈使用问题或提出功能建议</span>
        </div>
      </div>

      <!-- 加载状态 -->
      <div v-if="loading && issues.length === 0" class="board-empty">
        正在加载留言列表...
      </div>

      <!-- 错误提示 -->
      <div v-else-if="loadError" class="board-empty error-text">
        {{ loadError }}
      </div>

      <!-- 空列表 -->
      <div v-else-if="issues.length === 0" class="board-empty">
        <div class="empty-icon">💬</div>
        <div class="empty-title">暂无符合条件的留言</div>
        <div class="empty-sub">点击右上角「新建留言 / 提问题」提交你发现的问题或建议</div>
      </div>

      <!-- Issue 列表行 -->
      <div v-else class="issue-list">
        <div
          v-for="item in issues"
          :key="item.id"
          :class="['issue-row', { 'is-fixed': item.status === 'fixed' }]"
          @click="openDetail(item.id)"
        >
          <!-- 左侧状态图标 -->
          <div class="issue-status-col" :title="item.status === 'fixed' ? '已解决 (Fixed)' : '待解决 (Open)'">
            <svg
              v-if="item.status === 'fixed'"
              class="row-icon fixed"
              viewBox="0 0 16 16"
              width="17"
              height="17"
              fill="currentColor"
            >
              <path d="M11.28 6.78a.75.75 0 0 0-1.06-1.06L7.25 8.69 5.78 7.22a.75.75 0 0 0-1.06 1.06l2 2a.75.75 0 0 0 1.06 0l3.5-3.5Z" />
              <path d="M16 8A8 8 0 1 1 0 8a8 8 0 0 1 16 0Zm-1.5 0a6.5 6.5 0 1 0-13 0 6.5 6.5 0 0 0 13 0Z" />
            </svg>
            <svg
              v-else
              class="row-icon open"
              viewBox="0 0 16 16"
              width="17"
              height="17"
              fill="currentColor"
            >
              <path d="M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z" />
              <path d="M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Z" />
            </svg>
          </div>

          <!-- 中间主信息 -->
          <div class="issue-main">
            <div class="issue-title-line">
              <span class="issue-title">{{ item.title }}</span>
              <span :class="['cat-label', `cat-${item.category}`]">
                {{ categoryLabel(item.category) }}
              </span>
              <span v-if="item.status === 'fixed'" class="fixed-badge">
                ✓ Fixed
              </span>
            </div>

            <div class="issue-preview">{{ item.content }}</div>

            <div class="issue-meta">
              <span class="meta-id">#{{ item.id }}</span>
              <span>由 <strong>{{ item.author_username }}</strong></span>
              <span v-if="item.author_role === 'admin'" class="mini-role admin">Admin</span>
              <span v-else-if="item.author_role === 'eng'" class="mini-role eng">ENG</span>
              <span>提交于 {{ fmtDateTz(item.created_at) }}</span>
              <template v-if="item.status === 'fixed'">
                <span class="meta-sep">·</span>
                <span class="fixed-meta">
                  ✔ {{ item.fixed_by_username || 'admin' }} 标记为 Fixed
                  <template v-if="item.fixed_at">（{{ fmtDateTz(item.fixed_at) }}）</template>
                </span>
                <span v-if="item.fixed_note" class="fixed-note-chip">
                  📝 {{ item.fixed_note }}
                </span>
              </template>
            </div>
          </div>

          <!-- 右侧评论数 + Admin 快捷 Fixed 按钮 -->
          <div class="issue-right" @click.stop>
            <button
              type="button"
              class="comment-count-btn"
              title="查看详情与回复"
              @click="openDetail(item.id)"
            >
              <svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor">
                <path d="M1 2.75C1 1.784 1.784 1 2.75 1h10.5c.966 0 1.75.784 1.75 1.75v7.5A1.75 1.75 0 0 1 13.25 12H9.06l-2.573 2.573A1.458 1.458 0 0 1 4 13.543V12H2.75A1.75 1.75 0 0 1 1 10.25Zm1.75-.25a.25.25 0 0 0-.25.25v7.5c0 .138.112.25.25.25h2a.75.75 0 0 1 .75.75v2.19l2.72-2.72a.749.749 0 0 1 .53-.22h4.5a.25.25 0 0 0 .25-.25v-7.5a.25.25 0 0 0-.25-.25Z" />
              </svg>
              <span>{{ item.comment_count }}</span>
            </button>

            <template v-if="authStore.isAdmin">
              <button
                v-if="item.status !== 'fixed'"
                type="button"
                class="btn-mark-fixed"
                :disabled="statusBusyId === item.id"
                @click="quickToggleStatus(item, 'fixed')"
              >
                {{ statusBusyId === item.id ? '处理中...' : '✓ 标记 Fixed' }}
              </button>
              <button
                v-else
                type="button"
                class="btn-reopen"
                :disabled="statusBusyId === item.id"
                @click="quickToggleStatus(item, 'open')"
              >
                {{ statusBusyId === item.id ? '处理中...' : '↺ 取消 Fixed' }}
              </button>
            </template>
          </div>
        </div>
      </div>
    </div>

    <!-- 新建 / 编辑留言弹窗 -->
    <div v-if="formModalOpen" class="modal-mask" @click.self="closeFormModal">
      <div class="modal-card">
        <div class="modal-header">
          <h3>{{ editingIssueId ? `编辑留言 #${editingIssueId}` : '新建留言 / 提问题' }}</h3>
          <button type="button" class="modal-close" @click="closeFormModal">✕</button>
        </div>

        <form class="modal-body" @submit.prevent="submitIssueForm">
          <div class="form-group">
            <label>问题标题 <span class="req">*</span></label>
            <input
              v-model="issueForm.title"
              type="text"
              maxlength="200"
              placeholder="简要概括发现的问题或需求建议，例如：CP良率页面导出 Excel 报错"
              required
            />
          </div>

          <div class="form-group">
            <label>问题分类</label>
            <div class="cat-picker">
              <button
                v-for="c in CATEGORY_OPTIONS"
                :key="c.value"
                type="button"
                :class="['cat-pick-btn', { active: issueForm.category === c.value }, `pick-${c.value}`]"
                @click="issueForm.category = c.value"
              >
                {{ c.icon }} {{ c.label }}
              </button>
            </div>
          </div>

          <div class="form-group">
            <label>详细描述 <span class="req">*</span></label>
            <textarea
              v-model="issueForm.content"
              rows="7"
              maxlength="10000"
              placeholder="请详细描述你遇到的问题、操作步骤、报错信息或期望的改进效果..."
              required
            ></textarea>
          </div>

          <div v-if="formError" class="inline-msg error">{{ formError }}</div>

          <div class="modal-footer">
            <button type="button" class="btn-cancel" @click="closeFormModal">取消</button>
            <button type="submit" class="btn-submit-issue" :disabled="formSubmitting">
              {{ formSubmitting ? '提交中...' : (editingIssueId ? '保存修改' : '发布留言') }}
            </button>
          </div>
        </form>
      </div>
    </div>

    <!-- Issue 详情与讨论弹窗 -->
    <div v-if="detailOpen" class="modal-mask" @click.self="closeDetail">
      <div class="modal-card detail-card">
        <div v-if="detailLoading && !activeIssue" class="detail-loading">
          正在加载留言详情...
        </div>

        <template v-else-if="activeIssue">
          <div :class="['detail-header', { 'is-fixed': activeIssue.status === 'fixed' }]">
            <div class="detail-title-wrap">
              <div class="detail-title-row">
                <h3 class="detail-title">{{ activeIssue.title }}</h3>
                <span class="detail-id">#{{ activeIssue.id }}</span>
              </div>
              <div class="detail-sub-row">
                <span :class="['state-pill', activeIssue.status === 'fixed' ? 'fixed' : 'open']">
                  {{ activeIssue.status === 'fixed' ? '✓ Fixed' : '● Open' }}
                </span>
                <span :class="['cat-label', `cat-${activeIssue.category}`]">
                  {{ categoryLabel(activeIssue.category) }}
                </span>
                <span class="detail-meta-text">
                  <strong>{{ activeIssue.author_username }}</strong> 创建于 {{ fmtDateTz(activeIssue.created_at) }}
                  · {{ activeIssue.comments.length }} 条回复
                </span>
              </div>
            </div>

            <div class="detail-header-actions">
              <button
                v-if="canManageIssue(activeIssue)"
                type="button"
                class="btn-sm"
                @click="openEditFromDetail(activeIssue)"
              >
                编辑
              </button>
              <button
                v-if="canManageIssue(activeIssue)"
                type="button"
                class="btn-sm danger"
                @click="confirmDeleteIssue(activeIssue)"
              >
                删除
              </button>
              <button type="button" class="modal-close" @click="closeDetail">✕</button>
            </div>
          </div>

          <div class="detail-body-scroll">
            <!-- Fixed 绿色提示条 -->
            <div v-if="activeIssue.status === 'fixed'" class="fixed-banner">
              <div class="fixed-banner-main">
                <span class="fixed-badge">✓ Fixed</span>
                <span>
                  已由 <strong>{{ activeIssue.fixed_by_username || 'admin' }}</strong>
                  <template v-if="activeIssue.fixed_at">于 {{ fmtDateTz(activeIssue.fixed_at) }}</template>
                  标记为已解决
                </span>
              </div>
              <div v-if="activeIssue.fixed_note" class="fixed-banner-note">
                解决说明：{{ activeIssue.fixed_note }}
              </div>
            </div>

            <!-- 主楼正文 -->
            <div class="thread-item">
              <div class="thread-avatar">{{ activeIssue.author_username?.[0]?.toUpperCase() || '?' }}</div>
              <div class="thread-card main-post">
                <div class="thread-card-header">
                  <div class="thread-author">
                    <strong>{{ activeIssue.author_username }}</strong>
                    <span v-if="activeIssue.author_role === 'admin'" class="mini-role admin">Admin</span>
                    <span v-else-if="activeIssue.author_role === 'eng'" class="mini-role eng">ENG</span>
                    <span class="mini-role author">提问者</span>
                    <span class="thread-time">{{ fmtDateTz(activeIssue.created_at) }}</span>
                  </div>
                </div>
                <div class="thread-content">{{ activeIssue.content }}</div>
              </div>
            </div>

            <!-- 管理员专属：Fixed 状态与备注面板 -->
            <div v-if="authStore.isAdmin" class="admin-status-box">
              <div class="admin-box-title">管理员操作</div>
              <div class="admin-box-row">
                <input
                  v-model="adminFixedNote"
                  type="text"
                  maxlength="500"
                  class="fixed-note-input"
                  placeholder="可选：填写解决说明或版本备注（例如：已修复过滤异常）"
                />
                <button
                  v-if="activeIssue.status !== 'fixed'"
                  type="button"
                  class="btn-mark-fixed solid"
                  :disabled="detailStatusBusy"
                  @click="updateDetailStatus('fixed')"
                >
                  {{ detailStatusBusy ? '处理中...' : '✓ 标记为 Fixed' }}
                </button>
                <template v-else>
                  <button
                    type="button"
                    class="btn-mark-fixed"
                    :disabled="detailStatusBusy"
                    @click="updateDetailStatus('fixed')"
                  >
                    更新备注
                  </button>
                  <button
                    type="button"
                    class="btn-reopen"
                    :disabled="detailStatusBusy"
                    @click="updateDetailStatus('open')"
                  >
                    ↺ 取消 Fixed
                  </button>
                </template>
              </div>
            </div>

            <!-- 回复时间线 -->
            <div v-if="activeIssue.comments.length > 0" class="comments-timeline">
              <div
                v-for="comment in activeIssue.comments"
                :key="comment.id"
                class="thread-item"
              >
                <div :class="['thread-avatar', { admin: comment.author_role === 'admin' }]">
                  {{ comment.author_username?.[0]?.toUpperCase() || '?' }}
                </div>
                <div :class="['thread-card', { 'admin-reply': comment.author_role === 'admin' }]">
                  <div class="thread-card-header">
                    <div class="thread-author">
                      <strong>{{ comment.author_username }}</strong>
                      <span v-if="comment.author_role === 'admin'" class="mini-role admin">Admin</span>
                      <span v-else-if="comment.author_role === 'eng'" class="mini-role eng">ENG</span>
                      <span v-if="comment.author_id && comment.author_id === activeIssue.author_id" class="mini-role author">提问者</span>
                      <span class="thread-time">{{ fmtDateTz(comment.created_at) }}</span>
                    </div>
                    <button
                      v-if="canDeleteComment(comment)"
                      type="button"
                      class="btn-link-del"
                      @click="deleteComment(comment.id)"
                    >
                      删除
                    </button>
                  </div>
                  <div class="thread-content">{{ comment.content }}</div>
                </div>
              </div>
            </div>

            <!-- 发表评论框 -->
            <div class="reply-box">
              <div class="reply-label">添加回复</div>
              <textarea
                v-model="newCommentText"
                rows="3"
                maxlength="5000"
                placeholder="输入补充说明、跟进进展或回复内容（Ctrl + Enter 快速发送）..."
                @keydown.ctrl.enter="submitComment"
              ></textarea>
              <div v-if="commentError" class="inline-msg error">{{ commentError }}</div>
              <div class="reply-actions">
                <span class="reply-tip">所有用户均可参与讨论</span>
                <button
                  type="button"
                  class="btn-submit-issue"
                  :disabled="commentSubmitting || !newCommentText.trim()"
                  @click="submitComment"
                >
                  {{ commentSubmitting ? '发送中...' : '发表回复' }}
                </button>
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { fmtDateTz } from '@/utils/dateUtils'
import api from '@/api/index'

interface FeedbackComment {
  id: number
  issue_id: number
  author_id?: number | null
  author_username: string
  author_role: string
  content: string
  created_at: string
}

interface FeedbackIssue {
  id: number
  title: string
  content: string
  category: 'bug' | 'feature' | 'question' | 'other'
  status: 'open' | 'fixed'
  author_id?: number | null
  author_username: string
  author_role: string
  fixed_by_username?: string | null
  fixed_at?: string | null
  fixed_note?: string | null
  comment_count: number
  created_at: string
  updated_at: string
}

interface FeedbackIssueDetail extends FeedbackIssue {
  comments: FeedbackComment[]
}

const CATEGORY_OPTIONS: Array<{ value: FeedbackIssue['category']; label: string; icon: string }> = [
  { value: 'bug', label: 'Bug 反馈', icon: '🐛' },
  { value: 'feature', label: '功能建议', icon: '✨' },
  { value: 'question', label: '使用疑问', icon: '❓' },
  { value: 'other', label: '其他', icon: '💬' },
]

const authStore = useAuthStore()

// 列表状态
const issues = ref<FeedbackIssue[]>([])
const openCount = ref(0)
const fixedCount = ref(0)
const loading = ref(false)
const loadError = ref('')

// 筛选条件
const statusFilter = ref<'all' | 'open' | 'fixed'>('all')
const categoryFilter = ref('')
const searchQuery = ref('')
const mineOnly = ref(false)
const statusBusyId = ref<number | null>(null)

// 新建/编辑弹窗
const formModalOpen = ref(false)
const editingIssueId = ref<number | null>(null)
const formSubmitting = ref(false)
const formError = ref('')
const issueForm = ref<{
  title: string
  content: string
  category: FeedbackIssue['category']
}>({
  title: '',
  content: '',
  category: 'bug',
})

// 详情弹窗
const detailOpen = ref(false)
const detailLoading = ref(false)
const activeIssue = ref<FeedbackIssueDetail | null>(null)
const adminFixedNote = ref('')
const detailStatusBusy = ref(false)
const newCommentText = ref('')
const commentSubmitting = ref(false)
const commentError = ref('')

let searchTimer: ReturnType<typeof setTimeout> | null = null

function categoryLabel(cat: string): string {
  const found = CATEGORY_OPTIONS.find((item) => item.value === cat)
  return found ? found.label : cat
}

function canManageIssue(issue: FeedbackIssue): boolean {
  if (authStore.isAdmin) return true
  return !!authStore.user?.id && issue.author_id === authStore.user.id
}

function canDeleteComment(comment: FeedbackComment): boolean {
  if (authStore.isAdmin) return true
  return !!authStore.user?.id && comment.author_id === authStore.user.id
}

function debouncedLoad() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    loadIssues()
  }, 260)
}

function clearSearch() {
  searchQuery.value = ''
  loadIssues()
}

function setStatusFilter(st: 'all' | 'open' | 'fixed') {
  statusFilter.value = st
  loadIssues()
}

async function loadIssues() {
  loading.value = true
  loadError.value = ''
  try {
    const params: Record<string, any> = {
      status: statusFilter.value,
    }
    if (categoryFilter.value) params.category = categoryFilter.value
    if (searchQuery.value.trim()) params.q = searchQuery.value.trim()
    if (mineOnly.value) params.mine = true

    const data: any = await api.get('/feedback', { params })
    issues.value = data.items || []
    openCount.value = data.open_count ?? 0
    fixedCount.value = data.fixed_count ?? 0
  } catch (e: any) {
    loadError.value = typeof e === 'string' ? e : '加载留言列表失败'
  } finally {
    loading.value = false
  }
}

function openCreateModal() {
  editingIssueId.value = null
  issueForm.value = { title: '', content: '', category: 'bug' }
  formError.value = ''
  formModalOpen.value = true
}

function openEditFromDetail(issue: FeedbackIssueDetail) {
  editingIssueId.value = issue.id
  issueForm.value = {
    title: issue.title,
    content: issue.content,
    category: issue.category,
  }
  formError.value = ''
  formModalOpen.value = true
}

function closeFormModal() {
  formModalOpen.value = false
  editingIssueId.value = null
  formError.value = ''
}

async function submitIssueForm() {
  const title = issueForm.value.title.trim()
  const content = issueForm.value.content.trim()
  if (!title || !content) {
    formError.value = '请填写完整的问题标题与详细描述'
    return
  }

  formSubmitting.value = true
  formError.value = ''
  try {
    if (editingIssueId.value) {
      const targetId = editingIssueId.value
      await api.put(`/feedback/${targetId}`, {
        title,
        content,
        category: issueForm.value.category,
      })
      closeFormModal()
      await loadIssues()
      if (detailOpen.value && activeIssue.value?.id === targetId) {
        await refreshDetail(targetId)
      }
    } else {
      await api.post('/feedback', {
        title,
        content,
        category: issueForm.value.category,
      })
      closeFormModal()
      if (statusFilter.value === 'fixed') {
        statusFilter.value = 'all'
      }
      await loadIssues()
    }
  } catch (e: any) {
    formError.value = typeof e === 'string' ? e : '提交失败，请重试'
  } finally {
    formSubmitting.value = false
  }
}

async function quickToggleStatus(issue: FeedbackIssue, targetStatus: 'open' | 'fixed') {
  statusBusyId.value = issue.id
  try {
    await api.patch(`/feedback/${issue.id}/status`, {
      status: targetStatus,
      fixed_note: targetStatus === 'fixed' ? (issue.fixed_note || null) : null,
    })
    await loadIssues()
    if (detailOpen.value && activeIssue.value?.id === issue.id) {
      await refreshDetail(issue.id)
    }
  } catch (e: any) {
    alert(typeof e === 'string' ? e : '更新状态失败')
  } finally {
    statusBusyId.value = null
  }
}

async function openDetail(issueId: number) {
  detailOpen.value = true
  detailLoading.value = true
  newCommentText.value = ''
  commentError.value = ''
  await refreshDetail(issueId)
}

async function refreshDetail(issueId: number) {
  detailLoading.value = true
  try {
    const data: any = await api.get(`/feedback/${issueId}`)
    activeIssue.value = data
    adminFixedNote.value = data.fixed_note || ''
  } catch (e: any) {
    alert(typeof e === 'string' ? e : '加载详情失败')
    detailOpen.value = false
  } finally {
    detailLoading.value = false
  }
}

function closeDetail() {
  detailOpen.value = false
  activeIssue.value = null
  newCommentText.value = ''
  commentError.value = ''
}

async function updateDetailStatus(targetStatus: 'open' | 'fixed') {
  if (!activeIssue.value) return
  detailStatusBusy.value = true
  try {
    await api.patch(`/feedback/${activeIssue.value.id}/status`, {
      status: targetStatus,
      fixed_note: targetStatus === 'fixed' ? (adminFixedNote.value.trim() || null) : null,
    })
    await Promise.all([
      refreshDetail(activeIssue.value.id),
      loadIssues(),
    ])
  } catch (e: any) {
    alert(typeof e === 'string' ? e : '更新状态失败')
  } finally {
    detailStatusBusy.value = false
  }
}

async function confirmDeleteIssue(issue: FeedbackIssueDetail) {
  if (!window.confirm(`确定要删除留言 #${issue.id}「${issue.title}」吗？相关回复也会一并删除。`)) {
    return
  }
  try {
    await api.delete(`/feedback/${issue.id}`)
    closeDetail()
    await loadIssues()
  } catch (e: any) {
    alert(typeof e === 'string' ? e : '删除失败')
  }
}

async function submitComment() {
  if (!activeIssue.value) return
  const text = newCommentText.value.trim()
  if (!text) return

  commentSubmitting.value = true
  commentError.value = ''
  try {
    const created: any = await api.post(`/feedback/${activeIssue.value.id}/comments`, {
      content: text,
    })
    activeIssue.value.comments.push(created)
    activeIssue.value.comment_count = activeIssue.value.comments.length
    newCommentText.value = ''
    await loadIssues()
  } catch (e: any) {
    commentError.value = typeof e === 'string' ? e : '发送回复失败'
  } finally {
    commentSubmitting.value = false
  }
}

async function deleteComment(commentId: number) {
  if (!activeIssue.value) return
  if (!window.confirm('确定删除这条回复吗？')) return
  try {
    await api.delete(`/feedback/comments/${commentId}`)
    activeIssue.value.comments = activeIssue.value.comments.filter((c) => c.id !== commentId)
    activeIssue.value.comment_count = activeIssue.value.comments.length
    await loadIssues()
  } catch (e: any) {
    alert(typeof e === 'string' ? e : '删除回复失败')
  }
}

onMounted(() => {
  loadIssues()
})
</script>

<style scoped>
.feedback-board {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* 顶部工具栏 */
.board-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.toolbar-filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
  min-width: 280px;
  flex-wrap: wrap;
}

.search-box {
  position: relative;
  flex: 1;
  min-width: 220px;
  max-width: 420px;
}

.search-icon {
  position: absolute;
  left: 11px;
  top: 50%;
  transform: translateY(-50%);
  color: #64748b;
  pointer-events: none;
}

.search-input {
  width: 100%;
  padding: 8px 30px 8px 34px;
  border: 1px solid #d0d7de;
  border-radius: 8px;
  background: #ffffff;
  font-size: 13px;
  color: #1f2328;
  box-sizing: border-box;
  transition: border-color 0.2s, box-shadow 0.2s;
}

.search-input:focus {
  outline: none;
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.search-clear {
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  border: none;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
  font-size: 12px;
  padding: 2px 4px;
}

.search-clear:hover {
  color: #475569;
}

.filter-select {
  padding: 8px 12px;
  border: 1px solid #d0d7de;
  border-radius: 8px;
  background: #ffffff;
  font-size: 13px;
  color: #1f2328;
  cursor: pointer;
}

.mine-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #475569;
  cursor: pointer;
  user-select: none;
  padding: 6px 10px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid #d0d7de;
}

.mine-toggle input {
  accent-color: #3b82f6;
  cursor: pointer;
}

.btn-icon {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  border: 1px solid #d0d7de;
  background: #ffffff;
  color: #475569;
  font-size: 15px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: all 0.15s;
}

.btn-icon:hover:not(:disabled) {
  border-color: #3b82f6;
  color: #3b82f6;
}

.btn-new-issue {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border: 1px solid rgba(27, 31, 36, 0.15);
  border-radius: 8px;
  background: #1f883d;
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  box-shadow: 0 1px 2px rgba(27, 31, 36, 0.08);
  transition: background 0.15s;
}

.btn-new-issue:hover {
  background: #1a7f37;
}

/* GitHub Issues 风格列表容器 */
.issue-box {
  background: #ffffff;
  border: 1px solid #d0d7de;
  border-radius: 10px;
  overflow: hidden;
}

.issue-box-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  background: #f6f8fa;
  border-bottom: 1px solid #d0d7de;
  flex-wrap: wrap;
}

.status-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
}

.status-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: #57606a;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.status-tab:hover {
  background: rgba(208, 215, 222, 0.35);
  color: #1f2328;
}

.status-tab.active {
  background: #ffffff;
  border-color: #d0d7de;
  color: #1f2328;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
}

.status-tab.fixed-tab.active {
  background: #ecfdf5;
  border-color: #86efac;
  color: #15803d;
}

.st-icon.open {
  color: #d97706;
}

.st-icon.fixed {
  color: #16a34a;
}

.status-count {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 10px;
  background: #e2e8f0;
  color: #334155;
  font-weight: 600;
}

.status-count.green {
  background: #dcfce7;
  color: #15803d;
}

.header-hint {
  font-size: 12px;
  color: #64748b;
}

/* 空/加载态 */
.board-empty {
  padding: 48px 20px;
  text-align: center;
  color: #64748b;
  font-size: 14px;
}

.board-empty.error-text {
  color: #dc2626;
}

.empty-icon {
  font-size: 32px;
  margin-bottom: 8px;
}

.empty-title {
  font-size: 15px;
  font-weight: 600;
  color: #1f2328;
  margin-bottom: 4px;
}

.empty-sub {
  font-size: 13px;
  color: #64748b;
}

/* Issue 列表行 */
.issue-list {
  display: flex;
  flex-direction: column;
}

.issue-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid #eaeef2;
  background: #ffffff;
  border-left: 4px solid transparent;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s;
}

.issue-row:last-child {
  border-bottom: none;
}

.issue-row:hover {
  background: #f6f8fa;
}

/* Fixed 已解决行：绿色底色 + 左侧绿色边框 */
.issue-row.is-fixed {
  background: #ecfdf5;
  border-left-color: #16a34a;
  border-bottom-color: #bbf7d0;
}

.issue-row.is-fixed:hover {
  background: #dcfce7;
}

.issue-status-col {
  padding-top: 2px;
  flex-shrink: 0;
}

.row-icon.open {
  color: #d97706;
}

.row-icon.fixed {
  color: #16a34a;
}

.issue-main {
  flex: 1;
  min-width: 0;
}

.issue-title-line {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 5px;
}

.issue-title {
  font-size: 15px;
  font-weight: 600;
  color: #1f2328;
  word-break: break-word;
}

.issue-row:hover .issue-title {
  color: #0969da;
}

.issue-row.is-fixed:hover .issue-title {
  color: #15803d;
}

.cat-label {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 12px;
  line-height: 1.4;
}

.cat-label.cat-bug {
  background: #fee2e2;
  color: #b91c1c;
  border: 1px solid #fecaca;
}

.cat-label.cat-feature {
  background: #f3e8ff;
  color: #7e22ce;
  border: 1px solid #e9d5ff;
}

.cat-label.cat-question {
  background: #dbeafe;
  color: #1d4ed8;
  border: 1px solid #bfdbfe;
}

.cat-label.cat-other {
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #e2e8f0;
}

.fixed-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.2px;
  padding: 2px 9px;
  border-radius: 12px;
  background: #16a34a;
  color: #ffffff;
  box-shadow: 0 1px 2px rgba(22, 163, 74, 0.25);
}

.issue-preview {
  font-size: 13px;
  color: #57606a;
  margin-bottom: 6px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
  line-height: 1.45;
}

.issue-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #656d76;
}

.meta-id {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-weight: 600;
  color: #475569;
}

.meta-sep {
  color: #94a3b8;
}

.mini-role {
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 10px;
}

.mini-role.admin {
  background: #fef3c7;
  color: #b45309;
  border: 1px solid #fde68a;
}

.mini-role.eng {
  background: #dbeafe;
  color: #1d4ed8;
  border: 1px solid #bfdbfe;
}

.mini-role.author {
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #cbd5e1;
}

.fixed-meta {
  color: #15803d;
  font-weight: 500;
}

.fixed-note-chip {
  font-size: 11px;
  background: #dcfce7;
  color: #166534;
  padding: 1px 8px;
  border-radius: 6px;
  border: 1px solid #86efac;
}

/* 右侧操作列 */
.issue-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
  padding-top: 2px;
}

.comment-count-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #57606a;
  font-size: 12px;
  cursor: pointer;
}

.comment-count-btn:hover {
  background: rgba(15, 23, 42, 0.06);
  color: #0969da;
}

.btn-mark-fixed {
  padding: 5px 11px;
  border-radius: 6px;
  border: 1px solid #16a34a;
  background: #ffffff;
  color: #15803d;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s;
}

.btn-mark-fixed:hover:not(:disabled) {
  background: #16a34a;
  color: #ffffff;
}

.btn-mark-fixed.solid {
  background: #16a34a;
  color: #ffffff;
}

.btn-mark-fixed.solid:hover:not(:disabled) {
  background: #15803d;
}

.btn-mark-fixed:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.btn-reopen {
  padding: 5px 10px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s;
}

.btn-reopen:hover:not(:disabled) {
  border-color: #f59e0b;
  color: #b45309;
  background: #fffbeb;
}

.btn-reopen:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

/* 弹窗通用 */
.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 1200;
  background: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  backdrop-filter: blur(2px);
}

.modal-card {
  width: 100%;
  max-width: 640px;
  background: #ffffff;
  border-radius: 12px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.25);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  max-height: 90vh;
}

.modal-card.detail-card {
  max-width: 820px;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px;
  border-bottom: 1px solid #e2e8f0;
  background: #f8fafc;
}

.modal-header h3 {
  margin: 0;
  font-size: 16px;
  color: #1f2328;
}

.modal-close {
  border: none;
  background: transparent;
  font-size: 16px;
  color: #64748b;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 6px;
}

.modal-close:hover {
  background: #e2e8f0;
  color: #1f2328;
}

.modal-body {
  padding: 20px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.form-group label {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  margin-bottom: 6px;
}

.req {
  color: #dc2626;
}

.form-group input,
.form-group textarea {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #d0d7de;
  border-radius: 8px;
  font-size: 14px;
  color: #1f2328;
  font-family: inherit;
  box-sizing: border-box;
  resize: vertical;
}

.form-group input:focus,
.form-group textarea:focus {
  outline: none;
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.cat-picker {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.cat-pick-btn {
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid #d0d7de;
  background: #ffffff;
  font-size: 13px;
  color: #475569;
  cursor: pointer;
  transition: all 0.15s;
}

.cat-pick-btn:hover {
  border-color: #94a3b8;
}

.cat-pick-btn.active.pick-bug {
  background: #fee2e2;
  border-color: #f87171;
  color: #b91c1c;
  font-weight: 600;
}

.cat-pick-btn.active.pick-feature {
  background: #f3e8ff;
  border-color: #c084fc;
  color: #7e22ce;
  font-weight: 600;
}

.cat-pick-btn.active.pick-question {
  background: #dbeafe;
  border-color: #60a5fa;
  color: #1d4ed8;
  font-weight: 600;
}

.cat-pick-btn.active.pick-other {
  background: #e2e8f0;
  border-color: #94a3b8;
  color: #1e293b;
  font-weight: 600;
}

.inline-msg.error {
  font-size: 13px;
  color: #dc2626;
  background: #fef2f2;
  border: 1px solid #fecaca;
  padding: 8px 12px;
  border-radius: 6px;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 4px;
}

.btn-cancel {
  padding: 8px 16px;
  border-radius: 8px;
  border: 1px solid #d0d7de;
  background: #ffffff;
  color: #475569;
  font-size: 13px;
  cursor: pointer;
}

.btn-cancel:hover {
  background: #f8fafc;
}

.btn-submit-issue {
  padding: 8px 18px;
  border-radius: 8px;
  border: none;
  background: #1f883d;
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s;
}

.btn-submit-issue:hover:not(:disabled) {
  background: #1a7f37;
}

.btn-submit-issue:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* 详情弹窗 */
.detail-loading {
  padding: 48px 20px;
  text-align: center;
  color: #64748b;
}

.detail-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 18px 20px;
  border-bottom: 1px solid #e2e8f0;
  background: #f8fafc;
}

.detail-header.is-fixed {
  background: #ecfdf5;
  border-bottom-color: #bbf7d0;
}

.detail-title-wrap {
  flex: 1;
  min-width: 0;
}

.detail-title-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.detail-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: #1f2328;
  word-break: break-word;
}

.detail-id {
  font-size: 16px;
  font-weight: 500;
  color: #656d76;
}

.detail-sub-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.state-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 14px;
  font-size: 12px;
  font-weight: 700;
  color: #ffffff;
}

.state-pill.open {
  background: #d97706;
}

.state-pill.fixed {
  background: #16a34a;
}

.detail-meta-text {
  font-size: 12px;
  color: #57606a;
}

.detail-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.btn-sm {
  padding: 5px 10px;
  border-radius: 6px;
  border: 1px solid #d0d7de;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  cursor: pointer;
}

.btn-sm:hover {
  border-color: #3b82f6;
  color: #3b82f6;
}

.btn-sm.danger {
  border-color: #fca5a5;
  color: #dc2626;
}

.btn-sm.danger:hover {
  background: #fef2f2;
}

.detail-body-scroll {
  padding: 20px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.fixed-banner {
  background: #ecfdf5;
  border: 1px solid #86efac;
  border-radius: 8px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.fixed-banner-main {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #166534;
  flex-wrap: wrap;
}

.fixed-banner-note {
  font-size: 13px;
  color: #15803d;
  background: #dcfce7;
  padding: 6px 10px;
  border-radius: 6px;
}

/* 讨论楼层 */
.comments-timeline {
  display: flex;
  flex-direction: column;
  gap: 12px;
  position: relative;
}

.thread-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.thread-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: linear-gradient(135deg, #3b82f6, #6366f1);
  color: #ffffff;
  font-size: 14px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.thread-avatar.admin {
  background: linear-gradient(135deg, #16a34a, #059669);
}

.thread-card {
  flex: 1;
  min-width: 0;
  border: 1px solid #d0d7de;
  border-radius: 8px;
  overflow: hidden;
  background: #ffffff;
}

.thread-card.admin-reply {
  border-color: #86efac;
}

.thread-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 14px;
  background: #f6f8fa;
  border-bottom: 1px solid #eaeef2;
}

.thread-card.admin-reply .thread-card-header {
  background: #f0fdf4;
  border-bottom-color: #dcfce7;
}

.thread-author {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 13px;
  color: #1f2328;
}

.thread-time {
  font-size: 12px;
  color: #656d76;
}

.thread-content {
  padding: 14px;
  font-size: 14px;
  line-height: 1.65;
  color: #1f2328;
  white-space: pre-wrap;
  word-break: break-word;
}

.btn-link-del {
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 12px;
  cursor: pointer;
}

.btn-link-del:hover {
  color: #dc2626;
}

/* 管理员操作栏 */
.admin-status-box {
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 8px;
  padding: 12px 14px;
}

.admin-box-title {
  font-size: 12px;
  font-weight: 700;
  color: #475569;
  margin-bottom: 8px;
}

.admin-box-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.fixed-note-input {
  flex: 1;
  min-width: 220px;
  padding: 7px 10px;
  border: 1px solid #d0d7de;
  border-radius: 6px;
  font-size: 13px;
  background: #ffffff;
}

.fixed-note-input:focus {
  outline: none;
  border-color: #16a34a;
}

/* 回复框 */
.reply-box {
  border-top: 1px solid #e2e8f0;
  padding-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.reply-label {
  font-size: 13px;
  font-weight: 600;
  color: #1f2328;
}

.reply-box textarea {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #d0d7de;
  border-radius: 8px;
  font-size: 13px;
  font-family: inherit;
  box-sizing: border-box;
  resize: vertical;
}

.reply-box textarea:focus {
  outline: none;
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.reply-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.reply-tip {
  font-size: 12px;
  color: #64748b;
}

@media (max-width: 680px) {
  .issue-row {
    flex-wrap: wrap;
  }
  .issue-right {
    width: 100%;
    justify-content: flex-end;
    padding-left: 28px;
  }
}
</style>
