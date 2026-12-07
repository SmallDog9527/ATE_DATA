<template>
  <div
    v-if="visible"
    :class="['ai-pgs-panel', { expanded: isExpanded }]"
  >
    <!-- Header Bar -->
    <div class="ai-panel-header">
      <div class="ai-header-left">
        <span class="ai-badge-icon">🤖</span>
        <span class="ai-panel-title">
          {{ viewMode === 'result' ? 'AI 程序检查报告' : 'AI 程序检查' }}
        </span>
        <span v-if="programTitle" class="ai-panel-subtitle" :title="programTitle">
          — {{ programTitle }}
        </span>
        <span v-if="activeModelName" class="ai-model-tag" :title="`当前调用模型：${activeModelName}`">
          {{ activeModelName }}
        </span>
        <span v-if="isRunning" class="ai-status-running">
          <span class="ai-dot-pulse"></span> 检测分析中…
        </span>
        <span
          :class="['ai-turn-timer', { running: turnTimer.isTiming.value, done: turnTimer.hasCompleted.value }]"
          :title="turnTimer.isTiming.value ? '本轮对话计时中' : (turnTimer.hasCompleted.value ? '本轮对话耗时' : '本轮对话计时')"
        >
          ⏱ {{ turnTimer.formattedTime.value }}
        </span>
      </div>

      <div class="ai-header-actions">
        <button
          v-if="viewMode === 'result' && hasActiveSession"
          class="ai-hdr-btn ai-hdr-btn-ghost"
          @click="viewMode = 'chat'"
          title="查看本次 AI 检查对话与工具调用过程"
        >
          💬 检查过程
        </button>
        <button
          v-if="viewMode === 'chat' && latestResult && !isRunning"
          class="ai-hdr-btn ai-hdr-btn-ghost"
          @click="viewMode = 'result'"
          title="查看最终检查报告"
        >
          📄 检查报告
        </button>
        <button
          v-if="canDownloadResult"
          class="ai-hdr-btn ai-hdr-btn-download"
          @click="handleDownloadResult"
          title="下载 AI 检查报告"
        >
          ⬇ 下载报告
        </button>
        <button
          v-if="isRunning"
          class="ai-hdr-btn ai-hdr-btn-stop"
          @click="handleCancelAnalysis"
          title="停止当前检测"
        >
          ⏹ 停止
        </button>
        <button
          class="ai-hdr-btn ai-hdr-btn-icon"
          @click="isExpanded = !isExpanded"
          :title="isExpanded ? '还原窗口大小' : '放大窗口'"
        >
          {{ isExpanded ? '🗗' : '🗖' }}
        </button>
        <button
          class="ai-hdr-btn ai-hdr-btn-icon ai-hdr-btn-close"
          @click="closePanel"
          title="关闭窗口"
        >
          ✕
        </button>
      </div>
    </div>

    <!-- MODE 1: SAVED REPORT VIEW -->
    <div v-if="viewMode === 'result' && latestResult" class="ai-result-container">
      <div class="ai-result-meta-bar">
        <div class="ai-meta-left">
          <span class="ai-meta-time">
            🕒 最后检查时间：{{ formatTime(latestResult.analyzed_at) }}
          </span>
          <span class="ai-meta-skill">
            ⚡ 技能：{{ resolvedSkillLabel }}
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
          💡 以上为最近一次 AI 程序检查报告；如程序已更新或需复检，可点击右侧重新分析。
        </span>
        <div class="ai-footer-btns">
          <button
            class="ai-reanalyze-small-btn"
            :disabled="isRunning"
            @click="handleReanalyze"
            title="重新调用 AI 程序检查技能对该程序进行分析，并覆盖更新检查报告"
          >
            🔄 重新分析
          </button>
          <button class="ai-download-small-btn" @click="handleDownloadResult">
            ⬇ 下载报告
          </button>
        </div>
      </div>
    </div>

    <!-- MODE 2: LIVE AI CHECK & FOLLOW-UP DIALOG -->
    <div v-else class="ai-chat-container">
      <div ref="chatScrollRef" class="ai-chat-scroll" @scroll="onChatScroll">
        <div class="ai-context-card">
          <div class="ai-context-row">
            <span class="ai-ctx-label">调用技能：</span>
            <span v-for="sk in activeSkillBadges" :key="sk" class="ai-skill-pill">⚡ {{ sk }}</span>
          </div>
          <div class="ai-context-row">
            <span class="ai-ctx-label">检查目标：</span>
            <span class="ai-ctx-val">
              {{ productName }} / {{ programVersion || filename }}（Param {{ paramsCount }} 项 · Summary {{ summaryCount }} 项）
            </span>
          </div>
        </div>

        <div
          v-for="msg in messages"
          :key="msg.id"
          :class="['ai-msg-item', msg.role === 'user' ? 'ai-msg-user' : 'ai-msg-assistant']"
        >
          <template v-if="msg.role === 'user'">
            <div class="ai-user-bubble">
              <div class="ai-user-header">
                <span>🧑‍💻 程序检查指令</span>
                <button
                  v-if="msg.isAutoPrompt"
                  class="ai-toggle-prompt-btn"
                  @click="msg.expanded = !msg.expanded"
                >
                  {{ msg.expanded ? '收起详情' : '查看完整指令' }}
                </button>
              </div>
              <div v-if="msg.isAutoPrompt && !msg.expanded" class="ai-user-summary">
                {{ msg.shortSummary }}
              </div>
              <pre v-else class="ai-user-pre">{{ msg.text }}</pre>
            </div>
          </template>

          <template v-else>
            <div class="ai-assistant-card">
              <div v-if="msg.reasoning" class="ai-reasoning-box">
                <button class="ai-collapse-btn" @click="msg.showReasoning = !msg.showReasoning">
                  🧠 思考过程 {{ msg.showReasoning ? '▾' : '▸' }}
                </button>
                <pre v-if="msg.showReasoning" class="ai-reasoning-pre">{{ msg.reasoning }}</pre>
              </div>

              <div v-if="msg.tools && msg.tools.length" class="ai-tools-box">
                <button class="ai-collapse-btn" @click="msg.showTools = !msg.showTools">
                  🔧 工具调用 ({{ msg.tools.length }}) {{ msg.showTools ? '▾' : '▸' }}
                </button>
                <div v-if="msg.showTools" class="ai-tools-list">
                  <div v-for="(tool, idx) in msg.tools" :key="idx" class="ai-tool-row">
                    <span :class="['ai-tool-dot', tool.done ? 'done' : 'running']"></span>
                    <span class="ai-tool-name">{{ formatToolName(tool.name) }}</span>
                    <span v-if="tool.args" class="ai-tool-args" :title="tool.args">{{ tool.args }}</span>
                  </div>
                </div>
              </div>

              <div v-if="msg.text" class="ai-markdown-body" v-html="renderMarkdown(msg.text)"></div>

              <div v-else-if="msg.isThinking && !msg.error" class="ai-thinking-placeholder">
                <span class="ai-spinner"></span> AI 正在读取程序与代码并执行检查，请稍候…
              </div>

              <div v-if="msg.deliverables && msg.deliverables.length" class="ai-deliverables-bar">
                <span class="ai-deliv-label">📦 已生成报告文件：</span>
                <button
                  v-for="(file, idx) in msg.deliverables"
                  :key="idx"
                  class="ai-deliverable-chip"
                  @click="downloadDeliverableFile(file)"
                >
                  📎 {{ getBasename(file.path) }} ⬇
                </button>
              </div>

              <div v-if="msg.error" class="ai-error-box">
                ⚠️ {{ msg.error }}
              </div>
            </div>
          </template>
        </div>
      </div>

      <div class="ai-chat-input-bar">
        <input
          v-model="followUpInput"
          type="text"
          class="ai-chat-input"
          :disabled="isRunning || !activeSessionId"
          placeholder="可针对本次程序检查结果继续追问（如：详细解释某条风险代码或修改方案）…"
          @keydown.enter.prevent="handleSendFollowUp"
        />
        <button
          class="ai-send-btn"
          :disabled="isRunning || !activeSessionId || !followUpInput.trim()"
          @click="handleSendFollowUp"
        >
          发送
        </button>
        <button
          class="ai-reanalyze-small-btn"
          :disabled="isRunning"
          @click="handleReanalyze"
          title="重新分析该程序"
        >
          🔄 重新分析
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import api from '@/api'
import { useTurnTimer } from '@/composables/useTurnTimer'

