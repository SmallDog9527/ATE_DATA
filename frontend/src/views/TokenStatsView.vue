<template>
  <div class="token-stats-page">
    <!-- Admin permission guard -->
    <div v-if="!authStore.isAdmin" class="no-perm-box">
      <div class="no-perm-icon">🔒</div>
      <h2>仅管理员可访问 TOken统计</h2>
      <p>该页面包含全平台所有用户的 AI 助手 Token 用量统计及历史会话查询，仅限 Admin 权限查看。</p>
      <router-link to="/" class="btn-primary" style="text-decoration:none; margin-top:12px;">返回首页</router-link>
    </div>

    <template v-else>
      <!-- Top Header & Tab Bar -->
      <div class="ts-header">
        <div class="ts-title-group">
          <div class="ts-title-row">
            <span class="ts-logo">📊</span>
            <h1 class="ts-title">AI 助手 TOken统计与历史会话查询</h1>
            <span class="ts-pill">全用户 · 全模型</span>
          </div>
          <div class="ts-subtitle">
            实时扫描 ChipAgent 全部模型会话日志（含 Antigravity、GLM 等所有已接入模型）
            <span v-if="overview"> · 已扫描 {{ overview.scanned_files }} 个会话文件 · 更新于 {{ fmtTime(overview.generated_at) }}</span>
          </div>
        </div>

        <div class="ts-tab-bar">
          <button
            :class="['ts-tab-btn', { active: activeTab === 'stats' }]"
            @click="activeTab = 'stats'"
          >
            📊 Token 统计看板
          </button>
          <button
            :class="['ts-tab-btn', { active: activeTab === 'conv' }]"
            @click="switchToConvTab()"
          >
            💬 历史会话查询
            <span v-if="overview?.summary" class="tab-count">{{ overview.summary.total_sessions_scanned }}</span>
          </button>
        </div>
      </div>

      <!-- ══════════════════════════════════════════════════ -->
      <!-- Tab 1: Token 统计看板                               -->
      <!-- ══════════════════════════════════════════════════ -->
      <div v-show="activeTab === 'stats'" class="ts-body">
        <!-- Filter toolbar -->
        <div class="ts-toolbar card">
          <div class="toolbar-left">
            <span class="tb-label">统计维度:</span>
            <div class="gran-group">
              <button
                v-for="g in GRANULARITY_OPTS"
                :key="g.value"
                :class="['gran-btn', { active: granularity === g.value }]"
                @click="setGranularity(g.value)"
              >
                {{ g.label }}
              </button>
            </div>

            <span class="tb-label" style="margin-left:10px;">用户:</span>
            <select v-model="selectedUser" class="tb-select" @change="loadOverview">
              <option value="all">全部用户</option>
              <option v-for="u in filterUsers" :key="u.user_key" :value="u.user_key">
                {{ u.username }}{{ u.role ? ` (${u.role})` : '' }}
              </option>
            </select>

            <span class="tb-label" style="margin-left:6px;">供应商:</span>
            <select v-model="selectedProvider" class="tb-select" @change="loadOverview">
              <option value="all">全部供应商</option>
              <option v-for="p in filterProviders" :key="p" :value="p">{{ p }}</option>
            </select>

            <span class="tb-label" style="margin-left:6px;">模型:</span>
            <select v-model="selectedModel" class="tb-select" @change="loadOverview">
              <option value="all">全部模型</option>
              <option v-for="m in filterModels" :key="m" :value="m">{{ m }}</option>
            </select>

            <span class="tb-label" style="margin-left:6px;">范围:</span>
            <select v-model="selectedRange" class="tb-select" @change="onRangeChange">
              <option value="all">全部时间</option>
              <option value="1">最近 24 小时</option>
              <option value="7">最近 7 天</option>
              <option value="30">最近 30 天</option>
            </select>

            <button
              v-if="hasActiveFilter"
              class="btn-ghost"
              @click="resetStatsFilters"
              title="清除用户/供应商/模型筛选"
            >
              ✕ 重置筛选
            </button>
          </div>

          <div class="toolbar-right">
            <div class="export-group">
              <select v-model="exportType" class="tb-select" style="width:auto;">
                <option value="buckets">导出时段 CSV</option>
                <option value="users">导出用户 CSV</option>
                <option value="models">导出模型 CSV</option>
              </select>
              <button class="btn-outline" @click="exportCsv" :disabled="exporting">
                {{ exporting ? '导出中...' : '⬇ 导出' }}
              </button>
            </div>
            <button class="btn-primary" @click="refreshAll" :disabled="loadingOverview">
              {{ loadingOverview ? '刷新中...' : '🔄 刷新数据' }}
            </button>
          </div>
        </div>

        <div v-if="overviewError" class="ts-error-banner">❌ {{ overviewError }}</div>

        <!-- 6 Summary KPI Cards -->
        <div class="kpi-grid">
          <div class="kpi-card">
            <div class="kpi-title">会话 / 调用步数</div>
            <div class="kpi-value dark">
              {{ summary.conversations }} <span class="kpi-sep">/</span> {{ fmtNum(summary.steps) }}
            </div>
            <div class="kpi-sub">活跃用户 {{ summary.active_users }} 人 · 涉及 {{ summary.active_models }} 个模型</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-title">新增输入 (Input)</div>
            <div class="kpi-value blue">{{ fmtCompact(summary.input_tokens) }}</div>
            <div class="kpi-sub">{{ fmtNum(summary.input_tokens) }} tokens</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-title">缓存命中 (Cache Read)</div>
            <div class="kpi-value slate">{{ fmtCompact(summary.cache_read_tokens) }}</div>
            <div class="kpi-sub">{{ fmtNum(summary.cache_read_tokens) }} ({{ summary.cache_hit_rate.toFixed(1) }}%)</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-title">输出 (Output)</div>
            <div class="kpi-value green">{{ fmtCompact(summary.output_tokens) }}</div>
            <div class="kpi-sub">{{ fmtNum(summary.output_tokens) }} tokens</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-title">非缓存合计 (In+Out)</div>
            <div class="kpi-value amber">{{ fmtCompact(summary.non_cache_total) }}</div>
            <div class="kpi-sub">{{ fmtNum(summary.non_cache_total) }} tokens</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-title">全量合计 (含 Cache)</div>
            <div class="kpi-value dark">{{ fmtCompact(summary.grand_total) }}</div>
            <div class="kpi-sub">{{ fmtNum(summary.grand_total) }} tokens</div>
          </div>
        </div>

        <!-- Stacked Bar Trend Chart -->
        <div class="card chart-card">
          <div class="section-hdr">
            <div class="section-title">📈 Token 用量趋势图 <span class="hint">（悬停柱条查看详细构成）</span></div>
            <label class="checkbox-label">
              <input type="checkbox" v-model="chartIncludeCache" />
              <span>柱状图包含缓存命中 (Cache Read)</span>
            </label>
          </div>
          <div class="chart-wrap">
            <v-chart
              v-if="chartBuckets.length > 0"
              class="echarts-box"
              :option="chartOption"
              autoresize
            />
            <div v-else class="empty-placeholder">当前筛选条件下暂无 Token 记录</div>
          </div>
        </div>

        <!-- Two-Column Breakdown: By User & By Model (All Models) -->
        <div class="breakdown-grid">
          <!-- User Ranking Table -->
          <div class="card panel-card">
            <div class="section-hdr">
              <div class="section-title">👥 用户 Token 用量排行 <span class="hint">（点击用户行可一键筛选）</span></div>
              <span class="count-badge">{{ userBreakdown.length }} 人</span>
            </div>
            <div class="table-scroll">
              <table class="ts-table">
                <thead>
                  <tr>
                    <th>用户</th>
                    <th class="num">会话</th>
                    <th class="num">步数</th>
                    <th class="num">新增输入</th>
                    <th class="num">缓存命中</th>
                    <th class="num">输出</th>
                    <th class="num">非缓存合计</th>
                    <th class="num">占比</th>
                    <th>使用模型</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="u in userBreakdown"
                    :key="u.user_key"
                    :class="['clickable', { selected: selectedUser === u.user_key }]"
                    @click="toggleFilterUser(u.user_key)"
                  >
                    <td>
                      <div class="cell-primary">{{ u.username }}</div>
                      <div class="cell-sub">{{ u.email || u.user_key }}</div>
                    </td>
                    <td class="num">{{ u.conversations }}</td>
                    <td class="num">{{ fmtNum(u.steps) }}</td>
                    <td class="num blue">{{ fmtNum(u.input_tokens) }}</td>
                    <td class="num muted">{{ fmtCompact(u.cache_read_tokens) }} ({{ u.cache_hit_rate.toFixed(0) }}%)</td>
                    <td class="num green">{{ fmtNum(u.output_tokens) }}</td>
                    <td class="num bold amber">{{ fmtNum(u.non_cache_total) }}</td>
                    <td class="num">{{ u.share_pct.toFixed(1) }}%</td>
                    <td>
                      <div class="tag-list">
                        <span v-for="m in u.models" :key="m" class="mini-tag">{{ m }}</span>
                      </div>
                    </td>
                  </tr>
                  <tr v-if="!userBreakdown.length">
                    <td colspan="9" class="empty-cell">暂无用户用量数据</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- Model Ranking Table (ALL providers & models) -->
          <div class="card panel-card">
            <div class="section-hdr">
              <div class="section-title">🤖 全部模型 Token 用量排行 <span class="hint">（点击模型行可一键筛选）</span></div>
              <span class="count-badge">{{ modelBreakdown.length }} 个模型</span>
            </div>
            <div class="table-scroll">
              <table class="ts-table">
                <thead>
                  <tr>
                    <th>模型 / 供应商</th>
                    <th class="num">用户</th>
                    <th class="num">会话</th>
                    <th class="num">步数</th>
                    <th class="num">新增输入</th>
                    <th class="num">缓存命中</th>
                    <th class="num">输出</th>
                    <th class="num">非缓存合计</th>
                    <th class="num">占比</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="m in modelBreakdown"
                    :key="`${m.provider}::${m.model}`"
                    :class="['clickable', { selected: selectedModel === m.model && (selectedProvider === 'all' || selectedProvider === m.provider) }]"
                    @click="toggleFilterModel(m.provider, m.model)"
                  >
                    <td>
                      <div class="cell-primary">{{ m.model }}</div>
                      <div class="cell-sub">{{ m.provider }}</div>
                    </td>
                    <td class="num">{{ m.users }}</td>
                    <td class="num">{{ m.conversations }}</td>
                    <td class="num">{{ fmtNum(m.steps) }}</td>
                    <td class="num blue">{{ fmtNum(m.input_tokens) }}</td>
                    <td class="num muted">{{ fmtCompact(m.cache_read_tokens) }} ({{ m.cache_hit_rate.toFixed(0) }}%)</td>
                    <td class="num green">{{ fmtNum(m.output_tokens) }}</td>
                    <td class="num bold amber">{{ fmtNum(m.non_cache_total) }}</td>
                    <td class="num">{{ m.share_pct.toFixed(1) }}%</td>
                  </tr>
                  <tr v-if="!modelBreakdown.length">
                    <td colspan="9" class="empty-cell">暂无模型用量数据</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- Time Bucket Table + Drill-down Conversations -->
        <div class="card panel-card">
          <div class="section-hdr">
            <div class="section-title">📅 时段汇总明细 <span class="hint">（点击表头排序，点击时段行可在下方展开该时段会话）</span></div>
            <span class="count-badge">{{ sortedBuckets.length }} 个时段</span>
          </div>
          <div class="table-scroll" style="max-height:260px;">
            <table class="ts-table">
              <thead>
                <tr>
                  <th class="sortable" @click="sortBuckets('bucket_key')">时间段 {{ sortArrow('bucket_key') }}</th>
                  <th class="num sortable" @click="sortBuckets('conversations')">会话数 {{ sortArrow('conversations') }}</th>
                  <th class="num sortable" @click="sortBuckets('steps')">步数 {{ sortArrow('steps') }}</th>
                  <th class="num sortable" @click="sortBuckets('input_tokens')">新增输入 {{ sortArrow('input_tokens') }}</th>
                  <th class="num sortable" @click="sortBuckets('cache_read_tokens')">缓存命中 {{ sortArrow('cache_read_tokens') }}</th>
                  <th class="num sortable" @click="sortBuckets('cache_hit_rate')">命中率 {{ sortArrow('cache_hit_rate') }}</th>
                  <th class="num sortable" @click="sortBuckets('output_tokens')">输出 {{ sortArrow('output_tokens') }}</th>
                  <th class="num sortable" @click="sortBuckets('non_cache_total')">非缓存合计 {{ sortArrow('non_cache_total') }}</th>
                  <th class="num sortable" @click="sortBuckets('grand_total')">全量合计 {{ sortArrow('grand_total') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="b in sortedBuckets"
                  :key="b.bucket_key"
                  :class="['clickable', { selected: selectedBucketKey === b.bucket_key }]"
                  @click="selectedBucketKey = b.bucket_key"
                >
                  <td class="mono">{{ b.bucket_label }}</td>
                  <td class="num">{{ b.conversations }}</td>
                  <td class="num">{{ fmtNum(b.steps) }}</td>
                  <td class="num blue">{{ fmtNum(b.input_tokens) }}</td>
                  <td class="num muted">{{ fmtNum(b.cache_read_tokens) }}</td>
                  <td class="num">{{ b.cache_hit_rate.toFixed(1) }}%</td>
                  <td class="num green">{{ fmtNum(b.output_tokens) }}</td>
                  <td class="num bold amber">{{ fmtNum(b.non_cache_total) }}</td>
                  <td class="num bold">{{ fmtNum(b.grand_total) }}</td>
                </tr>
                <tr v-if="!sortedBuckets.length">
                  <td colspan="9" class="empty-cell">暂无时段数据</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- Selected Bucket Drill-Down Conversations -->
        <div class="card panel-card">
          <div class="section-hdr">
            <div class="section-title">
              🔎 当前选中时段内的会话明细
              <span v-if="selectedBucket" class="bucket-tag">{{ selectedBucket.bucket_label }}</span>
              <span class="hint">（点击会话行直接跳转至「历史会话查询」查看全文）</span>
            </div>
            <span class="count-badge">{{ selectedBucketConvs.length }} 个会话</span>
          </div>
          <div class="table-scroll" style="max-height:240px;">
            <table class="ts-table">
              <thead>
                <tr>
                  <th>对话标题</th>
                  <th>用户</th>
                  <th>模型</th>
                  <th class="num">步数</th>
                  <th class="num">新增输入</th>
                  <th class="num">缓存命中</th>
                  <th class="num">输出</th>
                  <th class="num">非缓存合计</th>
                  <th class="num">全量合计</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="c in selectedBucketConvs"
                  :key="c.session_id"
                  class="clickable"
                  @click="openSessionInHistory(c.session_id)"
                >
                  <td class="title-cell">{{ c.title }}</td>
                  <td><span class="user-chip">{{ c.username }}</span></td>
                  <td>
                    <div class="tag-list">
                      <span v-for="m in c.models" :key="m" class="mini-tag">{{ m }}</span>
                    </div>
                  </td>
                  <td class="num">{{ c.steps }}</td>
                  <td class="num blue">{{ fmtNum(c.input_tokens) }}</td>
                  <td class="num muted">{{ fmtNum(c.cache_read_tokens) }}</td>
                  <td class="num green">{{ fmtNum(c.output_tokens) }}</td>
                  <td class="num bold amber">{{ fmtNum(c.non_cache_total) }}</td>
                  <td class="num bold">{{ fmtNum(c.grand_total) }}</td>
                </tr>
                <tr v-if="!selectedBucketConvs.length">
                  <td colspan="9" class="empty-cell">请点击上方时段行查看对应会话明细</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <!-- ══════════════════════════════════════════════════ -->
      <!-- Tab 2: 历史会话查询                                 -->
      <!-- ══════════════════════════════════════════════════ -->
      <div v-show="activeTab === 'conv'" class="conv-layout">
        <!-- Left Pane: Session List -->
        <div class="conv-sidebar card">
          <div class="conv-search-row">
            <input
              v-model="convSearch"
              type="text"
              class="tb-input"
              placeholder="搜索标题 / 用户名 / 模型 / 会话ID..."
              @input="debouncedLoadConvs"
            />
            <button class="btn-outline" @click="loadConversations" :disabled="loadingConvs" title="刷新会话列表">🔄</button>
          </div>

          <div class="conv-filters">
            <select v-model="convUser" class="tb-select" @change="loadConversations">
              <option value="all">全部用户</option>
              <option v-for="u in filterUsers" :key="u.user_key" :value="u.user_key">{{ u.username }}</option>
            </select>
            <select v-model="convModel" class="tb-select" @change="loadConversations">
              <option value="all">全部模型</option>
              <option v-for="m in filterModels" :key="m" :value="m">{{ m }}</option>
            </select>
            <select v-model="convSort" class="tb-select" @change="loadConversations">
              <option value="time_desc">最新优先 ↓</option>
              <option value="time_asc">最早优先 ↑</option>
              <option value="tokens_desc">非缓存 Token ↓</option>
              <option value="grand_desc">全量 Token ↓</option>
            </select>
          </div>

          <div class="conv-filter-sub">
            <label class="checkbox-label">
              <input type="checkbox" v-model="convOnlyTokens" @change="loadConversations" />
              <span>仅显示有 Token 记录</span>
            </label>
            <span class="conv-total">共 {{ convItems.length }} 个会话</span>
          </div>

          <div class="conv-list">
            <div v-if="loadingConvs" class="empty-placeholder">加载会话列表中...</div>
            <div v-else-if="!convItems.length" class="empty-placeholder">暂无匹配的历史会话</div>
            <div
              v-for="item in convItems"
              :key="item.session_id"
              :class="['conv-item', { active: selectedSessionId === item.session_id }]"
              @click="selectSession(item.session_id)"
            >
              <div class="conv-item-top">
                <span class="user-chip">{{ item.username }}</span>
                <span class="conv-time">{{ fmtShortTime(item.last_active_at) }}</span>
              </div>
              <div class="conv-item-title">{{ item.title }}</div>
              <div class="conv-item-bottom">
                <div class="tag-list">
                  <span v-for="m in item.models" :key="m" class="mini-tag">{{ m }}</span>
                  <span v-if="!item.models.length" class="mini-tag muted">无模型调用</span>
                </div>
                <span class="conv-tok-badge" :title="`全量: ${fmtNum(item.grand_total)}`">
                  {{ fmtCompact(item.non_cache_total) }}
                </span>
              </div>
            </div>
          </div>
        </div>

        <!-- Right Pane: Full Conversation Transcript -->
        <div class="conv-detail card">
          <div v-if="!selectedSessionId" class="empty-placeholder" style="height:100%;">
            请在左侧选择一个历史会话查看完整请求与回复
          </div>
          <div v-else-if="loadingDetail" class="empty-placeholder" style="height:100%;">
            正在加载会话记录...
          </div>
          <template v-else-if="sessionDetail">
            <!-- Session Header Card -->
            <div class="detail-header">
              <div class="detail-hdr-top">
                <h2 class="detail-title">{{ sessionDetail.session.title }}</h2>
                <button class="btn-outline" @click="copySessionId">
                  {{ copiedId ? '✅ 已复制 ID' : '📋 复制会话 ID' }}
                </button>
              </div>
              <div class="detail-meta-row">
                <span class="user-chip">{{ sessionDetail.session.username }}</span>
                <span v-if="sessionDetail.session.email" class="meta-item">{{ sessionDetail.session.email }}</span>
                <span class="meta-item">创建: {{ fmtTime(sessionDetail.session.created_at) }}</span>
                <span class="meta-item">最后活跃: {{ fmtTime(sessionDetail.session.last_active_at) }}</span>
                <span class="meta-item">步数: {{ sessionDetail.session.step_count }}</span>
              </div>
              <div class="detail-token-bar">
                <span>模型:
                  <strong v-for="m in sessionDetail.session.models" :key="m" class="mini-tag" style="margin-left:4px;">{{ m }}</strong>
                  <span v-if="!sessionDetail.session.models.length">—</span>
                </span>
                <span class="tok-stat blue">输入: {{ fmtNum(sessionDetail.session.input_tokens) }}</span>
                <span class="tok-stat muted">缓存: {{ fmtNum(sessionDetail.session.cache_read_tokens) }} ({{ sessionDetail.session.cache_hit_rate.toFixed(1) }}%)</span>
                <span class="tok-stat green">输出: {{ fmtNum(sessionDetail.session.output_tokens) }}</span>
                <span class="tok-stat amber">非缓存合计: {{ fmtNum(sessionDetail.session.non_cache_total) }}</span>
                <span class="tok-stat dark">全量: {{ fmtNum(sessionDetail.session.grand_total) }}</span>
              </div>
              <div class="detail-toggles">
                <label class="checkbox-label">
                  <input type="checkbox" v-model="showThinking" />
                  <span>显示思考过程 (Reasoning)</span>
                </label>
                <label class="checkbox-label">
                  <input type="checkbox" v-model="showTools" />
                  <span>显示工具调用与返回 (Tool Calls)</span>
                </label>
              </div>
            </div>

            <!-- Transcript Messages -->
            <div class="transcript-scroll">
              <div v-if="!visibleEvents.length" class="empty-placeholder">该会话暂无可展示的对话消息</div>
              <template v-for="(ev, idx) in visibleEvents" :key="`${ev.seq}-${idx}`">
                <!-- User message -->
                <div v-if="ev.role === 'user'" class="msg-block msg-user">
                  <div class="msg-hdr">
                    <span class="role-badge user">👤 {{ sessionDetail.session.username }}</span>
                    <span class="msg-time">{{ fmtTime(ev.timestamp) }}</span>
                  </div>
                  <pre class="msg-text">{{ ev.content }}</pre>
                </div>

                <!-- Assistant message -->
                <div v-else-if="ev.role === 'assistant'" class="msg-block msg-assistant">
                  <div class="msg-hdr">
                    <div class="msg-hdr-left">
                      <span class="role-badge assistant">🤖 ChipAgent</span>
                      <span class="mini-tag">{{ ev.provider }} / {{ ev.model }}</span>
                      <span class="msg-time">{{ fmtTime(ev.timestamp) }}</span>
                    </div>
                    <div class="step-tok-pills">
                      <span class="step-pill blue">In {{ fmtNum(ev.input_tokens) }}</span>
                      <span v-if="ev.cache_read_tokens > 0" class="step-pill slate">Cache {{ fmtNum(ev.cache_read_tokens) }}</span>
                      <span class="step-pill green">Out {{ fmtNum(ev.output_tokens) }}</span>
                    </div>
                  </div>

                  <div v-if="showThinking && ev.thinking" class="thinking-box">
                    <div class="thinking-label">💭 思考过程 (Reasoning)</div>
                    <pre class="thinking-text">{{ ev.thinking }}</pre>
                  </div>

                  <pre v-if="ev.content" class="msg-text">{{ ev.content }}</pre>
                  <div v-else-if="!ev.tool_calls?.length" class="empty-step-hint">（该步仅执行工具调用，无正文输出）</div>
                </div>

                <!-- Tool call -->
                <div v-else-if="ev.role === 'tool_call' && showTools" class="msg-block msg-tool">
                  <div class="msg-hdr">
                    <span class="role-badge tool">🔧 Tool Call: {{ ev.tool_name }}</span>
                    <span class="msg-time">{{ fmtTime(ev.timestamp) }}</span>
                  </div>
                  <pre class="tool-code">{{ ev.content }}</pre>
                </div>

                <!-- Tool result -->
                <div v-else-if="ev.role === 'tool_result' && showTools" class="msg-block msg-tool-res">
                  <div class="msg-hdr">
                    <span :class="['role-badge', ev.is_error ? 'err' : 'tool-res']">
                      {{ ev.is_error ? '❌' : '📤' }} Tool Result: {{ ev.tool_name }}
                    </span>
                    <span class="msg-time">{{ fmtTime(ev.timestamp) }}</span>
                  </div>
                  <pre class="tool-code">{{ ev.content }}</pre>
                </div>
              </template>
            </div>
          </template>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import { useAuthStore } from '@/stores/auth'
import api from '@/api/index'

use([CanvasRenderer, BarChart, GridComponent, TooltipComponent, LegendComponent])

const authStore = useAuthStore()

const GRANULARITY_OPTS = [
  { value: 'hour', label: '按小时' },
  { value: 'day', label: '按天' },
  { value: 'week', label: '按周' },
  { value: 'month', label: '按月' },
]

// Active tab
const activeTab = ref<'stats' | 'conv'>('stats')

// Tab 1 state
const granularity = ref('day')
const selectedUser = ref('all')
const selectedProvider = ref('all')
const selectedModel = ref('all')
const selectedRange = ref('all')
const chartIncludeCache = ref(false)
const exportType = ref('buckets')
const exporting = ref(false)

const loadingOverview = ref(false)
const overviewError = ref('')
const overview = ref<any>(null)
const selectedBucketKey = ref('')
const bucketSortCol = ref('bucket_key')
const bucketSortDesc = ref(true)

// Tab 2 state
const convSearch = ref('')
const convUser = ref('all')
const convModel = ref('all')
const convSort = ref('time_desc')
const convOnlyTokens = ref(false)
const loadingConvs = ref(false)
const convItems = ref<any[]>([])
const selectedSessionId = ref('')
const loadingDetail = ref(false)
const sessionDetail = ref<any>(null)
const showThinking = ref(false)
const showTools = ref(false)
const copiedId = ref(false)

let searchTimer: ReturnType<typeof setTimeout> | null = null

const tzOffsetMinutes = -new Date().getTimezoneOffset()

const summary = computed(() => overview.value?.summary || {
  conversations: 0,
  total_sessions_scanned: 0,
  steps: 0,
  active_users: 0,
  active_models: 0,
  input_tokens: 0,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  output_tokens: 0,
  non_cache_total: 0,
  grand_total: 0,
  cache_hit_rate: 0,
})

const filterUsers = computed(() => overview.value?.filters?.users || [])
const filterProviders = computed(() => overview.value?.filters?.providers || [])
const filterModels = computed(() => overview.value?.filters?.models || [])
const userBreakdown = computed(() => overview.value?.user_breakdown || [])
const modelBreakdown = computed(() => overview.value?.model_breakdown || [])
const chartBuckets = computed(() => overview.value?.chart_buckets || [])

const hasActiveFilter = computed(() =>
  selectedUser.value !== 'all' || selectedProvider.value !== 'all' || selectedModel.value !== 'all'
)

const sortedBuckets = computed(() => {
  const list = [...(overview.value?.buckets || [])]
  const col = bucketSortCol.value
  const dir = bucketSortDesc.value ? -1 : 1
  list.sort((a: any, b: any) => {
    const va = a[col]
    const vb = b[col]
    if (typeof va === 'string') return va.localeCompare(vb) * dir
    return ((va || 0) - (vb || 0)) * dir
  })
  return list
})

const selectedBucket = computed(() =>
  (overview.value?.buckets || []).find((b: any) => b.bucket_key === selectedBucketKey.value) || null
)
const selectedBucketConvs = computed(() => selectedBucket.value?.conversation_breakdown || [])

const visibleEvents = computed(() => {
  const evs = sessionDetail.value?.events || []
  return evs.filter((ev: any) => {
    if (ev.role === 'tool_call' || ev.role === 'tool_result') return showTools.value
    if (ev.role === 'assistant') {
      if (!ev.content && !showThinking.value && !showTools.value) return false
    }
    return true
  })
})

function fmtNum(n: number | null | undefined): string {
  return Number(n || 0).toLocaleString('en-US')
}

function fmtCompact(n: number | null | undefined): string {
  const v = Number(n || 0)
  if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(2)}B`
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(2)}M`
  if (v >= 1_000) return `${(v / 1_000).toFixed(1)}K`
  return String(v)
}

function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (x: number) => String(x).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function fmtShortTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (x: number) => String(x).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function formatAxisLabel(key: string, idx: number, axisMode: string): string {
  if (axisMode === '24h') {
    const hh = key.slice(11, 13)
    if (idx === 0 || hh === '00') return `${key.slice(5, 10)}\n${hh}:00`
    return hh
  }
  if (axisMode === '7d') return key.slice(5, 10)
  if (axisMode === '30d') {
    const dd = key.slice(8, 10)
    if (idx === 0 || dd === '01') return key.slice(5, 10).replace('-', '/')
    return dd
  }
  return key.length > 11 ? key.slice(-11) : key
}

const chartOption = computed(() => {
  const buckets = chartBuckets.value
  const axisMode = overview.value?.axis_mode || 'auto'
  const xLabels = buckets.map((b: any, i: number) => formatAxisLabel(b.bucket_key, i, axisMode))
  const series: any[] = [
    {
      name: '新增输入',
      type: 'bar',
      stack: 'tokens',
      barMaxWidth: 36,
      itemStyle: { color: '#2563EB' },
      data: buckets.map((b: any) => b.input_tokens),
    },
    {
      name: '输出',
      type: 'bar',
      stack: 'tokens',
      barMaxWidth: 36,
      itemStyle: { color: '#059669' },
      data: buckets.map((b: any) => b.output_tokens),
    },
  ]
  if (chartIncludeCache.value) {
    series.push({
      name: '缓存命中',
      type: 'bar',
      stack: 'tokens',
      barMaxWidth: 36,
      itemStyle: { color: '#94A3B8' },
      data: buckets.map((b: any) => b.cache_read_tokens),
    })
  }
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: '#0F172A',
      borderColor: '#334155',
      textStyle: { color: '#F8FAFC', fontSize: 12 },
      formatter: (params: any[]) => {
        if (!params || !params.length) return ''
        const idx = params[0].dataIndex
        const b = buckets[idx]
        if (!b) return ''
        return [
          `<div style="font-weight:700;margin-bottom:4px;">${b.bucket_label}</div>`,
          `<div>会话: <b>${b.conversations}</b> &nbsp;|&nbsp; 调用: <b>${fmtNum(b.steps)}</b> 次</div>`,
          `<div style="color:#93C5FD;">新增输入: ${fmtNum(b.input_tokens)}</div>`,
          `<div style="color:#CBD5E1;">缓存命中: ${fmtNum(b.cache_read_tokens)} (${b.cache_hit_rate.toFixed(1)}%)</div>`,
          `<div style="color:#6EE7B7;">输出: ${fmtNum(b.output_tokens)}</div>`,
          `<div style="color:#FCD34D;margin-top:3px;">非缓存合计: <b>${fmtNum(b.non_cache_total)}</b></div>`,
          `<div>全量合计: <b>${fmtNum(b.grand_total)}</b></div>`,
        ].join('')
      },
    },
    legend: {
      top: 0,
      left: 8,
      textStyle: { color: '#334155', fontSize: 12 },
    },
    grid: {
      left: 62,
      right: 20,
      top: 34,
      bottom: axisMode === '24h' ? 42 : 30,
    },
    xAxis: {
      type: 'category',
      data: xLabels,
      axisLine: { lineStyle: { color: '#CBD5E1' } },
      axisLabel: { color: '#475569', fontSize: 11, interval: axisMode === 'auto' ? 'auto' : 0 },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#F1F5F9' } },
      axisLabel: {
        color: '#64748B',
        fontSize: 11,
        formatter: (v: number) => fmtCompact(v),
      },
    },
    series,
  }
})

