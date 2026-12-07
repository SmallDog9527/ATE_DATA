<template>
  <div
    v-if="visible"
    :class="['ai-analysis-panel', { expanded: isExpanded }]"
  >
    <!-- Header Bar -->
    <div class="ai-panel-header">
      <div class="ai-header-left">
        <span class="ai-badge-icon">🤖</span>
        <span class="ai-panel-title">
          {{ viewMode === 'result' ? 'AI 分析结果' : 'AI 智能分析对话框' }}
        </span>
        <span v-if="activeModelName" class="ai-panel-subtitle" :title="`当前调用模型：${activeModelName}`">
          — {{ activeModelName }}
        </span>
        <span v-if="activeParamBadgeCount > 0" class="ai-param-count-tag">
          重点参数 {{ activeParamBadgeCount }} 项
        </span>
        <span v-if="isRunning" class="ai-status-running">
          <span class="ai-dot-pulse"></span> 分析进行中…
        </span>
        <span
          :class="['ai-turn-timer', { running: turnTimer.isTiming.value, done: turnTimer.hasCompleted.value }]"
          :title="turnTimer.isTiming.value ? '本轮对话计时中' : (turnTimer.hasCompleted.value ? '本轮对话耗时' : '本轮对话计时')"
        >
          ⏱ {{ turnTimer.formattedTime.value }}
        </span>
      </div>

      <div class="ai-header-actions">
        <!-- Switch between Result and Dialog when both exist -->
        <button
          v-if="viewMode === 'result' && hasActiveSession"
          class="ai-hdr-btn ai-hdr-btn-ghost"
          @click="viewMode = 'chat'"
          title="查看本次 AI 分析对话与工具调用过程"
        >
          💬 对话过程
        </button>
        <button
          v-if="viewMode === 'chat' && latestResult && !isRunning"
          class="ai-hdr-btn ai-hdr-btn-ghost"
          @click="viewMode = 'result'"
          title="查看最终分析结果报告"
        >
          📄 最终结果
        </button>

        <!-- Download Final Result Button -->
        <button
          v-if="canDownloadResult"
          class="ai-hdr-btn ai-hdr-btn-download"
          @click="handleDownloadResult"
          title="下载最新 AI 分析报告"
        >
          ⬇ 下载分析结果
        </button>

        <!-- Re-analyze Button in top-right corner -->
        <button
          class="ai-hdr-btn ai-hdr-btn-reanalyze"
          :disabled="isRunning"
          @click="handleReanalyze"
          title="使用当前页面数据及已勾选参数重新拉起 AI 对话框进行分析，并更新最终结果"
        >
          🔄 重新分析{{ selectedParams.length ? ` (${selectedParams.length})` : '' }}
        </button>

        <!-- Stop Button while running -->
        <button
          v-if="isRunning"
          class="ai-hdr-btn ai-hdr-btn-stop"
          @click="handleCancelAnalysis"
          title="停止当前生成"
        >
          ⏹ 停止
        </button>

        <!-- Expand / Restore -->
        <button
          class="ai-hdr-btn ai-hdr-btn-icon"
          @click="isExpanded = !isExpanded"
          :title="isExpanded ? '还原为左下 1/2 窗口' : '放大窗口'"
        >
          {{ isExpanded ? '🗗' : '🗖' }}
        </button>

        <!-- Close -->
        <button
          class="ai-hdr-btn ai-hdr-btn-icon ai-hdr-btn-close"
          @click="closePanel"
          title="关闭窗口"
        >
          ✕
        </button>
      </div>
    </div>

    <!-- ════════════════════════════════════════════════════════════════
         MODE 1: SAVED LATEST RESULT VIEW
    ═════════════════════════════════════════════════════════════════ -->
    <div v-if="viewMode === 'result' && latestResult" class="ai-result-container">
      <div class="ai-result-meta-bar">
        <div class="ai-meta-left">
          <span class="ai-meta-time">
            🕒 最后分析时间：{{ formatTime(latestResult.analyzed_at) }}
          </span>
          <span
            v-if="latestResult.selected_params && latestResult.selected_params.length"
            class="ai-meta-params"
            :title="latestResult.selected_params.join(', ')"
          >
            🎯 重点分析参数：{{ latestResult.selected_params.join('、') }}
          </span>
          <span v-else class="ai-meta-params">
            🎯 分析范围：整页数据与 Summary 全量分析
          </span>
        </div>
        <div class="ai-meta-right">
          <button
            v-for="(file, idx) in (latestResult.deliverables || [])"
            :key="idx"
            class="ai-deliverable-chip"
            @click="downloadDeliverableFile(file)"
            :title="file.description || file.path"
          >
            📎 {{ getBasename(file.path) }} ⬇
          </button>
        </div>
      </div>

      <div class="ai-result-scroll">
        <div class="ai-markdown-body" v-html="renderMarkdown(latestResult.content_markdown)"></div>
      </div>

      <div class="ai-result-footer">
        <span class="ai-footer-tip">
          💡 提示：如需针对新的参数组合再次分析，可在表格中勾选参数后点击右上角「🔄 重新分析」。
        </span>
        <div class="ai-footer-btns">
          <button class="ai-footer-btn secondary" @click="handleReanalyze">
            🔄 重新分析{{ selectedParams.length ? ` (${selectedParams.length})` : '' }}
          </button>
          <button class="ai-footer-btn primary" @click="handleDownloadResult">
            ⬇ 下载分析结果
          </button>
        </div>
      </div>
    </div>

    <!-- ════════════════════════════════════════════════════════════════
         MODE 2: LIVE AI DIALOG VIEW
    ═════════════════════════════════════════════════════════════════ -->
    <div v-else class="ai-chat-container">
      <div ref="chatScrollRef" class="ai-chat-scroll" @scroll="onChatScroll">
        <!-- Context Banner -->
        <div class="ai-context-card">
          <div class="ai-context-row">
            <span class="ai-ctx-label">调用技能：</span>
            <span class="ai-skill-pill">⚡ yield-analysis (数据分析 Skill)</span>
            <span class="ai-skill-pill">🗄️ DataBase查询</span>
          </div>
          <div class="ai-context-row" v-if="activeFocusParams.length > 0">
            <span class="ai-ctx-label">重点参数 ({{ activeFocusParams.length }})：</span>
            <div class="ai-focus-param-list">
              <span v-for="p in activeFocusParams" :key="p" class="ai-focus-param-tag">{{ p }}</span>
            </div>
          </div>
          <div class="ai-context-row" v-else>
            <span class="ai-ctx-label">重点参数：</span>
            <span class="ai-ctx-muted">未勾选特定参数（默认分析本页全部异常项与 Summary）</span>
          </div>
        </div>

        <!-- Messages List -->
        <div
          v-for="msg in messages"
          :key="msg.id"
          :class="['ai-msg-item', msg.role === 'user' ? 'ai-msg-user' : 'ai-msg-assistant']"
        >
          <template v-if="msg.role === 'user'">
            <div class="ai-user-bubble">
              <div class="ai-user-header">
                <span>🧑‍💻 分析指令</span>
                <button
                  v-if="msg.isAutoPrompt"
                  class="ai-toggle-prompt-btn"
                  @click="msg.expanded = !msg.expanded"
                >
                  {{ msg.expanded ? '收起数据摘要 ▲' : '展开传入的数据摘要 ▼' }}
                </button>
              </div>
              <div class="ai-user-summary">{{ msg.shortSummary || msg.text }}</div>
              <pre v-if="msg.isAutoPrompt && msg.expanded" class="ai-user-full-prompt">{{ msg.text }}</pre>
            </div>
          </template>

          <template v-else>
            <div class="ai-assistant-card">
              <!-- Thinking / Reasoning Collapsible -->
              <div v-if="msg.reasoning" class="ai-thinking-box">
                <div class="ai-thinking-header" @click="msg.showReasoning = !msg.showReasoning">
                  <span class="ai-thinking-title">
                    🧠 {{ msg.isThinking ? '正在深度思考与分析数据…' : '已完成深度思考' }}
                  </span>
                  <span class="ai-thinking-arrow">{{ msg.showReasoning ? '▲' : '▼' }}</span>
                </div>
                <pre v-if="msg.showReasoning" class="ai-thinking-content">{{ msg.reasoning }}</pre>
              </div>

              <!-- Tool Calls (Skills, SQL queries, Python report generation) -->
              <div v-if="msg.tools && msg.tools.length > 0" class="ai-tools-box">
                <div class="ai-tools-header" @click="msg.showTools = !msg.showTools">
                  <span>
                    🛠️ 执行步骤 · {{ msg.tools.filter((t: any) => t.done).length }}/{{ msg.tools.length }} 个操作
                  </span>
                  <span v-if="msg.tools.some((t: any) => !t.done)" class="ai-tool-running-name">
                    正在执行: {{ msg.tools.find((t: any) => !t.done)?.name }}
                  </span>
                  <span class="ai-thinking-arrow">{{ msg.showTools ? '▲' : '▼' }}</span>
                </div>
                <div v-if="msg.showTools" class="ai-tools-list">
                  <div v-for="t in msg.tools" :key="t.callId" class="ai-tool-row">
                    <span :class="['ai-tool-dot', t.done ? (t.error ? 'err' : 'ok') : 'run']"></span>
                    <span class="ai-tool-name">{{ formatToolName(t.name) }}</span>
                    <span class="ai-tool-args" :title="t.args">{{ t.args }}</span>
                  </div>
                </div>
              </div>

              <!-- Streaming / Final Assistant Markdown -->
              <div
                v-if="msg.text"
                class="ai-markdown-body"
                v-html="renderMarkdown(msg.text)"
              ></div>
              <div v-else-if="msg.isThinking" class="ai-waiting-placeholder">
                <span class="ai-spinner-sm"></span>
                <span>AI 助手正在读取数据库与本页 Summary 数据生成分析报告…</span>
              </div>

              <!-- Error Banner -->
              <div v-if="msg.error" class="ai-error-banner">
                ⚠️ {{ msg.error }}
              </div>

              <!-- Presented Deliverable Files -->
              <div v-if="msg.deliverables && msg.deliverables.length > 0" class="ai-deliverables-box">
                <div class="ai-deliverables-title">📎 生成的分析报告文件：</div>
                <div class="ai-deliverables-list">
                  <div
                    v-for="(file, fIdx) in msg.deliverables"
                    :key="fIdx"
                    class="ai-deliverable-card"
                  >
                    <div class="ai-deliv-info">
                      <div class="ai-deliv-name">{{ getBasename(file.path) }}</div>
                      <div v-if="file.description" class="ai-deliv-desc">{{ file.description }}</div>
                    </div>
                    <button class="ai-deliv-dl-btn" @click="downloadDeliverableFile(file)">
                      ⬇ 下载报告
                    </button>
                  </div>
                </div>
              </div>

              <!-- Completion Action Bar inside Dialog -->
              <div v-if="!msg.isThinking && msg.text && !msg.error" class="ai-turn-done-bar">
                <span class="ai-done-badge">✅ 分析完成（已更新为当前页最新分析结果）</span>
                <div class="ai-done-actions">
                  <button class="ai-done-btn primary" @click="handleDownloadResult">
                    ⬇ 下载分析结果
                  </button>
                  <button class="ai-done-btn secondary" @click="viewMode = 'result'">
                    📄 切换到结果视图
                  </button>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>

      <!-- Bottom Input Bar for Follow-up Questions -->
      <div class="ai-chat-input-bar">
        <input
          v-model="followUpInput"
          type="text"
          class="ai-chat-input"
          :disabled="isRunning"
          placeholder="可继续追问当前数据（如：再对比一下 Site 1 和 Site 3 的 CPK 差异）…"
          @keydown.enter.prevent="handleSendFollowUp"
        />
        <button
          class="ai-send-btn"
          :disabled="isRunning || !followUpInput.trim()"
          @click="handleSendFollowUp"
        >
          发送
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick, onUnmounted } from 'vue'
import api from '@/api'
import { useTurnTimer } from '@/composables/useTurnTimer'

