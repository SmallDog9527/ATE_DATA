<template>
  <div class="ai-assistant-page">
    <!-- 顶部状态与工具栏 -->
    <div class="assistant-header">
      <div class="header-left">
        <!-- 视图模式切换：对话工作台 vs 我的项目 vs 模型与系统设置 -->
        <div class="view-mode-tabs">
          <button
            :class="['mode-tab-btn', { active: currentMode === 'chat' }]"
            @click="switchMode('chat')"
          >
            💬 对话
          </button>
          <button
            :class="['mode-tab-btn', { active: currentMode === 'projects' }]"
            @click="switchMode('projects')"
          >
            📁 我的项目
          </button>
          <button
            :class="['mode-tab-btn', { active: currentMode === 'settings' }]"
            @click="switchMode('settings')"
          >
            ⚙️ 模型与系统设置
          </button>
        </div>
      </div>

      <div class="header-right">
        <div
          v-if="currentMode === 'chat'"
          :class="['chat-turn-timer', { running: chatTurnTimer.isTiming.value, done: chatTurnTimer.hasCompleted.value }]"
          :title="chatTurnTimer.isTiming.value ? '本轮对话计时中' : (chatTurnTimer.hasCompleted.value ? '本轮对话耗时' : '本轮对话计时')"
        >
          <span v-if="chatTurnTimer.isTiming.value" class="timer-dot-pulse"></span>
          <span class="timer-icon">⏱</span>
          <span class="timer-value">{{ chatTurnTimer.formattedTime.value }}</span>
        </div>
        <button
          v-if="currentMode === 'settings'"
          class="action-btn"
          @click="loadOverview"
          :disabled="loadingConfig"
          title="重新同步数据库与引擎配置"
        >
          <span class="btn-icon">{{ loadingConfig ? '⏳' : '🔄' }}</span>
          刷新配置
        </button>
      </div>
    </div>

    <!-- 全局反馈提示条 -->
    <div v-if="toastMsg" :class="['toast-banner', toastType]">
      <span>{{ toastMsg }}</span>
      <button class="toast-close" @click="toastMsg = ''">×</button>
    </div>

    <!-- ==================== 模式一：⚙️ 模型与系统设置（原生数据库驱动 6 大模块） ==================== -->
    <div v-if="currentMode === 'settings'" class="settings-workspace">
      <!-- 左侧 6 大模块导航栏 -->
      <aside class="settings-sidebar">
        <div class="sidebar-group-title">服务配置中心</div>
        <button
          v-for="tab in settingsTabs"
          :key="tab.key"
          :class="['sidebar-nav-item', { active: activeSettingsTab === tab.key }]"
          @click="activeSettingsTab = tab.key"
        >
          <span class="nav-icon">{{ tab.icon }}</span>
          <div class="nav-text">
            <span class="nav-label">{{ tab.label }}</span>
            <span class="nav-desc">{{ tab.sub }}</span>
          </div>
          <span v-if="tab.badge" class="nav-badge">{{ tab.badge }}</span>
        </button>
      </aside>

      <!-- 右侧内容面板 -->
      <main class="settings-main">
        <!-- 1. 模型供应商 (dshprov) -->
        <section v-if="activeSettingsTab === 'dshprov'" class="tab-panel">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">🌐 模型供应商配置</h3>
              <p class="panel-desc">
                公司内网协议默认地址为 <code>http://aistudio.halomicro.com/v1</code>（直接填写个人 API Key 即可绑定）；同时支持添加外部 API（如 DeepSeek 官方 API）。
              </p>
            </div>
            <button class="btn-primary" @click="openAddProviderModal">
              + 添加模型供应商
            </button>
          </div>

          <!-- 供应商卡片列表 -->
          <div class="provider-list">
            <div v-if="!loadingConfig && providers.length === 0" class="sub-card empty-hint" style="text-align: center; padding: 28px;">
              暂无个人配置的模型供应商。点击右上角「+ 添加模型供应商」可配置您的个人模型；公共共享模型可直接在「对话工作台」中选用。
            </div>
            <div
              v-for="prov in providers"
              :key="prov.id"
              :class="['provider-card', { 'is-default': prov.is_default, 'is-expanded': prov.expanded }]"
            >
              <div
                class="provider-card-top clickable"
                @click="toggleProviderExpand(prov)"
                :title="prov.expanded ? '点击收起详情' : '点击展开查看与配置全部内容'"
              >
                <div class="provider-meta">
                  <span class="expand-arrow">{{ prov.expanded ? '▾' : '▸' }}</span>
                  <span class="provider-name">{{ prov.display_name }}</span>
                  <span class="provider-key-tag">{{ prov.provider_key }}</span>
                  <span v-if="!isAdmin" :class="['scope-tag', prov.scope]">
                    {{ prov.scope === 'public' ? '公共' : '个人' }}
                  </span>
                  <span v-if="prov.is_default" class="default-tag">★ 当前默认</span>
                  <span :class="['key-status-tag', prov.has_api_key ? 'configured' : 'missing']">
                    {{ prov.has_api_key ? `已配 Key (${prov.api_key_masked})` : '未配置 API Key' }}
                  </span>
                  <span class="model-count-tag">
                    {{ (prov.models || []).length }} 个模型
                  </span>
                </div>

                <div class="provider-actions" @click.stop>
                  <div v-if="isAdmin" class="scope-toggle-group" title="归属范围（默认个人，点击切换自动保存）">
                    <button
                      type="button"
                      :class="['scope-toggle-btn', { active: (prov.edit_scope || 'personal') === 'personal' }]"
                      :disabled="savingProviderId === prov.id"
                      @click.stop="changeProviderScope(prov, 'personal')"
                    >
                      个人
                    </button>
                    <button
                      type="button"
                      :class="['scope-toggle-btn', 'is-public', { active: prov.edit_scope === 'public' }]"
                      :disabled="savingProviderId === prov.id"
                      @click.stop="changeProviderScope(prov, 'public')"
                    >
                      公共
                    </button>
                  </div>
                  <button
                    v-if="!prov.is_default"
                    class="btn-sm btn-outline"
                    @click.stop="setDefaultProvider(prov)"
                  >
                    设为默认
                  </button>
                  <button
                    class="btn-sm btn-outline"
                    @click.stop="probeProviderModels(prov)"
                    :disabled="probingId === prov.id"
                  >
                    {{ probingId === prov.id ? '⏳ 探测中...' : '📡 探测模型 / 测速' }}
                  </button>
                  <button
                    v-if="isAdmin || prov.scope === 'personal'"
                    class="btn-sm btn-danger-outline"
                    :disabled="deletingProviderId === prov.id"
                    @click.stop="removeProvider(prov)"
                  >
                    {{ deletingProviderId === prov.id ? '删除中...' : '删除' }}
                  </button>
                </div>
              </div>

              <div v-if="prov.expanded" class="provider-card-body">
              <!-- 接口地址与 API Key 快速绑定行 -->
              <div class="provider-form-grid">
                <div class="form-field">
                  <label>接口地址 (Base URL)</label>
                  <input
                    v-model="prov.base_url"
                    class="field-input"
                    placeholder="http://aistudio.halomicro.com/v1"
                  />
                </div>
                <div class="form-field">
                  <label>
                    API Key
                    <span class="field-hint">
                      （{{ prov.has_api_key ? '留空保持原 Key，输入新值即覆盖' : '请直接粘贴您的 API Key' }}）
                    </span>
                  </label>
                  <div class="key-input-group">
                    <input
                      v-model="prov.edit_api_key"
                      type="password"
                      class="field-input"
                      :placeholder="prov.has_api_key ? prov.api_key_masked : 'sk-... 或内网 API Key'"
                    />
                    <button
                      class="btn-primary"
                      @click="saveProviderCard(prov)"
                      :disabled="savingProviderId === prov.id"
                    >
                      {{ savingProviderId === prov.id ? '保存中...' : '💾 保存配置' }}
                    </button>
                  </div>
                </div>
              </div>

              <!-- 探测结果反馈 -->
              <div v-if="prov.probe_result" :class="['probe-banner', prov.probe_result.ok ? 'ok' : 'err']">
                <template v-if="prov.probe_result.ok">
                  <div class="probe-banner-head">
                    <span>
                      ✅ 连通成功（延迟 {{ prov.probe_result.latency }}s）！发现 {{ prov.probe_result.models.length }} 个模型（点击点选需要保留的模型后，点击「💾 保存配置」）：
                    </span>
                    <div class="probe-banner-tools">
                      <input
                        v-model="prov.probe_filter"
                        class="field-input-xs"
                        placeholder="搜索过滤模型..."
                      />
                      <button type="button" class="btn-xs" @click="selectAllFilteredModels(prov)">
                        全选筛选
                      </button>
                      <button type="button" class="btn-xs" @click="clearProviderModels(prov)">
                        清空已选
                      </button>
                    </div>
                  </div>
                  <div class="probe-chips-wrap">
                    <span
                      v-for="mid in filteredDiscoveredModels(prov)"
                      :key="mid"
                      :class="['discovered-model-chip', { selected: isModelSelected(prov, mid) }]"
                      @click="toggleModelInProvider(prov, mid)"
                      :title="isModelSelected(prov, mid) ? '点击取消选中' : '点击选中加入下方列表'"
                    >
                      {{ isModelSelected(prov, mid) ? '✓' : '+' }} {{ mid }}
                    </span>
                  </div>
                </template>
                <template v-else>
                  ❌ 连接测试失败：{{ prov.probe_result.error }}
                </template>
              </div>

              <!-- 下属模型列表与参数配置 -->
              <div class="models-section">
                <div class="models-header">
                  <span class="models-title">
                    已选保存模型 ({{ (prov.models || []).length }})
                    <span class="field-hint">（保存后工作台对话仅显示此处保留的模型）</span>
                  </span>
                  <div class="add-model-inline">
                    <button
                      v-if="(prov.models || []).length > 0"
                      type="button"
                      class="btn-sm btn-outline"
                      @click="clearProviderModels(prov)"
                    >
                      清空列表
                    </button>
                    <input
                      v-model="prov.new_model_id"
                      class="field-input-sm"
                      placeholder="输入模型 ID，如 glm-5.2 / deepseek-chat"
                      @keyup.enter="addModelToProvider(prov, prov.new_model_id)"
                    />
                    <button class="btn-sm btn-outline" @click="addModelToProvider(prov, prov.new_model_id)">
                      + 添加模型
                    </button>
                  </div>
                </div>

                <div class="model-items">
                  <div
                    v-for="(m, idx) in prov.models"
                    :key="m.id || idx"
                    class="model-row"
                  >
                    <div class="model-id-badge">
                      <span class="model-dot"></span>
                      <strong>{{ m.id }}</strong>
                    </div>
                    <div class="model-param">
                      <label>上下文窗口 (Context):</label>
                      <div class="param-unit-group">
                        <input
                          :value="formatContextK(m.contextWindow)"
                          @input="onContextKInput(m, $event)"
                          type="number"
                          min="1"
                          step="1"
                          class="param-num-input param-num-input-k"
                          title="单位：K（1K = 1000 tokens，例如 128 即 128K）"
                        />
                        <span class="param-unit">K</span>
                      </div>
                    </div>
                    <div class="model-param">
                      <label>最大输出 (MaxTokens):</label>
                      <input
                        v-model.number="m.maxTokens"
                        type="number"
                        step="1000"
                        class="param-num-input"
                      />
                    </div>
                    <label class="model-checkbox">
                      <input type="checkbox" v-model="m.reasoning" />
                      支持深度思考 (Reasoning)
                    </label>
                    <label class="model-checkbox" title="勾选表示此模型可直接看图；未勾选时上传截图会自动先走 OCR 转文本">
                      <input type="checkbox" v-model="m.vision" />
                      支持识图 (Vision)
                    </label>
                    <button class="btn-icon-del" @click="removeModelFromProvider(prov, Number(idx))" title="移除此模型">
                      🗑️
                    </button>
                  </div>
                </div>
              </div>
              </div>
            </div>
          </div>

          <!-- 视觉模型 (Vision OCR API) 卡片（仅管理员可见） -->
          <div v-if="isAdmin" class="sub-card vision-card">
            <div class="sub-card-header">
              <div>
                <h4 class="sub-card-title">👁️ 视觉与电路图识别模型 (Vision API)</h4>
                <p class="sub-card-desc">用于原理图查看、波形截图与 Datasheet 图表 OCR 识别</p>
              </div>
              <label class="switch-label">
                <input type="checkbox" v-model="visionForm.enabled" />
                <span>{{ visionForm.enabled ? '已启用' : '已禁用' }}</span>
              </label>
            </div>
            <div class="provider-form-grid">
              <div class="form-field">
                <label>视觉服务地址 (Vision URL)</label>
                <input v-model="visionForm.url" class="field-input" placeholder="http://192.168.12.170:8083/v1" />
              </div>
              <div class="form-field">
                <label>模型名称 (Model)</label>
                <input v-model="visionForm.model" class="field-input" placeholder="glm-ocr" />
              </div>
              <div class="form-field">
                <label>API Key (选填)</label>
                <div class="key-input-group">
                  <input
                    v-model="visionForm.key"
                    type="password"
                    class="field-input"
                    :placeholder="visionForm.has_key ? visionForm.key_masked : '内网免密可留空'"
                  />
                  <button class="btn-primary" @click="saveVision">💾 保存视觉配置</button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 2. 程序索引 (index) -->
        <section v-if="isAdmin && activeSettingsTab === 'index'" class="tab-panel">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">📁 ATE 测试程序库索引</h3>
              <p class="panel-desc">扫描并索引 NAS 上的 C++ ATE 测试程序工程，供 AI 助手检索与版本对比</p>
            </div>
          </div>

          <div class="stats-row">
            <div class="stat-box">
              <div class="stat-label">已索引测试程序总数</div>
              <div class="stat-value highlight">{{ programIndex.count }} <span class="stat-unit">个工程</span></div>
            </div>
            <div class="stat-box">
              <div class="stat-label">最近索引构建时间</div>
              <div class="stat-value">{{ programIndex.built_at || '尚未构建' }}</div>
            </div>
            <div class="stat-box">
              <div class="stat-label">扫描状态</div>
              <div class="stat-value">
                <span :class="['scan-pill', programIndex.scan_progress?.running ? 'running' : 'idle']">
                  {{ programIndex.scan_progress?.running ? '🔄 正在扫描重建中...' : '✅ 空闲就绪' }}
                </span>
              </div>
            </div>
          </div>

          <div class="sub-card">
            <h4 class="sub-card-title">NAS 测试程序根目录设置</h4>
            <p class="sub-card-desc">默认路径为 <code>\\192.168.1.111\Tester</code>，支持配置共享盘或本地镜像目录</p>
            <div class="key-input-group" style="margin-top: 12px;">
              <input
                v-model="programIndex.nas_root"
                class="field-input"
                placeholder="\\192.168.1.111\Tester"
              />
              <button class="btn-primary" @click="saveProgramIndex(false)">💾 仅保存路径</button>
              <button class="btn-primary" @click="saveProgramIndex(true)" :disabled="rescanning">
                {{ rescanning ? '⏳ 正在启动扫描...' : '🚀 保存并增量扫描' }}
              </button>
              <button class="btn-secondary" @click="triggerRescan(false)" :disabled="rescanning">
                🔄 全量重建索引
              </button>
            </div>
          </div>
        </section>

        <!-- 3. Skill 管理 (skill) -->
        <section v-if="isAdmin && activeSettingsTab === 'skill'" class="tab-panel">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">⚡ Skill 技能库管理</h3>
              <p class="panel-desc">
                管理面向芯片良率分析、ATE 测试程序生成、Datasheet 参数提取等领域的专业技能指令库（共 {{ skillsList.length }} 项）
              </p>
            </div>
            <button class="btn-primary" @click="openSkillEditor()">+ 新建 Skill 技能</button>
          </div>

          <div class="skills-grid">
            <div
              v-for="sk in skillsList"
              :key="sk.name"
              :class="['skill-card', { disabled: !sk.enabled }]"
            >
              <div class="skill-card-header">
                <div class="skill-title-row">
                  <span class="skill-icon">{{ sk.is_auto ? '🤖' : '📘' }}</span>
                  <span class="skill-name">{{ sk.name }}</span>
                  <span v-if="sk.is_auto" class="auto-skill-tag">自进化生成</span>
                </div>
                <label class="switch-label">
                  <input type="checkbox" v-model="sk.enabled" @change="saveSkillsToggle" />
                  <span>{{ sk.enabled ? '启用' : '停用' }}</span>
                </label>
              </div>
              <p class="skill-desc">{{ sk.desc || '点击查看完整技能提示词与执行步骤...' }}</p>
              <div class="skill-card-footer">
                <button class="btn-sm btn-outline" @click="openSkillEditor(sk)">📝 查看 / 编辑内容</button>
                <button class="btn-sm btn-danger-outline" @click="removeSkill(sk.name)">删除</button>
              </div>
            </div>
          </div>
        </section>

        <!-- 4. 插件管理 (tool) -->
        <section v-if="isAdmin && activeSettingsTab === 'tool'" class="tab-panel">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">🧩 MCP 插件与工具管理</h3>
              <p class="panel-desc">控制 AI 助手在对话与分析时可调用的底层数据查询、知识库检索及代码执行插件</p>
            </div>
            <div class="header-btn-group">
              <button class="btn-sm btn-outline" @click="setAllTools(true)">全部启用</button>
              <button class="btn-sm btn-outline" @click="setAllTools(false)">全部禁用</button>
              <button class="btn-primary" @click="saveToolsConfig">💾 保存插件开关</button>
            </div>
          </div>

          <div
            v-for="cat in toolCategories"
            :key="cat.name"
            class="tool-category-block"
          >
            <h4 class="category-title">{{ cat.icon }} {{ cat.name }} ({{ cat.items.length }})</h4>
            <div class="tools-grid">
              <div
                v-for="t in cat.items"
                :key="t.name"
                :class="['tool-card', { disabled: !toolsEnabledMap[t.name] }]"
              >
                <div class="tool-top">
                  <div>
                    <div class="tool-label">{{ t.label }}</div>
                    <code class="tool-code">{{ t.name }}</code>
                  </div>
                  <label class="switch-label">
                    <input type="checkbox" v-model="toolsEnabledMap[t.name]" @change="saveToolsConfig" />
                    <span>{{ toolsEnabledMap[t.name] ? '启用' : '关闭' }}</span>
                  </label>
                </div>
                <p class="tool-desc">{{ t.desc }}</p>
              </div>
            </div>
          </div>
        </section>

        <!-- 5. Agent 设置 (agent) -->
        <section v-if="isAdmin && activeSettingsTab === 'agent'" class="tab-panel">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">🤖 Agent 核心参数设置</h3>
              <p class="panel-desc">定制智能助手角色设定、系统提示词 (System Prompt)、上下文压缩比与推理轮数限制</p>
            </div>
            <button class="btn-primary" @click="saveAgentConfig" :disabled="savingAgent">
              {{ savingAgent ? '⏳ 保存中...' : '💾 保存 Agent 设置' }}
            </button>
          </div>

          <div class="sub-card">
            <div class="agent-form-grid">
              <div class="form-field">
                <label>助手名称 (Agent Name)</label>
                <input v-model="agentForm.agent_name" class="field-input" placeholder="ChipAgent" />
              </div>
              <div class="form-field">
                <label>采样温度 (Temperature)</label>
                <input v-model="agentForm.temperature" class="field-input" placeholder="0.7" />
              </div>
              <div class="form-field">
                <label>
                  上下文自动压缩阈值 ({{ Math.round(agentForm.compress_threshold * 100) }}%)
                </label>
                <div class="slider-row">
                  <input
                    v-model.number="agentForm.compress_threshold"
                    type="range"
                    min="0.3"
                    max="1.0"
                    step="0.05"
                    class="range-slider"
                  />
                  <span class="slider-val">{{ agentForm.compress_threshold.toFixed(2) }}</span>
                </div>
              </div>
              <div class="form-field">
                <label>单次任务最大推理轮数 (Max Rounds)</label>
                <input v-model.number="agentForm.max_rounds" type="number" class="field-input" />
              </div>
              <div class="form-field">
                <label>最大执行时间 (秒)</label>
                <input v-model.number="agentForm.max_execution_time" type="number" class="field-input" />
              </div>
              <div class="form-field">
                <label>工具调用超时 (秒)</label>
                <input v-model.number="agentForm.tool_timeout" type="number" class="field-input" />
              </div>
              <div class="form-field">
                <label>上下文最大 Token 数</label>
                <input v-model.number="agentForm.context_max_tokens" type="number" step="1000" class="field-input" />
              </div>
            </div>

            <div class="form-field" style="margin-top: 16px;">
              <label>系统提示词 (System Prompt)</label>
              <textarea
                v-model="agentForm.system_prompt"
                rows="6"
                class="field-textarea"
                placeholder="你是芯片测试工程师助手，帮助用户查询和分析测试数据..."
              ></textarea>
            </div>
          </div>
        </section>

        <!-- 6. 自进化 (evolution) -->
        <section v-if="isAdmin && activeSettingsTab === 'evolution'" class="tab-panel">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">🌱 Agent 自进化与记忆中心</h3>
              <p class="panel-desc">自动扫描高频工具调用链，将重复分析操作沉淀为可复用的自动化 Skill 技能</p>
            </div>
            <button class="btn-danger-outline btn-sm" @click="clearEvolution">
              🗑️ 清空历史记忆与统计
            </button>
          </div>

          <div class="stats-row">
            <div class="stat-box">
              <div class="stat-label">累计扫描会话次数</div>
              <div class="stat-value highlight">{{ evolutionData.total_scans || 0 }} <span class="stat-unit">次</span></div>
            </div>
            <div class="stat-box">
              <div class="stat-label">最近扫描时间</div>
              <div class="stat-value">{{ evolutionData.last_scan || '暂无记录' }}</div>
            </div>
            <div class="stat-box">
              <div class="stat-label">已自动沉淀技能数</div>
              <div class="stat-value">{{ (evolutionData.auto_skills || []).length }} <span class="stat-unit">个</span></div>
            </div>
          </div>

          <div class="sub-card">
            <h4 class="sub-card-title">🤖 已自动生成的技能 (Auto-Generated Skills)</h4>
            <div v-if="(evolutionData.auto_skills || []).length === 0" class="empty-hint">
              暂无自动生成的技能（同一工具调用模式出现 ≥3 次后将自动生成）
            </div>
            <div v-else class="auto-skill-list">
              <div v-for="as in evolutionData.auto_skills" :key="as.name" class="auto-skill-item">
                <span class="as-name">⚡ {{ as.name }}</span>
                <span class="as-meta">状态：{{ as.state || 'active' }} | 最近更新：{{ as.last_used || '-' }}</span>
              </div>
            </div>
          </div>

          <div class="sub-card">
            <h4 class="sub-card-title">📊 高频工具调用链统计 (Operation Chains)</h4>
            <div v-if="Object.keys(evolutionData.operation_stats || {}).length === 0" class="empty-hint">
              暂无工具调用链统计记录
            </div>
            <div v-else class="op-chain-list">
              <div
                v-for="(info, chain) in evolutionData.operation_stats"
                :key="String(chain)"
                class="op-chain-item"
              >
                <div class="op-chain-code">{{ chain }}</div>
                <div class="op-chain-meta">
                  <span class="op-count">调用 {{ info.count }} 次</span>
                  <span class="op-time">最后出现：{{ info.last_ts }}</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 7. 技能广场 (market) -->
        <section v-if="isAdmin && activeSettingsTab === 'market'" class="tab-panel">
          <div class="panel-header">
            <div>
              <h3 class="panel-title">🏪 技能广场 (NAS 共享技能市场)</h3>
              <p class="panel-desc">
                从公司 NAS 技能市场（<code>{{ skillMarket.source || '\\\\192.168.1.111\\Tester\\Chipagent\\skills' }}</code>）浏览、安装、更新或卸载团队共享技能
              </p>
            </div>
            <button class="btn-sm btn-outline" @click="loadSkillMarket" :disabled="loadingMarket">
              {{ loadingMarket ? '⏳ 刷新中...' : '🔄 刷新技能市场' }}
            </button>
          </div>

          <!-- 子标签切换（技能市场 vs 已安装）与搜索框 -->
          <div class="market-toolbar">
            <div class="view-mode-tabs" style="margin-left: 0;">
              <button
                :class="['mode-tab-btn', { active: marketSubTab === 'market' }]"
                @click="marketSubTab = 'market'"
              >
                🛍️ 技能市场 ({{ marketAvailableList.length }})
              </button>
              <button
                :class="['mode-tab-btn', { active: marketSubTab === 'installed' }]"
                @click="marketSubTab = 'installed'"
              >
                ✅ 已安装 ({{ marketInstalledList.length }})
              </button>
            </div>
            <input
              v-model="marketSearch"
              class="field-input-sm"
              style="width: 260px;"
              placeholder="🔍 搜索技能名称、描述或触发场景..."
            />
          </div>

          <div v-if="skillMarket.error" class="probe-banner err">
            ⚠️ {{ skillMarket.error }}
          </div>

          <div v-if="displayedMarketItems.length === 0" class="sub-card empty-hint" style="text-align: center; padding: 32px;">
            {{ loadingMarket ? '正在从 NAS 技能市场加载...' : (marketSubTab === 'market' ? '技能市场暂无匹配的技能' : '暂无已安装的市场技能') }}
          </div>

          <div v-else class="skills-grid">
            <div
              v-for="item in displayedMarketItems"
              :key="item.file"
              class="skill-card"
            >
              <div class="skill-card-header">
                <div class="skill-title-row">
                  <span class="skill-icon">🧩</span>
                  <span class="skill-name">{{ item.name }}</span>
                  <span v-if="item.version" class="provider-key-tag">{{ item.version }}</span>
                  <span v-if="item.hasUpdate" class="auto-skill-tag">有新版本</span>
                </div>
                <span class="field-hint">{{ item.sizeKb || 0 }} KB</span>
              </div>

              <p class="skill-desc">{{ item.desc || '暂无技能描述' }}</p>
              <div v-if="item.whenToUse" class="market-when">
                <strong>触发场景：</strong>{{ item.whenToUse }}
              </div>

              <div class="skill-card-footer" style="justify-content: space-between; align-items: center; margin-top: 4px;">
                <span class="field-hint">
                  {{ item.installed ? `已安装 ${item.installedVersion || item.version || ''}` : '未安装' }}
                </span>
                <div style="display: flex; gap: 6px;">
                  <button
                    v-if="!item.installed || item.hasUpdate"
                    class="btn-sm btn-primary"
                    :disabled="marketBusyFile === item.file"
                    @click="handleMarketAction(item.file, 'install')"
                  >
                    {{ marketBusyFile === item.file ? '⏳ 处理中...' : (item.installed ? '⬆️ 更新技能' : '⬇️ 安装技能') }}
                  </button>
                  <span v-else class="key-status-tag configured">✓ 已是最新</span>
                  <button
                    v-if="item.installed"
                    class="btn-sm btn-danger-outline"
                    :disabled="marketBusyFile === item.file"
                    @click="handleMarketAction(item.file, 'uninstall')"
                  >
                    卸载
                  </button>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>
    </div>

    <!-- ==================== 模式二/三：💬 对话 / 📁 我的项目 ==================== -->
    <template v-else>
      <!-- 离线提示卡片（仅在服务未连通时展示） -->
      <div v-if="serviceStatus === 'offline'" class="offline-card">
        <div class="offline-icon">⚠️</div>
        <h3 class="offline-title">AI 对话引擎正在启动或未连通</h3>
        <p class="offline-desc">
          未能连接到对话服务（目标地址：<code>{{ currentIframeUrl }}</code>）。您仍可随时点击上方
          <strong style="color: #2563eb; cursor: pointer" @click="switchMode('settings')">⚙️ 模型与系统设置</strong>
          配置 API Key 与模型。
        </p>
        <div class="offline-steps">
          <div class="step-item">
            <span class="step-num">1</span>
            <span class="step-text">确认 Docker 容器 <code>chip_agent</code> 处于运行状态（未报异常退出）；</span>
          </div>
          <div class="step-item">
            <span class="step-num">2</span>
            <span class="step-text">确认当前 5174 前端网关能够连通容器内网地址 <code>http://chip_agent:1234</code>；</span>
          </div>
          <div class="step-item">
            <span class="step-num">3</span>
            <span class="step-text">点击下方“重试连接”，系统将自动切入工作台。</span>
          </div>
        </div>
        <div class="offline-actions">
          <button class="btn-primary" @click="checkHealth">🔄 重试连接</button>
          <button class="btn-secondary" @click="switchMode('settings')">⚙️ 前往模型与系统设置</button>
        </div>
      </div>

      <!-- 对话工作台与我的项目保活双 Iframe -->
      <div class="iframe-container" v-show="serviceStatus !== 'offline'">
        <div
          v-if="(currentMode === 'chat' && (loadingIframe || !agentAuthReady)) || (currentMode === 'projects' && (loadingProjectsIframe || !agentAuthReady))"
          class="iframe-loading"
        >
          <div class="loading-spinner"></div>
          <p>{{ currentMode === 'projects' ? '正在载入我的项目...' : '正在载入ChipAgent对话...' }}</p>
        </div>
        <iframe
          v-if="agentAuthReady && serviceStatus !== 'offline'"
          v-show="currentMode === 'chat'"
          :key="`chat-${iframeSessionKey}`"
          ref="iframeRef"
          :src="chatIframeUrl"
          class="assistant-iframe"
          allow="clipboard-read; clipboard-write; microphone"
          @load="onIframeLoad"
        ></iframe>
        <iframe
          v-if="projectsFrameActivated && agentAuthReady && serviceStatus !== 'offline'"
          v-show="currentMode === 'projects'"
          :key="`projects-${iframeSessionKey}`"
          ref="projectsIframeRef"
          :src="projectsIframeUrl"
          class="assistant-iframe"
          allow="clipboard-read; clipboard-write; microphone"
          @load="onProjectsIframeLoad"
        ></iframe>
      </div>
    </template>

    <!-- ==================== 弹窗：添加新模型供应商 ==================== -->
    <div v-if="showAddProviderModal" class="modal-backdrop" @click.self="showAddProviderModal = false">
      <div class="modal-card">
        <div class="modal-header">
          <h4>+ 添加模型供应商</h4>
          <button class="modal-close" @click="showAddProviderModal = false">×</button>
        </div>
        <div class="modal-body">
          <div class="form-field">
            <label>快速预设模板</label>
            <div class="preset-btns">
              <button class="btn-sm btn-outline" @click="applyProviderPreset('halomicro')">
                🏢 公司内网 Halo AI Studio
              </button>
              <button class="btn-sm btn-outline" @click="applyProviderPreset('deepseek')">
                🐋 DeepSeek 官方 API
              </button>
              <button class="btn-sm btn-outline" @click="applyProviderPreset('custom')">
                🔧 自定义 OpenAI 兼容接口
              </button>
            </div>
          </div>
          <div class="form-field">
            <label>供应商标识 (Key)</label>
            <input v-model="newProvider.provider_key" class="field-input" placeholder="如 halomicro / deepseek" />
          </div>
          <div class="form-field">
            <label>显示名称</label>
            <input v-model="newProvider.display_name" class="field-input" placeholder="如 公司内网 Halo AI / DeepSeek" />
          </div>
          <div class="form-field">
            <label>接口地址 (Base URL)</label>
            <input v-model="newProvider.base_url" class="field-input" placeholder="http://aistudio.halomicro.com/v1" />
          </div>
          <div class="form-field">
            <label>API Key</label>
            <div class="key-input-group">
              <input v-model="newProvider.api_key" type="password" class="field-input" placeholder="直接填写 API Key" />
              <button class="btn-sm btn-outline" @click="probeNewProvider" :disabled="probingNew">
                {{ probingNew ? '探测中...' : '📡 探测模型' }}
              </button>
            </div>
          </div>
          <div class="form-field">
            <label>默认模型 ID</label>
            <input v-model="newProvider.default_model_id" class="field-input" placeholder="如 glm-5.2 或 deepseek-chat" />
          </div>
          <div v-if="isAdmin" class="form-field">
            <label>归属范围</label>
            <select v-model="newProvider.scope" class="field-input">
              <option value="personal">个人</option>
              <option value="public">公共</option>
            </select>
          </div>
          <label class="model-checkbox" style="margin-top: 6px;">
            <input type="checkbox" v-model="newProvider.is_default" />
            设为默认激活模型供应商
          </label>
        </div>
        <div class="modal-footer">
          <button class="btn-secondary" @click="showAddProviderModal = false">取消</button>
          <button class="btn-primary" @click="createNewProvider">确认添加</button>
        </div>
      </div>
    </div>

    <!-- ==================== 弹窗：查看/编辑 Skill 技能 ==================== -->
    <div v-if="showSkillModal" class="modal-backdrop" @click.self="showSkillModal = false">
      <div class="modal-card modal-lg">
        <div class="modal-header">
          <h4>{{ skillForm.isEdit ? `📝 编辑技能：${skillForm.name}` : '+ 新建 Skill 技能' }}</h4>
          <button class="modal-close" @click="showSkillModal = false">×</button>
        </div>
        <div class="modal-body">
          <div class="form-field">
            <label>技能名称（文件名标识）</label>
            <input
              v-model="skillForm.name"
              :disabled="skillForm.isEdit"
              class="field-input"
              placeholder="例如：良率异常根因分析"
            />
          </div>
          <div class="form-field">
            <label>技能指令内容 (Markdown 格式)</label>
            <textarea
              v-model="skillForm.content"
              rows="16"
              class="field-textarea mono"
              placeholder="# 技能标题&#10;&#10;## 触发条件&#10;当用户询问...&#10;&#10;## 分析步骤&#10;1. ..."
            ></textarea>
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn-secondary" @click="showSkillModal = false">取消</button>
          <button class="btn-primary" @click="submitSkillModal">💾 保存技能</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted } from 'vue'