interface DeliverableFile {
  path: string
  description?: string
}

interface ToolCallItem {
  callId: string
  name: string
  args: string
  done: boolean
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
  tools?: ToolCallItem[]
  showTools?: boolean
  deliverables?: DeliverableFile[]
  isThinking?: boolean
  error?: string
}

interface SavedCheckResult {
  target_key: string
  session_id?: string
  analyzed_at: string
  title?: string
  selected_params?: string[]
  content_markdown: string
  deliverables?: DeliverableFile[]
}

const props = withDefaults(
  defineProps<{
    uploadId: number
    productName: string
    programVersion?: string
    filename?: string
    pgsVersion?: number | null
    paramsCount?: number
    summaryCount?: number
    hasQaData?: boolean
    qaAlertCount?: number
    qaAlertSample?: string[]
  }>(),
  {
    programVersion: '',
    filename: '',
    pgsVersion: null,
    paramsCount: 0,
    summaryCount: 0,
    hasQaData: false,
    qaAlertCount: 0,
    qaAlertSample: () => [],
  }
)

const emit = defineEmits<{
  (e: 'status-change', payload: { hasReport: boolean; isRunning: boolean }): void
}>()

const visible = ref(false)
const isExpanded = ref(false)
const viewMode = ref<'result' | 'chat'>('result')
const isRunning = ref(false)
const latestResult = ref<SavedCheckResult | null>(null)
const resultLoadedForKey = ref('')
const activeSessionId = ref('')
const activeModelName = ref('')
const messages = ref<ChatMsg[]>([])
const followUpInput = ref('')
const chatScrollRef = ref<HTMLElement | null>(null)
const userScrolledUp = ref(false)
const activeSkillBadges = ref<string[]>(['程序检查'])