interface DeliverableFile {
  path: string
  description?: string
}

interface SavedAiResult {
  target_key: string
  session_id: string
  analyzed_at: string
  title: string
  selected_params: string[]
  content_markdown: string
  deliverables: DeliverableFile[]
}

interface ToolEntry {
  callId: string
  name: string
  args: string
  done: boolean
  error?: string
}

interface ChatMsg {
  id: string
  role: 'user' | 'assistant'
  text: string
  shortSummary?: string
  isAutoPrompt?: boolean
  expanded?: boolean
  reasoning?: string
  showReasoning?: boolean
  tools?: ToolEntry[]
  showTools?: boolean
  deliverables?: DeliverableFile[]
  isThinking?: boolean
  error?: string
}

const props = defineProps<{
  targetKey: string
  modeType: 'single' | 'multi'
  lotInfo?: any
  lots?: any[]
  lotDetails?: any[]
  testItems: any[]
  selectedParams: any[]
  options: Record<string, any>
}>()

const visible = ref(false)
const isExpanded = ref(false)
const viewMode = ref<'result' | 'chat'>('result')
const isRunning = ref(false)
const turnTimer = useTurnTimer()

watch(isRunning, (running, prev) => {
  if (running) {
    turnTimer.start()
  } else if (prev) {
    turnTimer.stop()
  }
})