import api from '@/api'
import { useTurnTimer } from '@/composables/useTurnTimer'

const STORAGE_KEY = 'chipagent_base_url'
const defaultBaseUrl = ''

const rawSavedBase = localStorage.getItem(STORAGE_KEY) || ''
// Clear legacy direct :1234 overrides so all requests route through port 5174
if (rawSavedBase.includes(':1234')) {
  localStorage.removeItem(STORAGE_KEY)
}
const savedBase = rawSavedBase.includes(':1234') ? defaultBaseUrl : rawSavedBase
const baseServerUrl = ref(savedBase)

type ViewMode = 'chat' | 'projects' | 'settings'
const currentMode = ref<ViewMode>('chat')

type SettingsTabKey = 'dshprov' | 'index' | 'skill' | 'tool' | 'agent' | 'evolution' | 'market'
const activeSettingsTab = ref<SettingsTabKey>('dshprov')

const serviceStatus = ref<'checking' | 'online' | 'offline'>('checking')
const checking = ref(false)
const loadingIframe = ref(true)
const loadingProjectsIframe = ref(true)
const projectsFrameActivated = ref(false)
const agentAuthReady = ref(false)
const iframeSessionKey = ref(0)
const pendingChatRefresh = ref(false)
const lastSyncedToken = ref('')
const iframeRef = ref<HTMLIFrameElement | null>(null)
const projectsIframeRef = ref<HTMLIFrameElement | null>(null)
let pollTimer: ReturnType<typeof setInterval> | null = null
const chatTurnTimer = useTurnTimer()