function buildQueryParams() {
  const params: Record<string, any> = {
    granularity: granularity.value,
    tz_offset_minutes: tzOffsetMinutes,
  }
  if (selectedRange.value !== 'all') params.recent_days = Number(selectedRange.value)
  if (selectedUser.value !== 'all') params.user_key = selectedUser.value
  if (selectedProvider.value !== 'all') params.provider = selectedProvider.value
  if (selectedModel.value !== 'all') params.model = selectedModel.value
  return params
}

async function loadOverview() {
  if (!authStore.isAdmin) return
  loadingOverview.value = true
  overviewError.value = ''
  try {
    const data: any = await api.get('/token-stats/overview', { params: buildQueryParams() })
    overview.value = data
    const buckets = data?.buckets || []
    if (buckets.length && !buckets.some((b: any) => b.bucket_key === selectedBucketKey.value)) {
      selectedBucketKey.value = buckets[0].bucket_key
    } else if (!buckets.length) {
      selectedBucketKey.value = ''
    }
  } catch (e: any) {
    overviewError.value = String(e || '加载 Token 统计失败')
  } finally {
    loadingOverview.value = false
  }
}

function setGranularity(g: string) {
  granularity.value = g
  loadOverview()
}

function onRangeChange() {
  if (selectedRange.value === '1') granularity.value = 'hour'
  else if (selectedRange.value === '7' || selectedRange.value === '30') granularity.value = 'day'
  loadOverview()
}