watch(() => props.targetKey, () => {
  turnTimer.reset()
})
const latestResult = ref<SavedAiResult | null>(null)
const resultLoadedForKey = ref('')

const activeSessionId = ref('')
const activeModelName = ref('')
const activeFocusParams = ref<string[]>([])
const messages = ref<ChatMsg[]>([])
const followUpInput = ref('')
const chatScrollRef = ref<HTMLElement | null>(null)
const userScrolledUp = ref(false)

let followWs: WebSocket | null = null
let activeTurnMsgId = ''

const hasActiveSession = computed(() => Boolean(activeSessionId.value && messages.value.length > 0))

const summaryTitle = computed(() => {
  if (props.modeType === 'single' && props.lotInfo) {
    return props.lotInfo.filename || `${props.lotInfo.lot_id || ''}_${props.lotInfo.wafer_id || ''}`
  }
  if (props.modeType === 'multi') {
    return props.options?.single_lot_name || `多批次对比 (${props.lots?.length || 0} LOTs)`
  }
  return latestResult.value?.title || ''
})

const activeParamBadgeCount = computed(() => {
  if (viewMode.value === 'result' && latestResult.value) {
    return latestResult.value.selected_params?.length || 0
  }
  return activeFocusParams.value.length || props.selectedParams.length
})

const canDownloadResult = computed(() => {
  if (latestResult.value && latestResult.value.content_markdown) return true
  const lastAssistant = [...messages.value].reverse().find(m => m.role === 'assistant' && m.text.trim())
  return Boolean(lastAssistant)
})

function onChatScroll() {
  const el = chatScrollRef.value
  if (!el) return
  const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
  userScrolledUp.value = distFromBottom > 80
}

function scrollToBottom(force = false) {
  nextTick(() => {
    const el = chatScrollRef.value
    if (!el) return
    if (force || !userScrolledUp.value) {
      el.scrollTop = el.scrollHeight
    }
  })
}

async function loadSavedResult(force = false): Promise<SavedAiResult | null> {
  if (!props.targetKey) return null
  if (!force && resultLoadedForKey.value === props.targetKey && latestResult.value) {
    return latestResult.value
  }
  try {
    const res: any = await api.get(`/analysis/ai_result/${encodeURIComponent(props.targetKey)}`)
    resultLoadedForKey.value = props.targetKey
    if (res && res.exists && res.result && res.result.content_markdown) {
      latestResult.value = res.result
      return res.result
    }
    latestResult.value = null
    return null
  } catch (err) {
    console.warn('Failed to load saved AI analysis result:', err)
    return null
  }
}

async function saveLatestResultToBackend(contentMarkdown: string, deliverables: DeliverableFile[]) {
  if (!props.targetKey || !contentMarkdown.trim()) return
  const payload = {
    session_id: activeSessionId.value,
    analyzed_at: new Date().toISOString(),
    title: summaryTitle.value,
    selected_params: activeFocusParams.value,
    content_markdown: contentMarkdown,
    deliverables: deliverables || [],
  }
  try {
    const res: any = await api.post(`/analysis/ai_result/${encodeURIComponent(props.targetKey)}`, payload)
    if (res && res.result) {
      latestResult.value = res.result
      resultLoadedForKey.value = props.targetKey
    }
  } catch (err) {
    console.error('Failed to persist AI analysis result:', err)
  }
}

async function openOrTriggerAnalysis() {
  visible.value = true
  loadActiveModel()
  if (isRunning.value) {
    viewMode.value = 'chat'
    return
  }
  const saved = await loadSavedResult(true)
  if (saved && saved.content_markdown) {
    viewMode.value = 'result'
  } else {
    viewMode.value = 'chat'
    await startNewAnalysis()
  }
}

async function handleReanalyze() {
  if (isRunning.value) return
  visible.value = true
  viewMode.value = 'chat'
  await startNewAnalysis()
}

function closePanel() {
  visible.value = false
}

function closeFollowWs() {
  if (followWs) {
    try {
      followWs.close()
    } catch {}
    followWs = null
  }
}

async function loadActiveModel(skipAuth = false) {
  try {
    if (!skipAuth) {
      await ensureChipAgentSession()
    }
    const catalog = await dshRpc('session/modelCatalog', {})
    const model = catalog?.default?.model
    if (model) {
      activeModelName.value = String(model)
    }
  } catch (err) {
    console.warn('Failed to fetch active AI model:', err)
  }
}

async function ensureChipAgentSession(): Promise<string> {
  const token = localStorage.getItem('access_token') || ''
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  await fetch('/chipagent-api/auth/session', {
    method: 'POST',
    headers,
    credentials: 'include',
    body: JSON.stringify({ token }),
  })
  const pathResp = await fetch('/chipagent-api/paths', {
    method: 'GET',
    headers,
    credentials: 'include',
  })
  if (pathResp.ok) {
    const data = await pathResp.json()
    if (data && data.workspace) {
      return String(data.workspace)
    }
  }
  return '/app/workspace'
}