function handleIframeTurnMessage(ev: MessageEvent) {
  const data = ev?.data
  if (!data || typeof data !== 'object' || data.type !== 'chipagent-turn-state') return
  if (data.state === 'start') {
    chatTurnTimer.start()
  } else if (data.state === 'end') {
    chatTurnTimer.stop()
  } else if (data.state === 'reset') {
    chatTurnTimer.reset()
  }
}

// Toast message state
const toastMsg = ref('')
const toastType = ref<'success' | 'error'>('success')
function showToast(msg: string, type: 'success' | 'error' = 'success') {
  toastMsg.value = msg
  toastType.value = type
  setTimeout(() => {
    if (toastMsg.value === msg) toastMsg.value = ''
  }, 4000)
}

// ── 配置中心状态 ──
const loadingConfig = ref(false)
const currentUserInfo = reactive({ id: 0, username: '', role: '' })
const isAdmin = computed(() => currentUserInfo.role === 'admin')
const providers = ref<any[]>([])
const expandedProviderIds = new Set<number>()
const probingId = ref<number | null>(null)
const savingProviderId = ref<number | null>(null)
const deletingProviderId = ref<number | null>(null)

const visionForm = reactive({
  enabled: true,
  url: 'http://192.168.12.170:8083/v1',
  model: 'glm-ocr',
  key: '',
  has_key: false,
  key_masked: '',
})