let followWs: WebSocket | null = null
let activeTurnMsgId = ''

const targetKey = computed(() => `pgs_check_${props.uploadId}`)
const turnTimer = useTurnTimer()

watch(isRunning, (running, prev) => {
  if (running) {
    turnTimer.start()
  } else if (prev) {
    turnTimer.stop()
  }
})

watch(targetKey, () => {
  turnTimer.reset()
})

const programTitle = computed(() => {
  return props.programVersion || props.filename || `PGS #${props.uploadId}`
})

const hasActiveSession = computed(() => messages.value.length > 0)

const canDownloadResult = computed(() => {
  if (latestResult.value?.content_markdown) return true
  return messages.value.some(m => m.role === 'assistant' && m.text.trim().length > 0)
})

const resolvedSkillLabel = computed(() => activeSkillBadges.value.join(' + '))

function emitStatus() {
  emit('status-change', {
    hasReport: Boolean(latestResult.value?.content_markdown),
    isRunning: isRunning.value,
  })
}

watch(
  () => [latestResult.value, isRunning.value],
  () => emitStatus()
)

watch(
  () => targetKey.value,
  async () => {
    closeFollowWs()
    isRunning.value = false
    activeSessionId.value = ''
    messages.value = []
    latestResult.value = null
    resultLoadedForKey.value = ''
    await loadSavedResult(true)
  }
)

onMounted(() => {
  loadSavedResult(true)
})

onBeforeUnmount(() => {
  closeFollowWs()
})