async function dshRpc(method: string, args: Record<string, any>): Promise<any> {
  const token = localStorage.getItem('access_token') || ''
  const rpcId = `ai-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  const resp = await fetch(`/dsh/api/${method}`, {
    method: 'POST',
    headers,
    credentials: 'include',
    body: JSON.stringify({
      type: 'client-request',
      rpcId,
      method,
      payload: { args },
    }),
  })
  if (!resp.ok) {
    throw new Error(`DSH HTTP ${resp.status}`)
  }
  const data = await resp.json()
  if (!data?.result?.ok) {
    throw new Error(data?.result?.error?.message || `${method} 调用失败`)
  }
  return data.result.value
}

function formatNum(val: any, digits = 4): string {
  if (val === null || val === undefined || val === '' || Number.isNaN(Number(val))) return '-'
  return Number(val).toFixed(digits)
}

function formatPct(val: any, digits = 2): string {
  if (val === null || val === undefined || val === '' || Number.isNaN(Number(val))) return '-'
  return (Number(val) * 100).toFixed(digits) + '%'
}

function buildAnalysisPrompt(): { prompt: string; shortSummary: string; focusNames: string[] } {
  const selected = props.selectedParams || []
  const focusNames = selected
    .map((r: any) => String(r.item_name || '').trim())
    .filter(Boolean)

  const lines: string[] = []
  lines.push('请立即调用 `yield-analysis` 技能（以及 `DataBase查询` 技能），对当前数据分析页面的测试数据与 Summary 进行全面深入的良率与参数分析，并生成完整的分析报告文件（调用 `present` 工具交付可下载报告）。')
  lines.push('')

  if (props.modeType === 'single' && props.lotInfo) {
    const info = props.lotInfo
    const lotIdNum = info.id || props.targetKey.replace(/^lot_/, '')
    lines.push('### 1. 当前页面 Lot 与 Summary 基础信息（已入库，无需查找本地 CSV 文件）')
    lines.push(`- **ATE 数据库 ` + '`lots.id`' + `**: \`${lotIdNum}\`（可直接查询 \`test_items\` 和 \`bin_summary\` 表中 \`lot_id = ${lotIdNum}\` 的记录）`)
    lines.push(`- **数据文件名称**: \`${info.filename || '-'}\``)
    lines.push(`- **产品 / 程序**: \`${info.product_name || '-'}\` / \`${info.program || '-'}\``)
    lines.push(`- **LOT / WAFER**: \`${info.lot_id || '-'}_${info.wafer_id || '-'}\``)
    lines.push(`- **测试机台 / 工位数**: \`${info.test_machine || '-'}\` / \`${info.station_count ?? '-'}\` Sites`)
    lines.push(`- **测试阶段 / 日期**: \`${info.data_type || '-'}\` / \`${info.test_date || '-'}\``)
    lines.push(`- **测试项总数**: \`${props.testItems?.length || 0}\``)
    lines.push(`- **总测试颗数 (Die Count)**: \`${info.die_count ?? '-'}\``)
    lines.push(`- **PASS 颗数**: \`${info.pass_count ?? '-'}\``)
    lines.push(`- **页面当前良率**: \`${formatPct(info.yield_rate, 2)}\`（筛选模式: \`filter=${props.options?.filter_type || 'all'}\`, \`data_range=${props.options?.data_range || 'final'}\`）`)
    lines.push('')
  } else {
    const lotIds = (props.lots || []).map((l: any) => l.id).filter(Boolean)
    lines.push('### 1. 当前多批次对比页面 Summary 基础信息')
    lines.push(`- **ATE 数据库 ` + '`lots.id`' + ` 列表**: \`[${lotIds.join(', ')}]\``)
    lines.push(`- **对比名称**: \`${props.options?.single_lot_name || 'all_lot'}\`（共 ${lotIds.length} 个批次/晶圆）`)
    if (props.lotDetails && props.lotDetails.length) {
      lines.push('- **各批次良率概况**:')
      props.lotDetails.forEach((ld: any) => {
        lines.push(`  - \`lots.id=${ld.id}\` | \`${ld.lot_id || ''}_${ld.wafer_id || ''}\` (\`${ld.filename || ''}\`): 总数=${ld.die_count ?? '-'}, PASS=${ld.pass_count ?? '-'}, 良率=${formatPct(ld.yield_rate, 2)}, 程序=${ld.program || '-'}`)
      })
    }
    lines.push('')
  }

  // Site keys detection
  const siteKeys: string[] = []
  if (props.testItems && props.testItems.length > 0) {
    const keySet = new Set<string>()
    props.testItems.forEach((item: any) => {
      Object.keys(item || {}).forEach(k => {
        if (/^mean_s\d+$/i.test(k)) keySet.add(k)
      })
    })
    siteKeys.push(...Array.from(keySet).sort((a, b) => Number(a.replace(/\D/g, '')) - Number(b.replace(/\D/g, ''))))
  }

  const formatParamRow = (row: any) => {
    const siteMeans = siteKeys
      .map(k => `${k.toUpperCase()}=${formatNum(row[k], 4)}`)
      .join(', ')
    return `| ${row.item_number ?? '-'} | ${row.first_fail_bin ?? '-'} | ${row.item_name ?? '-'} | ${row.lower_limit ?? '-'} | ${row.upper_limit ?? '-'} | ${row.unit ?? '-'} | ${formatNum(row.min_val)} | ${formatNum(row.max_val)} | ${row.exec_qty ?? '-'} | ${row.fail_count ?? 0} | ${formatPct(row.fail_rate, 3)} | ${formatPct(row.yield_rate, 2)} | ${formatNum(row.mean)} | ${formatNum(row.stdev)} | ${formatNum(row.cpk)} | ${siteMeans || '-'} |`
  }

  const tableHeader = '| # | Bin | TestItem | L.Limit | U.Limit | Unit | Min | Max | ExecQty | Fail | FailRate | Yield | Mean | Stdev | CPK | 分Site均值 |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|'

  if (selected.length > 0) {
    lines.push(`### 2. 🎯 用户重点勾选的参数明细（共 ${selected.length} 项 —— 请务必着重深入分析！）`)
    lines.push('用户在当前页面专门勾选了以下参数，请**重点围绕这些参数**深入剖析其上下限裕度、均值与标准差分布、Cpk 过程能力（是否偏低或存在单边偏移）、失效率贡献、以及各 Site 之间的均值差异（排查探针卡/测试通道一致性问题）：')
    lines.push('')
    lines.push(tableHeader)
    selected.slice(0, 40).forEach((row: any) => {
      lines.push(formatParamRow(row))
    })
    lines.push('')
  }

  // Top failing items on current page
  const topFails = [...(props.testItems || [])]
    .filter((r: any) => Number(r.fail_count || 0) > 0)
    .sort((a: any, b: any) => Number(b.fail_count || 0) - Number(a.fail_count || 0))
    .slice(0, 15)

  if (topFails.length > 0) {
    lines.push(`### 3. 本页面 Top 失效测试项汇总（前 ${topFails.length} 项）`)
    lines.push(tableHeader)
    topFails.forEach((row: any) => {
      lines.push(formatParamRow(row))
    })
    lines.push('')
  }

  // Low CPK items on current page
  const lowCpkItems = [...(props.testItems || [])]
    .filter((r: any) => r.cpk !== null && r.cpk !== undefined && Number(r.cpk) < 1.33)
    .sort((a: any, b: any) => Number(a.cpk) - Number(b.cpk))
    .slice(0, 10)

  if (lowCpkItems.length > 0) {
    lines.push(`### 4. 本页面低 CPK (<1.33) 风险参数汇总（前 ${lowCpkItems.length} 项）`)
    lines.push(tableHeader)
    lowCpkItems.forEach((row: any) => {
      lines.push(formatParamRow(row))
    })
    lines.push('')
  }

  const safeReportName = (summaryTitle.value || props.targetKey || 'Lot')
    .replace(/[\\/:*?"<>|\s]+/g, '_')
    .slice(0, 50)

  lines.push('### 5. 分析与输出要求')
  lines.push('1. 请先调用 `yield-analysis` 技能，并结合数据库 `bin_summary`（注意区分 `original`/`final`，不要直接 `SELECT comment`）与 `test_items` 分 Site 统计补充核对。')
  if (selected.length > 0) {
    lines.push(`2. **重点章节**：单独设立「重点关注参数深度分析」章节，逐一剖析用户勾选的 ${selected.length} 个参数（\`${focusNames.join('`、`')}\`）的规格裕度、CPK、极值拖尾及各 Site 均值一致性。`)
  } else {
    lines.push('2. 深入分析整体良率、首测 vs 复测挽回情况、Top Bin 损失、Top 失效参数、低 CPK 参数及各 Site 一致性。')
  }
  lines.push(`3. 将完整 Markdown 分析报告保存至 \`/app/data/Temp/${safeReportName}_AI分析报告.md\`，并调用 \`present\` 工具推送该报告文件以便用户直接下载，同时在对话框回复中完整展示最终分析报告。`)

  const shortSummary = selected.length > 0
    ? `分析本页数据与 Summary（重点分析已勾选的 ${selected.length} 个参数：${focusNames.slice(0, 6).join('、')}${focusNames.length > 6 ? ' 等' : ''}）`
    : `全面分析本页数据（${summaryTitle.value}）的良率、Bin 分布与异常参数 Summary`

  return {
    prompt: lines.join('\n'),
    shortSummary,
    focusNames,
  }
}

function attachSessionFollowStream(sessionId: string, assistantMsgId: string) {
  closeFollowWs()
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const token = localStorage.getItem('access_token') || ''
  const wsUrl = `${proto}//${window.location.host}/dsh/api/remote.mux${token ? `?ate_token=${encodeURIComponent(token)}` : ''}`
  const ws = new WebSocket(wsUrl)
  followWs = ws

  const getAssistantMsg = (): ChatMsg | undefined =>
    messages.value.find(m => m.id === assistantMsgId)

  ws.onopen = () => {
    ws.send(
      JSON.stringify({
        type: 'open',
        streamId: `follow-${Date.now()}`,
        endpoint: 'session/follow',
        payload: {
          args: {
            request: {
              address: { kind: 'session', sessionId },
              assistantStream: true,
              maxMessages: 200,
            },
          },
        },
      })
    )
  }

  ws.onmessage = (ev) => {
    let packet: any
    try {
      packet = JSON.parse(ev.data)
    } catch {
      return
    }
    if (packet.type !== 'item' || !packet.value) return
    const val = packet.value

    if (val.type === 'assistant-stream') {
      const frame = val.frame
      if (frame?.type === 'chunk' && frame.chunk) {
        const msg = getAssistantMsg()
        if (!msg) return
        if (frame.chunk.type === 'text-delta' && typeof frame.chunk.text === 'string') {
          msg.text += frame.chunk.text
          scrollToBottom()
        } else if (frame.chunk.type === 'reasoning-delta' && typeof frame.chunk.text === 'string') {
          msg.reasoning = (msg.reasoning || '') + frame.chunk.text
          scrollToBottom()
        }
      }
      return
    }

    if (val.type === 'event' && val.event) {
      const event = val.event
      const edata = event.data || {}
      const msg = getAssistantMsg()
      if (!msg) return

      switch (event.type) {
        case 'request/header': {
          const m = edata.config?.model || edata.model
          if (m) activeModelName.value = String(m)
          break
        }
        case 'tool/call': {
          const callId = String(edata.callId || `tool-${Date.now()}-${Math.random()}`)
          const name = String(edata.name || edata.tool || 'tool')
          const rawArgs = typeof edata.arguments === 'string'
            ? edata.arguments
            : JSON.stringify(edata.arguments || edata.args || {})
          if (!msg.tools) msg.tools = []
          if (!msg.tools.some(t => t.callId === callId)) {
            msg.tools.push({
              callId,
              name,
              args: rawArgs.slice(0, 160),
              done: false,
            })
          }
          scrollToBottom()
          break
        }
        case 'tool/result':
        case 'tool/call_result': {
          const callId = String(edata.callId || '')
          if (msg.tools) {
            const target = msg.tools.find(t => t.callId === callId && !t.done) || msg.tools.find(t => !t.done)
            if (target) {
              target.done = true
            }
          }
          break
        }
        case 'deliverables/presented': {
          const files = Array.isArray(edata.files) ? edata.files : []
          if (!msg.deliverables) msg.deliverables = []
          files.forEach((f: any) => {
            if (f && f.path && !msg.deliverables!.some(d => d.path === f.path)) {
              msg.deliverables!.push({
                path: String(f.path),
                description: f.description ? String(f.description) : undefined,
              })
            }
          })
          scrollToBottom()
          break
        }
        case 'assistant/message': {
          const contentArr = edata.message?.content || []
          if (!msg.text.trim()) {
            const txt = contentArr
              .filter((c: any) => c?.type === 'text' && typeof c.text === 'string')
              .map((c: any) => c.text)
              .join('')
            if (txt) msg.text = txt
          }
          break
        }
        case 'turn/end': {
          msg.isThinking = false
          if (msg.tools) {
            msg.tools.forEach(t => { t.done = true })
          }
          isRunning.value = false
          const reason = edata.reason || {}
          if (reason.kind === 'error') {
            msg.error = reason.error?.message || 'AI 分析过程中发生错误'
          } else if (msg.text.trim()) {
            saveLatestResultToBackend(msg.text, msg.deliverables || [])
          }
          scrollToBottom()
          break
        }
      }
    }
  }

  ws.onerror = () => {
    console.warn('DSH follow WebSocket error')
  }
}

async function startNewAnalysis() {
  if (isRunning.value) return
  isRunning.value = true
  userScrolledUp.value = false
  messages.value = []

  const { prompt, shortSummary, focusNames } = buildAnalysisPrompt()
  activeFocusParams.value = focusNames

  const userMsgId = `u-${Date.now()}`
  const assistantMsgId = `a-${Date.now()}`
  activeTurnMsgId = assistantMsgId

  messages.value.push({
    id: userMsgId,
    role: 'user',
    text: prompt,
    shortSummary,
    isAutoPrompt: true,
    expanded: false,
  })

  messages.value.push({
    id: assistantMsgId,
    role: 'assistant',
    text: '',
    reasoning: '',
    showReasoning: false,
    tools: [],
    showTools: true,
    deliverables: [],
    isThinking: true,
  })

  scrollToBottom(true)

  try {
    const workspace = await ensureChipAgentSession()
    loadActiveModel(true)
    const created = await dshRpc('session/create', {
      request: { cwd: workspace },
    })
    const sid = created?.sessionId
    if (!sid) {
      throw new Error('未能创建 AI 会话')
    }
    activeSessionId.value = sid

    attachSessionFollowStream(sid, assistantMsgId)

    await dshRpc('session/prompt', {
      request: {
        requestId: `chipagent-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        sessionId: sid,
        mode: 'queue',
        content: [{ type: 'text', text: prompt }],
        clientTimeZone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Shanghai',
      },
    })
  } catch (err: any) {
    const msg = messages.value.find(m => m.id === assistantMsgId)
    if (msg) {
      msg.isThinking = false
      msg.error = err?.message || String(err)
    }
    isRunning.value = false
  }
}

async function handleSendFollowUp() {
  const text = followUpInput.value.trim()
  if (!text || isRunning.value || !activeSessionId.value) return
  followUpInput.value = ''
  isRunning.value = true
  userScrolledUp.value = false

  const userMsgId = `u-${Date.now()}`
  const assistantMsgId = `a-${Date.now()}`
  activeTurnMsgId = assistantMsgId

  messages.value.push({
    id: userMsgId,
    role: 'user',
    text,
    isAutoPrompt: false,
  })

  messages.value.push({
    id: assistantMsgId,
    role: 'assistant',
    text: '',
    reasoning: '',
    showReasoning: false,
    tools: [],
    showTools: true,
    deliverables: [],
    isThinking: true,
  })

  scrollToBottom(true)

  try {
    attachSessionFollowStream(activeSessionId.value, assistantMsgId)
    await dshRpc('session/prompt', {
      request: {
        requestId: `chipagent-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        sessionId: activeSessionId.value,
        mode: 'queue',
        content: [{ type: 'text', text }],
        clientTimeZone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Shanghai',
      },
    })
  } catch (err: any) {
    const msg = messages.value.find(m => m.id === assistantMsgId)
    if (msg) {
      msg.isThinking = false
      msg.error = err?.message || String(err)
    }
    isRunning.value = false
  }
}

async function handleCancelAnalysis() {
  if (!activeSessionId.value) return
  try {
    await dshRpc('session/cancel', {
      request: { sessionId: activeSessionId.value },
    })
  } catch {}
  isRunning.value = false
  const msg = messages.value.find(m => m.id === activeTurnMsgId)
  if (msg) {
    msg.isThinking = false
    if (msg.text.trim()) {
      saveLatestResultToBackend(msg.text, msg.deliverables || [])
    }
  }
}

async function downloadDeliverableFile(file: DeliverableFile) {
  if (!file || !file.path) return
  try {
    const token = localStorage.getItem('access_token') || ''
    const headers: Record<string, string> = {}
    if (token) headers['Authorization'] = `Bearer ${token}`
    const resp = await fetch(`/chipagent-api/document/download?path=${encodeURIComponent(file.path)}`, {
      method: 'GET',
      headers,
      credentials: 'include',
    })
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}`)
    }
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = getBasename(file.path) || 'AI_Analysis_Report.md'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  } catch (err) {
    // Fallback to downloading current markdown text
    downloadMarkdownBlob()
  }
}

function downloadMarkdownBlob() {
  const md =
    latestResult.value?.content_markdown ||
    [...messages.value].reverse().find(m => m.role === 'assistant' && m.text.trim())?.text ||
    ''
  if (!md) return
  const safeName = (summaryTitle.value || props.targetKey || 'Analysis')
    .replace(/[\\/:*?"<>|\s]+/g, '_')
    .slice(0, 60)
  const blob = new Blob(['\ufeff' + md], { type: 'text/markdown;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${safeName}_AI分析报告.md`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

async function handleDownloadResult() {
  const delivs =
    latestResult.value?.deliverables?.length
      ? latestResult.value.deliverables
      : [...messages.value].reverse().find(m => m.role === 'assistant' && m.deliverables?.length)?.deliverables
  if (delivs && delivs.length > 0) {
    await downloadDeliverableFile(delivs[delivs.length - 1])
    return
  }
  downloadMarkdownBlob()
}

function getBasename(p: string): string {
  if (!p) return ''
  return p.split(/[\\/]/).pop() || p
}

function formatToolName(name: string): string {
  const map: Record<string, string> = {
    skill: '调用技能 (Skill)',
    mcp__chipagent__query_database_sql: '查询 ATE 数据库 (SQL)',
    mcp__chipagent__query_lot_param_stats: '查询晶圆参数统计',
    mcp__chipagent__get_database_schema: '读取数据库表结构',
    mcp__chipagent__get_yield_stats: '查询良率汇总',
    mcp__chipagent__get_batch_details: '查询批次详情',
    mcp__chipagent__run_python: '运行 Python 数据处理',
    write: '生成分析报告文件',
    present: '交付可下载报告',
    bash: '执行分析脚本',
  }
  return map[name] || name
}

function formatTime(iso: string): string {
  if (!iso) return '-'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso
    return d.toLocaleString('zh-CN', { hour12: false })
  } catch {
    return iso
  }
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function formatInlineMarkdown(text: string): string {
  let out = escapeHtml(text)
  out = out.replace(/`([^`]+)`/g, '<code class="md-inline-code">$1</code>')
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  return out
}

function renderMarkdown(md: string): string {
  if (!md) return ''
  const lines = md.replace(/\r\n/g, '\n').split('\n')
  const html: string[] = []
  let inCodeBlock = false
  let codeLines: string[] = []
  let inTable = false
  let tableRows: string[][] = []
  let inList = false

  const flushTable = () => {
    if (!inTable || tableRows.length === 0) return
    inTable = false
    const header = tableRows[0]
    const bodyRows = tableRows.slice(1).filter(r => !r.every(c => /^[-:\s]+$/.test(c)))
    let t = '<div class="md-table-wrap"><table class="md-table"><thead><tr>'
    header.forEach(h => {
      t += `<th>${formatInlineMarkdown(h.trim())}</th>`
    })
    t += '</tr></thead><tbody>'
    bodyRows.forEach(r => {
      t += '<tr>'
      header.forEach((_, idx) => {
        t += `<td>${formatInlineMarkdown((r[idx] ?? '').trim())}</td>`
      })
      t += '</tr>'
    })
    t += '</tbody></table></div>'
    html.push(t)
    tableRows = []
  }

  const flushList = () => {
    if (inList) {
      html.push('</ul>')
      inList = false
    }
  }

  for (const rawLine of lines) {
    const trimmed = rawLine.trim()
    if (trimmed.startsWith('```')) {
      flushTable()
      flushList()
      if (!inCodeBlock) {
        inCodeBlock = true
        codeLines = []
      } else {
        inCodeBlock = false
        html.push(`<pre class="md-code-block"><code>${escapeHtml(codeLines.join('\n'))}</code></pre>`)
      }
      continue
    }
    if (inCodeBlock) {
      codeLines.push(rawLine)
      continue
    }

    if (trimmed.startsWith('|') && trimmed.endsWith('|') && trimmed.split('|').length > 2) {
      flushList()
      inTable = true
      const cells = trimmed.slice(1, -1).split('|')
      tableRows.push(cells)
      continue
    } else if (inTable) {
      flushTable()
    }

    if (!trimmed) {
      flushList()
      continue
    }

    if (/^---+$/.test(trimmed)) {
      flushList()
      html.push('<hr class="md-hr" />')
      continue
    }

    const hMatch = trimmed.match(/^(#{1,4})\s+(.+)$/)
    if (hMatch) {
      flushList()
      const level = hMatch[1].length
      html.push(`<h${level} class="md-h${level}">${formatInlineMarkdown(hMatch[2])}</h${level}>`)
      continue
    }

    const liMatch = trimmed.match(/^[-*]\s+(.+)$/) || trimmed.match(/^\d+\.\s+(.+)$/)
    if (liMatch) {
      if (!inList) {
        html.push('<ul class="md-list">')
        inList = true
      }
      html.push(`<li>${formatInlineMarkdown(liMatch[1])}</li>`)
      continue
    }

    flushList()
    html.push(`<p class="md-p">${formatInlineMarkdown(trimmed)}</p>`)
  }

  flushTable()
  flushList()
  if (inCodeBlock && codeLines.length) {
    html.push(`<pre class="md-code-block"><code>${escapeHtml(codeLines.join('\n'))}</code></pre>`)
  }
  return html.join('\n')
}

watch(
  () => props.targetKey,
  (newKey) => {
    if (newKey) {
      loadSavedResult(true)
    }
  },
  { immediate: true }
)

onUnmounted(() => {
  closeFollowWs()
})

defineExpose({
  openOrTriggerAnalysis,
  handleReanalyze,
  closePanel,
  latestResult,
})
</script>

<style scoped>
.ai-analysis-panel {
  position: fixed;
  left: 232px;
  bottom: 12px;
  width: calc(50vw - 124px);
  min-width: 520px;
  height: 52vh;
  min-height: 360px;
  background: #ffffff;
  border: 1px solid #d0d7de;
  border-radius: 10px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.22);
  display: flex;
  flex-direction: column;
  z-index: 250;
  overflow: hidden;
  transition: width 0.2s ease, height 0.2s ease;
}