const programIndex = reactive({
  nas_root: '\\\\192.168.1.111\\Tester',
  count: 862,
  built_at: '2026-09-07 11:39:27',
  scan_progress: { running: false } as any,
})
const rescanning = ref(false)

const skillsList = ref<any[]>([])
const toolsEnabledMap = reactive<Record<string, boolean>>({})

const agentForm = reactive({
  agent_name: 'ChipAgent',
  system_prompt: '你是芯片测试工程师助手，帮助用户查询和分析测试数据。',
  temperature: '0.7',
  compress_threshold: 1.0,
  max_rounds: 20,
  max_execution_time: 300,
  tool_timeout: 30,
  context_max_tokens: 80000,
})
const savingAgent = ref(false)

const evolutionData = reactive<any>({
  total_scans: 74,
  last_scan: '',
  auto_skills: [],
  lessons: [],
  operation_stats: {},
})

// ── 技能广场状态 ──
const skillMarket = reactive<{ source: string; items: any[]; error: string }>({
  source: '\\\\192.168.1.111\\Tester\\Chipagent\\skills',
  items: [],
  error: '',
})
const loadingMarket = ref(false)
const marketSubTab = ref<'market' | 'installed'>('market')
const marketSearch = ref('')
const marketBusyFile = ref('')

const marketAvailableList = computed(() => {
  const kw = marketSearch.value.trim().toLowerCase()
  return (skillMarket.items || []).filter((it: any) => {
    if (!kw) return true
    return `${it.name || ''} ${it.desc || ''} ${it.whenToUse || ''}`.toLowerCase().includes(kw)
  })
})

const marketInstalledList = computed(() => {
  return marketAvailableList.value.filter((it: any) => it.installed)
})

const displayedMarketItems = computed(() => {
  return marketSubTab.value === 'market' ? marketAvailableList.value : marketInstalledList.value
})

// 15 个内置 MCP 插件目录
const TOOLS_CATALOG_META = [
  { name: 'query_tms_data', label: 'TMS 数据查询', category: '测试数据', desc: '查询 TMS 测试/良率数据（按产品、日期范围）' },
  { name: 'get_yield_stats', label: '良率统计', category: '测试数据', desc: '获取产品良率汇总（批次级 pass/fail 统计）' },
  { name: 'get_batch_details', label: '批次详情', category: '测试数据', desc: '获取指定批次的详细测试数据' },
  { name: 'get_chip_info', label: '芯片信息', category: '测试数据', desc: '从数据库查询芯片型号与基础信息' },
  { name: 'query_ftp_files', label: 'FTP 文件列表', category: '测试数据', desc: '查询各产品测试数据文件列表（FTP 网盘元数据）' },
  { name: 'query_knowledge', label: '知识库检索', category: '知识库', desc: '检索数据手册/测试方案/文档知识库（混合语义+关键词检索）' },
  { name: 'kb_reindex', label: '知识库重建', category: '知识库', desc: '增量/全量重建知识库索引（后台执行）' },
  { name: 'kb_status', label: '知识库状态', category: '知识库', desc: '查看知识库文件数/块数/向量数与重建进度' },
  { name: 'search_program', label: '程序库搜索', category: '项目与程序', desc: '搜索网盘 ATE 测试程序库（按芯片型号/名称）' },
  { name: 'list_project_files', label: '项目文件列表', category: '项目与程序', desc: '列出项目目录下的文件树' },
  { name: 'read_project_file', label: '读取项目文件', category: '项目与程序', desc: '读取项目内文件内容（限项目根内）' },
  { name: 'write_project_file', label: '写入项目文件', category: '项目与程序', desc: '写入/创建项目内文件（限项目根内）' },
  { name: 'run_python', label: 'Python 执行', category: '执行', desc: '在安全沙盒中执行 Python 代码处理数据/生成图表文件' },
  { name: 'vision_read', label: '图片理解', category: '执行', desc: '使用视觉模型识别图片内容（电路图、波形、截图等）' },
  { name: 'load_skill_content', label: '加载技能', category: '执行', desc: '加载指定技能（SKILL.md）的完整操作指引内容' },
]