function toggleFilterUser(uk: string) {
  selectedUser.value = selectedUser.value === uk ? 'all' : uk
  loadOverview()
}

function toggleFilterModel(prov: string, mod: string) {
  if (selectedModel.value === mod && selectedProvider.value === prov) {
    selectedModel.value = 'all'
    selectedProvider.value = 'all'
  } else {
    selectedProvider.value = prov
    selectedModel.value = mod
  }
  loadOverview()
}

function resetStatsFilters() {
  selectedUser.value = 'all'
  selectedProvider.value = 'all'
  selectedModel.value = 'all'
  loadOverview()
}

function sortBuckets(col: string) {
  if (bucketSortCol.value === col) {
    bucketSortDesc.value = !bucketSortDesc.value
  } else {
    bucketSortCol.value = col
    bucketSortDesc.value = true
  }
}

function sortArrow(col: string): string {
  if (bucketSortCol.value !== col) return ''
  return bucketSortDesc.value ? '↓' : '↑'
}

async function exportCsv() {
  exporting.value = true
  try {
    const params = { ...buildQueryParams(), export_type: exportType.value }
    const resp: any = await api.get('/token-stats/export', { params, responseType: 'blob' })
    const blob = new Blob([resp.data], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `token_stats_${exportType.value}_${granularity.value}.csv`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e: any) {
    alert(`导出失败：${e}`)
  } finally {
    exporting.value = false
  }
}

async function loadConversations() {
  if (!authStore.isAdmin) return
  loadingConvs.value = true
  try {
    const params: Record<string, any> = {
      search: convSearch.value,
      sort_by: convSort.value,
      only_with_tokens: convOnlyTokens.value,
      tz_offset_minutes: tzOffsetMinutes,
    }
    if (convUser.value !== 'all') params.user_key = convUser.value
    if (convModel.value !== 'all') params.model = convModel.value
    const data: any = await api.get('/token-stats/conversations', { params })
    convItems.value = data?.items || []
    if (!selectedSessionId.value && convItems.value.length) {
      selectSession(convItems.value[0].session_id)
    }
  } catch (e: any) {
    console.error('Failed loading conversations:', e)
  } finally {
    loadingConvs.value = false
  }
}

function debouncedLoadConvs() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => loadConversations(), 260)
}