.ai-analysis-panel.expanded {
  width: calc(76vw - 124px);
  height: 78vh;
}

/* Header */
.ai-panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: linear-gradient(90deg, #1e293b 0%, #0f172a 100%);
  color: #ffffff;
  flex-shrink: 0;
  gap: 8px;
}

.ai-header-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}

.ai-badge-icon {
  font-size: 16px;
}

.ai-panel-title {
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}

.ai-panel-subtitle {
  font-size: 12px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 220px;
}

.ai-param-count-tag {
  background: rgba(56, 189, 248, 0.2);
  color: #38bdf8;
  border: 1px solid rgba(56, 189, 248, 0.4);
  border-radius: 12px;
  padding: 1px 8px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.ai-status-running {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: #4ade80;
  background: rgba(74, 222, 128, 0.14);
  padding: 2px 8px;
  border-radius: 12px;
  white-space: nowrap;
}

.ai-turn-timer {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  padding: 2px 9px;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.18);
  color: #cbd5e1;
  border: 1px solid rgba(148, 163, 184, 0.28);
  white-space: nowrap;
  flex-shrink: 0;
}

.ai-turn-timer.running {
  background: rgba(56, 189, 248, 0.22);
  color: #e0f2fe;
  border-color: rgba(56, 189, 248, 0.55);
}