// Initialize default tools enabled state
for (const item of TOOLS_CATALOG_META) {
  toolsEnabledMap[item.name] = true
}

const toolCategories = computed(() => {
  const groups: Record<string, { name: string; icon: string; items: typeof TOOLS_CATALOG_META }> = {
    '测试数据': { name: '测试数据插件', icon: '📊', items: [] },
    '知识库': { name: '知识库插件', icon: '📚', items: [] },
    '项目与程序': { name: '项目与测试程序插件', icon: '🗂️', items: [] },
    '执行': { name: '代码执行与视觉插件', icon: '⚡', items: [] },
  }
  for (const t of TOOLS_CATALOG_META) {
    groups[t.category]?.items.push(t)
  }
  return Object.values(groups)
})

const settingsTabs = computed(() => {
  const allTabs = [
    {
      key: 'dshprov' as SettingsTabKey,
      icon: '🌐',
      label: '模型供应商',
      sub: '个人模型与 API Key',
      badge: `${providers.value.length}`,
    },
    {
      key: 'index' as SettingsTabKey,
      icon: '📁',
      label: '程序索引',
      sub: 'NAS C++ 测试程序库',
      badge: `${programIndex.count}`,
    },
    {
      key: 'skill' as SettingsTabKey,
      icon: '⚡',
      label: 'Skill 管理',
      sub: '芯片测试专属技能库',
      badge: `${skillsList.value.length}`,
    },
    {
      key: 'tool' as SettingsTabKey,
      icon: '🧩',
      label: '插件管理',
      sub: 'MCP 工具与数据插件',
      badge: `${TOOLS_CATALOG_META.length}`,
    },
    {
      key: 'agent' as SettingsTabKey,
      icon: '🤖',
      label: 'Agent 设置',
      sub: '提示词 / 压缩比 / 轮数',
      badge: '',
    },
    {
      key: 'evolution' as SettingsTabKey,
      icon: '🌱',
      label: '自进化',
      sub: '调用链统计与技能沉淀',
      badge: `${(evolutionData.auto_skills || []).length}`,
    },
    {
      key: 'market' as SettingsTabKey,
      icon: '🏪',
      label: '技能广场',
      sub: 'NAS 共享技能市场',
      badge: `${(skillMarket.items || []).length}`,
    },
  ]
  return isAdmin.value ? allTabs : allTabs.filter((t) => t.key === 'dshprov')
})

const chatIframeUrl = computed(() => {
  const base = baseServerUrl.value.replace(/\/+$/, '')
  return base ? `${base}/chat?_v=9` : '/chat?_v=9'
})

const projectsIframeUrl = computed(() => {
  const base = baseServerUrl.value.replace(/\/+$/, '')
  return base ? `${base}/projects?_v=9` : '/projects?_v=9'
})

const currentIframeUrl = computed(() =>
  currentMode.value === 'projects' ? projectsIframeUrl.value : chatIframeUrl.value,
)

async function loadOverview() {
  loadingConfig.value = true
  try {
    const res: any = await api.get('/ai-config/overview', { params: { _t: Date.now() } })
    if (res.current_user) {
      Object.assign(currentUserInfo, res.current_user)
    }
    if (!isAdmin.value) {
      activeSettingsTab.value = 'dshprov'
    }
    if (Array.isArray(res.providers)) {
      providers.value = res.providers.map((p: any) => ({
        ...p,
        edit_api_key: '',
        edit_scope: p.scope || 'personal',
        new_model_id: '',
        probe_filter: '',
        probe_result: null,
        expanded: expandedProviderIds.has(p.id),
      }))
    }
    if (res.vision) {
      visionForm.enabled = res.vision.enabled
      visionForm.url = res.vision.url
      visionForm.model = res.vision.model
      visionForm.has_key = res.vision.has_key
      visionForm.key_masked = res.vision.key_masked
      visionForm.key = ''
    }
    if (res.program_index) {
      programIndex.nas_root = res.program_index.nas_root
      programIndex.count = res.program_index.count
      programIndex.built_at = res.program_index.built_at
      programIndex.scan_progress = res.program_index.scan_progress || { running: false }
    }
    if (Array.isArray(res.skills)) {
      skillsList.value = res.skills
    }
    if (res.tools_enabled) {
      for (const item of TOOLS_CATALOG_META) {
        toolsEnabledMap[item.name] = res.tools_enabled[item.name] !== false
      }
    }
    if (res.agent) {
      Object.assign(agentForm, res.agent)
    }
    if (res.evolution) {
      Object.assign(evolutionData, res.evolution)
    }
  } catch (err: any) {
    showToast(`加载配置失败：${err}`, 'error')
  } finally {
    loadingConfig.value = false
  }
}

// ── 1. 模型供应商操作 ──
function syncChatWorkbenchModels(preferredModels: any[] = [], clearInvalidProviders = false) {
  const validSet = new Set<string>()
  for (const p of providers.value || []) {
    if (!p?.enabled) continue
    for (const m of p?.models || []) {
      const mid = String(m?.id || '').trim()
      if (mid) validSet.add(mid)
    }
  }
  const prefIds = (preferredModels || []).map((m: any) => String(m?.id || '').trim()).filter(Boolean)
  for (const mid of prefIds) validSet.add(mid)
  const fallbackId = prefIds[0] || Array.from(validSet)[0] || ''

  try {
    const modelKeys: string[] = []
    const providerKeys: string[] = []
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i)
      if (!k) continue
      if (k === 'chat_dsh_model' || k.startsWith('chat_dsh_model__')) {
        modelKeys.push(k)
      } else if (k === 'chat_dsh_provider' || k.startsWith('chat_dsh_provider__')) {
        providerKeys.push(k)
      }
    }
    for (const k of modelKeys) {
      const cur = localStorage.getItem(k) || ''
      if (!validSet.has(cur)) {
        if (fallbackId) {
          localStorage.setItem(k, fallbackId)
        } else {
          localStorage.removeItem(k)
        }
      }
    }
    if (clearInvalidProviders) {
      for (const k of providerKeys) {
        localStorage.removeItem(k)
      }
    }
  } catch {}
  pendingChatRefresh.value = true
  const notifyFrames = () => {
    try {
      iframeRef.value?.contentWindow?.postMessage({ type: 'refreshModelCatalog' }, '*')
      projectsIframeRef.value?.contentWindow?.postMessage({ type: 'refreshModelCatalog' }, '*')
    } catch {}
  }
  notifyFrames()
  setTimeout(notifyFrames, 1800)
  setTimeout(notifyFrames, 3600)
}

async function changeProviderScope(prov: any, targetScope: 'personal' | 'public') {
  if (!isAdmin.value) return
  const prevScope = prov.scope || 'personal'
  prov.edit_scope = targetScope
  if (prevScope === targetScope) return
  savingProviderId.value = prov.id
  try {
    const payload: any = {
      provider_key: prov.provider_key,
      display_name: prov.display_name,
      base_url: prov.base_url,
      models: prov.models || [],
      is_default: prov.is_default,
      enabled: prov.enabled,
      scope: targetScope,
    }
    if (prov.edit_api_key && prov.edit_api_key.trim()) {
      payload.api_key = prov.edit_api_key.trim()
    }
    await api.put(`/ai-config/providers/${prov.id}`, payload)
    prov.scope = targetScope
    await loadOverview()
    syncChatWorkbenchModels(prov.models || [], true)
    showToast(`已将「${prov.display_name}」设为${targetScope === 'public' ? '公共' : '个人'}并自动保存`)
  } catch (err: any) {
    prov.edit_scope = prevScope
    showToast(`切换归属失败：${err}`, 'error')
  } finally {
    savingProviderId.value = null
  }
}

async function saveProviderCard(prov: any) {
  if (prov.is_default && (!Array.isArray(prov.models) || prov.models.length === 0)) {
    showToast('当前为默认供应商，请至少保留或点选 1 个模型后再保存', 'error')
    return
  }
  savingProviderId.value = prov.id
  try {
    const effectiveScope = isAdmin.value ? (prov.edit_scope || prov.scope || 'personal') : 'personal'
    const payload: any = {
      provider_key: prov.provider_key,
      display_name: prov.display_name,
      base_url: prov.base_url,
      models: prov.models || [],
      is_default: prov.is_default,
      enabled: prov.enabled,
      scope: effectiveScope,
    }
    if (prov.edit_api_key && prov.edit_api_key.trim()) {
      payload.api_key = prov.edit_api_key.trim()
    }
    const res: any = await api.put(`/ai-config/providers/${prov.id}`, payload)
    await loadOverview()
    syncChatWorkbenchModels(prov.models || [], false)
    if (res?.synced_to_engine) {
      showToast(`已保存「${prov.display_name}」的 ${(prov.models || []).length} 个模型并同步至对话工作台，切换工作台即可生效`)
    } else {
      showToast(`已保存「${prov.display_name}」的 ${(prov.models || []).length} 个模型`)
    }
  } catch (err: any) {
    showToast(`保存失败：${err}`, 'error')
  } finally {
    savingProviderId.value = null
  }
}

async function setDefaultProvider(prov: any) {
  if (!Array.isArray(prov.models) || prov.models.length === 0) {
    showToast('请先点选或添加至少 1 个模型后再设为默认', 'error')
    return
  }
  try {
    await api.put(`/ai-config/providers/${prov.id}`, {
      provider_key: prov.provider_key,
      display_name: prov.display_name,
      base_url: prov.base_url,
      models: prov.models || [],
      is_default: true,
      enabled: true,
      scope: isAdmin.value ? (prov.edit_scope || prov.scope || 'personal') : 'personal',
    })
    await loadOverview()
    syncChatWorkbenchModels(prov.models || [], false)
    showToast(`已将「${prov.display_name}」设为默认并同步 ${(prov.models || []).length} 个模型至对话工作台`)
  } catch (err: any) {
    showToast(`设置默认失败：${err}`, 'error')
  }
}