async function selectSession(sessionId: string) {
  selectedSessionId.value = sessionId
  loadingDetail.value = true
  copiedId.value = false
  try {
    const data: any = await api.get(`/token-stats/conversations/${encodeURIComponent(sessionId)}`, {
      params: { tz_offset_minutes: tzOffsetMinutes },
    })
    sessionDetail.value = data
  } catch (e: any) {
    sessionDetail.value = null
    console.error('Failed loading session detail:', e)
  } finally {
    loadingDetail.value = false
  }
}

function switchToConvTab() {
  activeTab.value = 'conv'
  if (!convItems.value.length) loadConversations()
}

function openSessionInHistory(sessionId: string) {
  activeTab.value = 'conv'
  if (!convItems.value.length) {
    loadConversations().then(() => selectSession(sessionId))
  } else {
    selectSession(sessionId)
  }
}

async function copySessionId() {
  if (!selectedSessionId.value) return
  try {
    await navigator.clipboard.writeText(selectedSessionId.value)
    copiedId.value = true
    setTimeout(() => { copiedId.value = false }, 1800)
  } catch {}
}

async function refreshAll() {
  await loadOverview()
  if (activeTab.value === 'conv' || convItems.value.length) {
    await loadConversations()
    if (selectedSessionId.value) await selectSession(selectedSessionId.value)
  }
}