.ai-turn-timer.done {
  background: rgba(34, 197, 94, 0.18);
  color: #bbf7d0;
  border-color: rgba(74, 222, 128, 0.45);
}

.ai-dot-pulse {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #4ade80;
  animation: ai-pulse 1.2s infinite ease-in-out;
}

@keyframes ai-pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.35; transform: scale(0.8); }
}

.ai-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.ai-hdr-btn {
  border: none;
  border-radius: 5px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-weight: 500;
  transition: all 0.15s;
}

.ai-hdr-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ai-hdr-btn-ghost {
  background: rgba(255, 255, 255, 0.12);
  color: #e2e8f0;
}
.ai-hdr-btn-ghost:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.22);
}

.ai-hdr-btn-download {
  background: #0284c7;
  color: #ffffff;
}
.ai-hdr-btn-download:hover:not(:disabled) {
  background: #0369a1;
}

.ai-hdr-btn-reanalyze {
  background: #52c41a;
  color: #ffffff;
}
.ai-hdr-btn-reanalyze:hover:not(:disabled) {
  background: #73d13d;
}

.ai-hdr-btn-stop {
  background: #ef4444;
  color: #ffffff;
}
.ai-hdr-btn-stop:hover {
  background: #dc2626;
}

.ai-hdr-btn-icon {
  background: rgba(255, 255, 255, 0.1);
  color: #cbd5e1;
  padding: 4px 8px;
}
.ai-hdr-btn-icon:hover {
  background: rgba(255, 255, 255, 0.22);
  color: #ffffff;
}
.ai-hdr-btn-close:hover {
  background: #ef4444;
  color: #ffffff;
}