function onChatScroll() {
  const el = chatScrollRef.value
  if (!el) return
  const distToBottom = el.scrollHeight - el.scrollTop - el.clientHeight
  userScrolledUp.value = distToBottom > 80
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

async function loadSavedResult(force = false): Promise<SavedCheckResult | null> {
  if (!props.uploadId) return null
  if (!force && resultLoadedForKey.value === targetKey.value) {
    return latestResult.value
  }
  try {
    const res: any = await api.get(`/analysis/ai_result/${encodeURIComponent(targetKey.value)}`)
    resultLoadedForKey.value = targetKey.value
    if (res && res.exists && res.result && res.result.content_markdown) {
      latestResult.value = res.result
      if (Array.isArray(res.result.selected_params) && res.result.selected_params.length) {
        activeSkillBadges.value = res.result.selected_params
      }
      return res.result
    }
    latestResult.value = null
    return null
  } catch (err) {
    console.warn('Failed to load saved PGS AI check result:', err)
    return null
  }
}

async function saveLatestResultToBackend(contentMarkdown: string, deliverables: DeliverableFile[]) {
  if (!props.uploadId || !contentMarkdown.trim()) return
  const payload = {
    session_id: activeSessionId.value,
    analyzed_at: new Date().toISOString(),
    title: programTitle.value,
    selected_params: activeSkillBadges.value,
    content_markdown: contentMarkdown,
    deliverables: deliverables || [],
  }
  try {
    const res: any = await api.post(`/analysis/ai_result/${encodeURIComponent(targetKey.value)}`, payload)
    if (res && res.result) {
      latestResult.value = res.result
      resultLoadedForKey.value = targetKey.value
    }
  } catch (err) {
    console.error('Failed to persist PGS AI check result:', err)
  }
}

async function openOrTriggerCheck() {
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
    await startNewCheck()
  }
}