onMounted(() => {
  if (authStore.isAdmin) {
    loadOverview()
    loadConversations()
  }
})
</script>

<style scoped>
.token-stats-page {
  padding: 16px 20px 28px;
  background: #F4F6F9;
  min-height: calc(100vh - 56px);
  color: #0F172A;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei UI", sans-serif;
}

.no-perm-box {
  max-width: 480px;
  margin: 80px auto;
  background: #fff;
  border: 1px solid #E2E8F0;
  border-radius: 12px;
  padding: 36px 28px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}
.no-perm-icon { font-size: 40px; }

.ts-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  margin-bottom: 14px;
  border-bottom: 2px solid #2563EB;
  padding-bottom: 0;
  flex-wrap: wrap;
}
.ts-title-group { padding-bottom: 10px; }
.ts-title-row { display: flex; align-items: center; gap: 8px; }
.ts-logo { font-size: 22px; }
.ts-title { margin: 0; font-size: 20px; font-weight: 700; color: #0F172A; }
.ts-pill {
  background: #DBEAFE;
  color: #1D4ED8;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
}
.ts-subtitle { font-size: 12px; color: #64748B; margin-top: 4px; }

.ts-tab-bar { display: flex; align-items: flex-end; gap: 6px; }
.ts-tab-btn {
  border: none;
  background: #E2E8F0;
  color: #1E293B;
  font-size: 13px;
  font-weight: 600;
  padding: 8px 18px;
  border-radius: 8px 8px 0 0;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: all 0.15s;
}
.ts-tab-btn:hover { background: #CBD5E1; }
.ts-tab-btn.active {
  background: #2563EB;
  color: #fff;
  padding: 11px 20px;
}
.tab-count {
  background: rgba(255, 255, 255, 0.25);
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
}
.ts-tab-btn:not(.active) .tab-count { background: #CBD5E1; color: #334155; }

.card {
  background: #FFFFFF;
  border: 1px solid #E2E8F0;
  border-radius: 10px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.ts-body { display: flex; flex-direction: column; gap: 12px; }

.ts-toolbar {
  padding: 10px 14px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.toolbar-left, .toolbar-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.tb-label { font-size: 12px; font-weight: 600; color: #475569; }
.gran-group { display: inline-flex; gap: 3px; }
.gran-btn {
  border: none;
  background: #E2E8F0;
  color: #1E293B;
  font-size: 12px;
  font-weight: 600;
  padding: 5px 11px;
  border-radius: 6px;
  cursor: pointer;
}
.gran-btn.active { background: #2563EB; color: #fff; }
.tb-select, .tb-input {
  height: 30px;
  border: 1px solid #CBD5E1;
  border-radius: 6px;
  padding: 0 8px;
  font-size: 12px;
  background: #fff;
  color: #0F172A;
}
.tb-input { flex: 1; min-width: 0; }

.export-group { display: inline-flex; gap: 4px; align-items: center; }

.btn-primary {
  background: #2563EB;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 6px 13px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.btn-primary:hover { background: #1D4ED8; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-outline {
  background: #fff;
  color: #1E293B;
  border: 1px solid #CBD5E1;
  border-radius: 6px;
  padding: 5px 11px;
  font-size: 12px;
  cursor: pointer;
}
.btn-outline:hover { background: #F8FAFC; }
.btn-ghost {
  background: #FEF2F2;
  color: #DC2626;
  border: 1px solid #FECACA;
  border-radius: 6px;
  padding: 4px 9px;
  font-size: 12px;
  cursor: pointer;
}

.ts-error-banner {
  background: #FEF2F2;
  border: 1px solid #FECACA;
  color: #B91C1C;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 13px;
}

/* KPI Cards */
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
}
@media (max-width: 1200px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
.kpi-card {
  background: #fff;
  border: 1px solid #E2E8F0;
  border-radius: 10px;
  padding: 12px 14px;
}
.kpi-title { font-size: 12px; color: #64748B; font-weight: 500; }
.kpi-value {
  font-family: "Consolas", "JetBrains Mono", monospace;
  font-size: 22px;
  font-weight: 700;
  margin-top: 4px;
}
.kpi-sep { color: #94A3B8; font-weight: 400; font-size: 16px; }
.kpi-sub { font-size: 11px; color: #64748B; margin-top: 3px; font-family: "Consolas", monospace; }

.dark { color: #0F172A; }
.blue { color: #2563EB; }
.green { color: #059669; }
.amber { color: #D97706; }
.slate { color: #64748B; }
.muted { color: #64748B; }
.bold { font-weight: 700; }
.mono { font-family: "Consolas", monospace; }

/* Chart */
.chart-card { padding: 12px 14px; }
.section-hdr {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}
.section-title { font-size: 14px; font-weight: 700; color: #0F172A; display: flex; align-items: center; gap: 6px; }
.hint { font-size: 12px; font-weight: 400; color: #64748B; }
.checkbox-label { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: #334155; cursor: pointer; }
.chart-wrap { height: 240px; width: 100%; }
.echarts-box { width: 100%; height: 100%; }

/* Breakdown tables */
.breakdown-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
@media (max-width: 1280px) {
  .breakdown-grid { grid-template-columns: 1fr; }
}
.panel-card { padding: 12px 14px; }
.count-badge {
  background: #F1F5F9;
  color: #475569;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
}
.bucket-tag {
  background: #DBEAFE;
  color: #1D4ED8;
  font-family: "Consolas", monospace;
  font-size: 12px;
  padding: 1px 8px;
  border-radius: 6px;
}

.table-scroll { overflow: auto; max-height: 290px; border: 1px solid #F1F5F9; border-radius: 6px; }
.ts-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.ts-table thead th {
  position: sticky;
  top: 0;
  background: #F8FAFC;
  color: #334155;
  font-weight: 600;
  text-align: left;
  padding: 8px 10px;
  border-bottom: 1px solid #E2E8F0;
  white-space: nowrap;
  z-index: 1;
}
.ts-table thead th.sortable { cursor: pointer; user-select: none; }
.ts-table thead th.sortable:hover { background: #E2E8F0; }
.ts-table tbody td {
  padding: 7px 10px;
  border-bottom: 1px solid #F1F5F9;
  white-space: nowrap;
}
.ts-table th.num, .ts-table td.num { text-align: right; font-family: "Consolas", monospace; }
.ts-table tbody tr.clickable { cursor: pointer; }
.ts-table tbody tr.clickable:hover { background: #EFF6FF; }
.ts-table tbody tr.selected { background: #DBEAFE; }
.empty-cell { text-align: center; color: #94A3B8; padding: 24px !important; }
.cell-primary { font-weight: 600; color: #0F172A; }
.cell-sub { font-size: 11px; color: #64748B; }
.title-cell { max-width: 340px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500; }

.tag-list { display: flex; flex-wrap: wrap; gap: 4px; }
.mini-tag {
  background: #EFF6FF;
  color: #1D4ED8;
  border: 1px solid #BFDBFE;
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-family: "Consolas", monospace;
}
.mini-tag.muted { background: #F1F5F9; color: #64748B; border-color: #E2E8F0; }
.user-chip {
  display: inline-block;
  background: #F1F5F9;
  color: #0F172A;
  border-radius: 999px;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 600;
}

.empty-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94A3B8;
  font-size: 13px;
  height: 160px;
}

/* Tab 2: Conversation Explorer */
.conv-layout {
  display: grid;
  grid-template-columns: 380px minmax(0, 1fr);
  gap: 12px;
  height: calc(100vh - 165px);
  min-height: 540px;
}
@media (max-width: 1024px) {
  .conv-layout { grid-template-columns: 1fr; height: auto; }
}
.conv-sidebar {
  display: flex;
  flex-direction: column;
  padding: 12px;
  overflow: hidden;
}
.conv-search-row { display: flex; gap: 6px; margin-bottom: 8px; }
.conv-filters { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-bottom: 8px; }
.conv-filter-sub {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid #F1F5F9;
}
.conv-total { font-size: 11px; color: #64748B; }
.conv-list { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; padding-right: 2px; }

.conv-item {
  border: 1px solid #E2E8F0;
  border-radius: 8px;
  padding: 9px 10px;
  cursor: pointer;
  background: #fff;
  transition: all 0.12s;
}
.conv-item:hover { border-color: #93C5FD; background: #F8FAFC; }
.conv-item.active { border-color: #2563EB; background: #EFF6FF; }
.conv-item-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
.conv-time { font-size: 11px; color: #64748B; font-family: "Consolas", monospace; }
.conv-item-title {
  font-size: 13px;
  font-weight: 600;
  color: #0F172A;
  margin-bottom: 6px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.conv-item-bottom { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
.conv-tok-badge {
  font-family: "Consolas", monospace;
  font-size: 11px;
  font-weight: 700;
  color: #B45309;
  background: #FEF3C7;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}

/* Right Detail Pane */
.conv-detail {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.detail-header {
  padding: 14px 16px 10px;
  border-bottom: 1px solid #E2E8F0;
  background: #F8FAFC;
}
.detail-hdr-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.detail-title { margin: 0; font-size: 16px; font-weight: 700; color: #0F172A; }
.detail-meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 6px;
  font-size: 12px;
  color: #64748B;
}
.detail-token-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-top: 8px;
  padding: 6px 10px;
  background: #fff;
  border: 1px solid #E2E8F0;
  border-radius: 6px;
  font-size: 12px;
}
.tok-stat { font-family: "Consolas", monospace; font-weight: 600; }
.detail-toggles { display: flex; gap: 16px; margin-top: 8px; }

.transcript-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  background: #F8FAFC;
}
.msg-block {
  border-radius: 8px;
  padding: 10px 14px;
  border: 1px solid #E2E8F0;
  background: #fff;
}
.msg-user { background: #EFF6FF; border-color: #BFDBFE; }
.msg-assistant { background: #FFFFFF; border-color: #E2E8F0; }
.msg-tool { background: #FFFBEB; border-color: #FDE68A; }
.msg-tool-res { background: #F1F5F9; border-color: #CBD5E1; }

.msg-hdr {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  flex-wrap: wrap;
}
.msg-hdr-left { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.role-badge { font-size: 12px; font-weight: 700; }
.role-badge.user { color: #1D4ED8; }
.role-badge.assistant { color: #059669; }
.role-badge.tool { color: #B45309; }
.role-badge.tool-res { color: #475569; }
.role-badge.err { color: #DC2626; }
.msg-time { font-size: 11px; color: #94A3B8; font-family: "Consolas", monospace; }

.step-tok-pills { display: flex; gap: 5px; flex-wrap: wrap; }
.step-pill {
  font-family: "Consolas", monospace;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  background: #F1F5F9;
}
.step-pill.blue { background: #DBEAFE; color: #1D4ED8; }
.step-pill.slate { background: #E2E8F0; color: #475569; }
.step-pill.green { background: #D1FAE5; color: #047857; }

.msg-text, .thinking-text, .tool-code {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.55;
  color: #1E293B;
}
.thinking-box {
  background: #F8FAFC;
  border-left: 3px solid #94A3B8;
  padding: 8px 10px;
  margin-bottom: 8px;
  border-radius: 4px;
}
.thinking-label { font-size: 11px; font-weight: 600; color: #64748B; margin-bottom: 4px; }
.thinking-text { font-size: 12px; color: #475569; }
.tool-code { font-family: "Consolas", monospace; font-size: 11.5px; color: #334155; }
.empty-step-hint { font-size: 12px; color: #94A3B8; font-style: italic; }
</style>