/* Result View */
.ai-result-container {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: #f8fafc;
}

.ai-result-meta-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 14px;
  background: #f1f5f9;
  border-bottom: 1px solid #e2e8f0;
  font-size: 12px;
  color: #475569;
}

.ai-meta-left {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  min-width: 0;
}

.ai-meta-params {
  color: #0f172a;
  font-weight: 500;
  max-width: 420px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-deliverable-chip {
  background: #e0f2fe;
  color: #0369a1;
  border: 1px solid #bae6fd;
  border-radius: 5px;
  padding: 3px 8px;
  font-size: 11px;
  cursor: pointer;
  font-weight: 500;
}
.ai-deliverable-chip:hover {
  background: #bae6fd;
}

.ai-result-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 14px 18px;
  background: #ffffff;
}

.ai-result-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 14px;
  background: #f8fafc;
  border-top: 1px solid #e2e8f0;
  gap: 10px;
  flex-shrink: 0;
}

.ai-footer-tip {
  font-size: 11px;
  color: #64748b;
}

.ai-footer-btns {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ai-footer-btn {
  border: none;
  border-radius: 5px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.ai-footer-btn.primary {
  background: #0284c7;
  color: #ffffff;
}
.ai-footer-btn.primary:hover {
  background: #0369a1;
}
.ai-footer-btn.secondary {
  background: #52c41a;
  color: #ffffff;
}
.ai-footer-btn.secondary:hover {
  background: #73d13d;
}

/* Chat Dialog View */
.ai-chat-container {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: #f8fafc;
}

.ai-chat-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ai-context-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-left: 3px solid #52c41a;
  border-radius: 6px;
  padding: 8px 12px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ai-context-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.ai-ctx-label {
  color: #64748b;
  font-weight: 500;
}

.ai-ctx-muted {
  color: #94a3b8;
}

.ai-skill-pill {
  background: #f0fdf4;
  color: #15803d;
  border: 1px solid #bbf7d0;
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-weight: 500;
}

.ai-focus-param-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.ai-focus-param-tag {
  background: #eff6ff;
  color: #1d4ed8;
  border: 1px solid #bfdbfe;
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-family: monospace;
}

.ai-user-bubble {
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 12px;
  color: #1e3a8a;
}

.ai-user-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
  margin-bottom: 4px;
}

.ai-toggle-prompt-btn {
  background: transparent;
  border: none;
  color: #2563eb;
  font-size: 11px;
  cursor: pointer;
}

.ai-user-summary {
  color: #1e40af;
}

.ai-user-full-prompt {
  margin-top: 8px;
  max-height: 160px;
  overflow-y: auto;
  background: #ffffff;
  border: 1px solid #dbeafe;
  border-radius: 4px;
  padding: 8px;
  font-size: 11px;
  white-space: pre-wrap;
  color: #334155;
}

.ai-assistant-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ai-thinking-box,
.ai-tools-box {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  overflow: hidden;
}

.ai-thinking-header,
.ai-tools-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px;
  font-size: 12px;
  color: #475569;
  cursor: pointer;
  user-select: none;
}