async function handleReanalyze() {
  if (isRunning.value) return
  visible.value = true
  viewMode.value = 'chat'
  await startNewCheck()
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

async function resolveProgramCheckSkills(): Promise<{ primary: string[]; hasDedicatedSkill: boolean }> {
  try {
    const token = localStorage.getItem('access_token') || ''
    const headers: Record<string, string> = {}
    if (token) headers['Authorization'] = `Bearer ${token}`
    const resp = await fetch('/chipagent-api/config/skills-detail', {
      method: 'GET',
      headers,
      credentials: 'include',
    })
    if (resp.ok) {
      const list = await resp.json()
      if (Array.isArray(list)) {
        const names: string[] = list
          .map((s: any) => String(s?.name || '').trim())
          .filter(Boolean)
        const dedicated = names.filter((n) => {
          const low = n.toLowerCase()
          return (
            n.includes('程序检查') ||
            n.includes('程序审计') ||
            low.includes('program-check') ||
            low.includes('program_check') ||
            low.includes('pgs-check') ||
            low.includes('pgs_check') ||
            low.includes('code-check') ||
            low.includes('program-review')
          )
        })
        if (dedicated.length > 0) {
          return { primary: dedicated, hasDedicatedSkill: true }
        }
        const fallbackCandidates = ['coding-standard', 'os-leakage-test-writing', 'programming-manual-kb']
        const availableFallback = fallbackCandidates.filter(c => names.includes(c))
        if (availableFallback.length > 0) {
          return { primary: availableFallback, hasDedicatedSkill: false }
        }
      }
    }
  } catch (err) {
    console.warn('Failed to resolve AI skills:', err)
  }
  return {
    primary: ['程序检查', 'coding-standard', 'os-leakage-test-writing'],
    hasDedicatedSkill: false,
  }
}

async function dshRpc(method: string, args: Record<string, any>): Promise<any> {
  const token = localStorage.getItem('access_token') || ''
  const rpcId = `pgs-ai-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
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

function buildProgramCheckPrompt(skills: string[], hasDedicatedSkill: boolean): { prompt: string; shortSummary: string } {
  const skillListText = skills.map(s => `\`${s}\``).join('、')
  const bundleUrl = `http://backend:8000/api/ai-db/pgs-bundle/${props.uploadId}`
  const lines: string[] = []

  if (hasDedicatedSkill) {
    lines.push(`请立即调用 ${skillListText} 技能，对当前 ATE 测试程序进行全面深度的程序检测与风险排查，找出可能存在的程序问题，并输出结构化的检查报告（同时调用 \`present\` 工具交付可下载的 Markdown 报告文件）。`)
  } else {
    lines.push(`请优先检查并调用程序检查技能（若当前环境未安装名为「程序检查」的技能，请调用 ${skillListText} 技能），对当前 ATE 测试程序进行全面深度的检测分析，找出可能存在的程序问题，并输出结构化的检查报告（同时调用 \`present\` 工具交付可下载的 Markdown 报告文件）。`)
  }

  lines.push('')
  lines.push('### 1. 待检查 PGS 程序基础信息')
  lines.push(`- **ATE 数据库 \`pgs_uploads.id\`**: \`${props.uploadId}\``)
  lines.push(`- **产品名称**: \`${props.productName || '-'}\``)
  lines.push(`- **程序版本**: \`${props.programVersion || '-'}\``)
  lines.push(`- **上传文件名**: \`${props.filename || '-'}\``)
  if (props.pgsVersion != null) {
    lines.push(`- **PGS 格式版本**: \`v${props.pgsVersion}\``)
  }
  lines.push(`- **Param 测试项数量**: \`${props.paramsCount}\``)
  lines.push(`- **Summary Bin 数量**: \`${props.summaryCount}\``)
  if (props.hasQaData) {
    lines.push(`- **含 QA 重测数据**: 是（其中 QA Limit 严于 FT 告警项: \`${props.qaAlertCount}\` 个）`)
    if (props.qaAlertSample && props.qaAlertSample.length > 0) {
      lines.push(`- **QA 严于 FT 示例项**: ${props.qaAlertSample.slice(0, 10).map(x => `\`${x}\``).join('、')}`)
    }
  }

  lines.push('')
  lines.push('### 2. 获取完整程序数据包（Param + Summary + `source/test.cpp` + Datasheet 规格）')
  lines.push(`请使用 Python 或 curl 直接请求后端内网接口获取该程序的完整 JSON 数据包，并落地到工作目录进行分析（切勿凭空猜测程序内容）：`)
  lines.push('```bash')
  lines.push(`python3 -c "import urllib.request, json; d=json.loads(urllib.request.urlopen('${bundleUrl}', timeout=30).read().decode()); open('pgs_bundle_${props.uploadId}.json','w',encoding='utf-8').write(json.dumps(d,ensure_ascii=False,indent=2)); open('test_${props.uploadId}.cpp','w',encoding='utf-8').write(d.get('cpp_content') or ''); print('params:', d.get('params_count'), 'summary:', d.get('summary_count'), 'has_cpp:', d.get('has_cpp'), 'cpp_error:', d.get('cpp_error'), 'has_ds:', bool(d.get('datasheet')))"`)
  lines.push('```')

  lines.push('')
  lines.push('### 3. 检查维度与报告要求')
  lines.push('请结合所调用技能的规范，尽量通过 Python 脚本对 `params`、`summary`、`test.cpp`（若有）及 `datasheet`（若有）做逐项扫描与交叉核对，重点关注：')
  lines.push('1. **Param 参数表检查**：Min/Max 倒置或异常量级、单位错误/不一致、缺失 Limit、重复 Param/Symbol、SWBin/HWBin 分配冲突或异常、QA Limit 严于 FT 或 QA Bin 异常等。')
  lines.push('2. **Summary Bin 定义检查**：Pass/Fail Bin 映射是否合理、Bin 名称与 Param 引用是否一致、是否存在未定义或未使用的异常 Bin。')
  lines.push('3. **C++ 源码（`source/test.cpp`）深度检查**（若 `has_cpp=True`）：')
  lines.push('   - 函数/参数名与 Param 表顺序及名称一致性、Log/Datalog 调用是否漏项或错位；')
  lines.push('   - 继电器（CBIT）切换与去抖延时、电源上下电顺序、异常退出或测试结束后是否安全归零/断开；')
  lines.push('   - OS / Leakage 测试规范（强制电流/电压钳位、量程设置、多 Site 并发与站点绑定）；')
  lines.push('   - C++ 常见缺陷（数组越界、未初始化变量、单位换算系数错误、条件分支遗漏、死代码或硬编码风险）。')
  lines.push('4. **Datasheet 规格一致性检查**（若 `datasheet` 非空）：核对 ATE 测试项 Limit 是否覆盖 Datasheet Spec、是否存在过松/过严或遗漏测试项。')
  lines.push('5. **最终输出结构**：')
  lines.push('   - 先给出 **总体结论与风险统计**（严重 🔴 / 警告 🟠 / 建议 🔵 数量）；')
  lines.push('   - 给出 **问题汇总表**（列：级别 | 类别 | 位置/测试项/行号 | 问题描述 | 修改建议）；')
  lines.push('   - 对每项严重和警告问题给出具体证据（参数数值或代码片段）与可落地的修改建议。')

  const shortSummary = `对 ${props.productName} / ${programTitle.value} 执行 AI 程序检查（调用技能：${skills.join(' + ')}，含 Param/Summary/C++/Datasheet 核对）。`
  return { prompt: lines.join('\n'), shortSummary }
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
        streamId: `pgs-follow-${Date.now()}`,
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
            if (target) target.done = true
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
            msg.error = reason.error?.message || 'AI 程序检查过程中发生错误'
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
    console.warn('DSH follow WebSocket error (PGS AI check)')
  }
}