function toggleProviderExpand(prov: any) {
  prov.expanded = !prov.expanded
  if (prov.expanded) {
    expandedProviderIds.add(prov.id)
  } else {
    expandedProviderIds.delete(prov.id)
  }
}

async function probeProviderModels(prov: any) {
  prov.expanded = true
  expandedProviderIds.add(prov.id)
  probingId.value = prov.id
  prov.probe_result = null
  prov.probe_filter = ''
  try {
    const res: any = await api.post('/ai-config/providers/discover-models', {
      base_url: prov.base_url,
      api_key: prov.edit_api_key || '',
      provider_id: prov.id,
    })
    prov.probe_result = res
  } catch (err: any) {
    prov.probe_result = { ok: false, error: String(err), models: [] }
  } finally {
    probingId.value = null
  }
}

function isModelSelected(prov: any, modelId: string): boolean {
  return Array.isArray(prov.models) && prov.models.some((m: any) => m.id === modelId)
}

function toggleModelInProvider(prov: any, modelId: string) {
  const clean = (modelId || '').trim()
  if (!clean) return
  if (!Array.isArray(prov.models)) prov.models = []
  const idx = prov.models.findIndex((m: any) => m.id === clean)
  if (idx >= 0) {
    prov.models.splice(idx, 1)
  } else {
    addModelToProvider(prov, clean)
  }
}

function filteredDiscoveredModels(prov: any): string[] {
  const list: string[] = Array.isArray(prov.probe_result?.models) ? prov.probe_result.models : []
  const kw = String(prov.probe_filter || '').trim().toLowerCase()
  if (!kw) return list
  return list.filter((mid) => String(mid).toLowerCase().includes(kw))
}

function selectAllFilteredModels(prov: any) {
  for (const mid of filteredDiscoveredModels(prov)) {
    addModelToProvider(prov, mid)
  }
}

function clearProviderModels(prov: any) {
  prov.models = []
}

function formatContextK(rawTokens: any): number {
  const n = Number(rawTokens)
  if (!Number.isFinite(n) || n <= 0) return 128
  return Math.max(1, Math.round(n / 1000))
}

function onContextKInput(model: any, event: Event) {
  const raw = (event.target as HTMLInputElement)?.value ?? ''
  const kVal = Number(raw)
  if (Number.isFinite(kVal) && kVal > 0) {
    model.contextWindow = Math.round(kVal * 1000)
  }
}

function inferModelVision(modelId: string): boolean {
  const low = (modelId || '').trim().toLowerCase()
  if (!low) return false
  if (['-vl', 'vision', 'pixtral', 'llava', 'glm-4v', 'glm-ocr'].some((k) => low.includes(k))) return true
  if (['gemini', 'claude-3', 'claude-4', 'claude-opus', 'claude-sonnet', 'claude-haiku', 'gpt-4o', 'gpt-4.1', 'gpt-5', 'qwen36', 'qwen38'].some((k) => low.includes(k))) return true
  return false
}

function addModelToProvider(prov: any, modelId: string) {
  const clean = (modelId || '').trim()
  if (!clean) return
  if (!Array.isArray(prov.models)) prov.models = []
  if (!prov.models.some((m: any) => m.id === clean)) {
    prov.models.push({
      id: clean,
      contextWindow: 128000,
      maxTokens: 16000,
      reasoning: true,
      vision: inferModelVision(clean),
    })
  }
  prov.new_model_id = ''
}

function removeModelFromProvider(prov: any, idx: number) {
  prov.models.splice(idx, 1)
}

async function removeProvider(prov: any) {
  if (!confirm(`确定要删除模型供应商「${prov.display_name}」吗？`)) return
  deletingProviderId.value = prov.id
  try {
    await api.delete(`/ai-config/providers/${prov.id}`)
    expandedProviderIds.delete(prov.id)
    providers.value = providers.value.filter((p: any) => p.id !== prov.id)
    syncChatWorkbenchModels([], true)
    showToast(`已删除供应商「${prov.display_name}」`)
    await loadOverview()
  } catch (err: any) {
    showToast(`删除失败：${err}`, 'error')
  } finally {
    deletingProviderId.value = null
  }
}

// 新增供应商弹窗
const showAddProviderModal = ref(false)
const probingNew = ref(false)
const newProvider = reactive({
  provider_key: 'deepseek',
  display_name: 'DeepSeek 官方 API',
  base_url: 'https://api.deepseek.com/v1',
  api_key: '',
  default_model_id: 'deepseek-chat',
  scope: 'personal',
  is_default: false,
})

function openAddProviderModal() {
  newProvider.scope = 'personal'
  newProvider.api_key = ''
  showAddProviderModal.value = true
}

function applyProviderPreset(preset: 'halomicro' | 'deepseek' | 'custom') {
  if (preset === 'halomicro') {
    newProvider.provider_key = 'halomicro'
    newProvider.display_name = '公司内网 Halo AI Studio'
    newProvider.base_url = 'http://aistudio.halomicro.com/v1'
    newProvider.default_model_id = 'glm-5.2'
  } else if (preset === 'deepseek') {
    newProvider.provider_key = 'deepseek'
    newProvider.display_name = 'DeepSeek 官方 API'
    newProvider.base_url = 'https://api.deepseek.com/v1'
    newProvider.default_model_id = 'deepseek-chat'
  } else {
    newProvider.provider_key = 'custom-llm'
    newProvider.display_name = '自定义大模型服务'
    newProvider.base_url = 'https://api.openai.com/v1'
    newProvider.default_model_id = 'gpt-4o'
  }
}

async function probeNewProvider() {
  probingNew.value = true
  try {
    const res: any = await api.post('/ai-config/providers/discover-models', {
      base_url: newProvider.base_url,
      api_key: newProvider.api_key,
    })
    if (res.ok && res.models?.length) {
      newProvider.default_model_id = res.models[0]
      showToast(`探测成功！发现模型：${res.models.slice(0, 5).join(', ')}`)
    } else {
      showToast(`探测未返回模型：${res.error || '请检查地址和 Key'}`, 'error')
    }
  } catch (err: any) {
    showToast(`探测失败：${err}`, 'error')
  } finally {
    probingNew.value = false
  }
}

async function createNewProvider() {
  if (!newProvider.base_url.trim()) {
    showToast('请填写接口地址 (Base URL)', 'error')
    return
  }
  try {
    const initialModels = [
      {
        id: newProvider.default_model_id || 'glm-5.2',
        contextWindow: 128000,
        maxTokens: 16000,
        reasoning: true,
        vision: inferModelVision(newProvider.default_model_id || 'glm-5.2'),
      },
    ]
    await api.post('/ai-config/providers', {
      provider_key: newProvider.provider_key,
      display_name: newProvider.display_name,
      base_url: newProvider.base_url,
      api_key: newProvider.api_key,
      models: initialModels,
      scope: isAdmin.value ? newProvider.scope : 'personal',
      is_default: newProvider.is_default,
      enabled: true,
    })
    showAddProviderModal.value = false
    showToast(`已成功添加供应商「${newProvider.display_name}」并同步至工作台`)
    await loadOverview()
    syncChatWorkbenchModels(initialModels, false)
  } catch (err: any) {
    showToast(`添加失败：${err}`, 'error')
  }
}

async function saveVision() {
  try {
    await api.put('/ai-config/vision', {
      enabled: visionForm.enabled,
      url: visionForm.url,
      model: visionForm.model,
      key: visionForm.key || undefined,
    })
    showToast('视觉模型 (Vision API) 配置已保存')
    await loadOverview()
  } catch (err: any) {
    showToast(`保存视觉配置失败：${err}`, 'error')
  }
}

// ── 2. 程序索引操作 ──
async function saveProgramIndex(andRescan = false) {
  try {
    await api.put('/ai-config/program-index', { nas_root: programIndex.nas_root })
    if (andRescan) {
      await triggerRescan(true)
    } else {
      showToast('测试程序库 NAS 路径已保存')
    }
  } catch (err: any) {
    showToast(`保存路径失败：${err}`, 'error')
  }
}

async function triggerRescan(incremental = true) {
  rescanning.value = true
  try {
    await api.post(`/ai-config/program-index/rescan?incremental=${incremental}`)
    programIndex.scan_progress = { running: true }
    showToast(incremental ? '后台增量扫描已启动' : '后台全量重建索引已启动')
  } catch (err: any) {
    showToast(`启动扫描失败：${err}`, 'error')
  } finally {
    rescanning.value = false
  }
}

// ── 3. Skill 管理操作 ──
const showSkillModal = ref(false)
const skillForm = reactive({
  isEdit: false,
  name: '',
  content: '',
  enabled: true,
})

function openSkillEditor(sk?: any) {
  if (sk) {
    skillForm.isEdit = true
    skillForm.name = sk.name
    skillForm.content = sk.content || `# ${sk.name}\n\n${sk.desc || ''}`
    skillForm.enabled = sk.enabled !== false
  } else {
    skillForm.isEdit = false
    skillForm.name = ''
    skillForm.content = '# 新建技能名称\n\n## 适用场景\n当用户询问...\n\n## 执行步骤\n1. ...\n2. ...\n'
    skillForm.enabled = true
  }
  showSkillModal.value = true
}

async function submitSkillModal() {
  if (!skillForm.name.trim()) {
    showToast('请输入技能名称', 'error')
    return
  }
  try {
    await api.post('/ai-config/skills', {
      name: skillForm.name.trim(),
      content: skillForm.content,
      enabled: skillForm.enabled,
    })
    showSkillModal.value = false
    showToast(`技能「${skillForm.name}」已保存`)
    await loadOverview()
  } catch (err: any) {
    showToast(`保存技能失败：${err}`, 'error')
  }
}

async function saveSkillsToggle() {
  const map: Record<string, boolean> = {}
  for (const s of skillsList.value) {
    map[s.name] = Boolean(s.enabled)
  }
  try {
    await api.put('/ai-config/skills/toggle', { skills_enabled: map })
    showToast('Skill 启用状态已更新')
  } catch (err: any) {
    showToast(`更新状态失败：${err}`, 'error')
  }
}

async function removeSkill(name: string) {
  if (!confirm(`确定要删除技能「${name}」吗？`)) return
  try {
    await api.delete(`/ai-config/skills/${encodeURIComponent(name)}`)
    showToast(`已删除技能「${name}」`)
    await loadOverview()
  } catch (err: any) {
    showToast(`删除失败：${err}`, 'error')
  }
}