.ai-thinking-header:hover,
.ai-tools-header:hover {
  background: #f1f5f9;
}

.ai-tool-running-name {
  color: #0284c7;
  font-size: 11px;
  margin-left: auto;
  margin-right: 8px;
}

.ai-thinking-content {
  max-height: 160px;
  overflow-y: auto;
  padding: 8px 10px;
  border-top: 1px solid #e2e8f0;
  font-size: 11px;
  color: #64748b;
  white-space: pre-wrap;
  margin: 0;
}

.ai-tools-list {
  border-top: 1px solid #e2e8f0;
  padding: 6px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 140px;
  overflow-y: auto;
}

.ai-tool-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: #334155;
}

.ai-tool-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.ai-tool-dot.run { background: #f59e0b; animation: ai-pulse 1s infinite; }
.ai-tool-dot.ok { background: #22c55e; }
.ai-tool-dot.err { background: #ef4444; }

.ai-tool-name {
  font-weight: 600;
  white-space: nowrap;
}

.ai-tool-args {
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: monospace;
}

.ai-waiting-placeholder {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #64748b;
  font-size: 12px;
  padding: 8px 0;
}

.ai-spinner-sm {
  width: 14px;
  height: 14px;
  border: 2px solid #cbd5e1;
  border-top-color: #0284c7;
  border-radius: 50%;
  animation: ai-spin 0.8s linear infinite;
}

@keyframes ai-spin {
  to { transform: rotate(360deg); }
}

.ai-error-banner {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #dc2626;
  padding: 8px 10px;
  border-radius: 6px;
  font-size: 12px;
}

.ai-deliverables-box {
  background: #f0f9ff;
  border: 1px solid #bae6fd;
  border-radius: 6px;
  padding: 8px 12px;
}

.ai-deliverables-title {
  font-size: 12px;
  font-weight: 600;
  color: #0369a1;
  margin-bottom: 6px;
}

.ai-deliverables-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ai-deliverable-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #ffffff;
  border: 1px solid #e0f2fe;
  border-radius: 5px;
  padding: 6px 10px;
  gap: 8px;
}

.ai-deliv-name {
  font-size: 12px;
  font-weight: 600;
  color: #0f172a;
}

.ai-deliv-desc {
  font-size: 11px;
  color: #64748b;
}

.ai-deliv-dl-btn {
  background: #0284c7;
  color: #ffffff;
  border: none;
  border-radius: 4px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  white-space: nowrap;
}
.ai-deliv-dl-btn:hover {
  background: #0369a1;
}

.ai-turn-done-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px dashed #cbd5e1;
}

.ai-done-badge {
  font-size: 12px;
  color: #15803d;
  font-weight: 500;
}

.ai-done-actions {
  display: flex;
  gap: 8px;
}

.ai-done-btn {
  border: none;
  border-radius: 5px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.ai-done-btn.primary {
  background: #0284c7;
  color: #ffffff;
}
.ai-done-btn.secondary {
  background: #f1f5f9;
  color: #334155;
  border: 1px solid #cbd5e1;
}

.ai-chat-input-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #ffffff;
  border-top: 1px solid #e2e8f0;
  flex-shrink: 0;
}

.ai-chat-input {
  flex: 1;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 6px 10px;
  font-size: 12px;
  outline: none;
}
.ai-chat-input:focus {
  border-color: #0284c7;
}

.ai-send-btn {
  background: #1890ff;
  color: #ffffff;
  border: none;
  border-radius: 6px;
  padding: 6px 14px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.ai-send-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* Markdown Typography */
.ai-markdown-body {
  font-size: 13px;
  line-height: 1.6;
  color: #1e293b;
}

.ai-markdown-body :deep(.md-h1),
.ai-markdown-body :deep(.md-h2),
.ai-markdown-body :deep(.md-h3),
.ai-markdown-body :deep(.md-h4) {
  margin: 10px 0 6px;
  font-weight: 600;
  color: #0f172a;
}
.ai-markdown-body :deep(.md-h1) { font-size: 16px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }
.ai-markdown-body :deep(.md-h2) { font-size: 14px; border-bottom: 1px solid #f1f5f9; padding-bottom: 3px; }
.ai-markdown-body :deep(.md-h3) { font-size: 13px; }

.ai-markdown-body :deep(.md-p) {
  margin: 5px 0;
}

.ai-markdown-body :deep(.md-list) {
  margin: 5px 0;
  padding-left: 18px;
}

.ai-markdown-body :deep(.md-inline-code) {
  background: #f1f5f9;
  color: #0f172a;
  padding: 1px 5px;
  border-radius: 4px;
  font-family: monospace;
  font-size: 12px;
}

.ai-markdown-body :deep(.md-code-block) {
  background: #0f172a;
  color: #f8fafc;
  padding: 8px 10px;
  border-radius: 6px;
  overflow-x: auto;
  font-size: 11px;
  margin: 6px 0;
}

.ai-markdown-body :deep(.md-table-wrap) {
  overflow-x: auto;
  margin: 8px 0;
}

.ai-markdown-body :deep(.md-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.ai-markdown-body :deep(.md-table th),
.ai-markdown-body :deep(.md-table td) {
  border: 1px solid #cbd5e1;
  padding: 4px 8px;
  text-align: left;
}

.ai-markdown-body :deep(.md-table th) {
  background: #f1f5f9;
  font-weight: 600;
}

.ai-markdown-body :deep(.md-hr) {
  border: none;
  border-top: 1px solid #e2e8f0;
  margin: 10px 0;
}
</style>