async function startNewCheck() {
  if (isRunning.value) return
  isRunning.value = true
  userScrolledUp.value = false
  messages.value = []

  const workspace = await ensureChipAgentSession().catch(() => '/app/workspace')
  loadActiveModel(true)
  const { primary, hasDedicatedSkill } = await resolveProgramCheckSkills()
  activeSkillBadges.value = primary

  const { prompt, shortSummary } = buildProgramCheckPrompt(primary, hasDedicatedSkill)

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
    const created = await dshRpc('session/create', {
      request: { cwd: workspace },
    })
    const sid = created?.sessionId
    if (!sid) {
      throw new Error('未能创建 AI 检查会话')
    }
    activeSessionId.value = sid

    attachSessionFollowStream(sid, assistantMsgId)

    await dshRpc('session/prompt', {
      request: {
        requestId: `pgs-check-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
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
        requestId: `pgs-follow-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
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
  if (!activeSessionId.value) {
    isRunning.value = false
    return
  }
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
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = getBasename(file.path) || `${programTitle.value}_AI_Check.md`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  } catch {
    downloadMarkdownBlob()
  }
}

function downloadMarkdownBlob() {
  const md =
    latestResult.value?.content_markdown ||
    [...messages.value].reverse().find(m => m.role === 'assistant' && m.text.trim())?.text ||
    ''
  if (!md) return
  const safeName = (programTitle.value || targetKey.value)
    .replace(/[\\/:*?"<>|\s]+/g, '_')
    .slice(0, 60)
  const blob = new Blob(['\ufeff' + md], { type: 'text/markdown;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${safeName}_AI程序检查报告.md`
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
    bash: '执行检查脚本',
    read: '读取程序文件',
    write: '生成检查报告文件',
    present: '交付可下载报告',
    mcp__chipagent__run_python: '运行 Python 检测脚本',
    mcp__chipagent__query_database_sql: '查询 ATE 数据库 (SQL)',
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

    if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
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

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.*)$/)
    if (headingMatch) {
      flushList()
      const lvl = headingMatch[1].length
      html.push(`<h${lvl} class="md-h${lvl}">${formatInlineMarkdown(headingMatch[2])}</h${lvl}>`)
      continue
    }

    if (/^[-*_]{3,}$/.test(trimmed)) {
      flushList()
      html.push('<hr class="md-hr" />')
      continue
    }

    const listMatch = trimmed.match(/^[-*•]\s+(.*)$/) || trimmed.match(/^\d+\.\s+(.*)$/)
    if (listMatch) {
      if (!inList) {
        html.push('<ul class="md-ul">')
        inList = true
      }
      html.push(`<li>${formatInlineMarkdown(listMatch[1])}</li>`)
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
  return html.join('')
}

defineExpose({
  openOrTriggerCheck,
  handleReanalyze,
  loadSavedResult,
  closePanel,
  latestResult,
  isRunning,
})
</script>

<style scoped>
.ai-pgs-panel {
  position: fixed;
  right: 18px;
  bottom: 18px;
  width: min(820px, calc(100vw - 36px));
  height: min(74vh, 720px);
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  box-shadow: 0 18px 48px rgba(15, 23, 42, 0.22);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  z-index: 2600;
  transition: width 0.2s ease, height 0.2s ease;
}

.ai-pgs-panel.expanded {
  right: 16px;
  bottom: 16px;
  width: calc(100vw - 32px);
  height: calc(100vh - 32px);
}

.ai-panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  background: linear-gradient(135deg, #1e293b 0%, #312e81 100%);
  color: #f8fafc;
  flex-shrink: 0;
}

.ai-header-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  overflow: hidden;
}

.ai-badge-icon { font-size: 17px; }
.ai-panel-title { font-size: 14px; font-weight: 700; white-space: nowrap; }
.ai-panel-subtitle {
  font-size: 12px;
  color: #cbd5e1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-model-tag {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 12px;
  background: rgba(148, 163, 184, 0.22);
  color: #e2e8f0;
  border: 1px solid rgba(148, 163, 184, 0.4);
  white-space: nowrap;
}

.ai-status-running {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(56, 189, 248, 0.2);
  color: #bae6fd;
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
  background: #38bdf8;
  animation: aiPulse 1.2s infinite ease-in-out;
}
@keyframes aiPulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.4; transform: scale(0.75); }
}

.ai-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.ai-hdr-btn {
  border: none;
  border-radius: 6px;
  padding: 4px 9px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  color: #fff;
  background: rgba(255, 255, 255, 0.14);
  transition: background 0.15s;
}
.ai-hdr-btn:hover { background: rgba(255, 255, 255, 0.25); }
.ai-hdr-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.ai-hdr-btn-download { background: #0284c7; }
.ai-hdr-btn-download:hover { background: #0369a1; }
.ai-hdr-btn-stop { background: #dc2626; }
.ai-hdr-btn-stop:hover { background: #b91c1c; }
.ai-hdr-btn-icon { padding: 4px 8px; }
.ai-hdr-btn-close:hover { background: #ef4444; }

/* Report Mode */
.ai-result-container,
.ai-chat-container {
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
  flex-shrink: 0;
}

.ai-meta-left {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.ai-meta-skill {
  background: #ede9fe;
  color: #5b21b6;
  padding: 1px 8px;
  border-radius: 999px;
  font-weight: 600;
  font-size: 11px;
}
.ai-meta-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.ai-result-scroll,
.ai-chat-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 14px 16px;
  min-height: 0;
}

.ai-result-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 14px;
  background: #ffffff;
  border-top: 1px solid #e2e8f0;
  flex-shrink: 0;
}

.ai-footer-tip {
  font-size: 12px;
  color: #64748b;
}

.ai-footer-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.ai-reanalyze-small-btn {
  padding: 4px 10px;
  font-size: 12px;
  font-weight: 600;
  color: #4f46e5;
  background: #eef2ff;
  border: 1px solid #c7d2fe;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s;
}
.ai-reanalyze-small-btn:hover:not(:disabled) {
  background: #4f46e5;
  color: #ffffff;
  border-color: #4f46e5;
}
.ai-reanalyze-small-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ai-download-small-btn {
  padding: 4px 10px;
  font-size: 12px;
  font-weight: 600;
  color: #ffffff;
  background: #0284c7;
  border: 1px solid #0284c7;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
}
.ai-download-small-btn:hover { background: #0369a1; }

/* Chat Mode */
.ai-context-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 12px;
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
.ai-ctx-label { color: #64748b; font-weight: 600; }
.ai-ctx-val { color: #1e293b; font-weight: 500; }
.ai-skill-pill {
  background: #ede9fe;
  color: #5b21b6;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.ai-msg-item { margin-bottom: 12px; }
.ai-user-bubble {
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  padding: 9px 12px;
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
  text-decoration: underline;
}
.ai-user-pre {
  margin: 6px 0 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: Consolas, Monaco, monospace;
  font-size: 11px;
  max-height: 220px;
  overflow-y: auto;
}

.ai-assistant-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px 14px;
}

.ai-reasoning-box,
.ai-tools-box {
  margin-bottom: 8px;
  padding: 6px 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
}
.ai-collapse-btn {
  border: none;
  background: transparent;
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  cursor: pointer;
  padding: 0;
}
.ai-reasoning-pre {
  margin: 6px 0 0;
  white-space: pre-wrap;
  font-size: 11px;
  color: #64748b;
  max-height: 160px;
  overflow-y: auto;
}

.ai-tools-list {
  margin-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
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
.ai-tool-dot.running { background: #f59e0b; animation: aiPulse 1s infinite; }
.ai-tool-dot.done { background: #16a34a; }
.ai-tool-name { font-weight: 600; white-space: nowrap; }
.ai-tool-args {
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-thinking-placeholder {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #475569;
  font-size: 13px;
  padding: 8px 0;
}
.ai-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid #cbd5e1;
  border-top-color: #4f46e5;
  border-radius: 50%;
  animation: aiSpin 0.8s linear infinite;
}
@keyframes aiSpin { to { transform: rotate(360deg); } }

.ai-deliverables-bar {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed #cbd5e1;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
}
.ai-deliv-label { color: #475569; font-weight: 600; }
.ai-deliverable-chip {
  padding: 3px 9px;
  font-size: 11px;
  border-radius: 999px;
  border: 1px solid #bae6fd;
  background: #e0f2fe;
  color: #0369a1;
  cursor: pointer;
  font-weight: 600;
}
.ai-deliverable-chip:hover { background: #bae6fd; }

.ai-error-box {
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 12px;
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
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
  outline: none;
}
.ai-chat-input:focus { border-color: #4f46e5; }
.ai-send-btn {
  padding: 6px 14px;
  border: none;
  border-radius: 6px;
  background: #4f46e5;
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.ai-send-btn:disabled { opacity: 0.5; cursor: not-allowed; }

/* Markdown Styles */
.ai-markdown-body {
  font-size: 13px;
  line-height: 1.65;
  color: #1e293b;
  word-break: break-word;
}
.ai-markdown-body :deep(.md-h1) { font-size: 17px; font-weight: 700; margin: 12px 0 6px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }
.ai-markdown-body :deep(.md-h2) { font-size: 15px; font-weight: 700; margin: 12px 0 6px; color: #1e3a8a; }
.ai-markdown-body :deep(.md-h3) { font-size: 14px; font-weight: 700; margin: 10px 0 4px; color: #334155; }
.ai-markdown-body :deep(.md-h4) { font-size: 13px; font-weight: 700; margin: 8px 0 4px; color: #475569; }
.ai-markdown-body :deep(.md-p) { margin: 5px 0; }
.ai-markdown-body :deep(.md-ul) { margin: 4px 0 8px 18px; padding: 0; }
.ai-markdown-body :deep(.md-ul li) { margin: 2px 0; }
.ai-markdown-body :deep(.md-inline-code) {
  background: #f1f5f9;
  color: #be185d;
  padding: 1px 5px;
  border-radius: 4px;
  font-family: Consolas, Monaco, monospace;
  font-size: 12px;
}
.ai-markdown-body :deep(.md-code-block) {
  background: #0f172a;
  color: #e2e8f0;
  padding: 10px 12px;
  border-radius: 6px;
  overflow-x: auto;
  font-size: 12px;
  line-height: 1.5;
  margin: 8px 0;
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
  padding: 5px 8px;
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