// ── 4. 插件管理操作 ──
function setAllTools(enabled: boolean) {
  for (const t of TOOLS_CATALOG_META) {
    toolsEnabledMap[t.name] = enabled
  }
  saveToolsConfig()
}

async function saveToolsConfig() {
  try {
    await api.put('/ai-config/tools/toggle', { tools_enabled: { ...toolsEnabledMap } })
    showToast('MCP 插件开关配置已保存')
  } catch (err: any) {
    showToast(`保存插件配置失败：${err}`, 'error')
  }
}

// ── 5. Agent 设置操作 ──
async function saveAgentConfig() {
  savingAgent.value = true
  try {
    await api.put('/ai-config/agent', { ...agentForm })
    showToast('Agent 核心参数设置已保存并同步至引擎')
  } catch (err: any) {
    showToast(`保存 Agent 设置失败：${err}`, 'error')
  } finally {
    savingAgent.value = false
  }
}

// ── 6. 自进化操作 ──
async function clearEvolution() {
  if (!confirm('确定要清空 Agent 的历史对话记忆与调用链统计吗？')) return
  try {
    await api.post('/ai-config/evolution/clear')
    evolutionData.operation_stats = {}
    evolutionData.lessons = []
    showToast('自进化历史记忆与统计已清空')
  } catch (err: any) {
    showToast(`清空失败：${err}`, 'error')
  }
}

// ── 7. 技能广场操作 ──
async function loadSkillMarket() {
  loadingMarket.value = true
  try {
    const res: any = await api.get('/ai-config/skill-market')
    skillMarket.source = res.source || '\\\\192.168.1.111\\Tester\\Chipagent\\skills'
    skillMarket.items = Array.isArray(res.items) ? res.items : []
    skillMarket.error = res.error || ''
  } catch (err: any) {
    skillMarket.error = String(err)
  } finally {
    loadingMarket.value = false
  }
}

async function handleMarketAction(file: string, action: 'install' | 'uninstall') {
  marketBusyFile.value = file
  try {
    await api.post(`/ai-config/skill-market/${action}`, { file })
    showToast(`${action === 'install' ? '已安装/更新' : '已卸载'}技能「${file.replace(/\.md$/, '')}」`)
    await loadSkillMarket()
    await loadOverview()
  } catch (err: any) {
    showToast(`操作失败：${err}`, 'error')
  } finally {
    marketBusyFile.value = ''
  }
}

// ── 对话工作台健康检查与切换 ──
function getChipAgentApiBase(base: string): string {
  const clean = (base || '').replace(/\/+$/, '')
  return clean ? `${clean}/api` : '/chipagent-api'
}

function getHealthUrl(base: string): string {
  return `${getChipAgentApiBase(base)}/health`
}

async function syncAgentSession(): Promise<boolean> {
  const token = localStorage.getItem('access_token') || ''
  if (!token) {
    agentAuthReady.value = false
    return false
  }
  if (agentAuthReady.value && lastSyncedToken.value === token) {
    return true
  }
  try {
    const resp = await fetch(`${getChipAgentApiBase(baseServerUrl.value)}/auth/session`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      credentials: 'same-origin',
      body: JSON.stringify({ token }),
    })
    if (resp.ok) {
      if (lastSyncedToken.value && lastSyncedToken.value !== token) {
        iframeSessionKey.value += 1
        loadingIframe.value = true
        loadingProjectsIframe.value = true
      }
      lastSyncedToken.value = token
      agentAuthReady.value = true
      return true
    }
  } catch {}
  return false
}

async function checkHealth() {
  checking.value = true
  const healthEndpoint = getHealthUrl(baseServerUrl.value)
  try {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 2500)
    const resp = await fetch(healthEndpoint, { method: 'GET', signal: controller.signal })
    clearTimeout(timer)
    serviceStatus.value = resp.ok ? 'online' : 'offline'
    if (resp.ok) {
      await syncAgentSession()
    }
  } catch {
    serviceStatus.value = 'offline'
  } finally {
    checking.value = false
  }
}

function switchMode(mode: ViewMode) {
  if (currentMode.value === mode) return
  currentMode.value = mode
  if (mode === 'settings') {
    loadOverview()
  } else {
    if (mode === 'projects') {
      projectsFrameActivated.value = true
    }
    if (pendingChatRefresh.value) {
      pendingChatRefresh.value = false
      loadingIframe.value = true
      loadingProjectsIframe.value = true
      iframeSessionKey.value += 1
    }
    checkHealth()
  }
}

function onIframeLoad() {
  loadingIframe.value = false
  try {
    iframeRef.value?.contentWindow?.postMessage({ theme: 'light' }, '*')
  } catch {}
}

function onProjectsIframeLoad() {
  loadingProjectsIframe.value = false
  try {
    projectsIframeRef.value?.contentWindow?.postMessage({ theme: 'light' }, '*')
  } catch {}
}

onMounted(async () => {
  window.addEventListener('message', handleIframeTurnMessage)
  await syncAgentSession()
  checkHealth()
  await loadOverview()
  if (isAdmin.value) {
    loadSkillMarket()
  }
  pollTimer = setInterval(() => {
    checkHealth()
  }, 8000)
})

onUnmounted(() => {
  window.removeEventListener('message', handleIframeTurnMessage)
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<style scoped>
.ai-assistant-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #f8fafc;
  overflow: hidden;
  box-sizing: border-box;
  padding: 10px 16px;
  gap: 8px;
}

.assistant-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: #ffffff;
  padding: 8px 16px;
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 14px;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.chat-turn-timer {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 11px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #cbd5e1;
  white-space: nowrap;
  transition: all 0.2s;
}

.chat-turn-timer.running {
  background: #eff6ff;
  color: #1d4ed8;
  border-color: #93c5fd;
}

.chat-turn-timer.done {
  background: #f0fdf4;
  color: #15803d;
  border-color: #86efac;
}

.timer-dot-pulse {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #2563eb;
  animation: timerPulse 1.2s infinite ease-in-out;
}

@keyframes timerPulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.35; transform: scale(0.75); }
}

.view-mode-tabs {
  display: flex;
  background: #f1f5f9;
  padding: 3px;
  border-radius: 6px;
  gap: 2px;
}

.mode-tab-btn {
  border: none;
  background: transparent;
  padding: 5px 14px;
  font-size: 12px;
  font-weight: 500;
  color: #64748b;
  border-radius: 4px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.mode-tab-btn:hover {
  color: #0f172a;
}

.mode-tab-btn.active {
  background: #ffffff;
  color: #2563eb;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
}

.header-right {
  display: flex;
  gap: 6px;
}

.action-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  font-size: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #ffffff;
  color: #334155;
  cursor: pointer;
  transition: all 0.15s ease;
}

.action-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #cbd5e1;
}

.toast-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 14px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
  flex-shrink: 0;
}

.toast-banner.success {
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #065f46;
}

.toast-banner.error {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
}

.toast-close {
  background: none;
  border: none;
  font-size: 16px;
  cursor: pointer;
  color: inherit;
}

/* ==================== 设置中心主布局 ==================== */
.settings-workspace {
  flex: 1;
  display: flex;
  gap: 12px;
  overflow: hidden;
  min-height: 0;
}

.settings-sidebar {
  width: 220px;
  background: #ffffff;
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
  padding: 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex-shrink: 0;
}

.sidebar-group-title {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
  padding: 4px 10px 8px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.sidebar-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border-radius: 6px;
  border: none;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: all 0.15s ease;
}

.sidebar-nav-item:hover {
  background: #f8fafc;
}

.sidebar-nav-item.active {
  background: #eff6ff;
  color: #1d4ed8;
}

.nav-icon {
  font-size: 18px;
  flex-shrink: 0;
}

.nav-text {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.nav-label {
  font-size: 13px;
  font-weight: 600;
  color: #1e293b;
}

.sidebar-nav-item.active .nav-label {
  color: #1d4ed8;
}

.nav-desc {
  font-size: 11px;
  color: #64748b;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.nav-badge {
  background: #e2e8f0;
  color: #475569;
  font-size: 11px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 10px;
}

.sidebar-nav-item.active .nav-badge {
  background: #dbeafe;
  color: #1d4ed8;
}

.settings-main {
  flex: 1;
  background: #ffffff;
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
  padding: 18px 22px;
  overflow-y: auto;
  min-width: 0;
}

.tab-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding-bottom: 12px;
  border-bottom: 1px solid #f1f5f9;
  gap: 16px;
}

.panel-title {
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
  margin: 0 0 4px 0;
}

.panel-desc {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}

.panel-desc code {
  background: #f1f5f9;
  padding: 1px 5px;
  border-radius: 4px;
  color: #0f172a;
}

/* 供应商卡片 */
.provider-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.provider-card {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px 16px;
  background: #ffffff;
  display: flex;
  flex-direction: column;
  gap: 0;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.provider-card.is-default {
  border-color: #93c5fd;
  background: #f8fbff;
}

.provider-card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.provider-card-top.clickable {
  cursor: pointer;
  user-select: none;
}

.provider-card-top.clickable:hover .provider-name {
  color: #2563eb;
}

.expand-arrow {
  font-size: 12px;
  color: #64748b;
  width: 14px;
  text-align: center;
  flex-shrink: 0;
}

.model-count-tag {
  font-size: 11px;
  background: #f1f5f9;
  color: #475569;
  padding: 2px 7px;
  border-radius: 4px;
  font-weight: 500;
}

.provider-card-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed #e2e8f0;
}

.provider-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.provider-name {
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
}

.provider-key-tag {
  font-size: 11px;
  background: #f1f5f9;
  color: #475569;
  padding: 2px 6px;
  border-radius: 4px;
  font-family: monospace;
}

.scope-tag {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 4px;
  font-weight: 500;
}

.scope-tag.personal {
  background: #ede9fe;
  color: #6d28d9;
}

.scope-tag.public {
  background: #e0f2fe;
  color: #0369a1;
}

.default-tag {
  font-size: 11px;
  background: #dbeafe;
  color: #1d4ed8;
  padding: 2px 7px;
  border-radius: 4px;
  font-weight: 600;
}

.key-status-tag {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 4px;
}

.key-status-tag.configured {
  background: #dcfce7;
  color: #15803d;
}

.key-status-tag.missing {
  background: #fef3c7;
  color: #b45309;
}

.provider-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.scope-toggle-group {
  display: inline-flex;
  align-items: center;
  background: #f1f5f9;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 2px;
  gap: 2px;
}

.scope-toggle-btn {
  border: none;
  background: transparent;
  color: #64748b;
  font-size: 12px;
  font-weight: 500;
  padding: 3px 9px;
  border-radius: 4px;
  cursor: pointer;
  line-height: 1.3;
  transition: all 0.15s ease;
}

.scope-toggle-btn:hover:not(:disabled):not(.active) {
  color: #0f172a;
  background: #e2e8f0;
}

.scope-toggle-btn.active {
  background: #ede9fe;
  color: #6d28d9;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}

.scope-toggle-btn.is-public.active {
  background: #0284c7;
  color: #ffffff;
}

.scope-toggle-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.provider-form-grid {
  display: grid;
  grid-template-columns: 1fr 1.5fr;
  gap: 12px;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.form-field label {
  font-size: 12px;
  font-weight: 500;
  color: #334155;
}

.field-hint {
  font-size: 11px;
  color: #94a3b8;
  font-weight: normal;
}

.field-input {
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
  color: #0f172a;
  outline: none;
}

.field-input:focus {
  border-color: #2563eb;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.12);
}

.key-input-group {
  display: flex;
  gap: 8px;
  align-items: center;
}

.key-input-group .field-input {
  flex: 1;
}

.scope-select {
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
  background: #f8fafc;
  color: #334155;
}

.probe-banner {
  padding: 10px 12px;
  border-radius: 6px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.probe-banner-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.probe-banner-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.probe-chips-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 180px;
  overflow-y: auto;
}

.field-input-xs {
  padding: 3px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 11px;
  width: 150px;
  background: #fff;
  color: #0f172a;
}

.btn-xs {
  padding: 3px 8px;
  font-size: 11px;
  border-radius: 5px;
  border: 1px solid #86efac;
  background: #fff;
  color: #15803d;
  cursor: pointer;
}

.btn-xs:hover {
  background: #dcfce7;
}

.probe-banner.ok {
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #166534;
}

.probe-banner.err {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
}

.discovered-model-chip {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  padding: 2px 9px;
  border-radius: 12px;
  font-size: 11px;
  cursor: pointer;
  color: #475569;
  transition: all 0.15s ease;
  user-select: none;
}

.discovered-model-chip:hover {
  border-color: #3b82f6;
  color: #1d4ed8;
}

.discovered-model-chip.selected {
  background: #16a34a;
  border-color: #16a34a;
  color: #ffffff;
  font-weight: 600;
}

.models-section {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.models-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.models-title {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
}

.add-model-inline {
  display: flex;
  gap: 6px;
}

.field-input-sm {
  padding: 4px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  font-size: 12px;
  width: 220px;
}

.model-items {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.model-row {
  display: flex;
  align-items: center;
  gap: 14px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  padding: 6px 10px;
  border-radius: 5px;
  font-size: 12px;
  flex-wrap: wrap;
}

.model-id-badge {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 140px;
  color: #0f172a;
}

.model-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #2563eb;
}

.model-param {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #64748b;
}

.param-num-input {
  width: 84px;
  padding: 3px 6px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  font-size: 12px;
}

.param-unit-group {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.param-num-input-k {
  width: 68px;
}

.param-unit {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
}

.model-checkbox {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #334155;
  cursor: pointer;
}

.btn-icon-del {
  margin-left: auto;
  background: none;
  border: none;
  cursor: pointer;
  font-size: 13px;
}

/* 通用子卡片与统计栏 */
.sub-card {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 14px 16px;
  background: #ffffff;
}

.sub-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.sub-card-title {
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
  margin: 0 0 4px 0;
}

.sub-card-desc {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.stat-box {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px 16px;
}

.stat-label {
  font-size: 12px;
  color: #64748b;
}

.stat-value {
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
  margin-top: 4px;
}

.stat-value.highlight {
  color: #2563eb;
}

.stat-unit {
  font-size: 12px;
  font-weight: normal;
  color: #64748b;
}

.scan-pill {
  font-size: 12px;
  padding: 3px 8px;
  border-radius: 12px;
  font-weight: 500;
}

.scan-pill.idle {
  background: #ecfdf5;
  color: #059669;
}

.scan-pill.running {
  background: #eff6ff;
  color: #2563eb;
}

/* Skill 卡片网格 */
.skills-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
  gap: 12px;
}

.skill-card {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  background: #ffffff;
}

.skill-card.disabled {
  opacity: 0.6;
  background: #f8fafc;
}

.skill-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.skill-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.skill-name {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.auto-skill-tag {
  font-size: 10px;
  background: #fef3c7;
  color: #b45309;
  padding: 1px 5px;
  border-radius: 4px;
}

.skill-desc {
  font-size: 12px;
  color: #64748b;
  margin: 0;
  line-height: 1.4;
}

.skill-card-footer {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

/* 插件管理网格 */
.tool-category-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.category-title {
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  margin: 4px 0;
}

.tools-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(270px, 1fr));
  gap: 10px;
}

.tool-card {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 10px 12px;
  background: #ffffff;
}

.tool-card.disabled {
  opacity: 0.55;
  background: #f8fafc;
}

.tool-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.tool-label {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.tool-code {
  font-size: 11px;
  color: #2563eb;
  background: #eff6ff;
  padding: 1px 5px;
  border-radius: 3px;
}

.tool-desc {
  font-size: 11px;
  color: #64748b;
  margin: 6px 0 0 0;
}

/* Agent 设置 */
.agent-form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 14px;
}

.slider-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.range-slider {
  flex: 1;
}

.slider-val {
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
  min-width: 36px;
}

.field-textarea {
  padding: 8px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
  color: #0f172a;
  resize: vertical;
  font-family: inherit;
}

.field-textarea.mono {
  font-family: Consolas, Monaco, monospace;
}

/* 自进化列表 */
.empty-hint {
  font-size: 12px;
  color: #94a3b8;
  padding: 12px 0;
}

.auto-skill-list,
.op-chain-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 10px;
}

.auto-skill-item,
.op-chain-item {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 8px 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  gap: 12px;
}

.op-chain-code {
  font-family: monospace;
  color: #1e293b;
  word-break: break-all;
  flex: 1;
}

.op-chain-meta {
  display: flex;
  gap: 10px;
  white-space: nowrap;
  color: #64748b;
}

.op-count {
  font-weight: 600;
  color: #2563eb;
}

/* 按钮与通用控件 */
.switch-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #475569;
  cursor: pointer;
}

.header-btn-group,
.preset-btns {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.btn-primary {
  padding: 6px 14px;
  background: #2563eb;
  color: white;
  border: none;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
  font-weight: 500;
}

.btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
}

.btn-secondary {
  padding: 6px 14px;
  background: #f1f5f9;
  color: #334155;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
}

.btn-sm {
  padding: 4px 10px;
  font-size: 12px;
  border-radius: 5px;
  cursor: pointer;
}

.btn-outline {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  color: #334155;
}

.btn-outline:hover {
  background: #f8fafc;
  border-color: #94a3b8;
}

.btn-danger-outline {
  background: #ffffff;
  border: 1px solid #fecaca;
  color: #dc2626;
}

.btn-danger-outline:hover {
  background: #fef2f2;
}

/* 模态框 */
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.modal-card {
  background: #ffffff;
  border-radius: 10px;
  width: 520px;
  max-width: 92vw;
  max-height: 88vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15);
}

.modal-card.modal-lg {
  width: 720px;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 18px;
  border-bottom: 1px solid #f1f5f9;
}

.modal-header h4 {
  margin: 0;
  font-size: 15px;
  color: #0f172a;
}

.modal-close {
  background: none;
  border: none;
  font-size: 20px;
  cursor: pointer;
  color: #64748b;
}

.modal-body {
  padding: 16px 18px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.modal-footer {
  padding: 12px 18px;
  border-top: 1px solid #f1f5f9;
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

/* 网络配置与离线提示 */
.config-banner {
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  padding: 8px 14px;
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex-shrink: 0;
}

.config-form {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #1e3a8a;
}

.config-input {
  flex: 1;
  padding: 4px 8px;
  border: 1px solid #93c5fd;
  border-radius: 4px;
  font-size: 12px;
}

.btn-save {
  padding: 4px 10px;
  background: #2563eb;
  color: white;
  border: none;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
}

.btn-reset {
  padding: 4px 8px;
  background: #e2e8f0;
  color: #475569;
  border: none;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
}

.config-tip {
  margin: 0;
  font-size: 11px;
  color: #3b82f6;
}

.offline-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  background: #ffffff;
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
  padding: 30px 20px;
  text-align: center;
}

.offline-icon {
  font-size: 42px;
  margin-bottom: 8px;
}

.offline-title {
  font-size: 17px;
  font-weight: 600;
  color: #0f172a;
  margin: 0 0 6px 0;
}

.offline-desc {
  font-size: 13px;
  color: #64748b;
  margin: 0 0 16px 0;
}

.offline-steps {
  max-width: 540px;
  text-align: left;
  background: #f8fafc;
  padding: 14px 18px;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
  margin-bottom: 20px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.step-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-size: 12px;
  color: #334155;
}

.step-num {
  background: #2563eb;
  color: #ffffff;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
  font-weight: bold;
  flex-shrink: 0;
}

.offline-actions {
  display: flex;
  gap: 10px;
}

.iframe-container {
  flex: 1;
  position: relative;
  background: #ffffff;
  border-radius: 8px;
  overflow: hidden;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
}

.iframe-loading {
  position: absolute;
  inset: 0;
  background: rgba(255, 255, 255, 0.85);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: #64748b;
  font-size: 12px;
  z-index: 10;
}

.loading-spinner {
  width: 26px;
  height: 26px;
  border: 3px solid #e2e8f0;
  border-top-color: #2563eb;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.assistant-iframe {
  width: 100%;
  height: 100%;
  border: none;
  display: block;
}

.market-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.market-when {
  font-size: 11px;
  color: #475569;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  padding: 6px 8px;
  line-height: 1.4;
}
</style>
